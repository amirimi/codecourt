"""An eval: N builds of one recorded run, each in its own copy of the run's store, compared by code.

The report holds each build's state, journeys and cost by stage, every attempt with its cap and spend, the inputs the
builds ran on, the comparison and its verdict, and what code counts of each build's quality. Two reports of the same
build target, one profile and its functions, can be set side by side, field by field, with the inputs that differ
between them named, a re-recorded source run among them. When either eval
is incomplete the comparison is partial: it reads only the complete builds and names the state of the rest.
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime

from curator.domain.cache import CacheMiss
from curator.domain.compare import BuildRecord, BuildState, Comparison, FieldStanding, compare, side_by_side
from curator.domain.contracts import Frozen, ModelRoute
from curator.domain.runs import JourneyRecord

COMPARED_INPUTS = ("source", "runs", "live", "policy_sha256", "prompts_sha256", "model")


class EvalRefused(RuntimeError):
    pass


class StageCost(Frozen):
    """One stage's requests by one route. A stage recorded before routes went by OpenRouter."""

    stage: str
    requests: int
    cost_usd: float
    cache_read_tokens: int
    cache_write_tokens: int
    route: ModelRoute = "openrouter"


class EvalBuild(Frozen):
    """One build of the eval as its latest attempt left it. `detail` names the stage a spent-out build stopped at,
    the question a store-miss build could not have answered, or when the model's usage limit resets. A build the limit
    kept from starting has no run. `misses` holds every prompt-cache miss among the build's
    live requests, with its cause."""

    build: int
    attempt: int
    state: BuildState
    detail: str
    run: str | None
    spent_usd: float
    stages: tuple[StageCost, ...]
    journeys: tuple[JourneyRecord, ...]
    misses: tuple[CacheMiss, ...]


class EvalAttempt(Frozen):
    attempt: int
    builds: tuple[int, ...]
    cap_usd: float
    spent_usd: float


class EvalInputs(Frozen):
    source: str
    runs: int
    live: bool
    policy_sha256: str
    prompts_sha256: str
    model: str


class BuildQuality(Frozen):
    """What code counts of one build: the slots that fell back to a template, the editorial flags it raised, its
    refusals by gate or review rule, and its model requests by stage."""

    build: int
    templated: tuple[str, ...]
    flags: tuple[str, ...]
    refusals: dict[str, int]
    requests: dict[str, int]


class EvalReport(Frozen):
    id: str
    created_at: datetime
    inputs: EvalInputs
    builds: tuple[EvalBuild, ...]
    attempts: tuple[EvalAttempt, ...]
    spent_usd: float
    comparison: Comparison
    quality: tuple[BuildQuality, ...]


class EvalStanding(Frozen):
    """One eval as a side-by-side comparison reads it: its complete builds, and each other build with its state and
    what stopped it."""

    eval: str
    builds: int
    complete: tuple[int, ...]
    incomplete: tuple[str, ...]


class Against(Frozen):
    """Two evals field by field. `partial` holds when either eval is incomplete, and then each field stands on the
    complete builds alone."""

    earlier: EvalStanding
    later: EvalStanding
    partial: bool
    inputs: tuple[str, ...]
    fields: tuple[FieldStanding, ...]


def build_record(build: EvalBuild) -> BuildRecord:
    return BuildRecord(build=build.build, state=build.state, detail=build.detail, journeys=build.journeys)


def refusals(journeys: tuple[JourneyRecord, ...]) -> dict[str, int]:
    counted: Counter[str] = Counter()
    for journey in journeys:
        counted.update(gate.id for gate in journey.gates if not gate.passed)
        counted.update(review.rule for review in journey.review if review.verdict != "yes")
    return dict(sorted(counted.items()))


def quality_of(build: EvalBuild) -> BuildQuality:
    return BuildQuality(
        build=build.build,
        templated=tuple(slot for journey in build.journeys for slot in journey.templated),
        flags=tuple(flag for journey in build.journeys for flag in journey.flags),
        refusals=refusals(build.journeys),
        requests={stage.stage: stage.requests for stage in build.stages},
    )


def report_of(eval_id: str, created_at: datetime, inputs: EvalInputs, builds: tuple[EvalBuild, ...], attempts: tuple[EvalAttempt, ...]) -> EvalReport:
    ordered = tuple(sorted(builds, key=lambda build: build.build))
    assert [build.build for build in ordered] == list(range(1, inputs.runs + 1)), f"the eval {eval_id} holds builds 1 to {inputs.runs}"
    return EvalReport(
        id=eval_id,
        created_at=created_at,
        inputs=inputs,
        builds=ordered,
        attempts=attempts,
        spent_usd=sum(attempt.spent_usd for attempt in attempts),
        comparison=compare(tuple(build_record(build) for build in ordered)),
        quality=tuple(quality_of(build) for build in ordered),
    )


def differing_inputs(earlier: EvalInputs, later: EvalInputs) -> tuple[str, ...]:
    before, after = earlier.model_dump(), later.model_dump()
    return tuple(name for name in COMPARED_INPUTS if before[name] != after[name])


def standing_of(report: EvalReport) -> EvalStanding:
    incomplete = tuple(f"build {build.build} {build.state.replace('_', ' ')}: {build.detail}" for build in report.builds if build.state != "complete")
    complete = tuple(build.build for build in report.builds if build.state == "complete")
    return EvalStanding(eval=report.id, builds=len(report.builds), complete=complete, incomplete=incomplete)


def complete_records(report: EvalReport) -> tuple[BuildRecord, ...]:
    return tuple(build_record(build) for build in report.builds if build.state == "complete")


def against(earlier: EvalReport, later: EvalReport, earlier_target: str, later_target: str) -> Against:
    """Two evals of one build target, field by field, partial when either is incomplete. Each target names the source
    run's profile and functions, so a re-recorded run of the same build compares with the run it replaced."""
    if earlier_target != later_target:
        raise EvalRefused(f"{earlier.id} rebuilt {earlier_target} and {later.id} rebuilt {later_target}, so they cannot be set side by side")
    for report in (earlier, later):
        if not complete_records(report):
            raise EvalRefused(f"{report.id} has no complete build to set beside the other")
    fields = side_by_side(complete_records(earlier), complete_records(later))
    partial = any(report.comparison.verdict == "incomplete" for report in (earlier, later))
    return Against(earlier=standing_of(earlier), later=standing_of(later), partial=partial, inputs=differing_inputs(earlier.inputs, later.inputs), fields=fields)


def configuration_problems(report: EvalReport, policy_sha256: str, prompts_sha256: str, model: str) -> list[str]:
    """Each way the current configuration differs from the one the eval's builds ran on."""
    problems = []
    if report.inputs.policy_sha256 != policy_sha256:
        problems.append("the policy changed")
    if report.inputs.prompts_sha256 != prompts_sha256:
        problems.append("the prompts changed")
    if report.inputs.model != model:
        problems.append(f"the model is now {model}, not {report.inputs.model}")
    return problems
