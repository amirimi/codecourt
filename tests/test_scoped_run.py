import html
import os
import re
import time
from urllib.parse import urlencode
from uuid import uuid4

import httpx
import psycopg


BASE_URL = "http://127.0.0.1:8000"
COOKIE = "licode_session"
SCOPE = urlencode((("topic", "resource lifecycle"), ("language", "Go")))
FIRST_ITEM = "grpc-xds-cache-retention"
SECOND_ITEM = "grpc-close-outside-pool-lock"


def wait_for_archive(client: httpx.Client) -> httpx.Response:
    deadline = time.monotonic() + 10
    while True:
        try:
            response = client.get(f"/archive?{SCOPE}")
            response.raise_for_status()
            return response
        except httpx.ConnectError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.1)


def submit_judgment(
    client: httpx.Client,
    slug: str,
    decision: str,
    opened_contexts: list[str] | None = None,
) -> dict:
    response = client.post(
        f"/api/items/{slug}/judgments?{SCOPE}",
        json={
            "decision": decision,
            "time_to_judgment_ms": 1_200,
            "opened_contexts": opened_contexts or [],
            "selected_lines": [],
        },
    )
    response.raise_for_status()
    return response.json()


def skip_reflection(client: httpx.Client, judgment_id: str) -> dict:
    response = client.post(
        f"/api/judgments/{judgment_id}/reflection?{SCOPE}",
        json={"reason": None, "confidence": None},
    )
    response.raise_for_status()
    return response.json()


def test_filtered_session_advances_within_scope_and_finishes_at_filtered_archive():
    session_id = str(uuid4())
    client = httpx.Client(
        base_url=BASE_URL,
        cookies={COOKIE: session_id},
        follow_redirects=True,
        timeout=10,
    )

    try:
        archive = wait_for_archive(client)
        assert "Two items match." in archive.text
        assert f'/items/{FIRST_ITEM}?{html.escape(SCOPE)}' in archive.text
        assert f'/items/{SECOND_ITEM}?{html.escape(SCOPE)}' in archive.text

        first = submit_judgment(client, FIRST_ITEM, "request_changes", ["caller"])
        assert first["next_url"] == f"/items/{FIRST_ITEM}/why?{SCOPE}"
        first_reveal_url = skip_reflection(client, first["judgment_id"])["reveal_url"]
        assert first_reveal_url == f"/items/{FIRST_ITEM}/reveal?{SCOPE}"

        first_reveal = html.unescape(client.get(first_reveal_url).text)
        assert f'id="next-item" href="/items/{SECOND_ITEM}?{SCOPE}"' in first_reveal

        second = submit_judgment(client, SECOND_ITEM, "merge")
        second_reveal_url = skip_reflection(client, second["judgment_id"])["reveal_url"]
        second_reveal = html.unescape(client.get(second_reveal_url).text)
        assert f'id="next-item" href="/archive?{SCOPE}"' in second_reveal
        assert "Review the archive" in second_reveal

        personal = client.get("/personal").text
        assert "Topic map" in personal
        assert re.search(r"resource lifecycle.*surfaced / 2", personal, re.DOTALL)

        resumed = client.get("/")
        assert resumed.url.path == f"/items/{SECOND_ITEM}/reveal"
        assert resumed.url.query.decode() == SCOPE

        database_url = os.environ["DATABASE_URL"].replace(
            "postgresql+psycopg://", "postgresql://"
        )
        with psycopg.connect(database_url) as connection:
            opened = connection.execute(
                "SELECT opened_contexts FROM judgments "
                "WHERE session_id = %s ORDER BY created_at LIMIT 1",
                (session_id,),
            ).fetchone()[0]
        assert opened == ["caller"]
    finally:
        client.close()
        database_url = os.environ["DATABASE_URL"].replace(
            "postgresql+psycopg://", "postgresql://"
        )
        with psycopg.connect(database_url) as connection:
            connection.execute("DELETE FROM sessions WHERE id = %s", (session_id,))
