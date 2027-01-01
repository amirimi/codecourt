"""GitHub's REST API over the Http port: serial requests with the token passed in, ETag revalidation against the store,
collections paged by `Link: rel="next"` exactly as the server gives it, and rate limits obeyed.

A request answered 403 or 429 with `Retry-After` or an exhausted rate limit stores its next attempt time per rate
resource (core, search, graphql). A later request on that resource waits when the time is within `max_wait`, and
otherwise returns `retry_at` without being sent. Every request, retries included, is admitted by the episode's meter
before it is sent and charged before its answer is read. A meter that refuses raises `BudgetExhausted`."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from email.utils import parsedate_to_datetime
from typing import Literal
from urllib.parse import urlencode, urlsplit

from pydantic import JsonValue, ValidationError

from curator.adapters.github_payloads import ApiSearchPage
from curator.adapters.http import NOT_MODIFIED, REDIRECTS, header
from curator.domain.budget import BudgetExhausted, Meter
from curator.domain.contracts import RecordedResponse
from curator.services.ports import Http, HttpResponse, Store


API = "https://api.github.com"
GRAPHQL = f"{API}/graphql"
API_VERSION = "2022-11-28"
PAGE_SIZE = 100
COMMIT_CAP = 250
FILE_CAP = 3000
SEARCH_CAP = 1000
UNCAPPED = 100_000
ATTEMPTS = 3
REDIRECT_HOPS = 3
DEFAULT_RETRY = timedelta(seconds=60)
NEXT = re.compile(r'<([^>]+)>;\s*rel="next"')

RestStatus = Literal["ok", "not_found", "forbidden", "unsupported", "retry_at"]
Resource = Literal["core", "search", "graphql"]


@dataclass(frozen=True)
class Item:
    """One JSON value as GitHub sent it, with the stored object of the response that held it."""

    value: JsonValue
    object_sha256: str


@dataclass(frozen=True)
class Fetched:
    status: RestStatus
    item: Item | None
    retry_at: datetime | None
    detail: str


@dataclass(frozen=True)
class Collected:
    status: RestStatus
    items: tuple[Item, ...]
    complete: bool
    retry_at: datetime | None
    detail: str
    refusal: RecordedResponse | None = None


@dataclass(frozen=True)
class Sent:
    """One request after its retries: the answer and the validator it carried, or the time a retry is next allowed.
    `refusal` is the last answer when every attempt ended in an error of GitHub's own, so a smaller request may do."""

    response: HttpResponse | None
    prior: RecordedResponse | None
    retry_at: datetime | None
    refusal: RecordedResponse | None = None


@dataclass(frozen=True)
class Page:
    status: RestStatus
    item: Item | None
    link: str | None
    retry_at: datetime | None
    detail: str
    refusal: RecordedResponse | None = None


def resource_of(url: str) -> Resource:
    path = urlsplit(url).path
    if path.startswith("/search/"):
        return "search"
    if path == "/graphql":
        return "graphql"
    return "core"


def retry_after(value: str, now: datetime) -> datetime | None:
    if value.strip().isdigit():
        return now + timedelta(seconds=int(value.strip()))
    try:
        return parsedate_to_datetime(value).astimezone(UTC)
    except (TypeError, ValueError):
        return None


def retry_time(response: HttpResponse, now: datetime) -> datetime | None:
    """When GitHub allows the next attempt after this answer, or None when it sets no wait."""
    waited = header(response.headers, "retry-after")
    if waited is not None:
        parsed = retry_after(waited, now)
        if parsed is not None:
            return parsed
    reset = header(response.headers, "x-ratelimit-reset")
    if header(response.headers, "x-ratelimit-remaining") == "0" and reset is not None and reset.isdigit():
        return max(datetime.fromtimestamp(int(reset), UTC), now)
    if response.status == 429 or response.status >= 500:
        return now + DEFAULT_RETRY
    return None


def classify(status: int) -> RestStatus:
    if 200 <= status < 300 or status == NOT_MODIFIED:
        return "ok"
    if status in (404, 410):
        return "not_found"
    if status in (403, 451):
        return "forbidden"
    return "unsupported"


def next_link(link: str | None) -> str | None:
    if link is None:
        return None
    found = NEXT.search(link)
    if found is None:
        return None
    return found.group(1)


def paged_url(url: str, size: int) -> str:
    separator = "?"
    if "?" in url:
        separator = "&"
    return f"{url}{separator}per_page={size}"


def dated_query(base: str, qualifier: str, since: date, until: date) -> str:
    return f"{base} {qualifier}:{since.isoformat()}..{until.isoformat()}"


def search_url(query: str) -> str:
    return f"{API}/search/issues?{urlencode({'q': query, 'per_page': PAGE_SIZE})}"


def decode(body: bytes) -> JsonValue:
    parsed: JsonValue = json.loads(body)
    return parsed


@dataclass
class GitHubRest:
    http: Http
    store: Store
    token: str
    clock: Callable[[], datetime]
    wait: Callable[[datetime], None]
    max_wait: timedelta
    not_before: dict[Resource, datetime] = field(default_factory=dict)

    def headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token}", "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": API_VERSION}

    def validator(self, url: str) -> RecordedResponse | None:
        """The latest recorded 200 for a URL, when it carries an ETag."""
        prior = self.store.response("GET", url, None)
        if prior is None or prior.status != 200 or prior.etag is None:
            return None
        return prior

    def admit(self, meter: Meter) -> None:
        """Refuse a request the meter could not pay for before it is sent."""
        if meter.requests + 1 > meter.limits.http_requests:
            raise BudgetExhausted(f"the episode reached {meter.limits.http_requests} HTTP requests")

    def charge(self, meter: Meter, size: int) -> None:
        meter.charge_request(size)

    def gate(self, resource: Resource) -> datetime | None:
        """Wait out a stored retry time within `max_wait`, or return it when it lies further ahead."""
        until = self.not_before.get(resource)
        if until is None:
            return None
        now = self.clock()
        if until <= now:
            del self.not_before[resource]
            return None
        if until - now <= self.max_wait:
            self.wait(until)
            del self.not_before[resource]
            return None
        return until

    def note_limits(self, resource: Resource, response: HttpResponse) -> None:
        reset = header(response.headers, "x-ratelimit-reset")
        if header(response.headers, "x-ratelimit-remaining") == "0" and reset is not None and reset.isdigit():
            self.not_before[resource] = datetime.fromtimestamp(int(reset), UTC)

    def send(self, method: Literal["GET", "POST"], url: str, body: bytes | None, meter: Meter) -> Sent:
        resource = resource_of(url)
        statuses: list[int] = []
        for _ in range(ATTEMPTS):
            blocked = self.gate(resource)
            if blocked is not None:
                return Sent(response=None, prior=None, retry_at=blocked)
            headers = self.headers()
            prior = None
            if method == "GET":
                prior = self.validator(url)
            if prior is not None and prior.etag is not None:
                headers["If-None-Match"] = prior.etag
            self.admit(meter)
            if body is None:
                response = self.http.get(url, headers)
            else:
                response = self.http.post(url, body, headers)
            self.charge(meter, len(response.body))
            self.note_limits(resource, response)
            if response.status not in (403, 429) and response.status < 500:
                return Sent(response=response, prior=prior, retry_at=None)
            statuses.append(response.status)
            later = retry_time(response, response.recorded.fetched_at)
            if later is None:
                return Sent(response=response, prior=prior, retry_at=None)
            self.not_before[resource] = later
        refusal = None
        if min(statuses) >= 500:
            refusal = response.recorded
        return Sent(response=None, prior=None, retry_at=self.not_before.get(resource), refusal=refusal)

    def settle(self, refusal: RecordedResponse) -> None:
        """Keep a refusal as its request's answer, so a replay is refused where the live read was."""
        if refusal.request_sha256 is not None:
            self.store.record_response(refusal.model_copy(update={"request_sha256": None}))

    def page(self, url: str, meter: Meter) -> Page:
        """One page, following GitHub's own redirects for a renamed or moved repository within the API host."""
        current = url
        for _ in range(REDIRECT_HOPS + 1):
            sent = self.send("GET", current, None, meter)
            response = sent.response
            if response is None:
                return Page(status="retry_at", item=None, link=None, retry_at=sent.retry_at, detail=f"{current} may be retried at {sent.retry_at}", refusal=sent.refusal)
            if response.status not in REDIRECTS:
                return self.answered(current, response, sent.prior)
            location = header(response.headers, "location")
            if location is None or not location.startswith(f"{API}/"):
                return Page(status="unsupported", item=None, link=None, retry_at=None, detail=f"{current} redirected off the API to {location}")
            current = location
        return Page(status="unsupported", item=None, link=None, retry_at=None, detail=f"{url} redirected more than {REDIRECT_HOPS} times")

    def answered(self, url: str, response: HttpResponse, prior: RecordedResponse | None) -> Page:
        status = classify(response.status)
        if status != "ok":
            return Page(status=status, item=None, link=None, retry_at=None, detail=f"{url} answered {response.status}")
        if response.status == NOT_MODIFIED and prior is not None:
            body = self.store.get_object(prior.object_sha256)
            return Page(status="ok", item=Item(value=decode(body), object_sha256=prior.object_sha256), link=prior.link, retry_at=None, detail="")
        item = Item(value=decode(response.body), object_sha256=response.recorded.object_sha256)
        return Page(status="ok", item=item, link=header(response.headers, "link"), retry_at=None, detail="")

    def get(self, url: str, meter: Meter) -> Fetched:
        found = self.page(url, meter)
        return Fetched(status=found.status, item=found.item, retry_at=found.retry_at, detail=found.detail)

    def collection(self, url: str, cap: int, meter: Meter, size: int = PAGE_SIZE) -> Collected:
        """Every item of a collection, paged to its end, or the first `cap` items marked partial."""
        items: list[Item] = []
        next_url: str | None = paged_url(url, size)
        while next_url is not None:
            found = self.page(next_url, meter)
            if found.status != "ok" or found.item is None:
                return Collected(status=found.status, items=tuple(items), complete=False, retry_at=found.retry_at, detail=found.detail, refusal=found.refusal)
            values = found.item.value
            if not isinstance(values, list):
                return Collected(status="unsupported", items=tuple(items), complete=False, retry_at=None, detail=f"{next_url} is not a list")
            items.extend(Item(value=value, object_sha256=found.item.object_sha256) for value in values)
            if len(items) >= cap:
                return Collected(status="ok", items=tuple(items[:cap]), complete=False, retry_at=None, detail=f"{url} reached its cap of {cap}")
            next_url = next_link(found.link)
        return Collected(status="ok", items=tuple(items), complete=True, retry_at=None, detail="")

    def post(self, url: str, body: bytes, meter: Meter) -> Fetched:
        sent = self.send("POST", url, body, meter)
        response = sent.response
        if response is None:
            return Fetched(status="retry_at", item=None, retry_at=sent.retry_at, detail=f"{url} may be retried at {sent.retry_at}")
        status = classify(response.status)
        if status != "ok":
            return Fetched(status=status, item=None, retry_at=None, detail=f"{url} answered {response.status}")
        return Fetched(status="ok", item=Item(value=decode(response.body), object_sha256=response.recorded.object_sha256), retry_at=None, detail="")

    def search_pages(self, query: str, splittable: bool, meter: Meter) -> tuple[Collected, int, bool]:
        """One search query paged to its end: its items, the total GitHub reports, and whether it said incomplete.
        A splittable query stops at its first page when that page shows it must be split."""
        items: list[Item] = []
        total = 0
        incomplete = False
        next_url: str | None = search_url(query)
        while next_url is not None:
            found = self.page(next_url, meter)
            if found.status != "ok" or found.item is None:
                return Collected(status=found.status, items=tuple(items), complete=False, retry_at=found.retry_at, detail=found.detail), total, incomplete
            try:
                parsed = ApiSearchPage.model_validate(found.item.value)
            except ValidationError as invalid:
                return Collected(status="unsupported", items=tuple(items), complete=False, retry_at=None, detail=str(invalid)), total, incomplete
            total = parsed.total_count
            incomplete = incomplete or parsed.incomplete_results
            if splittable and self.must_split(total, incomplete):
                return Collected(status="ok", items=(), complete=False, retry_at=None, detail=""), total, incomplete
            items.extend(Item(value=value, object_sha256=found.item.object_sha256) for value in parsed.items)
            next_url = next_link(found.link)
        complete = not self.must_split(total, incomplete) and len(items) >= total
        return Collected(status="ok", items=tuple(items), complete=complete, retry_at=None, detail=""), total, incomplete

    def must_split(self, total: int, incomplete: bool) -> bool:
        return incomplete or total >= SEARCH_CAP

    def search_dated(self, base: str, qualifier: str, since: date, until: date, meter: Meter) -> Collected:
        """Every result of a search over a date qualifier such as `merged` or `closed`, halving the date range while
        GitHub reports incomplete results or 1,000 or more. A single day that still overflows is returned partial."""
        found, total, incomplete = self.search_pages(dated_query(base, qualifier, since, until), since < until, meter)
        if found.status != "ok" or since >= until or not self.must_split(total, incomplete):
            return found
        middle = since + (until - since) // 2
        earlier = self.search_dated(base, qualifier, since, middle, meter)
        if earlier.status != "ok":
            return earlier
        later = self.search_dated(base, qualifier, middle + timedelta(days=1), until, meter)
        if later.status != "ok":
            return Collected(status=later.status, items=earlier.items, complete=False, retry_at=later.retry_at, detail=later.detail)
        return Collected(status="ok", items=(*earlier.items, *later.items), complete=earlier.complete and later.complete, retry_at=None, detail="")
