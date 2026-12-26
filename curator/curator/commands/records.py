"""A run's record: its name, the fixture tree it started from, and the manifest the store keeps when it ends."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from curator.adapters.http import utc_now
from curator.adapters.codecourt_contract import Checkout
from curator.adapters.package_data import policy_file
from curator.adapters.store import FileStore
from curator.domain.policy import Policy
from curator.domain.runs import CandidateRecord, ModelCall, RunCommand, RunManifest, RunMode
from curator.services.funnel import FunctionReport
from curator.services.rulebook import PROMPTS, prompt
from curator.services.runs import case_record, files_sha256, journey_records, tree_snapshot, written_keys


@dataclass(frozen=True)
class RunStart:
    """What a run's record knows before the run: its name, when it started, and the fixture tree it started from."""

    id: str
    command: RunCommand
    started_at: datetime
    tree: str


def start_run(store: FileStore, command: RunCommand, tree: Path) -> RunStart:
    return start_run_from(store, command, tree_snapshot(store, tree))


@dataclass(frozen=True)
class RunOutcome:
    """What a run's record holds once the run ends."""

    profile: str | None
    functions: tuple[str, ...]
    cap: float
    candidates: tuple[CandidateRecord, ...]
    reports: tuple[FunctionReport, ...]
    replays: str | None


def build_outcome(profile: str, cap: float, reports: tuple[FunctionReport, ...], paused: tuple[CandidateRecord, ...], replays: str | None) -> RunOutcome:
    candidates = (*(candidate for report in reports for candidate in report.candidates), *paused)
    return RunOutcome(profile=profile, functions=tuple(report.function for report in reports), cap=cap, candidates=candidates, reports=reports, replays=replays)


def calls_cost(requests: tuple[ModelCall, ...]) -> float:
    """What a run's fresh model calls cost. A replayed reply is never a call, so nothing is counted twice."""
    return sum(call.usage.cost_usd for call in requests)


def run_manifest(start: RunStart, outcome: RunOutcome, mode: RunMode, clock: datetime | None, policy: Policy, checkout: Checkout, tree: Path, requests: tuple[ModelCall, ...], closed: frozenset[str]) -> RunManifest:
    builds = tuple(build for report in outcome.reports for build in report.builds)
    policy_sha256, prompts_sha256 = current_hashes()
    return RunManifest(
        id=start.id,
        command=start.command,
        profile=outcome.profile,
        functions=outcome.functions,
        mode=mode,
        replays=outcome.replays,
        started_at=start.started_at,
        clock=clock,
        policy_sha256=policy_sha256,
        prompts_sha256=prompts_sha256,
        model=policy.model.id,
        cap_usd=outcome.cap,
        spent_usd=sum(report.cost() for report in outcome.reports),
        case_format=checkout.contract.format,
        tree=start.tree,
        candidates=outcome.candidates,
        journeys=tuple(record for build in builds for record in journey_records(build)),
        cases=tuple(case_record(tree, key) for key in written_keys(builds)),
        requests=requests,
        traces=tuple(report.trace() for report in outcome.reports),
        closed=tuple(sorted(closed)),
    )


def at_calls_cost(manifest: RunManifest) -> RunManifest:
    """The run's record with its fresh calls' cost as its spend, for a run whose functions do not report all of it."""
    return manifest.model_copy(update={"spent_usd": calls_cost(manifest.requests)})


def start_run_from(store: FileStore, command: RunCommand, snapshot: str) -> RunStart:
    started = utc_now()
    return RunStart(id=store.new_run_id(command, started), command=command, started_at=started, tree=snapshot)


def current_hashes() -> tuple[str, str]:
    """The policy and prompts hashes a run on this checkout records."""
    return files_sha256((policy_file().read_bytes(),)), files_sha256(prompt(name).encode() for name in PROMPTS)
