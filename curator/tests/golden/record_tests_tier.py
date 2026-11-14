"""Records the reference episode assembled on the second tier alone, then freezes what that assembly reads into a
golden store. The first tier is switched off by a harness that reaches nothing.

    uv run python -m tests.golden.record_tests_tier <clone> <curator home>

The clone is the blobless clone of psf/requests. The curator home holds the environment cache and the full clone the
test runs export trees from."""

from __future__ import annotations

import shutil
import sys
import tempfile
from datetime import timedelta
from pathlib import Path

import httpx

from curator.adapters.git_objects import LiveGit, RecordingGit, ReplayGit
from curator.adapters.github_graphql import GitHubGraphql
from curator.adapters.github_rest import GitHubRest
from curator.adapters.http import LiveHttp, ReplayHttp, resolve_host, utc_now
from curator.adapters.store import FileStore
from curator.adapters.tests_sandbox import DockerEnvironments, DockerTestRunner, GitTrees, RecordedEnvironments, RecordedTestRunner, runner_sha256
from curator.domain.budget import Meter
from curator.domain.contracts import Episode
from curator.domain.families import REGISTRY
from curator.domain.policy import Policy, load_policy
from curator.domain.profile import Profile, load_profile
from curator.services.assemble import assemble
from curator.services.fetch import GitHubSources
from curator.services.ports import GitObjects, Http, Store
from curator.services.tests_tier import SuiteTools
from tests.golden.capture_sources import refuse_to_wait, token
from tests.golden.freeze_build import CopyingStore
from tests.golden.record_episode import ReplayFirstGit, ReplayFirstHttp
from tests.reference import SEED
from tests.tests_tier_support import SilentHarness, replayed_suite


HERE = Path(__file__).parent
CURATOR = HERE.parent.parent
SOURCE = "requests-4851"
TARGET = "requests-4851-tests"
RUN_ID = "tests-tier-2026-11-14"


def assembled(store: Store, http: Http, git: GitObjects, suite: SuiteTools, policy: Policy, profile: Profile, key: str) -> Episode:
    family = REGISTRY.get(REGISTRY.keys()[0])
    assert family is not None
    rest = GitHubRest(http=http, store=store, token=key, clock=utc_now, wait=refuse_to_wait, max_wait=timedelta(0))
    meter = Meter(limits=policy.budget, price=policy.price())
    sources = GitHubSources(rest=rest, graphql=GitHubGraphql(rest), git=git, store=store, meter=meter, policy=policy, profile=profile, clock=utc_now, resolve=resolve_host)
    found = assemble(SEED, family, store, SilentHarness(), sources, git, profile, policy, meter, suite)
    assert isinstance(found, Episode), f"the second tier stopped: {found}"
    return found


def record(store: FileStore, clone: Path, home: Path, policy: Policy, profile: Profile) -> Episode:
    image = policy.tests_sandbox.image
    environments = DockerEnvironments(image=image, home=home, cache_bytes=policy.tests_sandbox.cache_bytes)
    trees = GitTrees(clone=home / "clones" / f"{profile.key}.full.git", repository=profile.repository)
    runner = DockerTestRunner(policy=policy.tests_sandbox, environments=environments, trees=trees, runner=runner_sha256())
    suite = SuiteTools(
        runner=RecordedTestRunner(inner=runner, store=store, run_id=RUN_ID, runner=runner_sha256(), image=image),
        environments=RecordedEnvironments(inner=environments, store=store, run_id=RUN_ID, image=image),
    )
    with httpx.Client(follow_redirects=False) as client:
        http = ReplayFirstHttp(replay=ReplayHttp(store), live=LiveHttp(store=store, client=client, clock=utc_now))
        git = ReplayFirstGit(replay=ReplayGit(store, profile.repository), live=RecordingGit(live=LiveGit(clone), store=store, repository=profile.repository))
        return assembled(store, http, git, suite, policy, profile, token())


def freeze(source: FileStore, policy: Policy, profile: Profile) -> Episode:
    target = HERE / TARGET
    if target.exists():
        shutil.rmtree(target)
    store = CopyingStore(source=source, target=FileStore(target))
    return assembled(store, ReplayHttp(store), ReplayGit(store, profile.repository), replayed_suite(store, policy), policy, profile, "replay")


def main(clone: Path, home: Path) -> None:
    policy = load_policy(CURATOR / "policy.yaml", REGISTRY)
    profile = load_profile(CURATOR / "profiles" / "psf-requests.yaml")
    with tempfile.TemporaryDirectory() as scratch:
        working = FileStore(Path(scratch) / SOURCE)
        shutil.copytree(HERE / SOURCE, working.root)
        live = record(working, clone, home, policy, profile)
        frozen = freeze(working, policy, profile)
    assert frozen.attribution == live.attribution
    print(f"attribution {live.attribution}")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
