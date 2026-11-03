"""Counting how many public repositories carry each topic: which tags a run counts and in what order, how each count
is asked for, and when counting stops. Requests go to an in-memory GitHub, so nothing here touches the network."""

import asyncio
import time
from datetime import datetime, timedelta, timezone

import httpx2

from app.topic_counts import COUNTS_PER_RUN, count_tags, due

NOW = datetime(2026, 11, 4, tzinfo=timezone.utc)
TOTALS = {"python": 998_532, "llm": 171_299, "llm-gateway": 1_554}


def search(statuses: dict[str, int] | None = None, seen: list[str] | None = None, in_flight: list[int] | None = None):
    active = [0]

    async def handle(request: httpx2.Request) -> httpx2.Response:
        assert request.url.path == "/search/repositories"
        assert request.url.params["per_page"] == "1"
        assert request.headers["authorization"] == "Bearer token-in-memory"
        tag = request.url.params["q"].removeprefix("topic:")
        active[0] += 1
        if in_flight is not None:
            in_flight.append(active[0])
        await asyncio.sleep(0)
        active[0] -= 1
        if seen is not None:
            seen.append(tag)
        forced = (statuses or {}).get(tag)
        if forced is not None:
            return httpx2.Response(forced, json={"message": "refused"}, request=request)
        if tag == "garbled":
            return httpx2.Response(200, json={"items": []}, request=request)
        return httpx2.Response(200, json={"total_count": TOTALS[tag], "incomplete_results": False, "items": []}, request=request)

    return httpx2.AsyncClient(
        base_url="https://api.github.test", transport=httpx2.MockTransport(handle), headers={"Authorization": "Bearer token-in-memory"}
    )


def count(client, tags, seconds: float = 60):
    async def go():
        async with client:
            return await count_tags(client, tags, time.monotonic() + seconds)

    return asyncio.run(go())


def test_a_run_counts_uncounted_and_stale_tags_in_the_order_given_and_leaves_fresh_counts_alone():
    counted_at = {"llm": NOW - timedelta(days=3), "rust": NOW - timedelta(days=31)}
    assert due(["python", "llm", "rust", "go"], counted_at, NOW) == ["python", "rust", "go"]


def test_a_run_counts_at_most_thirty_tags():
    order = [f"tag-{index}" for index in range(COUNTS_PER_RUN + 10)]
    assert COUNTS_PER_RUN == 30
    assert due(order, {}, NOW) == order[:COUNTS_PER_RUN]


def test_each_count_asks_repository_search_for_the_topic_one_request_at_a_time():
    seen: list[str] = []
    in_flight: list[int] = []
    counted = count(search(seen=seen, in_flight=in_flight), ["python", "llm-gateway", "llm"])
    assert counted == {"python": 998_532, "llm-gateway": 1_554, "llm": 171_299}
    assert seen == ["python", "llm-gateway", "llm"]
    assert max(in_flight) == 1


def test_a_count_that_fails_or_comes_back_garbled_leaves_its_tag_uncounted_and_the_run_moves_on():
    counted = count(search(statuses={"llm": 422}), ["python", "llm", "garbled", "llm-gateway"])
    assert counted == {"python": 998_532, "llm-gateway": 1_554}


def test_a_rate_limit_ends_the_counting_and_keeps_what_it_counted():
    seen: list[str] = []
    assert count(search(statuses={"llm": 403}, seen=seen), ["python", "llm", "llm-gateway"]) == {"python": 998_532}
    assert seen == ["python", "llm"]


def test_counting_stops_at_the_deadline():
    assert count(search(), ["python", "llm"], seconds=0) == {}
