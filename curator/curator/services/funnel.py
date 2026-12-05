"""The funnel: where each function a build tabled ended, and the lines `curator status` leads with.

A function ends at its table when no row flipped, with the first reason none did. It ends at the seed when the table
held behaviour changes and none was built, with the last note its candidates got. It ends at a build that stopped,
with that stop, or written, with the challenges it wrote. The funnel counts the latest attempt at each function across
every build and development run, and the challenges `curator deliver` delivered. Records written before stage paths
were kept are read from their candidates and journeys, and a function with neither is counted as `unrecorded` at its
table."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field

from curator.domain.consequence import Trajectory
from curator.domain.evals import EvalReport
from curator.domain.runs import CandidateRecord, FunctionTrace, RunManifest, TraceStage
from curator.domain.table import BARREN_REASONS, Barren
from curator.services.build import BuildReport
from curator.services.eval import eval_lines
from curator.services.runs import journey_reason, stop_code, written_keys

STAGES: tuple[TraceStage, ...] = ("table", "seed", "build", "written")
BUILT_BY = ("build", "run")
RECENT_RUNS = 20


@dataclass
class FunctionReport:
    """One function a build tabled: why its table held no behaviour change, the note each change got, and its builds."""

    function: str
    barren: Barren | None = None
    candidates: list[CandidateRecord] = field(default_factory=list)
    trajectories: list[Trajectory] = field(default_factory=list)
    builds: list[BuildReport] = field(default_factory=list)

    def cost(self) -> float:
        return sum(report.usage.cost_usd for report in self.builds if report.usage is not None)

    def note(self, change: str, outcome: str, reason: str) -> None:
        self.candidates.append(CandidateRecord(function=self.function, subject=change, outcome=outcome, reason=reason))

    def lines(self) -> list[str]:
        return [f"{candidate.subject[:8]}\t{candidate.outcome}\t{candidate.reason}" for candidate in self.candidates]

    def trace(self) -> FunctionTrace:
        if self.barren is not None:
            return self.ended("table", self.barren, BARREN_REASONS[self.barren], ())
        written = written_keys(self.builds)
        if written:
            return self.ended("written", "written", f"wrote {', '.join(written)}", written)
        for build in self.builds:
            if build.stopped is not None:
                return self.ended("build", build.stopped.reason, f"{build.stopped.reason} at {build.stopped.stage}: {build.stopped.detail}", ())
            for journey in build.journeys:
                code = stop_code(journey)
                if code is not None:
                    return self.ended("build", code, journey_reason(journey), ())
        assert self.candidates, f"{self.function} has behaviour changes and no note on any of them"
        last = self.candidates[-1]
        return self.ended("seed", last.outcome, last.reason, ())

    def ended(self, stage: TraceStage, code: str, reason: str, cases: tuple[str, ...]) -> FunctionTrace:
        return FunctionTrace(function=self.function, stage=stage, code=code, reason=reason, cost_usd=self.cost(), cases=cases)


def legacy_trace(manifest: RunManifest, function: str) -> FunctionTrace:
    """Where a function ended in a record from before stage paths were kept, read from its candidates and journeys."""
    candidates = [candidate for candidate in manifest.candidates if candidate.function == function]
    if not candidates:
        return FunctionTrace(function=function, stage="table", code="unrecorded", reason="no behaviour change, recorded before table reasons were kept", cost_usd=0.0, cases=())
    seeds = {f"seed_{manifest.profile}_{candidate.subject[:12]}" for candidate in candidates}
    journeys = [journey for journey in manifest.journeys if journey.seed in seeds]
    cases: tuple[str, ...] = ()
    if len(manifest.functions) == 1:
        cases = tuple(case.key for case in manifest.cases)
    if any(journey.outcome == "written" for journey in journeys):
        return FunctionTrace(function=function, stage="written", code="written", reason="written", cost_usd=0.0, cases=cases)
    if journeys:
        return FunctionTrace(function=function, stage="build", code=journeys[0].stopped or "stopped", reason=journeys[0].reason, cost_usd=0.0, cases=())
    last = candidates[-1]
    return FunctionTrace(function=function, stage="seed", code=last.outcome, reason=last.reason, cost_usd=0.0, cases=())


def traces_of(manifest: RunManifest) -> tuple[FunctionTrace, ...]:
    if manifest.traces:
        return manifest.traces
    return tuple(legacy_trace(manifest, function) for function in manifest.functions)


def latest_traces(manifests: Iterable[RunManifest]) -> tuple[tuple[FunctionTrace, ...], int]:
    """The latest trace of each function across builds and development runs, with the number of runs read."""
    built = sorted((manifest for manifest in manifests if manifest.command in BUILT_BY and manifest.replays is None), key=lambda manifest: manifest.started_at)
    latest: dict[tuple[str | None, str], FunctionTrace] = {}
    for manifest in built:
        for found in traces_of(manifest):
            latest[(manifest.profile, found.function)] = found
    return tuple(latest.values()), len(built)


def stage_line(stage: TraceStage, traces: tuple[FunctionTrace, ...]) -> str:
    rank = STAGES.index(stage)
    reached = [found for found in traces if STAGES.index(found.stage) >= rank]
    stopped = Counter(found.code for found in reached if found.stage == stage)
    line = f"  {stage}\t{len(reached)} in, {len(reached) - stopped.total()} on"
    if stopped:
        line += "\t" + ", ".join(f"{code} {count}" for code, count in sorted(stopped.items(), key=lambda item: (-item[1], item[0])))
    return line


def funnel_lines(manifests: tuple[RunManifest, ...]) -> list[str]:
    traces, runs = latest_traces(manifests)
    delivered = {candidate.subject for manifest in manifests if manifest.command == "deliver" for candidate in manifest.candidates if candidate.outcome == "delivered"}
    written = {case for found in traces for case in found.cases}
    lines = [f"Funnel over the latest attempt at {len(traces)} functions in {runs} builds"]
    lines += [stage_line(stage, traces) for stage in STAGES[:-1]]
    return [*lines, f"  written\t{len(written)} challenges, {len(written & delivered)} delivered"]


def run_line(manifest: RunManifest) -> str:
    return f"{manifest.id}\t{manifest.command}\t{manifest.mode}\t{manifest.started_at.isoformat()}\t{manifest.spent_usd:.4f} US dollars\t{len(manifest.cases)} written"


def status_lines(manifests: tuple[RunManifest, ...], evals: tuple[EvalReport, ...]) -> list[str]:
    """The funnel, then one line per recent run and per eval. `curator status <run>` prints one run in full."""
    if not manifests and not evals:
        return ["the store holds no run"]
    ordered = sorted(manifests, key=lambda manifest: manifest.started_at)
    lines = [*funnel_lines(manifests), ""]
    if len(ordered) > RECENT_RUNS:
        lines.append(f"{len(ordered) - RECENT_RUNS} earlier runs, each printed in full by curator status <run>")
    lines += [eval_lines(report)[0] for report in evals]
    return [*lines, *(run_line(manifest) for manifest in ordered[-RECENT_RUNS:])]


def trace_lines(manifest: RunManifest) -> list[str]:
    return [f"  {found.function}\t{found.stage}\t{found.code}\t{found.reason}\t{found.cost_usd:.4f} US dollars" for found in traces_of(manifest)]
