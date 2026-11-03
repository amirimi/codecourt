"""The one place that retries a GitHub request.

A caller hands over a coroutine function that sends the request once, and a policy. A timeout, a dropped connection,
a 5xx, or a 403 or 429 that carries `Retry-After` is retried after a cool-down of 1, 2 and then 4 seconds, each with up
to 250 ms of jitter, or after the wait GitHub asks for. Any other answer comes back at once, because sending it again
cannot change it. When a wait would run past the caller's deadline, `OutOfTime` stops the caller without sleeping. No
other module retries a GitHub request, so retries never stack.
"""

from __future__ import annotations

import asyncio
import random
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

import httpx2


RETRYABLE_STATUSES = frozenset({500, 502, 503, 504})
RATE_LIMITED_STATUSES = frozenset({403, 429})
JITTER_SECONDS = 0.25
API_HEADERS = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}

Send = Callable[[], Awaitable[httpx2.Response]]
Sleep = Callable[[float], Awaitable[None]]
Clock = Callable[[], float]
Jitter = Callable[[], float]


class OutOfTime(Exception):
    """A cool-down would end after the caller's deadline."""


class RateLimited(Exception):
    """GitHub kept refusing after the policy ran out."""


@dataclass(frozen=True)
class RetryPolicy:
    retries: int
    cool_downs: tuple[float, ...] = (1.0, 2.0, 4.0)

    def __post_init__(self) -> None:
        assert 0 <= self.retries <= len(self.cool_downs), "Every retry has a cool-down."


ONE_ATTEMPT = RetryPolicy(retries=0)
BACKGROUND = RetryPolicy(retries=3)


def retry_after(response: httpx2.Response) -> float | None:
    value = response.headers.get("Retry-After")
    if value is None or not value.strip().isdigit():
        return None
    return float(value.strip())


def wait_before_next(response: httpx2.Response | None, cool_down: float) -> float | None:
    """How long to wait before sending again, or None when this outcome is final."""
    if response is None or response.status_code in RETRYABLE_STATUSES:
        return cool_down
    if response.status_code in RATE_LIMITED_STATUSES:
        return retry_after(response)
    return None


def refuse_if_limited(response: httpx2.Response) -> httpx2.Response:
    """The response itself, unless GitHub is still refusing for its rate limit once the policy has run out."""
    if response.status_code in RATE_LIMITED_STATUSES:
        raise RateLimited()
    return response


def jitter() -> float:
    return random.uniform(0, JITTER_SECONDS)


async def github_get(
    send: Send,
    policy: RetryPolicy,
    deadline: float | None,
    sleep: Sleep = asyncio.sleep,
    clock: Clock = time.monotonic,
    spread: Jitter = jitter,
) -> httpx2.Response:
    """Send the request, retrying what can recover under `policy`, and return the last answer or raise the last error."""
    for attempt in range(policy.retries + 1):
        response: httpx2.Response | None = None
        failure: httpx2.TransportError | None = None
        try:
            response = await send()
        except httpx2.TransportError as error:
            failure = error
        last = attempt == policy.retries
        wait = None
        if not last:
            wait = wait_before_next(response, policy.cool_downs[attempt])
        if wait is None:
            if failure is not None:
                raise failure
            assert response is not None, "A request without a transport error has a response."
            return response
        delay = wait + spread()
        if deadline is not None and clock() + delay > deadline:
            raise OutOfTime()
        await sleep(delay)
    raise AssertionError("The last attempt always returns or raises.")
