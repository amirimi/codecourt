from concurrent.futures import ThreadPoolExecutor
import os
import time

import httpx
import psycopg

from tests.support.browser import guest_client


BASE_URL = "http://127.0.0.1:8000"
ITEM = "django-cache-sentinel-header"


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
    observer, observer_id = guest_client()
    voters = [guest_client() for _ in range(5)]
    decisions = ["merge", "merge", "request_changes", "need_context", "need_context"]
    created_owners = [observer_id, *(owner for _, owner in voters)]

    before = wait_for_stats(observer)
    observer.close()

    def submit(pair: tuple[tuple[httpx.Client, str], str]) -> httpx.Response:
        (client, _), decision = pair
        try:
            return client.post(
                f"/api/items/{ITEM}/judgments",
                json={
                    "decision": decision,
                    "time_to_judgment_ms": 25_000,
                    "opened_contexts": [],
                },
            )
        finally:
            client.close()

    try:
        with ThreadPoolExecutor(max_workers=5) as executor:
            responses = list(executor.map(submit, zip(voters, decisions, strict=True)))
        assert [response.status_code for response in responses] == [200] * 5

        expected_counts = dict(before["counts"])
        for decision in decisions:
            expected_counts[decision] += 1
        expected_total = before["response_count"] + len(decisions)

        with (
            httpx.Client(base_url=BASE_URL, timeout=10) as first_browser,
            httpx.Client(base_url=BASE_URL, timeout=10) as second_browser,
        ):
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
            connection.execute("DELETE FROM sessions WHERE id = ANY(%s)", (created_owners,))
