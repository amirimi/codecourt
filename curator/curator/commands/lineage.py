"""`curator lineage` and `curator table`: a profile's functions ranked by their history, and one function's table."""

from __future__ import annotations

import argparse
from datetime import UTC, date, datetime

from curator.adapters.licode_contract import open_checkout
from curator.adapters.store import FileStore, WriterLock
from curator.commands.wiring import CommandStopped, git_over, home, policy_and_profile, standalone_table_builder
from curator.domain.lineage import Lineage, interest
from curator.services.lineage import lineages, ranked_lineages
from curator.services.table import table_lines


def run_lineage(arguments: argparse.Namespace) -> int:
    _, profile = policy_and_profile(arguments.profile)
    store = FileStore(arguments.store or home())
    with WriterLock(store.root):
        found, pairs = ranked_lineages(git_over(store, profile.source, arguments.replay), profile.source, tuple(arguments.path), profile.window.since)
    for index, lineage in enumerate(found[: arguments.limit], start=1):
        print(lineage_line(index, lineage, profile.window.since, pairs.get(lineage.key, 0)))
    return 0


def lineage_line(index: int, lineage: Lineage, horizon: date, pairs: int) -> str:
    found = interest(lineage, horizon)
    keys = [name for name, held in (("revert", found.revert), ("assertion", found.assertion_changed), ("quick", found.quick_follow_up)) if held]
    return f"{index}\t{lineage.key}\t{pairs} small pairs\t{','.join(keys) or '-'}\t{found.tested} tested\t{found.changed} changed"


def run_table(arguments: argparse.Namespace) -> int:
    checkout = open_checkout(arguments.licode)
    policy, profile = policy_and_profile(arguments.profile)
    store = FileStore(arguments.store or home())
    path, _, member = arguments.function.partition("::")
    run_id = f"table-{datetime.now(UTC).strftime('%Y%m%dT%H%M%S')}"
    with WriterLock(store.root):
        git = git_over(store, profile.source, arguments.replay)
        head = git.head(profile.default_branch)
        found = next((lineage for lineage in lineages(git, profile.source, head, (path,)) if lineage.member == member), None)
        if found is None:
            raise CommandStopped(f"{arguments.function} has no lineage at the head of {profile.default_branch}")
        table = standalone_table_builder(store, policy, profile, git, arguments.replay, run_id, checkout.harness()).build(found, profile.window.since)
    print("\n".join(table_lines(table, found, policy.lineage.chain)))
    return 0
