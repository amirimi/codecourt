"""A change that held, offline: pull request 4851 fixed `should_strip_auth` and nothing later touched the behaviour it
began. Answered from the frozen reference store alone, its own pull request seeds the build, the held family's
evidence observes its rows at its base and head and at the newest change to the function, its one cut records a plain
merge, and its skeleton tells the merge and the release with no report and no correction."""

import shutil
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path

import pytest

from curator.adapters.sandbox import RecordedSandbox, harness_sha256
from curator.adapters.store import FileStore
from curator.adapters.codecourt_case import CodeCourtCase
from curator.commands.building import admitted_seed, seed_for
from curator.commands.wiring import (
    pipeline_over,
    policy_and_profile,
    closed_by,
    recorded_model,
    recorded_time,
    replay_adapters,
    suite_tools,
    table_builder,
)
from curator.domain.budget import Meter, no_time
from curator.domain.claims import central_claim
from curator.domain.consequence import Finding, Held, trajectories
from curator.domain.contracts import Episode, Evidence, JourneyPlan, Seed
from curator.domain.families import HELD
from curator.domain.gates.context import correcting_cut_of, discriminating_probes
from curator.domain.gates.family import introducing_cut_of
from curator.domain.plan import SKELETONS, Skeleton
from curator.domain.templates import end_state_template
from curator.services.assemble import Assembled, assemble
from curator.services.briefs import Material
from curator.services.build import Pipeline, Seeded, build_journey, code_for, episode_texts, make_cut, material_for
from curator.services.compose.plan import material_claims
from curator.services.fetch import SourceDeferred
from curator.services.funnel import FunctionReport
from curator.services.lineage import lineages
from curator.services.tests_tier import second_tier
from curator.services.reference import REFERENCE
from tests.acceptance.test_reference_build import FROZEN
from tests.reference import FIX_HEAD


@dataclass(frozen=True)
class HeldRun:
    pipeline: Pipeline
    seed: Seed
    finding: Finding
    episode: Episode
    spent: Pipeline


@pytest.fixture(scope="module")
def held(tmp_path_factory, codecourt) -> HeldRun:
    store = FileStore(Path(tmp_path_factory.mktemp("held")) / "store")
    shutil.copytree(FROZEN, store.root)
    policy, profile = policy_and_profile("psf-requests")
    target = CodeCourtCase(profile=profile, checkout=codecourt, python=Path("unused"))
    adapters = replay_adapters(store, profile, target, recorded_time(store), closed_by(target))
    path, _, member = REFERENCE.function.partition("::")
    lineage = next(item for item in lineages(adapters.git, profile.source, adapters.git.head(profile.default_branch), (path,)) if item.member == member)
    sandbox = RecordedSandbox(inner=None, store=store, run_id="held", harness=harness_sha256(codecourt.harness()))
    suite = suite_tools(store, "held", policy, profile, False)
    table = table_builder(store, policy, profile, adapters.git, sandbox, suite, "held", no_time).build(lineage, profile.window.since)
    change = next(item for item in trajectories(table, lineage, policy.lineage.chain, None) if isinstance(item, Held))
    finding = Finding(lineage=lineage, table=table, change=change)
    meter = Meter(limits=policy.budget, price=policy.price(), stopwatch=no_time)
    pipeline = pipeline_over(store, adapters.http, adapters.token, adapters.git, sandbox, suite, recorded_model(store, policy, "held", None), policy, profile, meter, Path("unused"), target, adapters.closed, adapters.now)
    seed = seed_for(pipeline, finding)
    assert seed is not None
    assembled = assemble(seed, finding, (HELD,), store, sandbox, pipeline.sources, adapters.git, profile, policy, meter, suite)
    assert isinstance(assembled, Assembled) and not assembled.stopped, assembled
    no_requests = Meter(limits=policy.budget.model_copy(update={"http_requests": 0}), price=policy.price(), stopwatch=no_time)
    spent = pipeline_over(store, adapters.http, adapters.token, adapters.git, sandbox, suite, recorded_model(store, policy, "held", None), policy, profile, no_requests, Path("unused"), target, adapters.closed, adapters.now)
    return HeldRun(pipeline=pipeline, seed=seed, finding=finding, episode=assembled.episode, spent=spent)


def test_the_change_that_held_seeds_its_own_pull_request(held):
    assert held.finding.change.cut == FIX_HEAD
    assert (held.seed.pull, held.seed.consequence) == (4851, None)


def test_its_rows_are_observed_at_its_base_head_and_the_newest_change_and_nothing_corrects_it(held):
    episode = held.episode
    assert episode.end == "held" and episode.newest == held.finding.table.revisions[-1]
    assert episode.discriminating
    newest = {item.probe_id for item in episode.observations if item.revision == episode.newest}
    assert set(episode.discriminating) <= newest
    assert episode.attribution is not None and episode.attribution.pull == 4851
    kinds = {relationship.kind for relationship in episode.relationships}
    assert "introduces" in kinds and not {"corrects", "reverts"} & kinds
    assert episode.chain == ()


def test_its_one_cut_is_a_plain_merge_and_its_skeleton_tells_no_report_or_correction(held):
    seeded = Seeded(episode=held.episode, stopped={})
    tier = second_tier(held.pipeline.suite, held.pipeline.git, held.pipeline.profile, held.pipeline.policy, Meter(limits=held.pipeline.policy.budget, price=held.pipeline.policy.price(), stopwatch=no_time))
    assert make_cut(held.pipeline, seeded, held.seed, HELD, tier) is None
    record = seeded.cuts[HELD.key]
    assert [cut.id for cut in seeded.episode.cuts] == [record.id]
    assert [(found.cut, found.outcome) for found in seeded.episode.outcomes] == [(record.id, "merged")]
    code = code_for(held.pipeline, seeded, record)
    material = material_for(held.pipeline, seeded.episode, record, HELD, episode_texts(seeded.episode, held.pipeline.store), code)
    assert isinstance(material, Material), material
    laid = SKELETONS[HELD.skeleton](material.episode, material.cut, HELD, material.excerpts, material.texts)
    assert isinstance(laid, Skeleton)
    told = [material.episode.event(beat.event).kind for beat in laid.told() if beat.event is not None]
    assert told[0] == "merged" and "reported" not in told and "reverted" not in told
    claims = material_claims(material, laid)
    assert central_claim(material.episode, material.cut, claims) is not None
    ending = end_state_template(material.episode, claims)
    assert ending is not None and ending[0].template.startswith("At the newest change to the function, ")


def test_a_result_at_the_newest_change_that_too_few_runs_agreed_on_is_left_out_of_the_episode(held):
    pipeline = held.pipeline
    strict = pipeline.policy.model_copy(update={"sandbox": pipeline.policy.sandbox.model_copy(update={"repeats": 3})})
    meter = Meter(limits=strict.budget, price=strict.price(), stopwatch=no_time)
    assembled = assemble(held.seed, held.finding, (HELD,), pipeline.store, pipeline.sandbox, pipeline.sources, pipeline.git, pipeline.profile, strict, meter, pipeline.suite)
    assert isinstance(assembled, Assembled)
    revisions = {item.revision for item in assembled.episode.observations}
    assert assembled.episode.newest not in revisions and FIX_HEAD in revisions


def test_a_result_the_journey_rests_on_that_too_few_runs_agreed_on_stops_it_before_any_model_request(held):
    seeded = Seeded(episode=held.episode, stopped={})
    assert make_cut(held.pipeline, seeded, held.seed, HELD, None) is None
    record = seeded.cuts[HELD.key]
    code_for(held.pipeline, seeded, record)
    probe = seeded.episode.discriminating[0]
    observations = tuple(
        item.model_copy(update={"repeats": 1}) if (item.probe_id, item.revision) == (probe, record.code.reviewed) else item
        for item in seeded.episode.observations
    )
    episode = seeded.episode.model_copy(update={"observations": observations})
    journey = build_journey(replace(held.pipeline, catalogue=tuple), episode, HELD, record, seeded.codes, None, frozenset())
    assert journey.stopped is not None and (journey.stopped.reason, journey.stopped.stage) == ("E2", "compose")
    assert journey.composition is None


def test_the_evidence_gates_read_the_one_cut_as_both_the_change_and_what_it_is_compared_by(held):
    seeded = Seeded(episode=held.episode, stopped={})
    tier = second_tier(held.pipeline.suite, held.pipeline.git, held.pipeline.profile, held.pipeline.policy, Meter(limits=held.pipeline.policy.budget, price=held.pipeline.policy.price(), stopwatch=no_time))
    assert make_cut(held.pipeline, seeded, held.seed, HELD, tier) is None
    record = seeded.cuts[HELD.key]
    plan = JourneyPlan(id="plan_held", family=HELD.key, episode=seeded.episode.id, cuts=(record.id,), exhibits=(), quotes=(), beats=(), decisions=(), central_claim="", payoff=(), target="codecourt_case")
    evidence = Evidence(episode=seeded.episode, excerpts=(), excerpt_observations=(), claims=(), texts={})
    assert introducing_cut_of(plan, evidence) == record == correcting_cut_of(plan, evidence)
    assert {probe.id for probe in discriminating_probes(plan, evidence)} == set(seeded.episode.discriminating)


def test_a_cut_that_reaches_the_episode_request_cap_stops_the_journey_with_budget_paused(held):
    seeded = Seeded(episode=held.episode, stopped={})
    stopped = make_cut(held.spent, seeded, held.seed, HELD, None)
    assert stopped is not None
    assert (stopped.reason, stopped.stage) == ("budget_paused", "cut")


def test_a_seed_that_reaches_the_episode_request_cap_notes_budget_paused_and_builds_nothing(held, tmp_path):
    report = FunctionReport(function=REFERENCE.function)
    assert admitted_seed(held.spent, report, held.finding, tmp_path) is None
    assert [(candidate.outcome, candidate.reason) for candidate in report.candidates] == [("budget_paused", "the episode reached 0 HTTP requests")]


class Deferring:
    """Sources whose every question about a commit's pull requests GitHub asks to wait on past the reader's limit."""

    def commit_pulls(self, repository: str, sha: str) -> tuple[int, ...]:
        raise SourceDeferred(f"{repository} commit {sha} may be retried later", datetime(2026, 12, 5, 22, tzinfo=UTC))


def test_a_seed_github_defers_notes_the_wait_and_builds_nothing(held, tmp_path):
    report = FunctionReport(function=REFERENCE.function)
    assert admitted_seed(replace(held.pipeline, sources=Deferring()), report, held.finding, tmp_path) is None
    assert [candidate.outcome for candidate in report.candidates] == ["source_deferred"]
    assert report.candidates[0].reason.endswith("may be retried later")
