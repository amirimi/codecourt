"""Shared fakes for the source tests: an Http that answers from canned replies and records like LiveHttp, a git that
knows a fixed set of commits, and a builder for `GitHubSources` over either."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from pydantic import JsonValue

from curator.adapters.github_graphql import GitHubGraphql
from curator.adapters.github_rest import GitHubRest
from curator.adapters.http import record_exchange
from curator.domain.budget import Meter, no_time
from curator.domain.policy import Policy
from curator.domain.profile import Profile
from curator.services.fetch import GitHubSources
from curator.services.ports import CommitInfo, FileCommit, GitObjects, Http, HttpResponse, Store, TagRef


NOW = datetime(2026, 11, 13, 12, 0, tzinfo=UTC)


@dataclass(frozen=True)
class Reply:
    status: int
    body: bytes
    headers: dict[str, str]


def reply(status: int, value: JsonValue, headers: dict[str, str] | None = None) -> Reply:
    return Reply(status=status, body=json.dumps(value).encode(), headers=headers or {})


@dataclass
class FakeHttp:
    """Answers each URL from its queue of replies in order, recording every exchange as LiveHttp does."""

    store: Store
    replies: dict[str, list[Reply]]
    sent: list[tuple[str, dict[str, str]]] = field(default_factory=list)

    def answer(self, method: str, url: str, body: bytes | None, headers: dict[str, str]) -> HttpResponse:
        self.sent.append((url, dict(headers)))
        queue = self.replies.get(url)
        assert queue, f"no reply queued for {method} {url}"
        found = queue.pop(0)
        return record_exchange(self.store, method, url, body, headers, found.status, found.headers, found.body, NOW)

    def get(self, url: str, headers: dict[str, str]) -> HttpResponse:
        return self.answer("GET", url, None, headers)

    def post(self, url: str, body: bytes, headers: dict[str, str]) -> HttpResponse:
        return self.answer("POST", url, body, headers)

    def urls(self) -> list[str]:
        return [url for url, _ in self.sent]


@dataclass
class FakeGit:
    """A repository holding exactly the commits it is given. Any other commit cannot be fetched."""

    known: dict[str, CommitInfo]
    heads: dict[int, str]

    def commit(self, sha: str) -> CommitInfo | None:
        return self.known.get(sha)

    def blob(self, commit: str, path: str) -> bytes | None:
        return None

    def changed_paths(self, commit: str, parent: str) -> tuple[str, ...]:
        return ()

    def merge_base(self, left: str, right: str) -> str | None:
        return None

    def is_ancestor(self, ancestor: str, descendant: str) -> bool:
        return False

    def pull_head(self, number: int) -> str | None:
        return self.heads.get(number)

    def tags(self, pattern: str) -> tuple[TagRef, ...]:
        return ()

    def commits_between(self, base: str, head: str) -> tuple[str, ...]:
        return ()

    def paths(self, commit: str, prefix: str) -> tuple[str, ...]:
        return ()

    def head(self, branch: str) -> str:
        return ""

    def file_log(self, head: str, path: str) -> tuple[FileCommit, ...]:
        return ()


def commit_info(sha: str, parents: tuple[str, ...], message: str) -> CommitInfo:
    return CommitInfo(sha=sha, parents=parents, tree="0" * 40, message=message, committed_at=NOW)


def refuse_to_wait(until: datetime) -> None:
    raise AssertionError(f"the reader waited until {until}")


def rest_over(http: Http, store: Store, clock: Callable[[], datetime] = lambda: NOW, max_wait: timedelta = timedelta(0)) -> GitHubRest:
    return GitHubRest(http=http, store=store, token="token", clock=clock, wait=refuse_to_wait, max_wait=max_wait)


def no_addresses(host: str) -> tuple[str, ...]:
    return ()


def sources_over(http: Http, store: Store, git: GitObjects, policy: Policy, profile: Profile, meter: Meter | None = None) -> GitHubSources:
    rest = rest_over(http, store)
    return GitHubSources(
        rest=rest,
        graphql=GitHubGraphql(rest),
        git=git,
        store=store,
        meter=meter or Meter(limits=policy.budget, price=policy.price(), stopwatch=no_time),
        policy=policy,
        profile=profile,
        clock=lambda: NOW,
        resolve=no_addresses,
    )
