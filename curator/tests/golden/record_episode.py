"""Fills the gaps in a golden store by running assemble from the seed with replay first and the network only on a
miss. Every new exchange and git answer is appended, never rewritten.

    uv run python -m tests.golden.record_episode requests-4851 psf-requests <clone> <codecourt checkout>
"""

from __future__ import annotations

import shutil
import sys
import tempfile
import time
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path

import httpx

from curator.adapters.git_objects import LiveGit, RecordingGit, ReplayGit
from curator.adapters.github_graphql import GitHubGraphql
from curator.adapters.github_rest import GitHubRest
from curator.adapters.http import LiveHttp, ReplayHttp, resolve_host, utc_now
from curator.adapters.codecourt_contract import Checkout, open_checkout
from curator.adapters.package_data import policy_file, profile_file
from curator.adapters.sandbox import DockerSandbox, RecordedSandbox
from curator.adapters.store import FileStore
from curator.domain.budget import Meter, no_time
from curator.domain.families import REGISTRY
from curator.domain.policy import load_policy
from curator.domain.profile import load_profile
from curator.services.assemble import assemble
from curator.services.fetch import GitHubSources
from curator.services.ports import CommitInfo, FileCommit, HttpResponse, ReplayMiss, TagRef
from tests.golden.capture_sources import append_new, refuse_to_wait, token
from tests.reference import RUN_ID, SEED, harness, reference_finding


HERE = Path(__file__).parent


@dataclass
class ReplayFirstHttp:
    replay: ReplayHttp
    live: LiveHttp

    def get(self, url: str, headers: dict[str, str]) -> HttpResponse:
        try:
            return self.replay.get(url, headers)
        except ReplayMiss:
            return self.live.get(url, headers)

    def post(self, url: str, body: bytes, headers: dict[str, str]) -> HttpResponse:
        try:
            return self.replay.post(url, body, headers)
        except ReplayMiss:
            return self.live.post(url, body, headers)


@dataclass
class ReplayFirstGit:
    replay: ReplayGit
    live: RecordingGit

    def commit(self, sha: str) -> CommitInfo | None:
        try:
            return self.replay.commit(sha)
        except ReplayMiss:
            return self.live.commit(sha)

    def blob(self, commit: str, path: str) -> bytes | None:
        try:
            return self.replay.blob(commit, path)
        except ReplayMiss:
            return self.live.blob(commit, path)

    def changed_paths(self, commit: str, parent: str) -> tuple[str, ...]:
        try:
            return self.replay.changed_paths(commit, parent)
        except ReplayMiss:
            return self.live.changed_paths(commit, parent)

    def merge_base(self, left: str, right: str) -> str | None:
        try:
            return self.replay.merge_base(left, right)
        except ReplayMiss:
            return self.live.merge_base(left, right)

    def is_ancestor(self, ancestor: str, descendant: str) -> bool:
        try:
            return self.replay.is_ancestor(ancestor, descendant)
        except ReplayMiss:
            return self.live.is_ancestor(ancestor, descendant)

    def pull_head(self, number: int) -> str | None:
        try:
            return self.replay.pull_head(number)
        except ReplayMiss:
            return self.live.pull_head(number)

    def tags(self, pattern: str) -> tuple[TagRef, ...]:
        try:
            return self.replay.tags(pattern)
        except ReplayMiss:
            return self.live.tags(pattern)

    def commits_between(self, base: str, head: str) -> tuple[str, ...]:
        try:
            return self.replay.commits_between(base, head)
        except ReplayMiss:
            return self.live.commits_between(base, head)

    def paths(self, commit: str, prefix: str) -> tuple[str, ...]:
        try:
            return self.replay.paths(commit, prefix)
        except ReplayMiss:
            return self.live.paths(commit, prefix)

    def head(self, branch: str) -> str:
        try:
            return self.replay.head(branch)
        except ReplayMiss:
            return self.live.head(branch)

    def file_log(self, head: str, path: str) -> tuple[FileCommit, ...]:
        try:
            return self.replay.file_log(head, path)
        except ReplayMiss:
            return self.live.file_log(head, path)


def record(store: FileStore, profile_key: str, clone: Path, codecourt: Checkout) -> None:
    policy = load_policy(policy_file(), REGISTRY)
    profile = load_profile(profile_file(profile_key))
    with httpx.Client(follow_redirects=False) as client:
        http = ReplayFirstHttp(replay=ReplayHttp(store), live=LiveHttp(store=store, client=client, clock=utc_now, pause=time.sleep))
        rest = GitHubRest(http=http, store=store, token=token(), clock=utc_now, wait=refuse_to_wait, max_wait=timedelta(0))
        git = ReplayFirstGit(replay=ReplayGit(store, profile.repository), live=RecordingGit(live=LiveGit(clone), store=store, repository=profile.repository))
        sources = GitHubSources(rest=rest, graphql=GitHubGraphql(rest), git=git, store=store, meter=Meter(limits=policy.budget, price=policy.price(), stopwatch=no_time), policy=policy, profile=profile, clock=utc_now, resolve=resolve_host)
        sandbox = RecordedSandbox(inner=DockerSandbox.from_policy(policy.sandbox, profile.stdlib_allow), store=store, run_id=RUN_ID, harness=harness(codecourt))
        episode = assemble(SEED, reference_finding(policy, profile, codecourt), REGISTRY.seeded_by("fixed"), store, sandbox, sources, git, profile, policy, Meter(limits=policy.budget, price=policy.price(), stopwatch=no_time), None)
        print(f"assemble returned {type(episode).__name__}")


def main(name: str, profile_key: str, clone: Path, codecourt: Path) -> None:
    with tempfile.TemporaryDirectory() as scratch:
        copy = Path(scratch) / name
        shutil.copytree(HERE / name, copy)
        record(FileStore(copy), profile_key, clone, open_checkout(codecourt))
        print(f"appended {append_new(copy, HERE / name)} journal lines and copied {copy_new_runs(copy, HERE / name)} run files")


def copy_new_runs(scratch: Path, golden: Path) -> int:
    """Copy each recorded run file the scratch store gained, with the objects its runs name."""
    copied = 0
    for path in sorted((scratch / "runs").rglob("*")):
        target = golden / path.relative_to(scratch)
        if path.is_file() and not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
            copied += 1
    for path in sorted((scratch / "objects").rglob("*")):
        target = golden / path.relative_to(scratch)
        if path.is_file() and not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
    return copied


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], Path(sys.argv[3]), Path(sys.argv[4]))
