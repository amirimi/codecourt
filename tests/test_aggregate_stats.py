from concurrent.futures import ThreadPoolExecutor
import os
import time
from uuid import uuid4

import httpx
import psycopg


BASE_URL = "http://127.0.0.1:8000"
ITEM = "django-cache-sentinel-header"
COOKIE = "licode_session"


def client_for(session_id: str) -> httpx.Client:
    return httpx.Client(base_url=BASE_URL, cookies={COOKIE: session_id}, timeout=10)


def wait_for_stats(client: httpx.Client) -> dict:
    deadline = time.monotonic() + 10
    while True:
        try:
            response = client.get(f"/api/items/{ITEM}/stats")
            response.raise_for_status()
            return response.json()
        except httpx.ConnectError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.1)


def test_concurrent_judgments_are_visible_in_both_aggregate_views():
    observer_id = str(uuid4())
    voter_ids = [str(uuid4()) for _ in range(5)]
    decisions = ["merge", "merge", "request_changes", "need_context", "need_context"]
    created_sessions = [observer_id, *voter_ids]

    with client_for(observer_id) as observer:
        before = wait_for_stats(observer)

    def submit(pair: tuple[str, str]) -> httpx.Response:
        session_id, decision = pair
        with client_for(session_id) as client:
            return client.post(
                f"/api/items/{ITEM}/judgments",
                json={
                    "decision": decision,
                    "time_to_judgment_ms": 25_000,
                    "opened_contexts": [],
                },
            )

    try:
        with ThreadPoolExecutor(max_workers=5) as executor:
            responses = list(executor.map(submit, zip(voter_ids, decisions, strict=True)))
        assert [response.status_code for response in responses] == [200] * 5

        expected_counts = dict(before["counts"])
        for decision in decisions:
            expected_counts[decision] += 1
        expected_total = before["response_count"] + len(decisions)

        with client_for(voter_ids[0]) as first_browser, client_for(voter_ids[1]) as second_browser:
            first_view = first_browser.get(f"/api/items/{ITEM}/stats").json()
            second_view = second_browser.get(f"/api/items/{ITEM}/stats").json()

        assert first_view["response_count"] == expected_total
        assert first_view["counts"] == expected_counts
        assert second_view == first_view
        assert first_view["enough_responses"] is True
        assert first_view["percentages"] == {
            decision: round(count / expected_total * 100)
            for decision, count in expected_counts.items()
        }
    finally:
        database_url = os.environ["DATABASE_URL"].replace("postgresql+psycopg://", "postgresql://")
        with psycopg.connect(database_url) as connection:
            connection.execute("DELETE FROM sessions WHERE id = ANY(%s)", (created_sessions,))
