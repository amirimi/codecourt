"""Records what the source readers need beyond `capture.py`'s REST pages: the GraphQL edit state of each body and the
git answers for every commit the reference episode's events name. REST pages are answered from the golden store,
GraphQL is asked live, and git is read from a blobless clone through `RecordingGit`. The readers run against a scratch copy of the golden
store, and only the new exchange and git journal lines, with the objects they name, are appended to the golden store,
which the offline suite replays and never rewrites. The versions the readers derive stay in the scratch copy.

    uv run python -m tests.golden.capture_sources requests-4851 <path to a blobless clone of psf/requests>
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

import httpx

from curator.adapters.git_objects import LiveGit, RecordingGit
from curator.adapters.github_graphql import GitHubGraphql
from curator.adapters.github_rest import GitHubRest
from curator.adapters.http import LiveHttp, ReplayHttp, resolve_host, utc_now
from curator.adapters.package_data import policy_file, profile_file
from curator.adapters.store import FileStore
from curator.domain.budget import Meter, no_time
from curator.domain.families import REGISTRY
from curator.domain.policy import load_policy
from curator.domain.profile import load_profile
from curator.services.fetch import GitHubSources
from curator.services.ports import HttpResponse


HERE = Path(__file__).parent
EPISODES = {
    "requests-4851": {"profile": "psf-requests", "pulls": (4851, 4718), "issues": (4850, 4716)},
}


@dataclass
class RecordedRestLiveGraphql:
    """GET from the golden store, POST to the network and into the golden store."""

    replay: ReplayHttp
    live: LiveHttp

    def get(self, url: str, headers: dict[str, str]) -> HttpResponse:
        return self.replay.get(url, headers)

    def post(self, url: str, body: bytes, headers: dict[str, str]) -> HttpResponse:
        return self.live.post(url, body, headers)


def token() -> str:
    return subprocess.run(["gh", "auth", "token"], capture_output=True, text=True, check=True).stdout.strip()


def refuse_to_wait(until: datetime) -> None:
    raise RuntimeError(f"GitHub asked for a wait until {until}")


def journals(root: Path) -> list[Path]:
    return [root / "requests.jsonl", *sorted((root / "git").glob("*.jsonl"))]


def append_new(scratch: Path, golden: Path) -> int:
    """Append each journal line the scratch store gained, and copy the object it names."""
    added = 0
    for journal in journals(scratch):
        target = golden / journal.relative_to(scratch)
        before = []
        if target.is_file():
            before = target.read_text().splitlines()
        lines = journal.read_text().splitlines()
        assert lines[: len(before)] == before, f"{journal.name} was rewritten, not appended"
        for line in lines[len(before):]:
            sha256 = json.loads(line).get("object_sha256")
            if sha256:
                source = FileStore(scratch).object_path(sha256)
                destination = FileStore(golden).object_path(sha256)
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, destination)
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("a") as handle:
                handle.write(line + "\n")
            added += 1
    return added


def capture(name: str, clone: Path) -> None:
    with tempfile.TemporaryDirectory() as scratch:
        copy = Path(scratch) / name
        shutil.copytree(HERE / name, copy)
        read(name, FileStore(copy), clone)
        print(f"appended {append_new(copy, HERE / name)} journal lines")


def read(name: str, store: FileStore, clone: Path) -> None:
    episode = EPISODES[name]
    policy = load_policy(policy_file(), REGISTRY)
    profile = load_profile(profile_file(episode["profile"]))
    with httpx.Client(follow_redirects=False) as client:
        http = RecordedRestLiveGraphql(replay=ReplayHttp(store), live=LiveHttp(store=store, client=client, clock=utc_now, pause=time.sleep))
        rest = GitHubRest(http=http, store=store, token=token(), clock=utc_now, wait=refuse_to_wait, max_wait=timedelta(0))
        sources = GitHubSources(
            rest=rest,
            graphql=GitHubGraphql(rest),
            git=RecordingGit(live=LiveGit(clone), store=store, repository=profile.repository),
            store=store,
            meter=Meter(limits=policy.budget, price=policy.price(), stopwatch=no_time),
            policy=policy,
            profile=profile,
            clock=utc_now,
            resolve=resolve_host,
        )
        for number in episode["pulls"]:
            print(f"pull {number}: {sources.pull(profile.repository, number).status}")
        for number in episode["issues"]:
            print(f"issue {number}: {sources.issue(profile.repository, number).status}")


if __name__ == "__main__":
    capture(sys.argv[1], Path(sys.argv[2]))
