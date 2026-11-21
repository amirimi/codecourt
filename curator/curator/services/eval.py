"""`curator eval`: N builds of one recorded run, each in its own copy of the run's store, then compared.

Each build copies the source store under `evals/<eval>/build-<n>/attempt-<k>/`, without its model replies when the
model is live, restores the run's starting fixture tree beside the copy, and runs the run's build at a cap of the
attempt's spend over its builds. A build that needed an answer the store lacks is a store miss, one that hit its cap is
spent out, and any other is complete. The report goes into the source store and, as JSON, into the reports folder.
`complete` reruns only the builds that did not complete, at a spend the owner gives again.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from curator.adapters.store import FileStore, copy_store, eval_json
from curator.domain.compare import BuildState
from curator.domain.evals import Against, EvalAttempt, EvalBuild, EvalInputs, EvalRefused, EvalReport, StageCost, configuration_problems, report_of
from curator.domain.runs import RunManifest
from curator.services.runs import restore_tree

SPENT_OUT = "budget_paused"


@dataclass(frozen=True)
class BuildRun:
    """What one build left: the run it recorded, its manifest when it finished, and the question it could not have
    answered when it stopped on a store miss."""

    run: str
    manifest: RunManifest | None
    missed: str | None


Builder = Callable[[int, FileStore, Path, float], BuildRun]


@dataclass(frozen=True)
class EvalPlan:
    """What every build of one eval shares."""

    source: FileStore
    original: RunManifest
    inputs: EvalInputs
    builder: Builder
    reports: Path


def build_state(ran: BuildRun) -> tuple[BuildState, str]:
    if ran.missed is not None:
        return "store_miss", ran.missed
    assert ran.manifest is not None, f"the build {ran.run} finished with a manifest"
    stopped = [journey for journey in ran.manifest.journeys if journey.stopped == SPENT_OUT]
    if stopped:
        return "spent_out", f"stopped at {stopped[0].stage}"
    paused = [candidate for candidate in ran.manifest.candidates if candidate.outcome == SPENT_OUT]
    if paused:
        return "spent_out", f"stopped before building {paused[0].subject[:12]}"
    return "complete", ""


def stage_costs(store: FileStore, run_id: str) -> tuple[StageCost, ...]:
    requests: dict[str, int] = defaultdict(int)
    costs: dict[str, float] = defaultdict(float)
    for stage, usage in store.usage(run_id):
        requests[stage] += usage.requests
        costs[stage] += usage.cost_usd
    return tuple(StageCost(stage=stage, requests=requests[stage], cost_usd=costs[stage]) for stage in sorted(requests))


def eval_build(plan: EvalPlan, folder: Path, number: int, attempt: int, cap: float) -> EvalBuild:
    root = folder / f"build-{number}" / f"attempt-{attempt}"
    copy = copy_store(plan.source, root / "store", keep_replies=not plan.inputs.live)
    tree = restore_tree(copy, plan.original.tree, root / "fixtures")
    ran = plan.builder(number, copy, tree, cap)
    state, detail = build_state(ran)
    stages = stage_costs(copy, ran.run)
    journeys = ()
    if ran.manifest is not None:
        journeys = ran.manifest.journeys
    return EvalBuild(build=number, attempt=attempt, state=state, detail=detail, run=ran.run, spent_usd=sum(stage.cost_usd for stage in stages), stages=stages, journeys=journeys)


def attempt_builds(plan: EvalPlan, eval_id: str, numbers: tuple[int, ...], attempt: int, spend: float) -> tuple[tuple[EvalBuild, ...], EvalAttempt]:
    cap = spend / len(numbers)
    folder = plan.source.root / "evals" / eval_id
    builds = tuple(eval_build(plan, folder, number, attempt, cap) for number in numbers)
    return builds, EvalAttempt(attempt=attempt, builds=numbers, cap_usd=spend, spent_usd=sum(build.spent_usd for build in builds))


def save(plan: EvalPlan, report: EvalReport) -> EvalReport:
    plan.source.write_eval(report)
    plan.reports.mkdir(parents=True, exist_ok=True)
    (plan.reports / f"{report.id}.json").write_bytes(eval_json(report))
    return report


def run_eval(plan: EvalPlan, eval_id: str, spend: float, created_at: datetime) -> EvalReport:
    numbers = tuple(range(1, plan.inputs.runs + 1))
    builds, attempt = attempt_builds(plan, eval_id, numbers, 1, spend)
    return save(plan, report_of(eval_id, created_at, plan.inputs, builds, (attempt,)))


def complete_eval(plan: EvalPlan, report: EvalReport, spend: float) -> EvalReport:
    """The eval's builds that did not complete, built again at an equal share of `spend`, in the configuration the
    eval was built in."""
    problems = configuration_problems(report, plan.inputs.policy_sha256, plan.inputs.prompts_sha256, plan.inputs.model)
    if problems:
        raise EvalRefused(f"{report.id} was built in another configuration: {'; '.join(problems)}")
    numbers = tuple(build.build for build in report.builds if build.state != "complete")
    if not numbers:
        raise EvalRefused(f"every build of {report.id} is complete")
    attempt = len(report.attempts) + 1
    rebuilt, made = attempt_builds(plan, report.id, numbers, attempt, spend)
    kept = tuple(build for build in report.builds if build.build not in numbers)
    return save(plan, report_of(report.id, report.created_at, report.inputs, (*kept, *rebuilt), (*report.attempts, made)))


def eval_lines(report: EvalReport) -> list[str]:
    inputs = report.inputs
    mode = "replayed"
    if inputs.live:
        mode = "live model"
    lines = [
        f"{report.id}\teval\t{report.comparison.verdict}\t{inputs.runs} builds of {inputs.source}, {mode}",
        f"  spent {report.spent_usd:.4f} US dollars over {len(report.attempts)} attempts on {inputs.model}",
        f"  policy {inputs.policy_sha256[:12]}, prompts {inputs.prompts_sha256[:12]}",
    ]
    for attempt in report.attempts:
        lines.append(f"  attempt {attempt.attempt}: builds {', '.join(str(number) for number in attempt.builds)}, cap {attempt.cap_usd:.2f}, spent {attempt.spent_usd:.4f}")
    for build in report.builds:
        detail = ""
        if build.detail:
            detail = f": {build.detail}"
        lines.append(f"  build {build.build}\t{build.state}{detail}\t{build.spent_usd:.4f} US dollars\t{build.run}")
    for quality in report.quality:
        lines.append(f"  build {quality.build} quality: {len(quality.templated)} templated, flags {', '.join(quality.flags) or 'none'}, refusals {quality.refusals or 'none'}, requests {quality.requests or 'none'}")
    for difference in report.comparison.differences:
        decides = "decides"
        if not difference.decides:
            decides = "reported"
        lines.append(f"  build {difference.build} {difference.journey}: {difference.field} {difference.kind} ({decides}): {difference.baseline} -> {difference.found}")
    return lines


def against_lines(found: Against) -> list[str]:
    differing = ", ".join(found.inputs) or "none"
    lines = [f"{found.earlier} against {found.later}", f"  inputs that differ: {differing}"]
    for row in found.fields:
        lines.append(f"  {row.standing}\t{row.field}\t{' | '.join(row.earlier)}\t{' | '.join(row.later)}")
    return lines
