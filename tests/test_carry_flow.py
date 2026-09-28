import os
import time
from uuid import uuid4

import httpx
import psycopg


BASE_URL = "http://127.0.0.1:8000"
COOKIE = "licode_session"
FIRST_ITEM = "grpc-xds-cache-retention"
SHARED_MOTIF_ITEM = "grpc-close-outside-pool-lock"
MOTIF_KEY = "cleanup-across-ownership"


def database_url() -> str:
    return os.environ["DATABASE_URL"].replace("postgresql+psycopg://", "postgresql://")


def client_for(session_id: str) -> httpx.Client:
    return httpx.Client(base_url=BASE_URL, cookies={COOKIE: session_id}, timeout=10)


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


def judge(client: httpx.Client, slug: str, decision: str = "merge") -> str:
    response = client.post(
        f"/api/items/{slug}/judgments",
        json={
            "decision": decision,
            "time_to_judgment_ms": 1_000,
            "findings_read": True,
            "opened_contexts": [],
            "selected_lines": [],
        },
    )
    response.raise_for_status()
    return response.json()["judgment_id"]


def delete_sessions(*session_ids: str) -> None:
    with psycopg.connect(database_url()) as connection:
        connection.execute("DELETE FROM sessions WHERE id = ANY(%s)", (list(session_ids),))


def test_carry_needs_a_call_first_and_records_only_the_outcome():
    session_id = str(uuid4())
    client = client_for(session_id)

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
    session_id = str(uuid4())
    client = client_for(session_id)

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
    session_id = str(uuid4())
    client = client_for(session_id)

    try:
        home = wait_for_home(client)
        slug = home["practice"]["waiting"]["slug"]
        seen = []

        for _ in range(8):
            seen.append(slug)
            judge(client, slug)
            reveal = client.get(f"/api/items/{slug}/reveal").json()
            assert reveal["carry_url"] == f"/items/{slug}/carry"
            carry = client.post(f"/api/items/{slug}/carry", json={"outcome": "not_now"}).json()
            next_url = carry["next_url"]
            if next_url == "/archive":
                break
            slug = next_url.removeprefix("/items/")

        assert len(seen) == 8
        assert len(set(seen)) == 8
        assert client.get("/api/home").json()["practice"]["waiting"] is None
        assert client.get("/api/archive").json()["reviewed_all"] is True
    finally:
        client.close()
        delete_sessions(session_id)


def test_a_written_reason_produces_a_reasoning_diagnosis():
    session_id = str(uuid4())
    client = client_for(session_id)

    try:
        wait_for_home(client)
        judgment_id = judge(client, FIRST_ITEM, "merge")
        client.post(
            f"/api/judgments/{judgment_id}/reflection",
            json={"reason": "The resubscribe branch closes the race.", "confidence": 4},
        ).raise_for_status()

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


def test_a_skipped_reason_leaves_no_diagnosis():
    session_id = str(uuid4())
    client = client_for(session_id)

    try:
        wait_for_home(client)
        judgment_id = judge(client, FIRST_ITEM)
        client.post(
            f"/api/judgments/{judgment_id}/reflection",
            json={"reason": None, "confidence": None},
        ).raise_for_status()
        assert client.get(f"/api/items/{FIRST_ITEM}/reveal").json()["diagnosis"] is None
    finally:
        client.close()
        delete_sessions(session_id)
