import os
import time
from urllib.parse import urlencode

import httpx
import psycopg

from tests.support.browser import account_client, delete_owners


BASE_URL = "http://127.0.0.1:8000"
SCOPE = urlencode((("topic", "observability"), ("language", "Go")))
FIRST_ITEM = "kubernetes-bounded-event-workers"
SECOND_ITEM = "prometheus-fresh-label-map"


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


def test_filtered_session_advances_within_scope_and_finishes_at_filtered_archive():
    client, session_id = account_client()
    client.follow_redirects = True

    try:
        archive = wait_for_archive(client)
        assert len(archive["items"]) == 2
        assert [item["slug"] for item in archive["items"]] == [FIRST_ITEM, SECOND_ITEM]
        assert [item["url"] for item in archive["items"]] == [
            f"/items/{FIRST_ITEM}?{SCOPE}",
            f"/items/{SECOND_ITEM}?{SCOPE}",
        ]

        first = submit_judgment(client, FIRST_ITEM, "request_changes", ["caller"])
        assert first["outcome_url"] == f"/api/items/{FIRST_ITEM}/reveal"

        first_reveal = client.get(f"/api/items/{FIRST_ITEM}/reveal?{SCOPE}").json()
        assert first_reveal["carry_url"] == f"/items/{FIRST_ITEM}/carry?{SCOPE}"
        assert first_reveal["next_url"] == f"/items/{SECOND_ITEM}?{SCOPE}"

        first_carry = client.get(f"/api/items/{FIRST_ITEM}/carry?{SCOPE}").json()
        assert first_carry["next_url"] == f"/items/{SECOND_ITEM}?{SCOPE}"
        assert first_carry["next_item"]["slug"] == SECOND_ITEM

        submit_judgment(client, SECOND_ITEM, "merge")
        assert client.get(f"/api/items/{SECOND_ITEM}/reveal?{SCOPE}").json()["next_url"] == f"/archive?{SCOPE}"
        second_carry = client.get(f"/api/items/{SECOND_ITEM}/carry?{SCOPE}").json()
        assert second_carry["next_url"] == f"/archive?{SCOPE}"
        assert second_carry["next_item"] is None

        patterns = client.get("/api/patterns").json()
        assert patterns["history_count"] == 2
        concurrency = next(
            row for row in patterns["motifs"] if row["motif_key"] == "concurrency-observable-contract"
        )
        assert concurrency["observations"] == 1
        assert concurrency["surfaced"] == 1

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
        delete_owners(session_id)
