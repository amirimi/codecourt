"""The one place that retries a GitHub request: what it retries, how long it cools down, when it gives up, and that no
other module retries on its own."""

import asyncio
import re
from pathlib import Path

import httpx2
import pytest

from app.github_requests import BACKGROUND, ONE_ATTEMPT, OutOfTime, RetryPolicy, github_get

APP = Path(__file__).resolve().parent.parent / "app"


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0
        self.waits: list[float] = []

    def time(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.waits.append(seconds)
        self.now += seconds


def replies(*answers):
    """A request that returns or raises each answer in turn, counting how often it was sent."""
    sent = {"count": 0}

    async def send() -> httpx2.Response:
        answer = answers[sent["count"]]
        sent["count"] += 1
        if isinstance(answer, Exception):
            raise answer
        return answer

    return send, sent


def status(code: int, retry_after: str | None = None) -> httpx2.Response:
    headers = {}
    if retry_after is not None:
        headers["Retry-After"] = retry_after
    return httpx2.Response(code, headers=headers, request=httpx2.Request("GET", "https://api.github.test/x"))


def run(send, policy: RetryPolicy, clock: Clock, deadline: float | None = None) -> httpx2.Response:
    return asyncio.run(github_get(send, policy, deadline, clock.sleep, clock.time, lambda: 0.0))


def test_a_server_error_is_retried_after_cool_downs_of_one_then_two_seconds():
    clock = Clock()
    send, sent = replies(status(502), status(502), status(200))
    assert run(send, BACKGROUND, clock).status_code == 200
    assert sent["count"] == 3
    assert clock.waits == [1.0, 2.0]


def test_a_dropped_connection_or_timeout_is_retried():
    clock = Clock()
    request = httpx2.Request("GET", "https://api.github.test/x")
    send, sent = replies(httpx2.ConnectError("down", request=request), httpx2.ReadTimeout("slow", request=request), status(200))
    assert run(send, BACKGROUND, clock).status_code == 200
    assert sent["count"] == 3


def test_three_retries_then_the_last_failure_returns():
    clock = Clock()
    send, sent = replies(status(503), status(503), status(503), status(503))
    assert run(send, BACKGROUND, clock).status_code == 503
    assert sent["count"] == 4
    assert clock.waits == [1.0, 2.0, 4.0]


def test_a_missing_file_or_a_rejected_token_is_never_retried():
    for code in (404, 401, 422):
        clock = Clock()
        send, sent = replies(status(code))
        assert run(send, BACKGROUND, clock).status_code == code
        assert sent["count"] == 1
        assert clock.waits == []


def test_a_rate_limit_waits_as_long_as_github_asks():
    clock = Clock()
    send, _ = replies(status(429, retry_after="7"), status(200))
    assert run(send, BACKGROUND, clock).status_code == 200
    assert clock.waits == [7.0]


def test_a_rate_limit_refusal_without_retry_after_is_not_retried():
    clock = Clock()
    send, sent = replies(status(403))
    assert run(send, BACKGROUND, clock).status_code == 403
    assert sent["count"] == 1


def test_a_wait_past_the_deadline_stops_at_once_without_sleeping():
    clock = Clock()
    send, _ = replies(status(429, retry_after="120"), status(200))
    with pytest.raises(OutOfTime):
        run(send, BACKGROUND, clock, deadline=clock.now + 60)
    assert clock.waits == []


def test_without_retries_the_first_answer_or_error_comes_straight_back():
    clock = Clock()
    send, sent = replies(status(502))
    assert run(send, ONE_ATTEMPT, clock).status_code == 502
    assert sent["count"] == 1
    request = httpx2.Request("GET", "https://api.github.test/x")
    send, _ = replies(httpx2.ConnectError("down", request=request))
    with pytest.raises(httpx2.ConnectError):
        run(send, ONE_ATTEMPT, clock)


def test_no_other_module_retries_a_github_request():
    looping = re.compile(r"\b(retry|retries|retrying|backoff)\b", re.IGNORECASE)
    offenders = [
        path.name
        for path in APP.glob("*.py")
        if path.name != "github_requests.py" and "github" in path.read_text().lower() and looping.search(path.read_text())
    ]
    assert offenders == []
