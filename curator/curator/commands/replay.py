"""`curator replay`: a recorded build rebuilt from the store alone and compared byte for byte."""

from __future__ import annotations

import argparse

from curator.adapters.codecourt_contract import Checkout, open_checkout
from curator.adapters.store import FileStore, WriterLock
from curator.commands.building import build_function
from curator.commands.records import build_outcome, run_manifest, start_run_from
from curator.commands.wiring import (
    REPLAYABLE,
    CommandStopped,
    policy_and_profile,
    home,
    codecourt_target,
    recorded_time,
    replay_adapters,
)
from curator.domain.runs import RunManifest
from curator.services.runs import manifest_lines, replay_differences, restore_tree


def replay_run(store: FileStore, original: RunManifest, checkout: Checkout) -> RunManifest:
    """The original's functions built again from the store alone, into its starting tree restored under the store, at
    the time the original read or else the store's last recorded response."""
    assert original.profile is not None, f"the build {original.id} names its profile"
    policy, profile = policy_and_profile(original.profile)
    at = original.clock or recorded_time(store)
    start = start_run_from(store, "replay", original.tree)
    tree = restore_tree(store, original.tree, store.root / "replays" / start.id / "fixtures")
    adapters = replay_adapters(store, profile, codecourt_target(store, checkout, profile), at, frozenset(original.closed))
    reports = tuple(build_function(adapters, original.profile, function, tree, original.cap_usd, start.id) for function in original.functions)
    outcome = build_outcome(original.profile, original.cap_usd, reports, (), original.id)
    return run_manifest(start, outcome, adapters.mode(), at, policy, checkout, tree, store.calls(start.id), adapters.closed)


def run_replay(arguments: argparse.Namespace) -> int:
    checkout = open_checkout(arguments.codecourt)
    store = FileStore(arguments.store or home())
    original = store.manifest(arguments.run)
    if original is None:
        raise CommandStopped(f"the store at {store.root} holds no run {arguments.run}")
    if original.command not in REPLAYABLE:
        raise CommandStopped(f"{original.id} is a {original.command}, and only builds replay")
    with WriterLock(store.root):
        replayed = replay_run(store, original, checkout)
        store.write_manifest(replayed)
    problems = replay_differences(original, replayed)
    print("\n".join(manifest_lines(replayed)))
    if problems:
        print("\n".join(f"differs from {original.id}: {problem}" for problem in problems))
        return 1
    print(f"{replayed.id} rebuilt the {len(replayed.cases)} cases of {original.id} byte for byte")
    return 0
