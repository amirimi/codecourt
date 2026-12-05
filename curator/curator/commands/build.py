"""`curator build` for one function, and `curator run`, the development run over a profile's top-ranked functions."""

from __future__ import annotations

import argparse
import httpx
from collections import Counter

from curator.adapters.licode_contract import open_checkout
from curator.adapters.store import FileStore, WriterLock
from curator.commands.building import build_function, function_lines
from curator.commands.records import build_outcome, run_manifest, start_run
from curator.commands.wiring import (
    fetched_git,
    home,
    licode_target,
    live_adapters,
    policy_and_profile,
    published_by,
    recorded_time,
    replay_adapters,
)
from curator.domain.consequence import STRENGTH, Trajectory
from curator.domain.runs import CandidateRecord
from curator.services.funnel import FunctionReport, funnel_lines
from curator.services.lineage import ranked_lineages
from curator.services.table import RepositoryBudgetSpent


def run_build(arguments: argparse.Namespace) -> int:
    checkout = open_checkout(arguments.licode)
    policy, profile = policy_and_profile(arguments.profile)
    store = FileStore(arguments.store or home())
    with WriterLock(store.root), httpx.Client(follow_redirects=False) as client:
        target = licode_target(store, checkout, profile)
        if arguments.live:
            adapters = live_adapters(store, client, policy, profile, target, fetched_git(store, profile), arguments.via)
        else:
            adapters = replay_adapters(store, profile, target, recorded_time(store), published_by(target))
        start = start_run(store, "build", arguments.tree)
        report = build_function(adapters, arguments.profile, arguments.function, arguments.tree, arguments.spend, start.id)
        outcome = build_outcome(arguments.profile, arguments.spend, (report,), (), None)
        store.write_manifest(run_manifest(start, outcome, adapters.mode(), adapters.replayed_at, policy, checkout, arguments.tree, store.calls(start.id), adapters.closed))
    print("\n".join(function_lines(report)))
    print(f"recorded as run {start.id}")
    return exit_code(report)


def exit_code(report: FunctionReport) -> int:
    if any(build_report.passed for build_report in report.builds):
        return 0
    return 1


def run_profile(arguments: argparse.Namespace) -> int:
    """The development run: the top-ranked functions of one profile, each built until the run's model money is spent."""
    checkout = open_checkout(arguments.licode)
    policy, profile = policy_and_profile(arguments.profile)
    store = FileStore(arguments.store or home())
    spent = 0.0
    counted: Counter[Trajectory] = Counter()
    reports: list[FunctionReport] = []
    paused: list[CandidateRecord] = []
    with WriterLock(store.root), httpx.Client(follow_redirects=False) as client:
        adapters = live_adapters(store, client, policy, profile, licode_target(store, checkout, profile), fetched_git(store, profile), arguments.via)
        start = start_run(store, "run", arguments.tree)
        ranked = ranked_lineages(adapters.git, profile, (), profile.window.since)[: policy.lineage.functions]
        print(f"{profile.repository}\t{len(ranked)} functions ranked for tables")
        for lineage in ranked:
            if spent >= arguments.spend:
                paused.append(CandidateRecord(function=lineage.key, subject=lineage.key, outcome="budget_paused", reason=f"spent {spent:.2f} of {arguments.spend:.2f} US dollars"))
                print(f"{lineage.key}\tbudget_paused\t{paused[-1].reason}")
                continue
            try:
                report = build_function(adapters, arguments.profile, lineage.key, arguments.tree, arguments.spend - spent, start.id)
            except RepositoryBudgetSpent as stopped:
                paused.append(CandidateRecord(function=lineage.key, subject=lineage.key, outcome="budget_paused", reason=str(stopped)))
                print(f"{lineage.key}\tbudget_paused\t{stopped}")
                break
            reports.append(report)
            spent += report.cost()
            counted.update(report.trajectories)
            print("\n".join(function_lines(report)), flush=True)
        outcome = build_outcome(arguments.profile, arguments.spend, tuple(reports), tuple(paused), None)
        manifest = run_manifest(start, outcome, "live", None, policy, checkout, arguments.tree, store.calls(start.id), adapters.closed)
        store.write_manifest(manifest)
    print("\n".join(funnel_lines((manifest,))))
    print(f"{profile.repository}\ttrajectories\t{trajectory_counts(counted)}")
    print(f"{profile.repository}\tspent {spent:.2f} US dollars on the model")
    print(f"recorded as run {start.id}")
    return 0


def trajectory_counts(counted: Counter[Trajectory]) -> str:
    return ", ".join(f"{trajectory} {counted[trajectory]}" for trajectory in STRENGTH)
