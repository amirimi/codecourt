"""The reference episode from seed psf/requests#4851 alone, offline: git answers and sandbox batches replay from the
golden store, and the REST captures through the real GitHubSources over replay. Expectations are section 2 of docs/curator-history.md and section 15 of docs/curator.md."""

import shutil
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from curator.adapters.git_objects import ReplayGit
from curator.adapters.http import ReplayHttp
from curator.adapters.codecourt_contract import Checkout
from curator.adapters.sandbox import RecordedSandbox
from curator.adapters.store import FileStore
from curator.domain.budget import Meter, no_time
from curator.domain.contracts import CodeRevisions, Cut, Episode, Observation, SourceResult
from curator.domain.families import REGISTRY
from curator.domain.outcome import Abstain
from curator.services.assemble import assemble, derive_outcomes
from curator.services.observe import PackageFiles, classify, observe
from tests.conftest import REFERENCE
from tests.evidence_support import built_image, docker_sandbox
from tests.reference import FIX_BASE, FIX_HEAD, INTRODUCING_HEAD, REPOSITORY, RUN_ID, SEED, TABLE, TABLE_PROBES, TABLE_REVISIONS, Reference, harness, reference_finding, run_reference
from curator.domain.contracts import ArtifactVersion
from curator.services.ports import SourceReader
from tests.sources_support import sources_over


DISCRIMINATING = [
    ("https://example.com:443/foo", "https://example.com/bar"),
    ("http://example.com:80/foo", "http://example.com/bar"),
    ("https://example.com/foo", "https://example.com:443/bar"),
    ("http://example.com/foo", "http://example.com:80/bar"),
]


@pytest.fixture(scope="module")
def reference(tmp_path_factory, requests_profile, policy, codecourt) -> Reference:
    golden = FileStore(REFERENCE)
    git = ReplayGit(store=golden, repository=REPOSITORY)
    sandbox = RecordedSandbox(inner=None, store=golden, run_id=RUN_ID, harness=harness(codecourt))
    return run_reference(REFERENCE, tmp_path_factory.mktemp("scratch"), git, sandbox, requests_profile, policy, codecourt)


@pytest.fixture(scope="module")
def episode(reference) -> Episode:
    assert isinstance(reference.episode, Episode), reference.episode
    return reference.episode


def native(episode: Episode, version_id: str) -> str:
    version = episode.version(version_id)
    assert version is not None, version_id
    return version.native_id


def observed(observations: tuple[Observation, ...], probe_id: str, revision: str) -> Observation:
    return next(item for item in observations if item.probe_id == probe_id and item.revision == revision)


def test_every_cell_of_the_reference_table_with_rebuild_auth(reference):
    for probe, (_, cells) in zip(TABLE_PROBES, TABLE, strict=True):
        for revision, cell in zip(TABLE_REVISIONS, cells.split(), strict=True):
            found = observed(reference.table, probe.id, revision)
            assert found.outcome == "value" and found.repeats == 2
            assert found.value is (cell == "keep"), (probe.args, revision)


def test_the_table_observations_name_the_files_the_synthetic_module_read(reference):
    found = observed(reference.table, TABLE_PROBES[4].id, FIX_HEAD)
    assert set(found.used) == {"requests/sessions.py", "requests/compat.py", "requests/utils.py"}
    assert found.image.startswith("sha256:") and found.lines


def test_the_table_gives_twelve_probes_on_should_strip_auth_the_consequence_s_four_rows_last(episode):
    assert len(episode.probes) == 12
    assert {probe.target for probe in episode.probes} == {"requests/sessions.py::SessionRedirectMixin.should_strip_auth"}
    assert sorted(tuple(probe.args) for probe in episode.probes[-4:]) == sorted(DISCRIMINATING)
    assert all(probe.origin == "test_diff" and probe.self_attrs == {} for probe in episode.probes)


def test_the_four_rows_discriminate_and_the_eight_older_assertions_are_controls(episode, reference):
    classified = classify(episode.probes, episode.observations, FIX_BASE, FIX_HEAD)
    assert [tuple(probe.args) for probe in classified.discriminating] == DISCRIMINATING
    for probe in classified.discriminating:
        assert observed(episode.observations, probe.id, FIX_BASE).value is True
        assert observed(episode.observations, probe.id, FIX_HEAD).value is False
    assert len(classified.controls) == 8
    for probe in classified.controls:
        values = {observed(source, probe.id, revision).value for source, revision in ((reference.controls, INTRODUCING_HEAD), (episode.observations, FIX_BASE), (episode.observations, FIX_HEAD))}
        assert len(values) == 1


def test_attribution_with_should_strip_auth_is_introduced_with_target_in_pull_4718(episode):
    attribution = episode.attribution
    assert attribution is not None
    assert (attribution.result, attribution.commit, attribution.pull) == ("introduced_with_target", INTRODUCING_HEAD, 4718)


def test_the_relationships_of_the_reference_episode(episode):
    found = {(item.kind, item.state, item.method, native(episode, item.source), native(episode, item.target)) for item in episode.relationships}
    assert ("closes", "explicit", "timeline", "4851", "4850") in found
    assert ("closes", "explicit", "closing_keyword", "4718", "4716") in found
    assert ("introduces", "corroborated", "behaviour", "4718", INTRODUCING_HEAD) in found
    assert ("corrects", "corroborated", "behaviour", "4851", INTRODUCING_HEAD) in found
    assert ("references", "explicit", "timeline", "4851", "4718") in found
    assert ("releases", "explicit", "tag_contains", "v2.20.0", "c45d7c49ea75133e52ab22a8e9e13173938e36ff") in found
    assert ("releases", "explicit", "tag_contains", "v2.20.1", "eaab47f033cae3bd443abb6707dfc30ae3482c36") in found
    corrects = next(item for item in episode.relationships if item.kind == "corrects")
    assert corrects.basis and all(basis.startswith("ob_") for basis in corrects.basis)


def test_the_events_and_releases_of_the_reference_episode(episode):
    found = [(event.kind, event.at.date(), event.at_basis, event.number, event.release) for event in episode.events]
    assert found == [
        ("merged", date(2018, 9, 14), "api_event", 4718, None),
        ("released", date(2018, 10, 18), "tag_notes", None, "v2.20.0"),
        ("reported", date(2018, 10, 29), "api_event", 4850, None),
        ("merged", date(2018, 10, 29), "api_event", 4851, None),
        ("released", date(2018, 11, 8), "tag_notes", None, "v2.20.1"),
    ]
    releases = {(native(episode, event.subject), native(episode, item.target)) for event in episode.events if event.kind == "released" for item in episode.relationships if item.kind == "releases" and item.source == event.subject}
    assert releases == {
        ("HISTORY.md@bd840450c0d1e9db3bf62382c15d96378cc3a056", "4718"),
        ("HISTORY.md@6cfbe1aedd56f8c2f9ff8b968efe65b22669795b", "4851"),
    }
    tags = {version.native_id: version.version_key for version in episode.versions if version.kind == "tag"}
    assert set(tags) == {"v2.20.0", "v2.20.1"}


def test_the_episode_leaves_cuts_and_outcomes_to_the_cut_stage(episode):
    assert episode.cuts == () and episode.outcomes == ()
    assert episode.profile == "psf-requests" and episode.seed == SEED.id


def test_derived_outcomes_are_merged_then_fixed_for_4718_and_merged_for_4851(episode):
    pulls = {version.native_id: version.id for version in episode.versions if version.kind == "pull"}
    boundary = datetime(2018, 9, 14, 12, 8, 5, tzinfo=UTC)
    first = Cut(id="cut_f1", family="lineage", subject=pulls["4718"], subject_title=None, code=CodeRevisions(reviewed=INTRODUCING_HEAD, base="dd754d13de250a6af8a68a6a83a8b4419fd429c6", teaching_base="dd754d13de250a6af8a68a6a83a8b4419fd429c6"), boundary=boundary, boundary_basis="ev", admitted=(), excluded=(), prerequisite=None)
    second = first.model_copy(update={"id": "cut_f2", "family": "lineage", "subject": pulls["4851"], "prerequisite": "cut_f1"})
    outcomes = {item.cut: item.outcome for item in derive_outcomes(episode, (first, second))}
    assert outcomes == {"cut_f1": "merged_then_fixed", "cut_f2": "merged"}


@dataclass
class WithoutIssue:
    """The real reader with one issue hidden and, optionally, the fix's description removed."""

    inner: SourceReader
    hidden: int = 0
    no_description: bool = False

    def issue(self, repository: str, number: int) -> SourceResult:
        if number == self.hidden:
            return SourceResult(status="not_found", retry_at=None, versions=(), pull=None, issue=None, gaps=())
        return self.inner.issue(repository, number)

    def pull(self, repository: str, number: int) -> SourceResult:
        found = self.inner.pull(repository, number)
        if self.no_description and number == 4851 and found.pull is not None:
            return found.model_copy(update={"pull": found.pull.model_copy(update={"body_version": None})})
        return found

    def text(self, version_id: str) -> str | None:
        return self.inner.text(version_id)

    def version(self, version_id: str) -> ArtifactVersion | None:
        return self.inner.version(version_id)

    def commit_pulls(self, repository: str, sha: str) -> tuple[int, ...]:
        return self.inner.commit_pulls(repository, sha)

    def advisories(self, repository: str) -> SourceResult:
        return self.inner.advisories(repository)


def scratch_store(scratch: Path) -> FileStore:
    store = FileStore(scratch / "store")
    shutil.copytree(REFERENCE, store.root)
    return store


def real_sources(store: FileStore, profile, policy) -> SourceReader:
    return sources_over(ReplayHttp(store), store, ReplayGit(store=store, repository=REPOSITORY), policy, profile)


def assemble_with(sources: SourceReader, store: FileStore, profile, policy, codecourt: Checkout) -> Episode | Abstain:
    git = ReplayGit(store=store, repository=REPOSITORY)
    sandbox = RecordedSandbox(inner=None, store=store, run_id=RUN_ID, harness=harness(codecourt))
    found = assemble(SEED, reference_finding(policy, profile, codecourt), REGISTRY.seeded_by("fixed"), store, sandbox, sources, git, profile, policy, Meter(limits=policy.budget, price=policy.price(), stopwatch=no_time), None)
    if isinstance(found, Abstain):
        return found
    assert not found.stopped, found.stopped
    return found.episode


def test_without_issue_4850_the_report_falls_back_to_the_fix_description(tmp_path, requests_profile, policy, codecourt):
    store = scratch_store(tmp_path)
    found = assemble_with(WithoutIssue(inner=real_sources(store, requests_profile, policy), hidden=4850), store, requests_profile, policy, codecourt)
    assert isinstance(found, Episode)
    reported = next(event for event in found.events if event.kind == "reported")
    assert reported.number == 4851 and native(found, reported.subject) == "4851"


def test_without_issue_4850_or_a_description_the_fix_gives_no_report(tmp_path, requests_profile, policy, codecourt):
    store = scratch_store(tmp_path)
    sources = WithoutIssue(inner=real_sources(store, requests_profile, policy), hidden=4850, no_description=True)
    found = assemble_with(sources, store, requests_profile, policy, codecourt)
    assert isinstance(found, Abstain) and found.reason == "no_report"


def test_a_spent_sandbox_budget_pauses_the_candidate(tmp_path, requests_profile, policy, codecourt):
    tight = policy.model_copy(update={"budget": policy.budget.model_copy(update={"sandbox_cpu_seconds": -1})})
    store = scratch_store(tmp_path)
    found = assemble_with(real_sources(store, requests_profile, tight), store, requests_profile, tight, codecourt)
    assert isinstance(found, Abstain) and found.reason == "budget_paused"


@pytest.mark.live
def test_the_docker_sandbox_gives_the_reference_table(policy, requests_profile, codecourt):
    sandbox = docker_sandbox(policy.sandbox, built_image(codecourt.root))
    files = PackageFiles(git=ReplayGit(store=FileStore(REFERENCE), repository=REPOSITORY), roots=requests_profile.package_roots)
    found = observe(TABLE_PROBES, TABLE_REVISIONS, sandbox, files)
    for probe, (_, cells) in zip(TABLE_PROBES, TABLE, strict=True):
        for revision, cell in zip(TABLE_REVISIONS, cells.split(), strict=True):
            item = observed(found, probe.id, revision)
            assert item.repeats == 2 and item.value is (cell == "keep")
