"""`curator eval`: a recorded build rebuilt several times from copies of its store and compared."""

from __future__ import annotations

import argparse
from pathlib import Path

from curator.adapters.http import utc_now
from curator.adapters.codecourt_contract import Checkout, open_checkout
from curator.adapters.model import Exchanger
from curator.adapters.package_data import policy_file
from curator.adapters.store import FileStore, WriterLock
from curator.commands.build import MODEL_LIMITED_EXIT
from curator.commands.building import build_function
from curator.commands.records import build_outcome, current_hashes, run_manifest, start_run_from
from curator.commands.wiring import (
    CREDENTIALS,
    REPLAYABLE,
    CommandStopped,
    policy_and_profile,
    home,
    codecourt_target,
    live_model,
    recorded_time,
    replay_adapters,
    stored_world_adapters,
)
from curator.domain.contracts import Subscription
from curator.domain.evals import EvalInputs, EvalRefused, EvalReport, against
from curator.domain.families import REGISTRY
from curator.domain.policy import Policy, load_policy
from curator.domain.runs import RunManifest
from curator.services.eval import BuildRun, Builder, EvalPlan, against_lines, complete_eval, eval_lines, run_eval
from curator.services.funnel import FunctionReport
from curator.services.ports import ModelLimited, ReplayMiss


def eval_builder(checkout: Checkout, policy: Policy, original: RunManifest, model: Exchanger | None) -> Builder:
    """Each build of an eval: the original's functions built in the copy, with the model live when one is given and
    replayed otherwise, and everything else answered from the copy."""
    assert original.profile is not None, f"the build {original.id} names its profile"
    profile_key = original.profile
    _, profile = policy_and_profile(profile_key)

    def build(number: int, store: FileStore, tree: Path, cap: float) -> BuildRun:
        target = codecourt_target(store, checkout, profile)
        at = original.clock or recorded_time(store)
        adapters = replay_adapters(store, profile, target, at, frozenset(original.closed))
        if model is not None:
            adapters = stored_world_adapters(store, profile, target, at, model, frozenset(original.closed))
        start = start_run_from(store, "build", original.tree)
        reports: list[FunctionReport] = []
        try:
            for function in original.functions:
                reports.append(build_function(adapters, profile_key, function, tree, cap - sum(report.cost() for report in reports), start.id))
        except ReplayMiss as missed:
            return BuildRun(run=start.id, manifest=None, missed=str(missed), limited=None)
        except ModelLimited as limited:
            return BuildRun(run=start.id, manifest=None, missed=None, limited=limited.resets)
        manifest = run_manifest(start, build_outcome(profile_key, cap, tuple(reports), (), None), adapters.mode(), at, policy, checkout, tree, store.calls(start.id), adapters.closed)
        store.write_manifest(manifest)
        return BuildRun(run=start.id, manifest=manifest, missed=None, limited=None)

    return build


def current_inputs(source: str, runs: int, live: bool, policy: Policy) -> EvalInputs:
    policy_sha256, prompts_sha256 = current_hashes()
    return EvalInputs(
        source=source,
        runs=runs,
        live=live,
        policy_sha256=policy_sha256,
        prompts_sha256=prompts_sha256,
        model=policy.model.id,
    )


def eval_model(live: bool, policy: Policy, via: Subscription) -> Exchanger | None:
    """The live model for a live eval, or none for a replayed one. A live eval without the route's credential in the
    shell stops."""
    if not live:
        return None
    model = live_model(policy, via)
    if model is None:
        raise CommandStopped(f"a live eval calls the model, so set {CREDENTIALS[via]} first")
    return model


def eval_plan(store: FileStore, arguments: argparse.Namespace, source: str, runs: int, live: bool) -> EvalPlan:
    if arguments.codecourt is None:
        raise CommandStopped("an eval builds cases, so give it --codecourt <checkout>")
    checkout = open_checkout(arguments.codecourt)
    original = store.manifest(source)
    if original is None:
        raise CommandStopped(f"the store at {store.root} holds no run {source}")
    if original.command not in REPLAYABLE:
        raise CommandStopped(f"{original.id} is a {original.command}, and only builds are evaluated")
    policy = load_policy(policy_file(), REGISTRY)
    builder = eval_builder(checkout, policy, original, eval_model(live, policy, arguments.via))
    return EvalPlan(source=store, original=original, inputs=current_inputs(source, runs, live, policy), builder=builder, reports=arguments.reports)


def run_against(store: FileStore, arguments: argparse.Namespace) -> int:
    if arguments.run is None:
        raise CommandStopped("--against <earlier> needs the later eval's id after it")
    earlier, later = store.eval_report(arguments.against), store.eval_report(arguments.run)
    for wanted, found in ((arguments.against, earlier), (arguments.run, later)):
        if found is None:
            raise CommandStopped(f"the store at {store.root} holds no eval {wanted}")
    assert earlier is not None and later is not None
    print("\n".join(against_lines(against(earlier, later, build_target(store, earlier.inputs.source), build_target(store, later.inputs.source)))))
    return 0


def build_target(store: FileStore, run_id: str) -> str:
    """The profile and functions a recorded build ran on, which two evals must share to be set side by side."""
    manifest = store.manifest(run_id)
    if manifest is None:
        raise CommandStopped(f"the store at {store.root} holds no run {run_id}")
    return f"{manifest.profile} {', '.join(manifest.functions)}"


def eval_exit(report: EvalReport) -> int:
    """`MODEL_LIMITED_EXIT` when the model's usage limit left builds for `--complete`."""
    if any(build.state == "model_limited" for build in report.builds):
        return MODEL_LIMITED_EXIT
    return 0


def run_complete(store: FileStore, arguments: argparse.Namespace) -> int:
    if arguments.spend is None:
        raise CommandStopped("--complete spends money beyond the eval's cap, so give it --spend <dollars>")
    report = store.eval_report(arguments.complete)
    if report is None:
        raise CommandStopped(f"the store at {store.root} holds no eval {arguments.complete}")
    with WriterLock(store.root):
        plan = eval_plan(store, arguments, report.inputs.source, report.inputs.runs, report.inputs.live)
        completed = complete_eval(plan, report, arguments.spend)
    print("\n".join(eval_lines(completed)))
    return eval_exit(completed)


def run_new_eval(store: FileStore, arguments: argparse.Namespace) -> int:
    if arguments.run is None:
        raise CommandStopped("name the recorded build to evaluate, as `curator status` prints it")
    if arguments.live and arguments.spend is None:
        raise CommandStopped("a live eval calls the model, so give it --spend <dollars>")
    with WriterLock(store.root):
        plan = eval_plan(store, arguments, arguments.run, arguments.runs, arguments.live)
        spend = arguments.spend
        if spend is None:
            spend = plan.original.cap_usd * arguments.runs
        report = run_eval(plan, store.new_eval_id(utc_now()), spend, utc_now())
    print("\n".join(eval_lines(report)))
    return eval_exit(report)


def run_eval_command(arguments: argparse.Namespace) -> int:
    store = FileStore(arguments.store or home())
    try:
        if arguments.against is not None:
            return run_against(store, arguments)
        if arguments.complete is not None:
            return run_complete(store, arguments)
        return run_new_eval(store, arguments)
    except EvalRefused as refused:
        raise CommandStopped(str(refused)) from refused
