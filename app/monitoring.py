"""Crash and error reports to Sentry, and the tunnel the page sends its own reports through.

The API reports in this order. `start_api_monitoring` runs once at import with the API's DSN. An unhandled exception
or a 5xx response becomes an event, `scrub_event` removes everything that could name a person or hold their work,
`first_sighting` drops a repeat of the same failure within the hour, and the SDK sends what is left through the
egress proxy. The page's SDK posts its envelopes to `POST /api/monitoring`, which admits at most 30 a minute per
browser, checks that each names the page's own project, and forwards it to Sentry through the same proxy.
"""

from __future__ import annotations

import hashlib
import json
from html import escape
import re
import time
from collections import deque

import httpx
import sentry_sdk
from fastapi import APIRouter, HTTPException, Request, Response
from sentry_sdk.integrations.fastapi import FastApiIntegration
from sentry_sdk.integrations.starlette import StarletteIntegration

from app.config import CONFIG, ConfigurationError, Dsn, Monitoring, parse_dsn
from app.identity import SESSION_COOKIE


router = APIRouter(prefix="/api")
MONITORING_PATH = "/api/monitoring"
KEPT_HEADERS = {"user-agent"}
CHECK_ADDRESS = re.compile(r"/checks/[^/?#]+")
SERVER_ERRORS = set(range(500, 600))
MAX_ENVELOPE_BYTES = 200_000
FORWARD_TIMEOUT_SECONDS = 5
ENVELOPES_PER_MINUTE = 30
WINDOW_SECONDS = 60
REPEAT_SECONDS = 3_600
MAX_REMEMBERED = 1_000
ENVELOPE_CONTENT_TYPE = "application/x-sentry-envelope"


def scrub_url(url: str) -> str:
    """The address without its query or fragment, and with any kept check's id replaced."""
    bare = url.split("#", 1)[0].split("?", 1)[0]
    return CHECK_ADDRESS.sub("/checks/:id", bare)


def scrub_request(request: dict) -> dict:
    kept: dict[str, object] = {}
    method = request.get("method")
    if isinstance(method, str):
        kept["method"] = method
    url = request.get("url")
    if isinstance(url, str):
        kept["url"] = scrub_url(url)
    headers = request.get("headers")
    if isinstance(headers, dict):
        kept["headers"] = {name: value for name, value in headers.items() if name.lower() in KEPT_HEADERS}
    return kept


def scrub_breadcrumb(crumb: dict, hint: object = None) -> dict:
    data = crumb.get("data")
    if isinstance(data, dict):
        for key in ("url", "from", "to"):
            value = data.get(key)
            if isinstance(value, str):
                data[key] = scrub_url(value)
    return crumb


def scrub_frames(event: dict) -> None:
    exception = event.get("exception")
    if not isinstance(exception, dict):
        return
    for value in exception.get("values") or []:
        frames = (value.get("stacktrace") or {}).get("frames") or []
        for frame in frames:
            frame.pop("vars", None)


def scrub_event(event: dict, hint: object = None) -> dict:
    """Keep the failure and its place in the code. Drop people, their requests' contents and every local variable."""
    event.pop("user", None)
    request = event.get("request")
    if isinstance(request, dict):
        event["request"] = scrub_request(request)
    breadcrumbs = event.get("breadcrumbs")
    if isinstance(breadcrumbs, dict):
        breadcrumbs["values"] = [scrub_breadcrumb(crumb) for crumb in breadcrumbs.get("values") or []]
    scrub_frames(event)
    return event


def signature(event: dict) -> str:
    """The failure's type, message and innermost frame, which together name one bug."""
    parts: list[str] = []
    exception = event.get("exception")
    if isinstance(exception, dict):
        for value in exception.get("values") or []:
            frames = (value.get("stacktrace") or {}).get("frames") or [{}]
            innermost = frames[-1]
            parts.append(f"{value.get('type')}:{value.get('value')}:{innermost.get('filename')}:{innermost.get('lineno')}")
    if not parts:
        parts.append(str(event.get("message") or event.get("logentry")))
    return hashlib.sha256("|".join(parts).encode()).hexdigest()


class Repeats:
    """Failures already reported within the hour, so a crash loop spends one event of the month's quota."""

    def __init__(self) -> None:
        self.seen: dict[str, float] = {}

    def first_sighting(self, key: str, now: float) -> bool:
        self.seen = {name: at for name, at in self.seen.items() if now - at < REPEAT_SECONDS}
        if key in self.seen:
            return False
        if len(self.seen) >= MAX_REMEMBERED:
            return False
        self.seen[key] = now
        return True


REPEATS = Repeats()


def before_send(event: dict, hint: object) -> dict | None:
    if not REPEATS.first_sighting(signature(event), time.monotonic()):
        return None
    return scrub_event(event, hint)


def start_api_monitoring(monitoring: Monitoring) -> None:
    sentry_sdk.init(
        dsn=monitoring.api_dsn.raw,
        release=monitoring.release,
        environment=monitoring.environment,
        send_default_pii=False,
        include_local_variables=False,
        max_request_body_size="never",
        traces_sample_rate=None,
        trace_propagation_targets=[],
        before_send=before_send,
        before_breadcrumb=scrub_breadcrumb,
        https_proxy=monitoring.outbound_proxy,
        integrations=[
            StarletteIntegration(failed_request_status_codes=SERVER_ERRORS),
            FastApiIntegration(failed_request_status_codes=SERVER_ERRORS),
        ],
    )


def page_tags(monitoring: Monitoring | None) -> str:
    """The page's DSN, release and environment, which the browser SDK reads at start. Nothing when monitoring is off."""
    if monitoring is None:
        return ""
    dsn = escape(monitoring.web_dsn.raw, quote=True)
    release = escape(monitoring.release, quote=True)
    environment = escape(monitoring.environment, quote=True)
    return (
        f'<meta name="licode-monitoring-dsn" content="{dsn}">\n'
        f'  <meta name="licode-release" content="{release}">\n'
        f'  <meta name="licode-environment" content="{environment}">'
    )


class Admission:
    """At most 30 envelopes a minute from each browser, counted in this process."""

    def __init__(self) -> None:
        self.arrivals: dict[str, deque[float]] = {}

    def admit(self, key: str, now: float) -> bool:
        arrivals = self.arrivals.setdefault(key, deque())
        while arrivals and now - arrivals[0] >= WINDOW_SECONDS:
            arrivals.popleft()
        if len(arrivals) >= ENVELOPES_PER_MINUTE:
            return False
        arrivals.append(now)
        if len(self.arrivals) > MAX_REMEMBERED:
            self.arrivals = {name: times for name, times in self.arrivals.items() if times}
        return True


ADMISSION = Admission()


def browser_key(request: Request) -> str:
    token = request.cookies.get(SESSION_COOKIE) or "no-session"
    return hashlib.sha256(token.encode()).hexdigest()


def envelope_dsn(envelope: bytes) -> Dsn:
    """The DSN an envelope's header names. An envelope without one cannot be checked, so it is refused."""
    header, _, _ = envelope.partition(b"\n")
    try:
        named = json.loads(header).get("dsn")
        if not isinstance(named, str):
            raise ValueError("The envelope header names no DSN.")
        return parse_dsn("envelope", named)
    except (ValueError, AttributeError, ConfigurationError) as invalid:
        raise HTTPException(status_code=400, detail="This report could not be read.") from invalid


def same_project(named: Dsn, expected: Dsn) -> bool:
    return (named.host, named.project_id, named.public_key) == (expected.host, expected.project_id, expected.public_key)


async def read_envelope(request: Request) -> bytes:
    received = bytearray()
    async for chunk in request.stream():
        received.extend(chunk)
        if len(received) > MAX_ENVELOPE_BYTES:
            raise HTTPException(status_code=413, detail="This report is too large.")
    return bytes(received)


async def forward(envelope: bytes, monitoring: Monitoring) -> int:
    async with httpx.AsyncClient(proxy=monitoring.outbound_proxy, timeout=FORWARD_TIMEOUT_SECONDS) as client:
        response = await client.post(
            monitoring.web_dsn.envelope_url,
            content=envelope,
            headers={"Content-Type": ENVELOPE_CONTENT_TYPE},
        )
    return response.status_code


@router.post("/monitoring", include_in_schema=False)
async def tunnel(request: Request) -> Response:
    """Forward the page's own error report to its Sentry project, and nothing addressed anywhere else."""
    monitoring = CONFIG.monitoring
    if monitoring is None:
        raise HTTPException(status_code=404, detail="Not found.")
    if not ADMISSION.admit(browser_key(request), time.monotonic()):
        raise HTTPException(status_code=429, detail="Too many reports from this browser.")
    envelope = await read_envelope(request)
    if not same_project(envelope_dsn(envelope), monitoring.web_dsn):
        raise HTTPException(status_code=403, detail="This report is not addressed to LiCode.")
    try:
        status = await forward(envelope, monitoring)
    except httpx.HTTPError as failure:
        raise HTTPException(status_code=502, detail="Sentry could not be reached.") from failure
    return Response(status_code=status)
