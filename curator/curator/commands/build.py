"""`curator build` for one function or pair, and `curator run`, the development run over a profile's searched pairs."""

from __future__ import annotations

import argparse
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass

import httpx

from curator.adapters.codecourt_contract import open_checkout
from curator.adapters.store import FileStore, WriterLock
from curator.commands.building import build_function, function_lines
from curator.commands.records import at_calls_cost, build_outcome, run_manifest, start_run
from curator.commands.search import searched
from curator.commands.wiring import (
    policy_and_profile,
    fetched_git,
    home,
    codecourt_target,
    live_adapters,
    closed_by,
    recorded_time,
    replay_adapters,
)
from curator.domain.consequence import STRENGTH, Trajectory
from curator.domain.runs import CandidateRecord, RunManifest
from curator.services.funnel import FunctionReport, funnel_lines
from curator.services.ports import ModelLimited
from curator.services.table import RepositoryBudgetSpent

MODEL_LIMITED_EXIT = 75


def run_build(arguments: argparse.Namespace) -> int:
    checkout = open_checkout(arguments.codecourt)
    policy, profile = policy_and_profile(arguments.profile)
    store = FileStore(arguments.store or home())
    with WriterLock(store.root), httpx.Client(follow_redirects=False) as client:
        target = codecourt_target(store, checkout, profile)
        if arguments.live:
            adapters = live_adapters(store, client, policy, profile, target, fetched_git(store, profile.source), arguments.via)
        else:
            adapters = replay_adapters(store, profile, target, recorded_time(store), closed_by(target))
        start = start_run(store, "build", arguments.tree)
        ran = build_one(arguments.function, lambda: build_function(adapters, arguments.profile, arguments.function, arguments.tree, arguments.spend, start.id))
        outcome = build_outcome(arguments.profile, arguments.spend, ran.reports, ran.paused, None)
        manifest = run_manifest(start, outcome, adapters.mode(), adapters.replayed_at, policy, checkout, arguments.tree, store.calls(start.id), adapters.closed)
        store.write_manifest(ran.recorded(manifest))
    print("\n".join(ran.lines()))
    print(f"recorded as run {start.id}")
    return ran.exit_code()


@dataclass(frozen=True)
class Ran:
    """What the run's loop built, the functions it paused and why, and when the model's usage limit resets if it ended
    the run."""

    reports: tuple[FunctionReport, ...]
    paused: tuple[CandidateRecord, ...]
    limited: str | None

    def recorded(self, manifest: RunManifest) -> RunManifest:
        """The run's record. The function the usage limit stopped has no report, so its spend is read from its calls."""
        if self.limited is None:
            return manifest
        return at_calls_cost(manifest)

    def lines(self) -> list[str]:
        built = [line for report in self.reports for line in function_lines(report)]
        return [*built, *(f"{record.function}\t{record.outcome}\t{record.reason}" for record in self.paused)]

    def exit_code(self) -> int:
        """0 when a case was written, 1 when none was, and `MODEL_LIMITED_EXIT` when the usage limit ended the run."""
        if self.limited is not None:
            return MODEL_LIMITED_EXIT
        if any(build.passed for report in self.reports for build in report.builds):
            return 0
        return 1


def model_limited(key: str, limited: ModelLimited) -> CandidateRecord:
    return CandidateRecord(function=key, subject=key, outcome="model_limited", reason=str(limited))


def build_one(key: str, build: Callable[[], FunctionReport]) -> Ran:
    """One function's build, or its record when the model's usage limit stopped it."""
    try:
        return Ran(reports=(build(),), paused=(), limited=None)
    except ModelLimited as limited:
        return Ran(reports=(), paused=(model_limited(key, limited),), limited=limited.resets)


def run_functions(build: Callable[[str, float], FunctionReport], keys: tuple[str, ...], spend: float) -> Ran:
    """Each function built with the money left, the rest paused once it is spent, and the loop ended when the
    repository's table budget is spent or the model's usage limit is reached."""
    reports: list[FunctionReport] = []
    paused: list[CandidateRecord] = []
    spent = 0.0
    for key in keys:
        if spent >= spend:
            paused.append(CandidateRecord(function=key, subject=key, outcome="budget_paused", reason=f"spent {spent:.2f} of {spend:.2f} US dollars"))
            print(f"{key}\tbudget_paused\t{paused[-1].reason}")
            continue
        try:
            report = build(key, spend - spent)
        except RepositoryBudgetSpent as stopped:
            paused.append(CandidateRecord(function=key, subject=key, outcome="budget_paused", reason=str(stopped)))
            print(f"{key}\tbudget_paused\t{stopped}")
            break
        except ModelLimited as limited:
            paused.append(model_limited(key, limited))
            print(f"{key}\tmodel_limited\t{limited}")
            return Ran(reports=tuple(reports), paused=tuple(paused), limited=limited.resets)
        reports.append(report)
        spent += report.cost()
        print("\n".join(function_lines(report)), flush=True)
    return Ran(reports=tuple(reports), paused=tuple(paused), limited=None)


def run_profile(arguments: argparse.Namespace) -> int:
    """The development run: the searched pairs of one profile, most direct link first, each built until the run's
    model money is spent. A run the model's usage limit ended exits with `MODEL_LIMITED_EXIT`, so its driver waits for
    the reset."""
    checkout = open_checkout(arguments.codecourt)
    policy, profile = policy_and_profile(arguments.profile)
    store = FileStore(arguments.store or home())
    with WriterLock(store.root), httpx.Client(follow_redirects=False) as client:
        adapters = live_adapters(store, client, policy, profile, codecourt_target(store, checkout, profile), fetched_git(store, profile.source), arguments.via)
        start = start_run(store, "run", arguments.tree)
        found = searched(store, adapters.http, adapters.token, adapters.git, policy, profile.source, profile.window.since)
        print(f"{profile.repository}\t{len(found.pairs)} pairs to table")

        def build(key: str, left: float) -> FunctionReport:
            return build_function(adapters, arguments.profile, key, arguments.tree, left, start.id)

        ran = run_functions(build, tuple(pair.key for pair in found.pairs), arguments.spend)
        outcome = build_outcome(arguments.profile, arguments.spend, ran.reports, ran.paused, None)
        manifest = run_manifest(start, outcome, "live", None, policy, checkout, arguments.tree, store.calls(start.id), adapters.closed)
        manifest = ran.recorded(manifest)
        store.write_manifest(manifest)
    counted: Counter[Trajectory] = Counter(trajectory for report in ran.reports for trajectory in report.trajectories)
    print("\n".join(funnel_lines((manifest,))))
    print(f"{profile.repository}\ttrajectories\t{trajectory_counts(counted)}")
    print(f"{profile.repository}\tspent {manifest.spent_usd:.2f} US dollars on the model")
    print(f"recorded as run {start.id}")
    if ran.limited is not None:
        print(f"{profile.repository}\tmodel limited until {ran.limited}")
        return MODEL_LIMITED_EXIT
    return 0


def trajectory_counts(counted: Counter[Trajectory]) -> str:
    return ", ".join(f"{trajectory} {counted[trajectory]}" for trajectory in STRENGTH)
