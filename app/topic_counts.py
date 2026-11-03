"""How many public repositories on GitHub carry each topic, kept in one table every account shares.

The background task asks GitHub's repository search for `topic:<tag>` one tag at a time, after the dependency reads
and before the same deadline, and keeps each answer's `total_count`. A run counts at most `COUNTS_PER_RUN` tags,
because search allows 30 requests a minute for one token and limits concurrent ones too. A count older than
`STALE_AFTER` is counted again when a run has room. An answer that is not a count leaves its tag uncounted and the run
moves on. A rate-limit refusal or the deadline ends the run, and what it counted is kept. A count describes a topic,
never a person, so no export includes one.
"""

from __future__ import annotations

import asyncio
import contextlib
import time
from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta

import httpx2
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.db import TopicCount
from app.github_requests import API_HEADERS, BACKGROUND, OutOfTime, RateLimited, github_get, refuse_if_limited


COUNTS_PER_RUN = 30
STALE_AFTER = timedelta(days=30)


def due(order: Sequence[str], counted_at: Mapping[str, datetime], now: datetime) -> list[str]:
    """The tags this run counts: those never counted or counted too long ago, in `order`, up to `COUNTS_PER_RUN`."""
    waiting = [tag for tag in order if tag not in counted_at or now - counted_at[tag] > STALE_AFTER]
    return waiting[:COUNTS_PER_RUN]


def stored_counts(db: Session, tags: frozenset[str]) -> dict[str, int]:
    rows = db.execute(select(TopicCount.tag, TopicCount.repositories).where(TopicCount.tag.in_(tags)))
    return {tag: repositories for tag, repositories in rows}


def counted_at(db: Session, tags: frozenset[str]) -> dict[str, datetime]:
    rows = db.execute(select(TopicCount.tag, TopicCount.counted_at).where(TopicCount.tag.in_(tags)))
    return {tag: when for tag, when in rows}


def counted_tags(db: Session) -> frozenset[str]:
    return frozenset(db.scalars(select(TopicCount.tag)))


def keep_counts(db: Session, found: Mapping[str, int], now: datetime) -> None:
    """Record each count, replacing an older one for the same tag."""
    if not found:
        return
    rows = [{"tag": tag, "repositories": total, "counted_at": now} for tag, total in found.items()]
    statement = insert(TopicCount).values(rows)
    db.execute(
        statement.on_conflict_do_update(
            index_elements=[TopicCount.tag],
            set_={"repositories": statement.excluded.repositories, "counted_at": statement.excluded.counted_at},
        )
    )
    db.commit()


async def count_one(client: httpx2.AsyncClient, tag: str, deadline: float) -> int | None:
    """The number of public repositories carrying `tag`, or None when GitHub's answer holds no count."""
    params = {"q": f"topic:{tag}", "per_page": "1"}
    response = refuse_if_limited(
        await github_get(lambda: client.get("/search/repositories", params=params, headers=API_HEADERS), BACKGROUND, deadline)
    )
    if response.status_code != 200:
        return None
    body = response.json()
    if not isinstance(body, dict):
        return None
    total = body.get("total_count")
    if not isinstance(total, int) or total < 0:
        return None
    return total


async def count_tags(client: httpx2.AsyncClient, tags: Sequence[str], deadline: float) -> dict[str, int]:
    """Counts for `tags`, one request at a time, for as many as the deadline and the rate limit allow."""
    counted: dict[str, int] = {}

    async def in_order() -> None:
        for tag in tags:
            try:
                total = await count_one(client, tag, deadline)
            except (OutOfTime, RateLimited):
                return
            except (httpx2.HTTPError, ValueError):
                continue
            if total is not None:
                counted[tag] = total

    remaining = max(deadline - time.monotonic(), 0.0)
    with contextlib.suppress(TimeoutError):
        await asyncio.wait_for(in_order(), timeout=remaining)
    return dict(counted)
