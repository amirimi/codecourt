"""What every command runs on: the store's home, the policy and profile, GitHub, git, the sandboxes, the model by its
route, and the adapters a build reads live or from the store.
"""

from __future__ import annotations

import httpx
import os
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import assert_never

from inference.claude_code import claude_installed

from curator.adapters.git_objects import LiveGit, RecordingGit, ReplayGit, full_clone
from curator.adapters.github_graphql import GitHubGraphql
from curator.adapters.github_rest import GitHubRest
from curator.adapters.go_sandbox import DockerGoRunner, DockerModules, RecordedModules, go_run_key, go_runner_sha256
from curator.adapters.http import LiveHttp, ReplayHttp, resolve_host, utc_now
from curator.adapters.codecourt_case import CodeCourtCase, catalogue
from curator.adapters.codecourt_contract import Checkout
from curator.adapters.codecourt_environment import CodeCourtEnvironment
from curator.adapters.model import ClaudeSubscription, Exchanger, RecordedModel
from curator.adapters.package_data import policy_file, profile_file
from curator.adapters.sandbox import DockerSandbox, RecordedSandbox, harness_sha256
from curator.adapters.store import CODECOURT_ENVIRONMENT, FileStore
from curator.adapters.tests_sandbox import (
    DockerEnvironments,
    DockerTestRunner,
    GitTrees,
    RecordedEnvironments,
    RecordedTestRunner,
    python_run_key,
    python_runner_sha256,
)
from curator.domain.budget import Meter, no_time
from curator.domain.contracts import Subscription
from curator.domain.dependencies import SourceBuild
from curator.domain.families import REGISTRY
from curator.domain.policy import GoSandboxPolicy, Policy, SuiteSandboxPolicy, load_policy, model_policy_sha256
from curator.domain.profile import Profile, Source, load_profile
from curator.domain.runs import RunCommand, RunMode
from curator.services.build import Pipeline
from curator.services.fetch import GitHubSources
from curator.services.observe import PackageFiles
from curator.services.ports import Http, Store
from curator.services.table import RepositoryBudget, TableBuilder
from curator.services.tests_tier import GoSuite, PythonSuite, SuiteTools, second_tier
from curator.services.write import closed_tracks


CREDENTIALS: dict[Subscription, str] = {"claude-code": "CLAUDE_CODE_OAUTH_TOKEN"}
HOME_VARIABLE = "CURATOR_HOME"
CREDENTIALS_VARIABLE = "CREDENTIALS_DIRECTORY"
TOKEN_FILE = "github-token"
RATE_WAIT = timedelta(minutes=5)


class CommandStopped(RuntimeError):
    pass


def sleep_until(until: datetime) -> None:
    time.sleep(max(0.0, (until - utc_now()).total_seconds()))


def github_token() -> str:
    """The token systemd hands the curator's service on the server, or the GitHub CLI's anywhere else."""
    handed = os.environ.get(CREDENTIALS_VARIABLE, "")
    if handed:
        return (Path(handed) / TOKEN_FILE).read_text().strip()
    finished = subprocess.run(["gh", "auth", "token"], capture_output=True, text=True, check=False)
    if finished.returncode != 0:
        raise CommandStopped("Sign in with the GitHub CLI so the curator can read public data.")
    return finished.stdout.strip()


def home() -> Path:
    configured = os.environ.get(HOME_VARIABLE, "")
    if configured:
        return Path(configured)
    return Path.home() / ".local" / "share" / "codecourt-curator"


def policy_and_profile(profile_key: str) -> tuple[Policy, Profile]:
    return load_policy(policy_file(), REGISTRY), load_profile(profile_file(profile_key))


def meter_for(policy: Policy, stopwatch: Callable[[], float]) -> Meter:
    return Meter(limits=policy.budget, price=policy.price(), stopwatch=stopwatch)


def rest_over(http: Http, store: Store, token: str) -> GitHubRest:
    """GitHub's REST API. A wait GitHub asks for is slept through when it ends within `RATE_WAIT`, and a longer one comes
    back as the time to retry."""
    return GitHubRest(http=http, store=store, token=token, clock=utc_now, wait=sleep_until, max_wait=RATE_WAIT)


def live_model(policy: Policy, via: Subscription) -> Exchanger | None:
    """The model on the chosen subscription when its credential is in the shell. Without it, only recorded replies are
    answered."""
    if not os.environ.get(CREDENTIALS[via], ""):
        return None
    match via:
        case "claude-code":
            return claude_subscription(policy)
        case _:
            assert_never(via)


def claude_subscription(policy: Policy) -> ClaudeSubscription:
    if not claude_installed():
        raise CommandStopped("--via claude-code runs the claude binary, and no absolute PATH entry holds one")
    return ClaudeSubscription(model=policy.routes.claude_code.model, effort=policy.model.effort, price=policy.price(), clock=time.monotonic)


def recorded_model(store: Store, policy: Policy, run_id: str, live: Exchanger | None) -> RecordedModel:
    return RecordedModel(store=store, live=live, run_id=run_id, model_policy_sha256=model_policy_sha256(policy), model_id=policy.model.id, price=policy.price(), now=utc_now)


def python_suite(store: FileStore, run_id: str, policy: SuiteSandboxPolicy, profile: Profile, live: bool) -> PythonSuite:
    environments, runner = None, None
    builds = (*(SourceBuild(pin=pin) for pin in policy.source_builds), *profile.source_builds)
    if live:
        environments = DockerEnvironments(image=policy.image, home=store.root, cache_bytes=policy.cache_bytes, source_builds=builds)
        runner = DockerTestRunner(policy=policy, environments=environments, trees=suite_trees(store, profile), runner=python_runner_sha256())
    return PythonSuite(
        runner=RecordedTestRunner(inner=runner, store=store, run_id=run_id, runner=python_runner_sha256(), image=policy.image, key_of=python_run_key),
        environments=RecordedEnvironments(inner=environments, store=store, run_id=run_id, image=policy.image, source_builds=builds),
    )


def go_suite(store: FileStore, run_id: str, policy: GoSandboxPolicy, profile: Profile, live: bool) -> GoSuite:
    modules, runner = None, None
    if live:
        modules = DockerModules(image=policy.image, home=store.root, cache_bytes=policy.cache_bytes)
        runner = DockerGoRunner(policy=policy, modules=modules, trees=suite_trees(store, profile), runner=go_runner_sha256())
    return GoSuite(
        runner=RecordedTestRunner(inner=runner, store=store, run_id=run_id, runner=go_runner_sha256(), image=policy.image, key_of=go_run_key),
        modules=RecordedModules(inner=modules, store=store, run_id=run_id, image=policy.image),
    )


def suite_trees(store: FileStore, profile: Profile) -> GitTrees:
    return GitTrees(clone=full_clone_path(store, profile.source), repository=profile.repository)


def suite_tools(store: FileStore, run_id: str, policy: Policy, profile: Profile, live: bool) -> SuiteTools:
    """The second tier of the profile's language over the store: answered from it alone unless it is live."""
    match profile.language:
        case "python":
            return python_suite(store, run_id, policy.tests_sandbox, profile, live)
        case "go":
            return go_suite(store, run_id, policy.go_sandbox, profile, live)
        case other:
            assert_never(other)


def codecourt_target(store: FileStore, checkout: Checkout, profile: Profile) -> CodeCourtCase:
    """The `codecourt_case` adapter over the checkout, with CodeCourt's interpreter kept in the store."""
    python = CodeCourtEnvironment(store.root / CODECOURT_ENVIRONMENT).python(checkout)
    return CodeCourtCase(profile=profile, checkout=checkout, python=python)


def pipeline_over(store: Store, http: Http, token: str, git: ReplayGit | RecordingGit, sandbox: RecordedSandbox, suite: SuiteTools, model: RecordedModel, policy: Policy, profile: Profile, meter: Meter, tree: Path, adapter: CodeCourtCase, closed: frozenset[str], clock: Callable[[], datetime]) -> Pipeline:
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
        closed=closed,
        clock=clock,
    )


@dataclass(frozen=True)
class Adapters:
    """What one command runs on, live or answered from the store."""

    store: FileStore
    http: Http
    token: str
    git: ReplayGit | RecordingGit
    inner: DockerSandbox | None
    tests: bool
    live: Exchanger | None
    target: CodeCourtCase
    closed: frozenset[str]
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


def meter_within(policy: Policy, remaining: float, stopwatch: Callable[[], float]) -> Meter:
    """An episode's meter, its cost cap lowered to what the run has left."""
    limits = policy.budget.model_copy(update={"cost_usd": min(policy.budget.cost_usd, remaining)})
    return Meter(limits=limits, price=policy.price(), stopwatch=stopwatch)


def recorded_time(store: FileStore) -> datetime:
    """The moment the store's last response was recorded, which a replay reads as its clock."""
    recorded = store.recorded_until()
    if recorded is None:
        raise CommandStopped(f"the store at {store.root} holds no recorded response to replay")
    return recorded


def closed_by(target: CodeCourtCase) -> frozenset[str]:
    """The tracks the CodeCourt checkout has published or retired, which a new build never adds a case to."""
    return closed_tracks(target.checkout.fixtures())


def replay_adapters(store: FileStore, profile: Profile, target: CodeCourtCase, at: datetime, closed: frozenset[str]) -> Adapters:
    """Adapters answered from the store alone: no network, no Docker, no model, the clock stopped at `at`, and the tracks
    in `closed` treated as published."""
    return Adapters(store=store, http=ReplayHttp(store), token="replay", git=ReplayGit(store, profile.repository), inner=None, tests=False, live=None, target=target, closed=closed, replayed_at=at)


def stored_world_adapters(store: FileStore, profile: Profile, target: CodeCourtCase, at: datetime, model: Exchanger, closed: frozenset[str]) -> Adapters:
    """GitHub, git and the sandbox answered from the store alone, with the clock stopped at `at`, and the model live.
    A build on these never reaches the network for anything but the model and never starts Docker. A question the
    store cannot answer stops the build with `ReplayMiss`."""
    return Adapters(store=store, http=ReplayHttp(store), token="replay", git=ReplayGit(store, profile.repository), inner=None, tests=False, live=model, target=target, closed=closed, replayed_at=at)


def fetched_git(store: FileStore, source: Source) -> RecordingGit:
    """Git over the full clone, brought up to date first."""
    return RecordingGit(live=LiveGit(full_clone(full_clone_path(store, source), source.repository)), store=store, repository=source.repository)


def pinned_git(store: FileStore, source: Source) -> RecordingGit:
    """Git over the full clone as it stands, cloned only when missing, so a re-recording reads the history the frozen
    store was recorded from."""
    clone = full_clone_path(store, source)
    if not (clone / "HEAD").is_file():
        full_clone(clone, source.repository)
    return RecordingGit(live=LiveGit(clone), store=store, repository=source.repository)


def live_adapters(store: FileStore, client: httpx.Client, policy: Policy, profile: Profile, target: CodeCourtCase, git: RecordingGit, via: Subscription) -> Adapters:
    return Adapters(
        store=store,
        http=LiveHttp(store=store, client=client, clock=utc_now, pause=time.sleep),
        token=github_token(),
        git=git,
        inner=DockerSandbox.from_policy(policy.sandbox, profile.stdlib_allow),
        tests=True,
        live=live_model(policy, via),
        target=target,
        closed=closed_by(target),
        replayed_at=None,
    )


REPLAYABLE: frozenset[RunCommand] = frozenset({"build", "run", "replay", "record reference"})


def full_clone_path(store: FileStore, source: Source) -> Path:
    return store.root / "clones" / f"{source.key}.full.git"


def git_over(store: FileStore, source: Source, replay: bool) -> ReplayGit | RecordingGit:
    """Git for lineages and tables, over the full clone, since they read one blob per commit."""
    if replay:
        return ReplayGit(store, source.repository)
    return fetched_git(store, source)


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
    stopwatch: Callable[[], float] = no_time
    if not replay:
        inner = DockerSandbox.from_policy(policy.sandbox, profile.stdlib_allow)
        stopwatch = time.perf_counter
    sandbox = RecordedSandbox(inner=inner, store=store, run_id=run_id, harness=harness_sha256(harness))
    return table_builder(store, policy, profile, git, sandbox, suite_tools(store, run_id, policy, profile, not replay), run_id, stopwatch)
