import os
import time

import httpx
import psycopg

from app.seed import load_fixture
from tests.support.browser import account_client, delete_owners


BASE_URL = "http://127.0.0.1:8000"
FIRST_ITEM = "grpc-xds-cache-retention"
SHARED_MOTIF_ITEM = "grpc-close-outside-pool-lock"
MOTIF_KEY = "cleanup-across-ownership"


def database_url() -> str:
    return os.environ["DATABASE_URL"].replace("postgresql+psycopg://", "postgresql://")


def wait_for_home(client: httpx.Client) -> dict:
    deadline = time.monotonic() + 10
    while True:
        try:
            response = client.get("/api/home")
            response.raise_for_status()
            return response.json()
        except httpx.ConnectError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.1)


def judge(
    client: httpx.Client, slug: str, decision: str = "merge", reason: str | None = None, confidence: int | None = None
) -> str:
    response = client.post(
        f"/api/items/{slug}/judgments",
        json={
            "decision": decision,
            "reason": reason,
            "confidence": confidence,
            "time_to_judgment_ms": 1_000,
            "findings_read": True,
            "opened_contexts": [],
            "selected_lines": [],
        },
    )
    response.raise_for_status()
    return response.json()["judgment_id"]


def delete_sessions(*session_ids: str) -> None:
    delete_owners(*session_ids)


def test_carry_needs_a_call_first_and_records_only_the_outcome():
    client, session_id = account_client()

    try:
        wait_for_home(client)
        blocked = client.get(f"/api/items/{FIRST_ITEM}/carry")
        assert blocked.status_code == 409
        assert blocked.json()["detail"]["item_url"] == f"/items/{FIRST_ITEM}"

        judge(client, FIRST_ITEM)
        carry = client.get(f"/api/items/{FIRST_ITEM}/carry").json()
        assert carry["carry"] is None
        assert carry["motif"]["key"] == MOTIF_KEY
        assert carry["motif"]["command"]
        assert carry["motif"]["hits"]
        assert carry["next_item"]["slug"] != FIRST_ITEM

        recorded = client.post(f"/api/items/{FIRST_ITEM}/carry", json={"outcome": "found"})
        recorded.raise_for_status()
        assert recorded.json()["next_url"] == carry["next_url"]

        with psycopg.connect(database_url()) as connection:
            rows = connection.execute(
                "SELECT motif_key, outcome FROM carries WHERE session_id = %s",
                (session_id,),
            ).fetchall()
        assert rows == [(MOTIF_KEY, "found")]

        home = client.get("/api/home").json()
        assert home["last_carry"]["motif_key"] == MOTIF_KEY
        assert home["last_carry"]["outcome"] == "found"
    finally:
        client.close()
        delete_sessions(session_id)


def test_one_carry_per_motif_survives_a_second_item_that_shares_it():
    client, session_id = account_client()

    try:
        wait_for_home(client)
        judge(client, FIRST_ITEM)
        client.post(f"/api/items/{FIRST_ITEM}/carry", json={"outcome": "not_now"}).raise_for_status()

        judge(client, SHARED_MOTIF_ITEM)
        shared = client.get(f"/api/items/{SHARED_MOTIF_ITEM}/carry").json()
        assert shared["motif"]["key"] == MOTIF_KEY
        assert shared["carry"]["outcome"] == "not_now"

        client.post(
            f"/api/items/{SHARED_MOTIF_ITEM}/carry", json={"outcome": "looked_nothing"}
        ).raise_for_status()

        with psycopg.connect(database_url()) as connection:
            rows = connection.execute(
                "SELECT motif_key, outcome FROM carries WHERE session_id = %s",
                (session_id,),
            ).fetchall()
        assert rows == [(MOTIF_KEY, "looked_nothing")]

        patterns = client.get("/api/patterns").json()
        carried = next(row for row in patterns["carried"] if row["motif_key"] == MOTIF_KEY)
        assert carried["outcome"] == "looked_nothing"
        assert patterns["found_count"] == 0
        assert patterns["carry_count"] == 1
    finally:
        client.close()
        delete_sessions(session_id)


def test_the_session_runs_from_reveal_through_carry_into_the_next_item():
    client, session_id = account_client()

    try:
        home = wait_for_home(client)
        slug = home["practice"]["waiting"]["slug"]
        seen = []
        corrections = {}

        total = len(load_fixture()["items"])
        for _ in range(total):
            seen.append(slug)
            judge(client, slug)
            reveal = client.get(f"/api/items/{slug}/reveal").json()
            assert reveal["carry_url"] == f"/items/{slug}/carry"
            corrections[slug] = reveal["item"]["correction"]
            carry = client.post(f"/api/items/{slug}/carry", json={"outcome": "not_now"}).json()
            next_url = carry["next_url"]
            if next_url == "/archive":
                break
            slug = next_url.removeprefix("/items/")

        assert len(seen) == total
        assert len(set(seen)) == total
        assert corrections.pop("requests-root-uri-auth").startswith("Corrected on 2026-10-09.")
        assert set(corrections.values()) == {None}
        assert client.get("/api/home").json()["practice"]["waiting"] is None
        assert client.get("/api/archive").json()["reviewed_all"] is True
    finally:
        client.close()
        delete_sessions(session_id)


def test_a_written_reason_produces_a_reasoning_diagnosis():
    client, session_id = account_client()

    try:
        wait_for_home(client)
        judge(client, FIRST_ITEM, "merge", reason="The resubscribe branch closes the race.", confidence=4)

        reveal = client.get(f"/api/items/{FIRST_ITEM}/reveal").json()
        diagnosis = reveal["diagnosis"]
        assert diagnosis["reason"] == "The resubscribe branch closes the race."
        assert diagnosis["held"]
        assert diagnosis["missed"]
        assert "second finding" in diagnosis["finding_note"]
        assert reveal["judgment"]["confidence_label"] == "Confident"
    finally:
        client.close()
        delete_sessions(session_id)


def test_a_reason_left_blank_leaves_no_diagnosis():
    client, session_id = account_client()

    try:
        wait_for_home(client)
        judge(client, FIRST_ITEM)
        assert client.get(f"/api/items/{FIRST_ITEM}/reveal").json()["diagnosis"] is None
    finally:
        client.close()
        delete_sessions(session_id)
