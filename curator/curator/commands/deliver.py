"""`curator deliver`: the challenges in the tree that are not on the base or in an open curator pull request, as one
shadow pull request. The model drafts their search copy through the route `--via` names.
"""

from __future__ import annotations

import argparse
from datetime import date
from pathlib import PurePosixPath

from curator.adapters.delivery import DeliveryFailed, GhPullRequests, GitWorktrees, WorktreeChecks
from curator.adapters.codecourt_contract import open_checkout
from curator.adapters.codecourt_environment import CodeCourtEnvironment
from curator.adapters.package_data import policy_file, profile_files
from curator.adapters.store import FileStore, WriterLock
from curator.commands.records import RunOutcome, calls_cost, run_manifest, start_run
from curator.commands.wiring import CREDENTIALS, CommandStopped, home, live_model, recorded_model
from curator.domain.families import REGISTRY
from curator.domain.policy import load_policy
from curator.domain.profile import Profile, load_profile
from curator.domain.search_copy import SearchLimits
from curator.services.deliver import Layout, deliver
from curator.services.search_copy import ModelCopywriter


def every_profile() -> dict[str, Profile]:
    loaded = (load_profile(path) for path in profile_files())
    return {profile.repository: profile for profile in loaded}


def run_deliver(arguments: argparse.Namespace) -> int:
    """Shadow delivery: the challenges in the tree that are not yet on the base or in an open curator pull request,
    as one pull request for the owner."""
    checkout = open_checkout(arguments.codecourt)
    policy = load_policy(policy_file(), REGISTRY)
    delivery_policy = policy.delivery
    live = live_model(policy, arguments.via)
    if live is None:
        raise CommandStopped(f"A delivery drafts search copy through the model, so it needs {CREDENTIALS[arguments.via]} in the shell for --via {arguments.via}.")
    store = FileStore(arguments.store or home())
    repository = GitWorktrees(checkout=checkout, remote=delivery_policy.remote, base=delivery_policy.base, worktrees=store.root / "deliveries")
    pulls = GhPullRequests(repository=delivery_policy.repository, base=delivery_policy.base, checkout=checkout)
    limits = SearchLimits(title=checkout.contract.max_search_title, description=checkout.contract.max_search_description)
    layout = Layout(
        fixtures=PurePosixPath(checkout.contract.fixtures),
        stats=PurePosixPath(checkout.contract.journey_stats),
        search_copy=PurePosixPath(checkout.contract.search_copy),
        search_limits=limits,
    )
    checks = WorktreeChecks(environment=CodeCourtEnvironment(store.root / "deliveries" / "app-environment"), checkout=checkout)
    with WriterLock(store.root):
        start = start_run(store, "deliver", arguments.tree)
        copywriter = ModelCopywriter(model=recorded_model(store, policy, start.id, live), limits=limits)
        try:
            delivery = deliver(arguments.tree, repository, pulls, checks, copywriter, delivery_policy, every_profile(), layout, date.today())
        except DeliveryFailed as failed:
            raise CommandStopped(str(failed)) from failed
        outcome = RunOutcome(profile=None, functions=(), cap=0.0, candidates=tuple(delivery.candidates), reports=(), replays=None)
        manifest = run_manifest(start, outcome, "live", None, policy, checkout, arguments.tree, store.calls(start.id), frozenset())
        store.write_manifest(manifest.model_copy(update={"spent_usd": calls_cost(manifest.requests)}))
    print("\n".join(delivery.lines()))
    print(f"recorded as run {start.id}")
    if delivery.failed:
        return 1
    return 0
