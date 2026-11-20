"""The curator's commands, run from the owner's shell from any directory. A command that renders, checks or delivers
cases is given a LiCode checkout as `--licode` and reads it only through its case contract. This module is the only
one that reads the environment and builds live adapters; everything below it receives them."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path, PurePosixPath

import httpx

from curator.adapters.delivery import DeliveryFailed, GhPullRequests, GitWorktrees, WorktreeChecks
from curator.adapters.git_objects import LiveGit, RecordingGit, ReplayGit, full_clone
from curator.adapters.github_graphql import GitHubGraphql
from curator.adapters.github_rest import GitHubRest
from curator.adapters.http import LiveHttp, ReplayHttp, resolve_host, utc_now
from curator.adapters.licode_case import LicodeCase, catalogue, curated_families
from curator.adapters.licode_contract import Checkout, ContractRefused, open_checkout
from curator.adapters.licode_environment import EnvironmentFailed, LicodeEnvironment
from curator.adapters.model import OpenRouterModel, RecordedModel, openrouter_client
from curator.adapters.package_data import policy_file, profile_file, profile_files
from curator.adapters.sandbox import DockerSandbox, RecordedSandbox, harness_sha256
from curator.adapters.store import FileStore, WriterLock
from curator.adapters.tests_sandbox import DockerEnvironments, DockerTestRunner, GitTrees, RecordedEnvironments, RecordedTestRunner, runner_sha256
from curator.domain.budget import Meter, no_time
from curator.domain.consequence import STRENGTH, Consequence, Finding, Held, NoConsequence, Trajectory, trajectories
from curator.domain.contracts import Seed
from curator.domain.lineage import Lineage, interest
from curator.domain.families import REGISTRY
from curator.domain.selection import Remark, judgement, outlived, tally
from curator.domain.policy import Policy, load_policy, model_policy_sha256
from curator.domain.profile import Profile, load_profile
from curator.services.assemble import owning_pull
from curator.services.build import BuildReport, Pipeline, SandboxPartials, build
from curator.services.compose import Composer, load_prompts
from curator.services.deliver import Layout, deliver
from curator.services.lineage import lineages, ranked_lineages
from curator.services.observe import PackageFiles
from curator.services.table import RepositoryBudget, RepositoryBudgetSpent, TableBuilder, chain_text, table_lines
from curator.services.fetch import GitHubSources
from curator.services.ports import Http, Store
from curator.services.report import report_lines
from curator.services.tests_tier import SuiteTools, second_tier


KEY_VARIABLE = "OPEN_ROUTER_API_KEY"
HOME_VARIABLE = "CURATOR_HOME"
LICODE_ENVIRONMENT = "licode-environment"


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
    return load_policy(policy_file(), REGISTRY), load_profile(profile_file(profile_key))


def meter_for(policy: Policy, stopwatch: Callable[[], float]) -> Meter:
    return Meter(limits=policy.budget, price=policy.price(), stopwatch=stopwatch)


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


def licode_target(store: FileStore, checkout: Checkout, profile: Profile) -> LicodeCase:
    """The `licode_case` adapter over the checkout, with LiCode's interpreter kept in the store."""
    python = LicodeEnvironment(store.root / LICODE_ENVIRONMENT).python(checkout)
    return LicodeCase(profile=profile, checkout=checkout, python=python)


def pipeline_over(store: Store, http: Http, token: str, git: ReplayGit | RecordingGit, sandbox: RecordedSandbox, suite: SuiteTools, model: RecordedModel, policy: Policy, profile: Profile, meter: Meter, tree: Path, adapter: LicodeCase, clock: Callable[[], datetime]) -> Pipeline:
    rest = rest_over(http, store, token)
    sources = GitHubSources(rest=rest, graphql=GitHubGraphql(rest), git=git, store=store, meter=meter, policy=policy, profile=profile, clock=clock, resolve=resolve_host)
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
        clock=clock,
    )


def seeding_commits(finding: Finding) -> tuple[str, str | None]:
    """The commit whose pull request seeds the build, and the consequence: the fix or revert for a change a later one
    corrected, the change itself for one that held."""
    match finding.change:
        case Consequence():
            return finding.change.consequence, finding.change.consequence
        case Held():
            return finding.change.cut, None


def seed_for(pipeline: Pipeline, finding: Finding) -> Seed | None:
    """The seed of one behaviour change: the consequence's pull request, or the change's own when it held, or None
    when that commit belongs to none."""
    repository = pipeline.profile.repository
    commit, consequence = seeding_commits(finding)
    number = owning_pull(pipeline.sources, repository, commit)
    if number is None:
        return None
    found = pipeline.sources.pull(repository, number)
    if found.pull is None or found.pull.merged_at is None:
        return None
    return Seed(
        id=f"seed_{pipeline.profile.key}_{finding.change.cut[:12]}",
        profile=pipeline.profile.key,
        pull=number,
        title=found.pull.title,
        merged_at=found.pull.merged_at,
        priority=1.0,
        state="building",
        reason=None,
        function=finding.lineage.key,
        cut=finding.change.cut,
        consequence=consequence,
    )


def held_judgement(pipeline: Pipeline, seed: Seed, finding: Finding) -> str | None:
    """Why the held change's pull request carries a judgement worth testing, or None."""
    pull = pipeline.sources.pull(pipeline.profile.repository, seed.pull).pull
    assert pull is not None, "the seed's pull request was read when the seed was made"
    remarks = []
    for identifier in (*pull.reviews, *pull.review_comments, *pull.issue_comments):
        version = pipeline.sources.version(identifier)
        if version is not None:
            remarks.append(Remark(version=version, text=pipeline.sources.text(identifier) or ""))
    change = next((found for found in finding.lineage.changes if found.sha == finding.change.cut), None)
    return judgement(pull, tuple(remarks), change)


@dataclass(frozen=True)
class Adapters:
    """What one command runs on, live or answered from the store."""

    store: FileStore
    http: Http
    token: str
    git: ReplayGit | RecordingGit
    inner: DockerSandbox | None
    tests: DockerTestRunner | None
    live: OpenRouterModel | None
    target: LicodeCase
    clock: Callable[[], datetime]
    stopwatch: Callable[[], float]


@dataclass
class FunctionReport:
    function: str
    lines: list[str] = field(default_factory=list)
    trajectories: list[Trajectory] = field(default_factory=list)
    builds: list[BuildReport] = field(default_factory=list)

    def cost(self) -> float:
        return sum(report.usage.cost_usd for report in self.builds if report.usage is not None)


def meter_within(policy: Policy, remaining: float, stopwatch: Callable[[], float]) -> Meter:
    """An episode's meter, its cost cap lowered to what the run has left."""
    limits = policy.budget.model_copy(update={"cost_usd": min(policy.budget.cost_usd, remaining)})
    return Meter(limits=limits, price=policy.price(), stopwatch=stopwatch)


@dataclass(frozen=True)
class Building:
    """What every build of one function's changes shares."""

    adapters: Adapters
    policy: Policy
    profile: Profile
    model: RecordedModel
    sandbox: RecordedSandbox
    suite: SuiteTools
    tree: Path
    remaining: float


def held_last(result: Consequence | Held | NoConsequence) -> bool:
    return isinstance(result, Held)


def build_function(adapters: Adapters, profile_key: str, function: str, tree: Path, remaining: float) -> FunctionReport:
    """One function's table, then a build for each behaviour change that was fixed or reverted, then for each that
    held, while the repository's catalogue has room for one."""
    policy, profile = policy_and_profile(profile_key)
    run_id = f"build-{datetime.now(UTC).strftime('%Y%m%dT%H%M%S')}"
    store, git = adapters.store, adapters.git
    path, _, member = function.partition("::")
    found = next((item for item in lineages(git, profile, git.head(profile.default_branch), (path,)) if item.member == member), None)
    if found is None:
        raise CommandStopped(f"{function} has no lineage at the head of {profile.default_branch}")
    sandbox = RecordedSandbox(inner=adapters.inner, store=store, run_id=run_id, harness=harness_sha256(adapters.target.checkout.harness()))
    suite = suite_tools(store, run_id, policy, adapters.tests)
    building = Building(adapters=adapters, policy=policy, profile=profile, model=recorded_model(store, policy, run_id, adapters.live), sandbox=sandbox, suite=suite, tree=tree, remaining=remaining)
    table = table_builder(store, policy, profile, git, sandbox, suite, run_id, adapters.stopwatch).build(found, profile.window.since)
    report = FunctionReport(function=function)
    for result in sorted(trajectories(table, found, policy.lineage.chain), key=held_last):
        match result:
            case NoConsequence():
                report.trajectories.append(result.trajectory)
                report.lines.append(f"{result.cut[:8]}\t{result.trajectory}\t{len(result.flipped_at_cut)} rows flipped")
            case Consequence():
                report.trajectories.append(result.kind)
                report.lines.append(f"{result.cut[:8]}\t{result.kind}\t{chain_text(result)}")
                build_change(building, report, Finding(lineage=found, table=table, change=result))
            case Held():
                report.trajectories.append(result.kind)
                report.lines.append(f"{result.cut[:8]}\theld\t{len(result.flipped_at_cut)} rows flipped")
                build_change(building, report, Finding(lineage=found, table=table, change=result))
    return report


def build_change(building: Building, report: FunctionReport, finding: Finding) -> None:
    """One change's build, unless the run's money is spent, its seed has no merged pull request, or it held without a
    judgement worth testing or room in the repository's catalogue."""
    cut = finding.change.cut[:8]
    left = building.remaining - report.cost()
    if left <= 0:
        report.lines.append(f"{cut}\tbudget_paused\tthe run's model money is spent")
        return
    adapters, policy, profile = building.adapters, building.policy, building.profile
    meter = meter_within(policy, left, adapters.stopwatch)
    pipeline = pipeline_over(adapters.store, adapters.http, adapters.token, adapters.git, building.sandbox, building.suite, building.model, policy, profile, meter, building.tree, adapters.target, adapters.clock)
    seed = seed_for(pipeline, finding)
    if seed is None:
        report.lines.append(f"{cut}\tfix_without_introducer\tthe seeding commit belongs to no merged pull request")
        return
    if isinstance(finding.change, Held):
        refused = held_refusal(pipeline, seed, finding, building.tree)
        if refused is not None:
            report.lines.append(f"{cut}\theld\t{refused}")
            return
        report.lines.append(f"{cut}\theld\tseeded, since its pull request carries a judgement to test")
    partials = SandboxPartials(sandbox=pipeline.sandbox, files=PackageFiles(git=adapters.git, roots=profile.package_roots), tier=second_tier(building.suite, adapters.git, profile, policy, meter))
    composer = Composer(model=building.model, meter=meter, limits=pipeline.adapter.limits(), target=pipeline.adapter.name, prompts=load_prompts(), policy=policy, capacity=pipeline.adapter.capacity(), partials=partials)
    report.builds.append(build(pipeline, seed, finding, meter, composer, building.tree))


def held_refusal(pipeline: Pipeline, seed: Seed, finding: Finding, tree: Path) -> str | None:
    """Why a held change is not built, or None when a later change ran on it, its pull request carries a judgement, and
    the repository's catalogue has room for another held challenge."""
    if not outlived(finding.change.cut, finding.table.revisions):
        return "it is the newest change to the function, so nothing later has run on it"
    if held_judgement(pipeline, seed, finding) is None:
        return "no review, comment or rewritten assertion carries a judgement to test"
    families = tuple(found for key in curated_families(tree, pipeline.profile.repository) if (found := REGISTRY.get(key)) is not None)
    counted = tally(families)
    if not counted.room_for_held():
        return f"the catalogue holds {counted.held} held and {counted.corrected} fixed or reverted challenges from this repository"
    return None


def replay_clock(store: FileStore) -> Callable[[], datetime]:
    """A replay's clock: the moment the store's last response was recorded, so a replayed bundle and the date its case
    is checked through are the same on every run."""
    recorded = store.recorded_until()
    if recorded is None:
        raise CommandStopped(f"the store at {store.root} holds no recorded response to replay")
    return lambda: recorded


def replay_adapters(store: FileStore, profile: Profile, target: LicodeCase) -> Adapters:
    """Adapters answered from the store alone: no network, no Docker, no model, and no clock."""
    return Adapters(
        store=store,
        http=ReplayHttp(store),
        token="replay",
        git=ReplayGit(store, profile.repository),
        inner=None,
        tests=None,
        live=None,
        target=target,
        clock=replay_clock(store),
        stopwatch=no_time,
    )


def live_adapters(store: FileStore, client: httpx.Client, policy: Policy, profile: Profile, target: LicodeCase) -> Adapters:
    git = RecordingGit(live=LiveGit(full_clone(full_clone_path(store, profile), profile.repository)), store=store, repository=profile.repository)
    return Adapters(
        store=store,
        http=LiveHttp(store=store, client=client, clock=utc_now),
        token=github_token(),
        git=git,
        inner=DockerSandbox.from_policy(policy.sandbox, profile.stdlib_allow),
        tests=live_runner(store, policy, profile),
        live=live_model(policy),
        target=target,
        clock=utc_now,
        stopwatch=time.perf_counter,
    )


def function_lines(report: FunctionReport) -> list[str]:
    lines = [report.function, *report.lines]
    for build_report in report.builds:
        lines.extend(report_lines(build_report))
    return lines


def run_build(arguments: argparse.Namespace) -> int:
    checkout = open_checkout(arguments.licode)
    policy, profile = policy_and_profile(arguments.profile)
    store = FileStore(arguments.store or home())
    with WriterLock(store.root), httpx.Client(follow_redirects=False) as client:
        target = licode_target(store, checkout, profile)
        adapters = replay_adapters(store, profile, target)
        if not arguments.replay:
            adapters = live_adapters(store, client, policy, profile, target)
        report = build_function(adapters, arguments.profile, arguments.function, arguments.tree, arguments.spend)
    print("\n".join(function_lines(report)))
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
    with WriterLock(store.root), httpx.Client(follow_redirects=False) as client:
        adapters = live_adapters(store, client, policy, profile, licode_target(store, checkout, profile))
        ranked = ranked_lineages(adapters.git, profile, (), profile.window.since)[: policy.lineage.functions]
        print(f"{profile.repository}\t{len(ranked)} functions ranked for tables")
        for lineage in ranked:
            if spent >= arguments.spend:
                print(f"{lineage.key}\tbudget_paused\tspent {spent:.2f} of {arguments.spend:.2f} US dollars")
                continue
            try:
                report = build_function(adapters, arguments.profile, lineage.key, arguments.tree, arguments.spend - spent)
            except RepositoryBudgetSpent as stopped:
                print(f"{lineage.key}\tbudget_paused\t{stopped}")
                break
            spent += report.cost()
            counted.update(report.trajectories)
            print("\n".join(function_lines(report)), flush=True)
    print(f"{profile.repository}\ttrajectories\t{trajectory_counts(counted)}")
    print(f"{profile.repository}\tspent {spent:.2f} US dollars on the model")
    return 0


def trajectory_counts(counted: Counter[Trajectory]) -> str:
    return ", ".join(f"{trajectory} {counted[trajectory]}" for trajectory in STRENGTH)


def every_profile() -> dict[str, Profile]:
    loaded = (load_profile(path) for path in profile_files())
    return {profile.repository: profile for profile in loaded}


def run_deliver(arguments: argparse.Namespace) -> int:
    """Shadow delivery: the challenges in the tree that are not yet on the base or in an open curator pull request,
    as one pull request for the owner."""
    checkout = open_checkout(arguments.licode)
    delivery_policy = load_policy(policy_file(), REGISTRY).delivery
    store = FileStore(arguments.store or home())
    repository = GitWorktrees(checkout=checkout, remote=delivery_policy.remote, base=delivery_policy.base, worktrees=store.root / "deliveries")
    pulls = GhPullRequests(repository=delivery_policy.repository, base=delivery_policy.base, checkout=checkout)
    layout = Layout(fixtures=PurePosixPath(checkout.contract.fixtures), stats=PurePosixPath(checkout.contract.journey_stats))
    try:
        checks = WorktreeChecks(environment=LicodeEnvironment(store.root / "deliveries" / "app-environment"), checkout=checkout)
        delivery = deliver(arguments.tree, repository, pulls, checks, delivery_policy, every_profile(), layout, date.today())
    except DeliveryFailed as failed:
        raise CommandStopped(str(failed)) from failed
    print("\n".join(delivery.lines))
    if delivery.failed:
        return 1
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


def table_builder(store: FileStore, policy: Policy, profile: Profile, git: ReplayGit | RecordingGit, sandbox: RecordedSandbox, suite: SuiteTools, run_id: str, stopwatch: Callable[[], float]) -> TableBuilder:
    return TableBuilder(
        git=git,
        profile=profile,
        sandbox=sandbox,
        files=PackageFiles(git=git, roots=profile.package_roots),
        tier=second_tier(suite, git, profile, policy, meter_for(policy, stopwatch)),
        limits=policy.lineage,
        repeats=policy.sandbox.repeats,
        budget=RepositoryBudget(seconds=policy.lineage.sandbox_seconds),
    )


def standalone_table_builder(store: FileStore, policy: Policy, profile: Profile, git: ReplayGit | RecordingGit, replay: bool, run_id: str, harness: Path) -> TableBuilder:
    inner = None
    tests = None
    stopwatch: Callable[[], float] = no_time
    if not replay:
        inner = DockerSandbox.from_policy(policy.sandbox, profile.stdlib_allow)
        tests = live_runner(store, policy, profile)
        stopwatch = time.perf_counter
    sandbox = RecordedSandbox(inner=inner, store=store, run_id=run_id, harness=harness_sha256(harness))
    return table_builder(store, policy, profile, git, sandbox, suite_tools(store, run_id, policy, tests), run_id, stopwatch)


def run_table(arguments: argparse.Namespace) -> int:
    checkout = open_checkout(arguments.licode)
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
        table = standalone_table_builder(store, policy, profile, git, arguments.replay, run_id, checkout.harness()).build(found, profile.window.since)
    print("\n".join(table_lines(table, found, policy.lineage.chain)))
    return 0


def licode_argument(command: argparse.ArgumentParser) -> None:
    command.add_argument("--licode", type=Path, required=True, help="The LiCode checkout whose case contract the cases are rendered and checked by.")


def parser() -> argparse.ArgumentParser:
    commands = argparse.ArgumentParser(prog="curator", description="Reconstruct episodes from public history and render them as LiCode cases.")
    commands.add_argument("--store", type=Path, default=None, help=f"The store directory. Defaults to ${HOME_VARIABLE}.")
    actions = commands.add_subparsers(dest="command", required=True)
    building = actions.add_parser("build", help="Build every behaviour change of one function that has a consequence, and write the cases that pass into a fixture tree.")
    building.add_argument("profile")
    building.add_argument("function", help="The function as path::qualified.name, as `curator lineage` prints it.")
    building.add_argument("--tree", type=Path, required=True, help="The fixture directory the cases are written into.")
    building.add_argument("--replay", action="store_true", help="Answer from the store alone: no network, no Docker, no model.")
    building.add_argument("--spend", type=float, default=3.0, help="The most US dollars the model may cost.")
    licode_argument(building)
    running = actions.add_parser("run", help="The development run: rank a profile's functions, then table and build the top ones until the model money is spent.")
    running.add_argument("profile")
    running.add_argument("--tree", type=Path, required=True, help="The fixture directory the cases are written into.")
    running.add_argument("--spend", type=float, default=3.0, help="The most US dollars the model may cost across the run.")
    licode_argument(running)
    ranking = actions.add_parser("lineage", help="Rank a profile's functions by the interest of their history, from git alone.")
    ranking.add_argument("profile")
    ranking.add_argument("--path", action="append", default=[], help="Read only this file. Repeat for more.")
    ranking.add_argument("--limit", type=int, default=25)
    ranking.add_argument("--replay", action="store_true", help="Answer from the store alone.")
    delivering = actions.add_parser("deliver", help="Open one pull request with the built challenges not yet delivered, for the owner to merge, edit or close.")
    delivering.add_argument("--tree", type=Path, required=True, help="The fixture directory builds wrote the cases into.")
    licode_argument(delivering)
    tabling = actions.add_parser("table", help="Observe one function's behaviour table and the consequence of each change.")
    tabling.add_argument("profile")
    tabling.add_argument("function", help="The function as path::qualified.name, as `curator lineage` prints it.")
    tabling.add_argument("--replay", action="store_true", help="Answer from the store alone: no network and no Docker.")
    licode_argument(tabling)
    return commands


def main(argv: list[str]) -> int:
    arguments = parser().parse_args(argv)
    try:
        match arguments.command:
            case "build":
                return run_build(arguments)
            case "run":
                return run_profile(arguments)
            case "lineage":
                return run_lineage(arguments)
            case "table":
                return run_table(arguments)
            case "deliver":
                return run_deliver(arguments)
            case other:
                raise CommandStopped(f"unknown command {other}")
    except (CommandStopped, ContractRefused, EnvironmentFailed) as stopped:
        print(stopped, file=sys.stderr)
        return 2


def entry() -> None:
    sys.exit(main(sys.argv[1:]))
