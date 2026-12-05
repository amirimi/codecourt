"""The curator's commands, run from the owner's shell from any directory. A command that renders, checks or delivers
cases is given a LiCode checkout as `--licode` and reads it only through its case contract. This module is the only
one that reads the environment and builds live adapters; everything below it receives them."""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path, PurePosixPath
from typing import assert_never, get_args

import httpx

from curator.adapters.delivery import DeliveryFailed, GhPullRequests, GitWorktrees, WorktreeChecks
from curator.adapters.git_objects import LiveGit, RecordingGit, ReplayGit, full_clone
from curator.adapters.github_graphql import GitHubGraphql
from curator.adapters.github_rest import GitHubRest
from curator.adapters.http import LiveHttp, ReplayHttp, resolve_host, utc_now
from curator.adapters.licode_case import LicodeCase, catalogue, curated_families
from curator.adapters.licode_contract import Checkout, ContractRefused, open_checkout
from curator.adapters.licode_environment import EnvironmentFailed, LicodeEnvironment
from curator.adapters.model import ClaudeCodeModel, Exchanger, OpenRouterModel, RecordedModel, openrouter_client
from curator.adapters.package_data import policy_file, profile_file, profile_files
from curator.adapters.sandbox import DockerSandbox, RecordedSandbox, harness_sha256
from curator.adapters.store import LICODE_ENVIRONMENT, FileStore, WriterLock
from curator.adapters.tests_sandbox import DockerEnvironments, DockerTestRunner, GitTrees, RecordedEnvironments, RecordedTestRunner, runner_sha256
from curator.domain.budget import Meter, no_time
from curator.domain.consequence import STRENGTH, Consequence, Finding, Held, NoConsequence, Trajectory, trajectories
from curator.domain.contracts import ModelRoute, Seed
from curator.domain.lineage import Lineage, interest
from curator.domain.families import REGISTRY
from curator.domain.selection import Remark, judgement, outlived, tally
from curator.domain.policy import Policy, load_policy, model_policy_sha256
from curator.domain.profile import Profile, load_profile
from curator.domain.bar import bar
from curator.domain.evals import EvalInputs, EvalRefused, against
from curator.domain.runs import CandidateRecord, ModelCall, RunCommand, RunManifest, RunMode
from curator.services.assemble import owning_pull
from curator.services.build import BuildReport, Pipeline, SandboxPartials, build
from curator.services.compose import Composer, load_prompts
from curator.services.deliver import Layout, deliver
from curator.services.lineage import lineages, ranked_lineages
from curator.services.observe import PackageFiles
from curator.services.table import RepositoryBudget, RepositoryBudgetSpent, TableBuilder, chain_text, table_lines
from curator.services.fetch import GitHubSources
from curator.services.eval import Builder, BuildRun, EvalPlan, against_lines, complete_eval, eval_lines, run_eval
from curator.services.ports import Http, ReplayMiss, Store
from curator.services.write import published_tracks
from curator.services.reference import REFERENCE, reference_tree
from curator.services.report import report_lines
from curator.services.rulebook import PROMPTS, prompt
from curator.services.runs import bar_lines, case_record, files_sha256, journey_records, manifest_lines, replay_differences, restore_tree, status_lines, tree_snapshot, written_keys
from curator.services.tests_tier import SuiteTools, second_tier


CREDENTIALS: dict[ModelRoute, str] = {"openrouter": "OPEN_ROUTER_API_KEY", "claude-code": "CLAUDE_CODE_OAUTH_TOKEN"}
HOME_VARIABLE = "CURATOR_HOME"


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


def live_model(policy: Policy, via: ModelRoute) -> Exchanger | None:
    """The model by the chosen route when that route's credential is in the shell. Without it, only recorded replies
    are answered."""
    secret = os.environ.get(CREDENTIALS[via], "")
    if not secret:
        return None
    match via:
        case "openrouter":
            return OpenRouterModel(client=openrouter_client(secret, policy.model.base_url), policy=policy.model, routing=policy.routing, price=policy.price(), clock=time.monotonic)
        case "claude-code":
            return claude_code_model(policy, secret)
        case _:
            assert_never(via)


def claude_code_model(policy: Policy, token: str) -> ClaudeCodeModel:
    binary = shutil.which("claude")
    if binary is None:
        raise CommandStopped("--via claude-code runs the claude binary, and none is on PATH")
    search_path = os.environ.get("PATH", "")
    return ClaudeCodeModel(binary=Path(binary).absolute(), token=token, model=policy.routes.claude_code.model, policy=policy.model, price=policy.price(), search_path=search_path, clock=time.monotonic)


def recorded_model(store: Store, policy: Policy, run_id: str, live: Exchanger | None) -> RecordedModel:
    return RecordedModel(store=store, live=live, run_id=run_id, model_policy_sha256=model_policy_sha256(policy), model_id=policy.model.id, now=utc_now)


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
        closed=published_tracks(adapter.checkout.fixtures()),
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
    live: Exchanger | None
    target: LicodeCase
    replayed_at: datetime | None

    def mode(self) -> RunMode:
        """Everything live, everything from the store, or the live model over a store that answers everything else."""
        if self.replayed_at is None:
            return "live"
        if self.live is None:
            return "replay"
        return "live_model"

    def now(self) -> datetime:
        """The wall clock when live. A replay reads the time it replays at, so its bundle is the same on every run."""
        if self.replayed_at is None:
            return utc_now()
        return self.replayed_at

    def stopwatch(self) -> float:
        if self.replayed_at is None:
            return time.perf_counter()
        return no_time()


@dataclass
class FunctionReport:
    function: str
    candidates: list[CandidateRecord] = field(default_factory=list)
    trajectories: list[Trajectory] = field(default_factory=list)
    builds: list[BuildReport] = field(default_factory=list)

    def cost(self) -> float:
        return sum(report.usage.cost_usd for report in self.builds if report.usage is not None)

    def note(self, change: str, outcome: str, reason: str) -> None:
        self.candidates.append(CandidateRecord(function=self.function, subject=change, outcome=outcome, reason=reason))

    def lines(self) -> list[str]:
        return [f"{candidate.subject[:8]}\t{candidate.outcome}\t{candidate.reason}" for candidate in self.candidates]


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


def build_function(adapters: Adapters, profile_key: str, function: str, tree: Path, remaining: float, run_id: str) -> FunctionReport:
    """One function's table, then a build for each behaviour change that was fixed or reverted, then for each that
    held, while the repository's catalogue has room for one."""
    policy, profile = policy_and_profile(profile_key)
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
                report.note(result.cut, result.trajectory, f"{len(result.flipped_at_cut)} rows flipped")
            case Consequence():
                report.trajectories.append(result.kind)
                report.note(result.cut, result.kind, chain_text(result))
                build_change(building, report, Finding(lineage=found, table=table, change=result))
            case Held():
                report.trajectories.append(result.kind)
                report.note(result.cut, "held", f"{len(result.flipped_at_cut)} rows flipped")
                build_change(building, report, Finding(lineage=found, table=table, change=result))
    return report


def build_change(building: Building, report: FunctionReport, finding: Finding) -> None:
    """One change's build, unless the run's money is spent, its seed has no merged pull request, or it held without a
    judgement worth testing or room in the repository's catalogue."""
    cut = finding.change.cut
    left = building.remaining - report.cost()
    if left <= 0:
        report.note(cut, "budget_paused", "the run's model money is spent")
        return
    adapters, policy, profile = building.adapters, building.policy, building.profile
    meter = meter_within(policy, left, adapters.stopwatch)
    pipeline = pipeline_over(adapters.store, adapters.http, adapters.token, adapters.git, building.sandbox, building.suite, building.model, policy, profile, meter, building.tree, adapters.target, adapters.now)
    seed = seed_for(pipeline, finding)
    if seed is None:
        report.note(cut, "fix_without_introducer", "the seeding commit belongs to no merged pull request")
        return
    if isinstance(finding.change, Held):
        refused = held_refusal(pipeline, seed, finding, building.tree)
        if refused is not None:
            report.note(cut, "held", refused)
            return
        report.note(cut, "held", "seeded, since its pull request carries a judgement to test")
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


def recorded_time(store: FileStore) -> datetime:
    """The moment the store's last response was recorded, which a replay reads as its clock."""
    recorded = store.recorded_until()
    if recorded is None:
        raise CommandStopped(f"the store at {store.root} holds no recorded response to replay")
    return recorded


def replay_adapters(store: FileStore, profile: Profile, target: LicodeCase, at: datetime) -> Adapters:
    """Adapters answered from the store alone: no network, no Docker, no model, and the clock stopped at `at`."""
    return Adapters(store=store, http=ReplayHttp(store), token="replay", git=ReplayGit(store, profile.repository), inner=None, tests=None, live=None, target=target, replayed_at=at)


def stored_world_adapters(store: FileStore, profile: Profile, target: LicodeCase, at: datetime, model: Exchanger) -> Adapters:
    """GitHub, git and the sandbox answered from the store alone, with the clock stopped at `at`, and the model live.
    A build on these never reaches the network for anything but the model and never starts Docker. A question the
    store cannot answer stops the build with `ReplayMiss`."""
    return Adapters(store=store, http=ReplayHttp(store), token="replay", git=ReplayGit(store, profile.repository), inner=None, tests=None, live=model, target=target, replayed_at=at)


def fetched_git(store: FileStore, profile: Profile) -> RecordingGit:
    """Git over the full clone, brought up to date first."""
    return RecordingGit(live=LiveGit(full_clone(full_clone_path(store, profile), profile.repository)), store=store, repository=profile.repository)


def pinned_git(store: FileStore, profile: Profile) -> RecordingGit:
    """Git over the full clone as it stands, cloned only when missing, so a re-recording reads the history the frozen
    store was recorded from."""
    clone = full_clone_path(store, profile)
    if not (clone / "HEAD").is_file():
        full_clone(clone, profile.repository)
    return RecordingGit(live=LiveGit(clone), store=store, repository=profile.repository)


def live_adapters(store: FileStore, client: httpx.Client, policy: Policy, profile: Profile, target: LicodeCase, git: RecordingGit, via: ModelRoute) -> Adapters:
    return Adapters(
        store=store,
        http=LiveHttp(store=store, client=client, clock=utc_now),
        token=github_token(),
        git=git,
        inner=DockerSandbox.from_policy(policy.sandbox, profile.stdlib_allow),
        tests=live_runner(store, policy, profile),
        live=live_model(policy, via),
        target=target,
        replayed_at=None,
    )


def function_lines(report: FunctionReport) -> list[str]:
    lines = [report.function, *report.lines()]
    for build_report in report.builds:
        lines.extend(report_lines(build_report))
    return lines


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


def run_manifest(start: RunStart, outcome: RunOutcome, mode: RunMode, clock: datetime | None, policy: Policy, checkout: Checkout, tree: Path, requests: tuple[ModelCall, ...]) -> RunManifest:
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
    )


def run_build(arguments: argparse.Namespace) -> int:
    checkout = open_checkout(arguments.licode)
    policy, profile = policy_and_profile(arguments.profile)
    store = FileStore(arguments.store or home())
    with WriterLock(store.root), httpx.Client(follow_redirects=False) as client:
        target = licode_target(store, checkout, profile)
        if arguments.live:
            adapters = live_adapters(store, client, policy, profile, target, fetched_git(store, profile), arguments.via)
        else:
            adapters = replay_adapters(store, profile, target, recorded_time(store))
        start = start_run(store, "build", arguments.tree)
        report = build_function(adapters, arguments.profile, arguments.function, arguments.tree, arguments.spend, start.id)
        outcome = build_outcome(arguments.profile, arguments.spend, (report,), (), None)
        store.write_manifest(run_manifest(start, outcome, adapters.mode(), adapters.replayed_at, policy, checkout, arguments.tree, store.calls(start.id)))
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
        store.write_manifest(run_manifest(start, outcome, "live", None, policy, checkout, arguments.tree, store.calls(start.id)))
    print(f"{profile.repository}\ttrajectories\t{trajectory_counts(counted)}")
    print(f"{profile.repository}\tspent {spent:.2f} US dollars on the model")
    print(f"recorded as run {start.id}")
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
    checks = WorktreeChecks(environment=LicodeEnvironment(store.root / "deliveries" / "app-environment"), checkout=checkout)
    with WriterLock(store.root):
        start = start_run(store, "deliver", arguments.tree)
        try:
            delivery = deliver(arguments.tree, repository, pulls, checks, delivery_policy, every_profile(), layout, date.today())
        except DeliveryFailed as failed:
            raise CommandStopped(str(failed)) from failed
        outcome = RunOutcome(profile=None, functions=(), cap=0.0, candidates=tuple(delivery.candidates), reports=(), replays=None)
        store.write_manifest(run_manifest(start, outcome, "live", None, load_policy(policy_file(), REGISTRY), checkout, arguments.tree, store.calls(start.id)))
    print("\n".join(delivery.lines()))
    print(f"recorded as run {start.id}")
    if delivery.failed:
        return 1
    return 0


REPLAYABLE: frozenset[RunCommand] = frozenset({"build", "run", "replay", "record reference"})


def replay_run(store: FileStore, original: RunManifest, checkout: Checkout) -> RunManifest:
    """The original's functions built again from the store alone, into its starting tree restored under the store, at
    the time the original read or else the store's last recorded response."""
    assert original.profile is not None, f"the build {original.id} names its profile"
    policy, profile = policy_and_profile(original.profile)
    at = original.clock or recorded_time(store)
    start = start_run_from(store, "replay", original.tree)
    tree = restore_tree(store, original.tree, store.root / "replays" / start.id / "fixtures")
    adapters = replay_adapters(store, profile, licode_target(store, checkout, profile), at)
    reports = tuple(build_function(adapters, original.profile, function, tree, original.cap_usd, start.id) for function in original.functions)
    outcome = build_outcome(original.profile, original.cap_usd, reports, (), original.id)
    return run_manifest(start, outcome, adapters.mode(), at, policy, checkout, tree, store.calls(start.id))


def start_run_from(store: FileStore, command: RunCommand, snapshot: str) -> RunStart:
    started = utc_now()
    return RunStart(id=store.new_run_id(command, started), command=command, started_at=started, tree=snapshot)


def run_replay(arguments: argparse.Namespace) -> int:
    checkout = open_checkout(arguments.licode)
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


def current_hashes() -> tuple[str, str]:
    """The policy and prompts hashes a run on this checkout records."""
    return files_sha256((policy_file().read_bytes(),)), files_sha256(prompt(name).encode() for name in PROMPTS)


def run_bar(store: FileStore) -> int:
    policy_sha256, prompts_sha256 = current_hashes()
    lines = bar(store.eval_reports(), store.manifests(), policy_sha256, prompts_sha256)
    print("\n".join(bar_lines(lines)))
    if all(line.met for line in lines):
        return 0
    return 1


def run_status(arguments: argparse.Namespace) -> int:
    store = FileStore(arguments.store or home())
    if arguments.bar:
        return run_bar(store)
    manifests = store.manifests()
    evals = store.eval_reports()
    if arguments.run is not None:
        manifests = tuple(manifest for manifest in manifests if manifest.id == arguments.run)
        evals = tuple(report for report in evals if report.id == arguments.run)
        if not manifests and not evals:
            raise CommandStopped(f"the store at {store.root} holds no run or eval {arguments.run}")
    lines = [line for report in evals for line in eval_lines(report)]
    if manifests or not evals:
        lines = [*status_lines(manifests), *lines]
    print("\n".join(lines))
    return 0


def eval_builder(checkout: Checkout, policy: Policy, original: RunManifest, model: Exchanger | None) -> Builder:
    """Each build of an eval: the original's functions built in the copy, with the model live when one is given and
    replayed otherwise, and everything else answered from the copy."""
    assert original.profile is not None, f"the build {original.id} names its profile"
    profile_key = original.profile
    _, profile = policy_and_profile(profile_key)

    def build(number: int, store: FileStore, tree: Path, cap: float) -> BuildRun:
        target = licode_target(store, checkout, profile)
        at = original.clock or recorded_time(store)
        adapters = replay_adapters(store, profile, target, at)
        if model is not None:
            adapters = stored_world_adapters(store, profile, target, at, model)
        start = start_run_from(store, "build", original.tree)
        reports: list[FunctionReport] = []
        try:
            for function in original.functions:
                reports.append(build_function(adapters, profile_key, function, tree, cap - sum(report.cost() for report in reports), start.id))
        except ReplayMiss as missed:
            return BuildRun(run=start.id, manifest=None, missed=str(missed))
        manifest = run_manifest(start, build_outcome(profile_key, cap, tuple(reports), (), None), adapters.mode(), at, policy, checkout, tree, store.calls(start.id))
        store.write_manifest(manifest)
        return BuildRun(run=start.id, manifest=manifest, missed=None)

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


def eval_model(live: bool, policy: Policy, via: ModelRoute) -> Exchanger | None:
    """The live model for a live eval, or none for a replayed one. A live eval without the route's credential in the
    shell stops."""
    if not live:
        return None
    model = live_model(policy, via)
    if model is None:
        raise CommandStopped(f"a live eval calls the model, so set {CREDENTIALS[via]} first")
    return model


def eval_plan(store: FileStore, arguments: argparse.Namespace, source: str, runs: int, live: bool) -> EvalPlan:
    if arguments.licode is None:
        raise CommandStopped("an eval builds cases, so give it --licode <checkout>")
    checkout = open_checkout(arguments.licode)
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
    return 0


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
    return 0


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


def run_record_reference(arguments: argparse.Namespace) -> int:
    """The reference build, live, into the store: replies already recorded answer from it, and git reads the store's
    full clone as it stands. Freeze the store into `tests/golden/reference-build` afterwards."""
    checkout = open_checkout(arguments.licode)
    policy, profile = policy_and_profile(REFERENCE.profile)
    store = FileStore(arguments.store or home())
    with WriterLock(store.root), httpx.Client(follow_redirects=False) as client:
        tree = reference_tree(checkout.fixtures(), store.root / "reference" / "fixtures")
        adapters = live_adapters(store, client, policy, profile, licode_target(store, checkout, profile), pinned_git(store, profile), arguments.via)
        start = start_run(store, "record reference", tree)
        report = build_function(adapters, REFERENCE.profile, REFERENCE.function, tree, arguments.spend, start.id)
        outcome = build_outcome(REFERENCE.profile, arguments.spend, (report,), (), None)
        store.write_manifest(run_manifest(start, outcome, "live", None, policy, checkout, tree, store.calls(start.id)))
    print("\n".join(function_lines(report)))
    print(f"recorded as run {start.id}, at a model cost of {report.cost():.4f} US dollars")
    return exit_code(report)


def full_clone_path(store: FileStore, profile: Profile) -> Path:
    return store.root / "clones" / f"{profile.key}.full.git"


def git_over(store: FileStore, profile: Profile, replay: bool) -> ReplayGit | RecordingGit:
    """Git for lineages and tables, over the full clone, since they read one blob per commit."""
    if replay:
        return ReplayGit(store, profile.repository)
    return fetched_git(store, profile)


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


def via_argument(command: argparse.ArgumentParser) -> None:
    command.add_argument("--via", choices=get_args(ModelRoute), default="openrouter", help="How live requests reach the model: OpenRouter with OPEN_ROUTER_API_KEY, or the claude binary with CLAUDE_CODE_OAUTH_TOKEN from `claude setup-token`.")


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
    building.add_argument("--live", action="store_true", help="Read GitHub, run Docker and call the model. Without it the build is answered from the store alone.")
    building.add_argument("--spend", type=float, default=3.0, help="The most US dollars the model may cost.")
    via_argument(building)
    licode_argument(building)
    running = actions.add_parser("run", help="The development run: rank a profile's functions, then table and build the top ones until the model money is spent.")
    running.add_argument("profile")
    running.add_argument("--tree", type=Path, required=True, help="The fixture directory the cases are written into.")
    running.add_argument("--spend", type=float, default=3.0, help="The most US dollars the model may cost across the run.")
    via_argument(running)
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
    replaying = actions.add_parser("replay", help="Rebuild a recorded build from the store alone and check that it writes the same cases byte for byte.")
    replaying.add_argument("run", help="The run's id, as `curator status` prints it.")
    licode_argument(replaying)
    status = actions.add_parser("status", help="Print every recorded run and eval: its spend, its hashes, and what became of each candidate.")
    status.add_argument("run", nargs="?", default=None, help="Print this run or eval alone.")
    status.add_argument("--bar", action="store_true", help="Check every line of the bar from the run records, and exit 1 when one is not met.")
    evaluating = actions.add_parser("eval", help="Rebuild a recorded build several times, each from its own copy of the store, and compare the builds.")
    evaluating.add_argument("run", nargs="?", default=None, help="The recorded build to rebuild, or with --against the later eval.")
    evaluating.add_argument("--runs", type=int, default=3, help="How many builds to make.")
    evaluating.add_argument("--spend", type=float, default=None, help="The most US dollars the model may cost across the builds, split equally between them.")
    evaluating.add_argument("--live", action="store_true", help="Call the model afresh. Without it every build replays the recorded replies at no cost.")
    evaluating.add_argument("--complete", default=None, metavar="EVAL", help="Rebuild only this eval's incomplete builds, at a new --spend.")
    evaluating.add_argument("--against", default=None, metavar="EARLIER", help="Set this earlier eval beside the later one, field by field.")
    evaluating.add_argument("--reports", type=Path, default=Path("evals"), help="The folder the report is also written into as JSON, `curator/evals/` when run from `curator/`.")
    evaluating.add_argument("--licode", type=Path, default=None, help="The LiCode checkout the builds render and check cases by.")
    via_argument(evaluating)
    recording = actions.add_parser("record", help="Record a frozen build for the offline suite.").add_subparsers(dest="recorded", required=True)
    reference = recording.add_parser("reference", help="Build the reference live into the store, reusing every reply it already holds.")
    reference.add_argument("--spend", type=float, default=1.0, help="The most US dollars the model may cost.")
    via_argument(reference)
    licode_argument(reference)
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
            case "replay":
                return run_replay(arguments)
            case "status":
                return run_status(arguments)
            case "record":
                return run_record_reference(arguments)
            case "eval":
                return run_eval_command(arguments)
            case other:
                raise CommandStopped(f"unknown command {other}")
    except (CommandStopped, ContractRefused, EnvironmentFailed) as stopped:
        print(stopped, file=sys.stderr)
        return 2


def entry() -> None:
    sys.exit(main(sys.argv[1:]))
