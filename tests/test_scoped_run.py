import os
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


def wait_for_archive(client: httpx.Client) -> dict:
    deadline = time.monotonic() + 10
    while True:
        try:
            response = client.get(f"/api/archive?{SCOPE}")
            response.raise_for_status()
            return response.json()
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
        assert len(archive["items"]) == 2
        assert [item["slug"] for item in archive["items"]] == [FIRST_ITEM, SECOND_ITEM]
        assert [item["url"] for item in archive["items"]] == [
            f"/items/{FIRST_ITEM}?{SCOPE}",
            f"/items/{SECOND_ITEM}?{SCOPE}",
        ]

        first = submit_judgment(client, FIRST_ITEM, "request_changes", ["caller"])
        assert first["next_url"] == f"/items/{FIRST_ITEM}/why?{SCOPE}"
        first_reveal_url = skip_reflection(client, first["judgment_id"])["reveal_url"]
        assert first_reveal_url == f"/items/{FIRST_ITEM}/reveal?{SCOPE}"

        first_reveal = client.get(f"/api/items/{FIRST_ITEM}/reveal?{SCOPE}").json()
        assert first_reveal["carry_url"] == f"/items/{FIRST_ITEM}/carry?{SCOPE}"

        first_carry = client.get(f"/api/items/{FIRST_ITEM}/carry?{SCOPE}").json()
        assert first_carry["next_url"] == f"/items/{SECOND_ITEM}?{SCOPE}"
        assert first_carry["next_item"]["slug"] == SECOND_ITEM

        second = submit_judgment(client, SECOND_ITEM, "merge")
        second_reveal_url = skip_reflection(client, second["judgment_id"])["reveal_url"]
        assert second_reveal_url == f"/items/{SECOND_ITEM}/reveal?{SCOPE}"
        second_carry = client.get(f"/api/items/{SECOND_ITEM}/carry?{SCOPE}").json()
        assert second_carry["next_url"] == f"/archive?{SCOPE}"
        assert second_carry["next_item"] is None

        patterns = client.get("/api/patterns").json()
        assert patterns["history_count"] == 2
        cleanup = next(
            row for row in patterns["motifs"] if row["motif_key"] == "cleanup-across-ownership"
        )
        assert cleanup["observations"] == 1
        assert cleanup["surfaced"] == 1

        home = client.get("/")
        assert home.status_code == 200
        assert home.url.path == "/"
        unfinished = client.get("/api/home").json()["continue"]
        practice = next(entry for entry in unfinished if entry["kind"] == "practice")
        assert practice["url"] == f"/items/{SECOND_ITEM}/carry?{SCOPE}"
        assert practice["stage_label"] == "Outcome read, carry not answered"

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
