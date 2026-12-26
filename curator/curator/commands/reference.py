"""`curator record reference`: the reference build recorded live into the store."""

from __future__ import annotations

import argparse
import httpx

from curator.adapters.codecourt_contract import open_checkout
from curator.adapters.store import FileStore, WriterLock
from curator.commands.build import build_one
from curator.commands.building import build_function
from curator.commands.records import build_outcome, run_manifest, start_run
from curator.commands.wiring import home, codecourt_target, live_adapters, pinned_git, policy_and_profile
from curator.services.reference import REFERENCE, reference_tree


def run_record_reference(arguments: argparse.Namespace) -> int:
    """The reference build, live, into the store: replies already recorded answer from it, and git reads the store's
    full clone as it stands. Freeze the store into `tests/golden/reference-build` afterwards."""
    checkout = open_checkout(arguments.codecourt)
    policy, profile = policy_and_profile(REFERENCE.profile)
    store = FileStore(arguments.store or home())
    with WriterLock(store.root), httpx.Client(follow_redirects=False) as client:
        tree = reference_tree(checkout.fixtures(), store.root / "reference" / "fixtures")
        adapters = live_adapters(store, client, policy, profile, codecourt_target(store, checkout, profile), pinned_git(store, profile.source), arguments.via)
        start = start_run(store, "record reference", tree)
        ran = build_one(REFERENCE.function, lambda: build_function(adapters, REFERENCE.profile, REFERENCE.function, tree, arguments.spend, start.id))
        outcome = build_outcome(REFERENCE.profile, arguments.spend, ran.reports, ran.paused, None)
        manifest = ran.recorded(run_manifest(start, outcome, "live", None, policy, checkout, tree, store.calls(start.id), adapters.closed))
        store.write_manifest(manifest)
    print("\n".join(ran.lines()))
    print(f"recorded as run {start.id}, at a model cost of {manifest.spent_usd:.4f} US dollars")
    return ran.exit_code()
