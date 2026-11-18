"""The curator's commands, run from the owner's shell inside a LiCode checkout. This module is the only one that reads
the environment and builds live adapters; everything below it receives them."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx

from curator.adapters.git_objects import LiveGit, RecordingGit, ReplayGit, ensure_clone, full_clone
from curator.adapters.github_graphql import GitHubGraphql
from curator.adapters.github_rest import GitHubRest
from curator.adapters.http import LiveHttp, ReplayHttp, resolve_host, utc_now
from curator.adapters.licode_case import LicodeCase, catalogue
from curator.adapters.model import OpenRouterModel, RecordedModel, openrouter_client
from curator.adapters.sandbox import DockerSandbox, RecordedSandbox, harness_sha256
from curator.adapters.store import FileStore, WriterLock
from curator.adapters.tests_sandbox import DockerEnvironments, DockerTestRunner, GitTrees, RecordedEnvironments, RecordedTestRunner, runner_sha256
from curator.domain.budget import Meter
from curator.domain.contracts import Seed
from curator.domain.lineage import Lineage, interest
from curator.domain.families import REGISTRY
from curator.domain.policy import Policy, load_policy, model_policy_sha256
from curator.domain.profile import Profile, load_profile
from curator.services.build import BuildReport, Pipeline, build
from curator.services.compose import Composer, load_prompts
from curator.services.discover import discover, seed_id
from curator.services.feasibility import Reach, reach, summary_lines
from curator.services.lineage import lineages, ranked_lineages
from curator.services.observe import PackageFiles
from curator.services.table import RepositoryBudget, TableBuilder, table_lines
from curator.services.fetch import GitHubSources
from curator.services.ports import Http, Store
from curator.services.report import report_lines
from curator.services.tests_tier import SuiteTools, second_tier


KEY_VARIABLE = "OPEN_ROUTER_API_KEY"
HOME_VARIABLE = "CURATOR_HOME"
CURATOR = Path(__file__).resolve().parent.parent
REPOSITORY_ROOT = CURATOR.parent
HARNESS = REPOSITORY_ROOT / "app" / "evidence_harness.py"
APP_PYTHON = REPOSITORY_ROOT / ".venv" / "bin" / "python"


class CommandStopped(RuntimeError):
    pass


def refuse_to_wait(until: datetime) -> None:
    raise CommandStopped(f"GitHub asked the curator to wait until {until.isoformat()}")


def github_token() -> str:
    finished = subprocess.run(["gh", "auth", "token"], capture_output=True, text=True, check=False)
    if finished.returncode != 0:
        raise CommandStopped("Sign in with the GitHub CLI so the curator can read public data.")
    return finished.stdout.strip()


def home() -> Path:
    configured = os.environ.get(HOME_VARIABLE, "")
    if configured:
        return Path(configured)
    return Path.home() / ".local" / "share" / "licode-curator"


def policy_and_profile(profile_key: str) -> tuple[Policy, Profile]:
    return load_policy(CURATOR / "policy.yaml", REGISTRY), load_profile(CURATOR / "profiles" / f"{profile_key}.yaml")


def meter_for(policy: Policy) -> Meter:
    return Meter(limits=policy.budget, price=policy.price())


def rest_over(http: Http, store: Store, token: str) -> GitHubRest:
    return GitHubRest(http=http, store=store, token=token, clock=utc_now, wait=refuse_to_wait, max_wait=timedelta(0))


def live_model(policy: Policy) -> OpenRouterModel | None:
    """The model when its key is in the shell. Without it, only recorded replies are answered."""
    key = os.environ.get(KEY_VARIABLE, "")
    if not key:
        return None
    return OpenRouterModel(client=openrouter_client(key, policy.model.base_url), policy=policy.model, price=policy.price(), clock=time.monotonic)


def recorded_model(store: Store, policy: Policy, run_id: str, live: OpenRouterModel | None) -> RecordedModel:
    return RecordedModel(store=store, live=live, run_id=run_id, model_policy_sha256=model_policy_sha256(policy), model_id=policy.model.id)


def suite_tools(store: Store, run_id: str, policy: Policy, live: DockerTestRunner | None) -> SuiteTools:
    """The second tier over the store: answered from it alone when nothing live is given."""
    image = policy.tests_sandbox.image
    environments = None
    if live is not None:
        environments = live.environments
    return SuiteTools(
        runner=RecordedTestRunner(inner=live, store=store, run_id=run_id, runner=runner_sha256(), image=image),
        environments=RecordedEnvironments(inner=environments, store=store, run_id=run_id, image=image),
    )


def live_runner(store: FileStore, policy: Policy, profile: Profile) -> DockerTestRunner:
    environments = DockerEnvironments(image=policy.tests_sandbox.image, home=store.root, cache_bytes=policy.tests_sandbox.cache_bytes)
    trees = GitTrees(clone=full_clone_path(store, profile), repository=profile.repository)
    return DockerTestRunner(policy=policy.tests_sandbox, environments=environments, trees=trees, runner=runner_sha256())


def pipeline_over(store: Store, http: Http, token: str, git: ReplayGit | RecordingGit, sandbox: RecordedSandbox, suite: SuiteTools, model: RecordedModel, policy: Policy, profile: Profile, meter: Meter, tree: Path) -> Pipeline:
    rest = rest_over(http, store, token)
    sources = GitHubSources(rest=rest, graphql=GitHubGraphql(rest), git=git, store=store, meter=meter, policy=policy, profile=profile, clock=utc_now, resolve=resolve_host)
    adapter = LicodeCase(profile=profile, repository_root=REPOSITORY_ROOT, python=APP_PYTHON)
    return Pipeline(
        store=store,
        sources=sources,
        git=git,
        sandbox=sandbox,
        suite=suite,
        model=model,
        adapter=adapter,
        registry=REGISTRY,
        policy=policy,
        profile=profile,
        catalogue=lambda: catalogue(tree),
        horizon=date.today(),
    )


def seed_of(pipeline: Pipeline, number: int) -> Seed:
    found = pipeline.sources.pull(pipeline.profile.repository, number)
    if found.pull is None or found.pull.merged_at is None:
        raise CommandStopped(f"pull request {number} is {found.status} or was not merged")
    return Seed(id=seed_id(pipeline.profile, number), profile=pipeline.profile.key, pull=number, title=found.pull.title, merged_at=found.pull.merged_at, priority=1.0, state="building", reason=None)


def composed_build(store: Store, http: Http, token: str, git: ReplayGit | RecordingGit, inner: DockerSandbox | None, tests: DockerTestRunner | None, live: OpenRouterModel | None, profile_key: str, pull: int, tree: Path) -> BuildReport:
    policy, profile = policy_and_profile(profile_key)
    run_id = f"build-{datetime.now(UTC).strftime('%Y%m%dT%H%M%S')}"
    meter = meter_for(policy)
    model = recorded_model(store, policy, run_id, live)
    sandbox = RecordedSandbox(inner=inner, store=store, run_id=run_id, harness=harness_sha256(HARNESS))
    pipeline = pipeline_over(store, http, token, git, sandbox, suite_tools(store, run_id, policy, tests), model, policy, profile, meter, tree)
    composer = Composer(model=model, meter=meter, limits=pipeline.adapter.limits(), target=pipeline.adapter.name, prompts=load_prompts(), policy=policy, capacity=pipeline.adapter.capacity())
    return build(pipeline, seed_of(pipeline, pull), meter, composer, tree)


def replay_build(store: Store, profile_key: str, pull: int, tree: Path) -> BuildReport:
    """A build answered from the store alone: no network, no Docker, no model."""
    _, profile = policy_and_profile(profile_key)
    return composed_build(store, ReplayHttp(store), "replay", ReplayGit(store, profile.repository), None, None, None, profile_key, pull, tree)


def live_build(store: FileStore, profile_key: str, pull: int, tree: Path) -> BuildReport:
    policy, profile = policy_and_profile(profile_key)
    with httpx.Client(follow_redirects=False) as client:
        http = LiveHttp(store=store, client=client, clock=utc_now)
        git = RecordingGit(live=LiveGit(ensure_clone(store.root, profile.repository)), store=store, repository=profile.repository)
        inner = DockerSandbox.from_policy(policy.sandbox, profile.stdlib_allow)
        return composed_build(store, http, github_token(), git, inner, live_runner(store, policy, profile), live_model(policy), profile_key, pull, tree)


def run_build(arguments: argparse.Namespace) -> int:
    store = FileStore(arguments.store or home())
    with WriterLock(store.root):
        if arguments.replay:
            report = replay_build(store, arguments.profile, arguments.pull, arguments.tree)
        else:
            report = live_build(store, arguments.profile, arguments.pull, arguments.tree)
    print("\n".join(report_lines(report)))
    return exit_code(report)


def exit_code(report: BuildReport) -> int:
    if report.passed:
        return 0
    return 1


def run_discover(arguments: argparse.Namespace) -> int:
    policy, profile = policy_and_profile(arguments.profile)
    store = FileStore(arguments.store or home())
    meter = Meter(limits=policy.budget.model_copy(update={"http_requests": arguments.requests}), price=policy.price())
    with WriterLock(store.root), httpx.Client(follow_redirects=False) as client:
        rest = rest_over(LiveHttp(store=store, client=client, clock=utc_now), store, github_token())
        seeds = discover(profile, arguments.since or profile.window.since, meter, rest, store)
    for seed in seeds:
        print(f"{seed.pull}\t{seed.priority:.2f}\t{seed.title}")
    return 0


def live_sources(store: FileStore, client: httpx.Client, token: str, policy: Policy, profile: Profile, meter: Meter, git: RecordingGit) -> GitHubSources:
    rest = rest_over(LiveHttp(store=store, client=client, clock=utc_now), store, token)
    return GitHubSources(rest=rest, graphql=GitHubGraphql(rest), git=git, store=store, meter=meter, policy=policy, profile=profile, clock=utc_now, resolve=resolve_host)


def feasibility_of(profile_key: str, store: FileStore, client: httpx.Client, token: str, count: int, requests: int, tiers: int, run_id: str) -> list[Reach]:
    policy, profile = policy_and_profile(profile_key)
    discovery_meter = Meter(limits=policy.budget.model_copy(update={"http_requests": requests}), price=policy.price())
    seeds = discover(profile, profile.window.since, discovery_meter, rest_over(LiveHttp(store=store, client=client, clock=utc_now), store, token), store)
    git = RecordingGit(live=LiveGit(ensure_clone(store.root, profile.repository)), store=store, repository=profile.repository)
    sandbox = RecordedSandbox(inner=DockerSandbox.from_policy(policy.sandbox, profile.stdlib_allow), store=store, run_id=run_id, harness=harness_sha256(HARNESS))
    tools = None
    if tiers == 2:
        tools = suite_tools(store, run_id, policy, live_runner(store, policy, profile))
    results: list[Reach] = []
    for seed in seeds[:count]:
        meter = meter_for(policy)
        sources = live_sources(store, client, token, policy, profile, meter, git)
        found = reach(seed, sources, git, sandbox, second_tier(tools, git, profile, policy, meter), profile, policy)
        print(f"{profile.repository}#{seed.pull}\t{found.tier}\t{found.outcome}\t{found.probes} probes\t{found.discriminating} discriminating\t{found.detail}", flush=True)
        results.append(found)
    return results


def run_feasibility(arguments: argparse.Namespace) -> int:
    store = FileStore(arguments.store or home())
    results: list[Reach] = []
    with WriterLock(store.root), httpx.Client(follow_redirects=False) as client:
        token = github_token()
        for profile_key in arguments.profiles:
            results.extend(feasibility_of(profile_key, store, client, token, arguments.per_repository, arguments.requests, arguments.tiers, arguments.run))
    print("\n".join(summary_lines(results)))
    return 0


def full_clone_path(store: FileStore, profile: Profile) -> Path:
    return store.root / "clones" / f"{profile.key}.full.git"


def git_over(store: FileStore, profile: Profile, replay: bool) -> ReplayGit | RecordingGit:
    """Git for lineages and tables, over the full clone, since they read one blob per commit."""
    if replay:
        return ReplayGit(store, profile.repository)
    return RecordingGit(live=LiveGit(full_clone(full_clone_path(store, profile), profile.repository)), store=store, repository=profile.repository)


def run_lineage(arguments: argparse.Namespace) -> int:
    _, profile = policy_and_profile(arguments.profile)
    store = FileStore(arguments.store or home())
    with WriterLock(store.root):
        found = ranked_lineages(git_over(store, profile, arguments.replay), profile, tuple(arguments.path), profile.window.since)
    for index, lineage in enumerate(found[: arguments.limit], start=1):
        print(lineage_line(index, lineage, profile.window.since))
    return 0


def lineage_line(index: int, lineage: Lineage, horizon: date) -> str:
    found = interest(lineage, horizon)
    keys = [name for name, held in (("revert", found.revert), ("assertion", found.assertion_changed), ("quick", found.quick_follow_up)) if held]
    return f"{index}\t{lineage.key}\t{','.join(keys) or '-'}\t{found.tested} tested\t{found.changed} changed"


def table_builder(store: FileStore, policy: Policy, profile: Profile, git: ReplayGit | RecordingGit, replay: bool, run_id: str) -> TableBuilder:
    inner = None
    tests = None
    if not replay:
        inner = DockerSandbox.from_policy(policy.sandbox, profile.stdlib_allow)
        tests = live_runner(store, policy, profile)
    sandbox = RecordedSandbox(inner=inner, store=store, run_id=run_id, harness=harness_sha256(HARNESS))
    tier = second_tier(suite_tools(store, run_id, policy, tests), git, profile, policy, meter_for(policy))
    return TableBuilder(
        git=git,
        profile=profile,
        sandbox=sandbox,
        files=PackageFiles(git=git, roots=profile.package_roots),
        tier=tier,
        limits=policy.lineage,
        repeats=policy.sandbox.repeats,
        budget=RepositoryBudget(seconds=policy.lineage.sandbox_seconds),
    )


def run_table(arguments: argparse.Namespace) -> int:
    policy, profile = policy_and_profile(arguments.profile)
    store = FileStore(arguments.store or home())
    path, _, member = arguments.function.partition("::")
    run_id = f"table-{datetime.now(UTC).strftime('%Y%m%dT%H%M%S')}"
    with WriterLock(store.root):
        git = git_over(store, profile, arguments.replay)
        head = git.head(profile.default_branch)
        found = next((lineage for lineage in lineages(git, profile, head, (path,)) if lineage.member == member), None)
        if found is None:
            raise CommandStopped(f"{arguments.function} has no lineage at the head of {profile.default_branch}")
        table = table_builder(store, policy, profile, git, arguments.replay, run_id).build(found, profile.window.since)
    print("\n".join(table_lines(table, found)))
    return 0


def parser() -> argparse.ArgumentParser:
    commands = argparse.ArgumentParser(prog="curator", description="Reconstruct episodes from public history and render them as LiCode cases.")
    commands.add_argument("--store", type=Path, default=None, help=f"The store directory. Defaults to ${HOME_VARIABLE}.")
    actions = commands.add_subparsers(dest="command", required=True)
    discovering = actions.add_parser("discover", help="Add seeds to the store and print them in priority order.")
    discovering.add_argument("profile")
    discovering.add_argument("--since", type=date.fromisoformat, default=None)
    discovering.add_argument("--requests", type=int, default=400, help="The most GitHub requests discovery may send.")
    building = actions.add_parser("build", help="Take one merged pull request through every stage and write its cases into a fixture tree.")
    building.add_argument("profile")
    building.add_argument("pull", type=int)
    building.add_argument("--tree", type=Path, required=True, help="The fixture directory the cases are written into.")
    building.add_argument("--replay", action="store_true", help="Answer from the store alone: no network, no Docker, no model.")
    probing = actions.add_parser("feasibility", help="Probe P4: how many discovered fixes have a target either sandbox tier reaches.")
    probing.add_argument("profiles", nargs="+")
    probing.add_argument("--per-repository", type=int, default=25)
    probing.add_argument("--requests", type=int, default=400, help="The most GitHub requests discovery may send per repository.")
    probing.add_argument("--tiers", type=int, choices=(1, 2), default=2, help="1 runs the harness alone. 2 also runs the fix's own tests where the harness finds no discriminating probe.")
    probing.add_argument("--run", default="feasibility-p4", help="The run the recorded sandbox results are filed under.")
    ranking = actions.add_parser("lineage", help="Rank a profile's functions by the interest of their history, from git alone.")
    ranking.add_argument("profile")
    ranking.add_argument("--path", action="append", default=[], help="Read only this file. Repeat for more.")
    ranking.add_argument("--limit", type=int, default=25)
    ranking.add_argument("--replay", action="store_true", help="Answer from the store alone.")
    tabling = actions.add_parser("table", help="Observe one function's behaviour table and the consequence of each change.")
    tabling.add_argument("profile")
    tabling.add_argument("function", help="The function as path::qualified.name, as `curator lineage` prints it.")
    tabling.add_argument("--replay", action="store_true", help="Answer from the store alone: no network and no Docker.")
    return commands


def main(argv: list[str]) -> int:
    arguments = parser().parse_args(argv)
    try:
        match arguments.command:
            case "build":
                return run_build(arguments)
            case "discover":
                return run_discover(arguments)
            case "feasibility":
                return run_feasibility(arguments)
            case "lineage":
                return run_lineage(arguments)
            case "table":
                return run_table(arguments)
            case other:
                raise CommandStopped(f"unknown command {other}")
    except CommandStopped as stopped:
        print(stopped, file=sys.stderr)
        return 2


def entry() -> None:
    sys.exit(main(sys.argv[1:]))
