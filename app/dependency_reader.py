"""Reading the direct dependencies of a person's recent repositories in the background, after a GitHub callback.

The callback stores the snapshot and redirects, then `start_reading` runs a task in the same process. The task lists
the root of each snapshot repository pushed within the window, ten at a time, fetches every dependency file it finds,
and writes the dependency names back into the snapshot it started from. It holds the person's GitHub token in memory
for its own lifetime only and never stores, logs or returns it. Every request goes through `github_get` under the
background policy. The task stops after 60 seconds, or when GitHub's rate limit outlasts that policy, and keeps what
it read. A restart loses a running task, and the next Refresh starts it again. A newer snapshot discards an older
task's results, and a newer task for the same identity cancels the older one.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from urllib.parse import quote

import httpx2
from starlette.concurrency import run_in_threadpool

from app.config import GitHub
from app.db import GitHubSnapshot, SessionLocal
from app.dependency_files import dependencies_in, parser_for
from app.github_requests import BACKGROUND, OutOfTime, github_get
from app.identity import now_utc
from app.topics import WINDOW, pushed


CONCURRENCY = 10
TASK_SECONDS = 60
REQUEST_SECONDS = 10
MAX_FILE_BYTES = 1_000_000
RATE_LIMITED = frozenset({403, 429})
API_HEADERS = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
RAW_HEADERS = {"Accept": "application/vnd.github.raw", "X-GitHub-Api-Version": "2022-11-28"}

RUNNING: dict[str, asyncio.Task[None]] = {}


class RateLimited(Exception):
    """GitHub kept refusing after the background policy ran out."""


@dataclass(frozen=True)
class Reading:
    identity_id: str
    login: str
    fetched_at: datetime
    repositories: tuple[str, ...]


def recent_names(rows: Sequence[Mapping[str, object]], now: datetime) -> tuple[str, ...]:
    """The snapshot repositories pushed within the window, which are the only ones whose dependencies count."""
    names = []
    for row in rows:
        name = row.get("name")
        last_push = pushed(row.get("pushed_at"))
        if isinstance(name, str) and last_push is not None and now - last_push <= WINDOW:
            names.append(name)
    return tuple(names)


def reading_pending(fetched_at: datetime, read_at: datetime | None, now: datetime) -> bool:
    """A task may still be reading this snapshot. It never runs longer than `TASK_SECONDS`, so an older one is lost."""
    unread = read_at is None or read_at < fetched_at
    return unread and now - fetched_at < timedelta(seconds=TASK_SECONDS)


def refused(response: httpx2.Response) -> bool:
    return response.status_code in RATE_LIMITED


async def read_repository(client: httpx2.AsyncClient, login: str, name: str, deadline: float) -> frozenset[str]:
    """The direct dependencies named by the dependency files at one repository's root."""
    base = f"/repos/{quote(login)}/{quote(name)}/contents"
    listing = await github_get(lambda: client.get(base, headers=API_HEADERS), BACKGROUND, deadline)
    if refused(listing):
        raise RateLimited()
    if listing.status_code != 200:
        return frozenset()
    entries = listing.json()
    if not isinstance(entries, list):
        return frozenset()
    found: set[str] = set()
    for entry in entries:
        if not isinstance(entry, dict) or entry.get("type") != "file":
            continue
        filename = entry.get("name")
        size = entry.get("size")
        if not isinstance(filename, str) or parser_for(filename) is None:
            continue
        if not isinstance(size, int) or size > MAX_FILE_BYTES:
            continue
        path = f"{base}/{quote(filename)}"
        response = await github_get(lambda: client.get(path, headers=RAW_HEADERS), BACKGROUND, deadline)
        if refused(response):
            raise RateLimited()
        if response.status_code == 200:
            found |= dependencies_in(filename, response.text)
    return frozenset(found)


async def read_dependencies(client: httpx2.AsyncClient, reading: Reading, deadline: float) -> dict[str, frozenset[str]]:
    """Dependencies by repository name, for as many repositories as the time and the rate limit allow."""
    found: dict[str, frozenset[str]] = {}
    gate = asyncio.Semaphore(CONCURRENCY)
    stopped = asyncio.Event()

    async def one(name: str) -> None:
        async with gate:
            if stopped.is_set():
                return
            try:
                found[name] = await read_repository(client, reading.login, name, deadline)
            except (OutOfTime, RateLimited):
                stopped.set()
            except (httpx2.HTTPError, ValueError):
                return

    remaining = max(deadline - time.monotonic(), 0.0)
    try:
        await asyncio.wait_for(asyncio.gather(*(one(name) for name in reading.repositories)), timeout=remaining)
    except TimeoutError:
        stopped.set()
    return dict(found)


def keep_dependencies(reading: Reading, found: Mapping[str, frozenset[str]], now: datetime) -> bool:
    """Write the names into the snapshot the task started from. A newer snapshot keeps its own, and nothing changes."""
    with SessionLocal() as db:
        snapshot = db.get(GitHubSnapshot, reading.identity_id, with_for_update=True)
        if snapshot is None or snapshot.fetched_at != reading.fetched_at:
            return False
        rows = []
        for row in snapshot.repositories:
            name = row.get("name")
            if isinstance(name, str) and name in found:
                row = {**row, "dependencies": sorted(found[name])}
            rows.append(row)
        snapshot.repositories = rows
        snapshot.dependencies_read_at = now
        db.commit()
        return True


def client_for(config: GitHub, token: str) -> httpx2.AsyncClient:
    return httpx2.AsyncClient(
        base_url=config.api_base,
        headers={"Authorization": f"Bearer {token}"},
        timeout=REQUEST_SECONDS,
        proxy=config.outbound_proxy,
    )


async def read_and_keep(config: GitHub, token: str, reading: Reading) -> None:
    deadline = time.monotonic() + TASK_SECONDS
    async with client_for(config, token) as client:
        found = await read_dependencies(client, reading, deadline)
    await run_in_threadpool(keep_dependencies, reading, found, now_utc())


def forget(identity_id: str, task: asyncio.Task[None]) -> None:
    if RUNNING.get(identity_id) is task:
        del RUNNING[identity_id]


def start_reading(config: GitHub, token: str, reading: Reading) -> None:
    """Start the task, cancelling one still running for the same identity, and return at once."""
    previous = RUNNING.pop(reading.identity_id, None)
    if previous is not None:
        previous.cancel()
    task = asyncio.create_task(read_and_keep(config, token, reading))
    RUNNING[reading.identity_id] = task
    task.add_done_callback(lambda done: forget(reading.identity_id, done))
