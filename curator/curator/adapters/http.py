"""HTTP that stores every response before anything reads it, and its replay twin that answers from the store alone.

Requests are serial. The live client records each exchange as a `RecordedResponse` whose body is a stored object,
keyed by method, URL and the SHA-256 of the request body, so a replay of the same request returns the same bytes.

Two kinds of answer are keyed apart so they never shadow the last full answer for a URL. A 304 is keyed by the
validator it answered, so the 200 it revalidated stays the latest record for its URL and replay of the same
conditional request returns the 304. A transient refusal (429, a rate-limited 403, a 5xx) is keyed by its own
arrival time: it is journalled and never replayed in place of the answer that preceded it.

External documents are read through `fetch_document`, which follows redirects by hand and refuses any hop off the
host allowlist or to a private, loopback or link-local address."""

from __future__ import annotations

import hashlib
import ipaddress
import socket
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal
from urllib.parse import urljoin, urlsplit

import httpx

from curator.domain.contracts import RecordedResponse
from curator.services.ports import Http, HttpResponse, ReplayMiss, Store


RECORDED_HEADERS = (
    "etag",
    "link",
    "location",
    "retry-after",
    "x-ratelimit-reset",
    "x-ratelimit-remaining",
    "content-type",
)
TIMEOUT_SECONDS = 30.0
TRANSPORT_ATTEMPTS = 3
TRANSPORT_PAUSE_SECONDS = 10.0
NOT_MODIFIED = 304
REDIRECTS = frozenset({301, 302, 303, 307, 308})
DOCUMENT_HOPS = 5
DOCUMENT_TEXT_BYTES = 256 * 1024


def body_sha256(body: bytes | None) -> str | None:
    if body is None:
        return None
    return hashlib.sha256(body).hexdigest()


def header(headers: Mapping[str, str], name: str) -> str | None:
    """A header's value regardless of the case its sender used."""
    wanted = name.lower()
    for key, value in headers.items():
        if key.lower() == wanted:
            return value
    return None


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


def conditional_key(validator: str) -> str:
    """The request key of a conditional GET: the hash of the validator it carried."""
    return hashlib.sha256(f"if-none-match:{validator}".encode()).hexdigest()


def is_transient(status: int, headers: Mapping[str, str]) -> bool:
    if status == 429 or status >= 500:
        return True
    if status != 403:
        return False
    return header(headers, "retry-after") is not None or header(headers, "x-ratelimit-remaining") == "0"


def exchange_key(status: int, body: bytes | None, sent: Mapping[str, str], received: Mapping[str, str], at: datetime) -> str | None:
    validator = header(sent, "if-none-match")
    if status == NOT_MODIFIED and validator is not None:
        return conditional_key(validator)
    if is_transient(status, received):
        return hashlib.sha256(f"transient:{status}:{at.isoformat()}".encode()).hexdigest()
    return body_sha256(body)


def record_exchange(
    store: Store,
    method: str,
    url: str,
    body: bytes | None,
    sent: Mapping[str, str],
    status: int,
    received: Mapping[str, str],
    content: bytes,
    at: datetime,
) -> HttpResponse:
    """Store one exchange's bytes and journal it, then hand back what a caller may read."""
    sha256 = store.put_object(content)
    recorded = RecordedResponse(
        method=recorded_method(method),
        url=url,
        request_sha256=exchange_key(status, body, sent, received, at),
        status=status,
        etag=header(received, "etag"),
        link=header(received, "link"),
        retry_after=header(received, "retry-after"),
        rate_reset=header(received, "x-ratelimit-reset"),
        object_sha256=sha256,
        fetched_at=at,
    )
    store.record_response(recorded)
    kept: dict[str, str] = {}
    for name in RECORDED_HEADERS:
        value = header(received, name)
        if value is not None:
            kept[name] = value
    return HttpResponse(status=status, headers=kept, body=content, recorded=recorded)


@dataclass
class LiveHttp:
    """One serial client. Credentials are passed per request by the adapter that owns them. A request whose connection
    drops or times out is sent again after `pause`, up to `TRANSPORT_ATTEMPTS` times. Every request the curator sends
    reads, so sending one again changes nothing."""

    store: Store
    client: httpx.Client
    clock: Callable[[], datetime]
    pause: Callable[[float], None]

    def answered(self, method: str, url: str, body: bytes | None, headers: dict[str, str]) -> httpx.Response:
        for attempt in range(1, TRANSPORT_ATTEMPTS + 1):
            try:
                return self.client.request(method, url, content=body, headers=headers, timeout=TIMEOUT_SECONDS)
            except httpx.TransportError:
                if attempt == TRANSPORT_ATTEMPTS:
                    raise
                self.pause(TRANSPORT_PAUSE_SECONDS)
        raise AssertionError("the last attempt either returns or raises")

    def exchange(self, method: str, url: str, body: bytes | None, headers: dict[str, str]) -> HttpResponse:
        response = self.answered(method, url, body, headers)
        received = {name: value for name, value in response.headers.items()}
        return record_exchange(self.store, method, url, body, headers, response.status_code, received, response.content, self.clock())

    def get(self, url: str, headers: dict[str, str]) -> HttpResponse:
        return self.exchange("GET", url, None, headers)

    def post(self, url: str, body: bytes, headers: dict[str, str]) -> HttpResponse:
        return self.exchange("POST", url, body, headers)


@dataclass
class ReplayHttp:
    """Answers each request from the store's recorded exchanges and refuses one it never saw. A conditional GET is
    answered by the 304 recorded for its validator, or else by the full answer recorded for its URL."""

    store: Store

    def lookup(self, method: str, url: str, body: bytes | None, headers: Mapping[str, str]) -> RecordedResponse | None:
        validator = header(headers, "if-none-match")
        if validator is not None:
            revalidated = self.store.response(method, url, conditional_key(validator))
            if revalidated is not None:
                return revalidated
        return self.store.response(method, url, body_sha256(body))

    def answer(self, method: str, url: str, body: bytes | None, headers: Mapping[str, str]) -> HttpResponse:
        recorded = self.lookup(method, url, body, headers)
        if recorded is None:
            raise ReplayMiss(f"no recorded response for {method} {url}")
        return HttpResponse(
            status=recorded.status,
            headers=recorded_headers(recorded),
            body=self.store.get_object(recorded.object_sha256),
            recorded=recorded,
        )

    def get(self, url: str, headers: dict[str, str]) -> HttpResponse:
        return self.answer("GET", url, None, headers)

    def post(self, url: str, body: bytes, headers: dict[str, str]) -> HttpResponse:
        return self.answer("POST", url, body, headers)


def utc_now() -> datetime:
    return datetime.now(UTC)


DocumentStatus = Literal["fetched", "host_refused", "address_refused", "not_found", "unsupported", "too_many_redirects"]


@dataclass(frozen=True)
class DocumentAnswer:
    """An external document as read, or why it was refused. `text` holds at most 256 KB, and `complete` is false
    when the body was longer."""

    status: DocumentStatus
    url: str
    hops: tuple[str, ...]
    text: str | None
    complete: bool
    response: HttpResponse | None
    detail: str


def resolve_host(host: str) -> tuple[str, ...]:
    """Every address the system resolver gives for a host."""
    try:
        found = socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)
    except socket.gaierror:
        return ()
    return tuple(sorted({str(entry[4][0]) for entry in found}))


def address_refused(address: str) -> bool:
    parsed = ipaddress.ip_address(address)
    return (
        parsed.is_private
        or parsed.is_loopback
        or parsed.is_link_local
        or parsed.is_reserved
        or parsed.is_multicast
        or parsed.is_unspecified
    )


def hop_refusal(url: str, hosts: tuple[str, ...], resolve: Callable[[str], tuple[str, ...]]) -> tuple[DocumentStatus, str] | None:
    """Why one hop may not be requested, or None when it may."""
    parts = urlsplit(url)
    host = parts.hostname
    if parts.scheme != "https" or host is None or host not in hosts:
        return "host_refused", f"{url} is not an https address on a host the policy allows"
    addresses = resolve(host)
    if not addresses:
        return "address_refused", f"{host} resolves to no address"
    for address in addresses:
        if address_refused(address):
            return "address_refused", f"{host} resolves to {address}, a private, loopback or link-local address"
    return None


def unread(status: DocumentStatus, url: str, hops: tuple[str, ...], response: HttpResponse | None, detail: str) -> DocumentAnswer:
    return DocumentAnswer(status=status, url=url, hops=hops, text=None, complete=False, response=response, detail=detail)


def document_text(response: HttpResponse, url: str, hops: tuple[str, ...]) -> DocumentAnswer:
    kind = header(response.headers, "content-type")
    if kind is not None and not kind.lower().startswith("text/"):
        return unread("unsupported", url, hops, response, f"{url} is {kind}, not text")
    return DocumentAnswer(
        status="fetched",
        url=url,
        hops=hops,
        text=response.body[:DOCUMENT_TEXT_BYTES].decode("utf-8", errors="replace"),
        complete=len(response.body) <= DOCUMENT_TEXT_BYTES,
        response=response,
        detail="",
    )


def fetch_document(
    http: Http,
    url: str,
    hosts: tuple[str, ...],
    resolve: Callable[[str], tuple[str, ...]],
    charge: Callable[[int], None],
) -> DocumentAnswer:
    """Read one document from an allowed host, following at most five redirects by hand and checking every hop
    before it is requested. No credential is sent. `charge` receives the size of every answer."""
    current = url
    hops: list[str] = []
    for _ in range(DOCUMENT_HOPS + 1):
        refusal = hop_refusal(current, hosts, resolve)
        if refusal is not None:
            return unread(refusal[0], current, tuple(hops), None, refusal[1])
        hops.append(current)
        response = http.get(current, {"Accept": "text/html, text/plain"})
        charge(len(response.body))
        if response.status in REDIRECTS:
            location = header(response.headers, "location")
            if location is None:
                return unread("unsupported", current, tuple(hops), response, f"{current} redirected with no location")
            current = urljoin(current, location)
            continue
        if response.status in (404, 410):
            return unread("not_found", current, tuple(hops), response, f"{current} answered {response.status}")
        if response.status != 200:
            return unread("unsupported", current, tuple(hops), response, f"{current} answered {response.status}")
        return document_text(response, current, tuple(hops))
    return unread("too_many_redirects", current, tuple(hops), None, f"{url} redirected more than {DOCUMENT_HOPS} times")
