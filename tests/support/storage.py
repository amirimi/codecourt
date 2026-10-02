"""Stored investigation data written straight to the database, to bring an owner up to a cap without
hundreds of requests. Every filler event is an edit back to the authored source, which replays harmlessly."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import psycopg

from app.cases import find_case
from tests.support.browser import database_url


FILLER_CASE = "tenant-profile-cache"
EARLIER = datetime(2026, 1, 1, tzinfo=timezone.utc)


def filler_payload() -> str:
    case = find_case(FILLER_CASE)
    assert case is not None
    return json.dumps({"source": case.proposed_source})


def add_events(investigation_id: str, count: int) -> None:
    """Append `count` filler events after the investigation's last event."""
    with psycopg.connect(database_url()) as connection:
        last = connection.execute(
            "SELECT coalesce(max(seq), 0) FROM investigation_events WHERE investigation_id = %s", (investigation_id,)
        ).fetchone()[0]
        payload = filler_payload()
        with connection.cursor() as cursor:
            cursor.executemany(
                "INSERT INTO investigation_events (id, investigation_id, seq, kind, payload, created_at) "
                "VALUES (%s, %s, %s, 'edited', %s::json, %s)",
                [
                    (str(uuid4()), investigation_id, last + offset, payload, EARLIER + timedelta(seconds=offset))
                    for offset in range(1, count + 1)
                ],
            )


def add_investigations(owner_id: str, count: int, events_each: int = 0) -> list[str]:
    """Earlier investigations of the filler case for this owner, each with `events_each` filler events."""
    created = []
    with psycopg.connect(database_url()) as connection:
        for index in range(count):
            investigation_id = str(uuid4())
            connection.execute(
                "INSERT INTO investigations (id, session_id, case_key, created_at) VALUES (%s, %s, %s, %s)",
                (investigation_id, owner_id, FILLER_CASE, EARLIER - timedelta(days=index + 1)),
            )
            created.append(investigation_id)
    for investigation_id in created:
        add_events(investigation_id, events_each)
    return created


def event_count(investigation_id: str) -> int:
    with psycopg.connect(database_url()) as connection:
        return connection.execute(
            "SELECT count(*) FROM investigation_events WHERE investigation_id = %s", (investigation_id,)
        ).fetchone()[0]


def add_judgment(owner_id: str, slug: str, decision: str = "merge", reason: str | None = None) -> str:
    """A judgment a guest made before judgments needed an account, which a claim at sign-in still moves."""
    judgment_id = str(uuid4())
    confidence = None
    if reason is not None:
        confidence = 3
    with psycopg.connect(database_url()) as connection:
        connection.execute(
            "INSERT INTO judgments (id, session_id, item_id, decision, reason, confidence, findings_read, "
            "time_to_judgment_ms, opened_contexts, selected_lines, created_at) "
            "SELECT %s, %s, id, %s, %s, %s, false, 12000, '[]', '[]', now() FROM items WHERE slug = %s",
            (judgment_id, owner_id, decision, reason, confidence, slug),
        )
    return judgment_id
