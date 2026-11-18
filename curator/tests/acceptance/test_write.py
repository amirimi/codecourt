"""Write: the hand-built pair, rendered and written into a scratch copy of the fixtures from which the two hand-written
redirect cases were removed, passes LiCode's fixture check, and writing twice changes nothing. With the hand-written
cases present, K1 drops both. Placement fills a track to eight and continues in `<key>-2`, and a missing track is
created with its `service` and its `journeys.yaml` entry."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from curator.adapters.licode_case import catalogue
from curator.domain.contracts import ZERO_USAGE, Bundle, CaseDraft
from curator.domain.families import F1, F2
from curator.domain.profile import Profile, TrackProfile
from curator.services.evaluate import signals
from curator.services.write import place, write, write_case
from tests.acceptance import edits
from tests.acceptance.edits import Run
from tests.acceptance.fixture_tree import (
    HAND_WRITTEN_PAIR,
    HARNESS,
    adapter,
    app_python,
    scratch_tree,
)
from tests.acceptance.pair import Journey, pair

PAIR = pair()
PYTHON = app_python()
needs_app = pytest.mark.skipif(PYTHON is None, reason="LiCode's .venv is not installed")


def bundle_for(journey: Journey, draft: CaseDraft) -> Bundle:
    evidence, plan = journey.evidence, journey.composition.plan
    episode = evidence.episode
    return Bundle(
        rulebook=2,
        family=plan.family,
        case=draft.key,
        revision=1,
        plan=plan,
        adapter=draft.adapter,
        cuts=episode.cuts,
        versions=episode.versions,
        excerpts=evidence.excerpts,
        relationships=episode.relationships,
        events=episode.events,
        probes=episode.probes,
        observations=episode.observations,
        attribution=episode.attribution,
        claims=evidence.claims,
        gates=(),
        review=journey.composition.findings,
        quality=signals(plan, evidence),
        flags=(),
        usage=ZERO_USAGE,
        model="anthropic/claude-sonnet-5.5",
        horizon=episode.horizon,
    )


def episode_cases(profile: Profile) -> tuple[tuple[CaseDraft, Bundle], ...]:
    case = adapter(profile, Path("python"))
    written = []
    for journey in (PAIR.first, PAIR.second):
        draft = case.render(journey.composition.plan, journey.evidence)
        assert isinstance(draft, CaseDraft)
        written.append((draft, bundle_for(journey, draft)))
    return tuple(written)


def snapshot(tree: Path) -> dict[str, bytes]:
    return {str(path.relative_to(tree)): path.read_bytes() for path in sorted(tree.rglob("*")) if path.is_file()}


@needs_app
def test_the_pair_written_into_the_fixtures_passes_check_fixtures_and_writing_twice_changes_nothing(tmp_path, requests_profile):
    tree = scratch_tree(tmp_path, HAND_WRITTEN_PAIR)
    cases = episode_cases(requests_profile)
    assert write(cases, tree, requests_profile) == "requests-credentials"
    track = yaml.safe_load((tree / "journeys" / "requests-credentials.yaml").read_text())
    assert track["cases"][-2:] == [draft.key for draft, _ in cases]
    assert (tree / "cases" / cases[0][0].key / "evidence" / "bundle.json").is_file()
    written = yaml.safe_load((tree / "cases" / cases[0][0].key / "case.yaml").read_text())
    assert written["taken"] == "carry"
    assert PYTHON is not None
    fixtures = adapter(requests_profile, PYTHON).check_fixtures(tree)
    assert fixtures.passed, fixtures.detail
    before = snapshot(tree)
    write(cases, tree, requests_profile)
    assert snapshot(tree) == before


@needs_app
@pytest.mark.skipif(not HARNESS.is_file(), reason="app/evidence_harness.py does not exist yet")
def test_each_written_case_passes_its_evidence_check_against_the_real_harness(tmp_path, requests_profile):
    tree = scratch_tree(tmp_path, HAND_WRITTEN_PAIR)
    write(episode_cases(requests_profile), tree, requests_profile)
    assert PYTHON is not None
    result = adapter(requests_profile, PYTHON).check_evidence(tree)
    assert result.passed, result.detail


def test_with_the_hand_written_cases_present_k1_drops_both(tmp_path, policy):
    tree = scratch_tree(tmp_path, ())
    published = catalogue(tree)
    for journey, family, passed in ((PAIR.first, F1, frozenset()), (PAIR.second, F2, frozenset({"cut_4718"}))):
        found = edits.results(Run(journey=journey, family=family, catalogue=published, passed=passed), policy)
        assert not edits.gate(found, "K1").passed


def test_a_full_track_continues_in_a_second_track_titled_ii(tmp_path, requests_profile):
    tree = scratch_tree(tmp_path, HAND_WRITTEN_PAIR)
    cases = episode_cases(requests_profile)
    for draft, bundle in cases:
        write_case(draft, bundle, tree)
    path = tree / "journeys" / "requests-credentials.yaml"
    document = yaml.safe_load(path.read_text())
    document["cases"] = [f"case-{index}" for index in range(7)]
    path.write_text(yaml.safe_dump(document, sort_keys=False))
    keys = tuple(draft.key for draft, _ in cases)
    assert place(tree, requests_profile, keys, ("requests/sessions.py",)) == "requests-credentials-2"
    second = yaml.safe_load((tree / "journeys" / "requests-credentials-2.yaml").read_text())
    assert second["title"] == "Where credentials go II"
    assert second["cases"] == list(keys)
    assert second["topics"] == list(requests_profile.tracks[0].topics)
    assert yaml.safe_load((tree / "journeys.yaml").read_text())["journeys"][-1] == "requests-credentials-2"


@needs_app
def test_a_missing_track_is_created_with_its_service_and_listed_in_practice(tmp_path, requests_profile):
    redirects = TrackProfile(
        key="requests-redirects",
        paths=("requests/sessions.py",),
        title="Where redirects go",
        destination="Review Requests redirect changes.",
        introduction="Changes to how psf/requests follows redirects.",
        topics=("python", "requests", "http"),
    )
    profile = requests_profile.model_copy(update={"tracks": (redirects, *requests_profile.tracks)})
    tree = scratch_tree(tmp_path, ())
    assert write(episode_cases(profile), tree, profile) == "requests-redirects"
    created = yaml.safe_load((tree / "journeys" / "requests-redirects.yaml").read_text())
    assert 1 <= len(created["service"]) <= 4
    assert all(part["signature"].startswith("def ") for part in created["service"])
    assert yaml.safe_load((tree / "journeys.yaml").read_text())["journeys"][-1] == "requests-redirects"
    assert PYTHON is not None
    fixtures = adapter(profile, PYTHON).check_fixtures(tree)
    assert fixtures.passed, fixtures.detail
