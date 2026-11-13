"""HTTP that stores every response before anything reads it, and its replay twin that answers from the store alone.

Requests are serial. The live client records each exchange as a `RecordedResponse` whose body is a stored object,
keyed by method, URL and the SHA-256 of the request body, so a replay of the same request returns the same bytes."""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal

import httpx

from curator.domain.contracts import RecordedResponse
from curator.services.ports import HttpResponse, ReplayMiss, Store


RECORDED_HEADERS = ("etag", "link", "retry-after", "x-ratelimit-reset", "x-ratelimit-remaining", "content-type")
TIMEOUT_SECONDS = 30.0


def body_sha256(body: bytes | None) -> str | None:
    if body is None:
        return None
    return hashlib.sha256(body).hexdigest()


def recorded_headers(recorded: RecordedResponse) -> dict[str, str]:
    headers: dict[str, str] = {}
    if recorded.etag is not None:
        headers["etag"] = recorded.etag
    if recorded.link is not None:
        headers["link"] = recorded.link
    if recorded.retry_after is not None:
        headers["retry-after"] = recorded.retry_after
    if recorded.rate_reset is not None:
        headers["x-ratelimit-reset"] = recorded.rate_reset
    return headers


def recorded_method(method: str) -> Literal["GET", "POST"]:
    match method:
        case "GET":
            return "GET"
        case "POST":
            return "POST"
        case _:
            raise ValueError(f"the curator sends only GET and POST, not {method}")


@dataclass
class LiveHttp:
    """One serial client. Credentials are passed per request by the adapter that owns them."""

    store: Store
    client: httpx.Client
    clock: Callable[[], datetime]

    def exchange(self, method: str, url: str, body: bytes | None, headers: dict[str, str]) -> HttpResponse:
        response = self.client.request(method, url, content=body, headers=headers, timeout=TIMEOUT_SECONDS)
        sha256 = self.store.put_object(response.content)
        recorded = RecordedResponse(
            method=recorded_method(method),
            url=url,
            request_sha256=body_sha256(body),
            status=response.status_code,
            etag=response.headers.get("etag"),
            link=response.headers.get("link"),
            retry_after=response.headers.get("retry-after"),
            rate_reset=response.headers.get("x-ratelimit-reset"),
            object_sha256=sha256,
            fetched_at=self.clock(),
        )
        self.store.record_response(recorded)
        kept = {name: response.headers[name] for name in RECORDED_HEADERS if name in response.headers}
        return HttpResponse(status=response.status_code, headers=kept, body=response.content, recorded=recorded)

    def get(self, url: str, headers: dict[str, str]) -> HttpResponse:
        return self.exchange("GET", url, None, headers)

    def post(self, url: str, body: bytes, headers: dict[str, str]) -> HttpResponse:
        return self.exchange("POST", url, body, headers)


@dataclass
class ReplayHttp:
    """Answers each request from the store's recorded exchanges and refuses one it never saw."""

    store: Store

    def answer(self, method: str, url: str, body: bytes | None) -> HttpResponse:
        recorded = self.store.response(method, url, body_sha256(body))
        if recorded is None:
            raise ReplayMiss(f"no recorded response for {method} {url}")
        return HttpResponse(
            status=recorded.status,
            headers=recorded_headers(recorded),
            body=self.store.get_object(recorded.object_sha256),
            recorded=recorded,
        )

    def get(self, url: str, headers: dict[str, str]) -> HttpResponse:
        return self.answer("GET", url, None)

    def post(self, url: str, body: bytes, headers: dict[str, str]) -> HttpResponse:
        return self.answer("POST", url, body)


def utc_now() -> datetime:
    return datetime.now(UTC)
