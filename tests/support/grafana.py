"""A visitor to Grafana, and the walk through the controlled sign-in provider that lets the owner in."""

from __future__ import annotations

import re
import time
from urllib.parse import parse_qs, urlsplit

import httpx

from tests.support.browser import PROVIDER_INTERNAL_BASE, PROVIDER_PUBLIC_BASE
from tests.support.dashboards import Panel


GRAFANA = "http://grafana:3000"
CALLBACK = "http://localhost:3003/login/google"
HIDDEN = re.compile(r'type="hidden" name="([a-z_]+)" value="([^"]*)"')
QUARTER = 90 * 24 * 3600 * 1000


def visitor() -> httpx.Client:
    return httpx.Client(base_url=GRAFANA, timeout=30)


def sign_in(person: str) -> httpx.Client:
    """Open Grafana, follow it to the provider, choose this person and return to Grafana with the code."""
    client = visitor()
    first = client.get("/login")
    assert first.is_redirect and urlsplit(first.headers["location"]).path == "/login/google", first.text[:200]
    leaving = client.get("/login/google")
    address = leaving.headers["location"]
    assert address.startswith(f"{PROVIDER_PUBLIC_BASE}/authorize")
    assert parse_qs(urlsplit(address).query)["redirect_uri"] == [CALLBACK]
    page = httpx.get(address.replace(PROVIDER_PUBLIC_BASE, PROVIDER_INTERNAL_BASE, 1))
    assert page.status_code == 200, page.text
    chosen = httpx.post(f"{PROVIDER_INTERNAL_BASE}/authorize/decide", data={**dict(HIDDEN.findall(page.text)), "person": person})
    returning = urlsplit(chosen.headers["location"])
    client.get(f"/login/google?{returning.query}")
    return client


def ask(client: httpx.Client, panel: Panel) -> list[list]:
    """The panel's columns, as Grafana's own query endpoint returns them for the last 90 days."""
    now = int(time.time() * 1000)
    query = {**panel.target, "rawSql": panel.query}
    reply = client.post("/api/ds/query", json={"from": str(now - QUARTER), "to": str(now), "queries": [query]})
    assert reply.status_code == 200, f"{panel.title}: {reply.text}"
    answer = reply.json()["results"]["A"]
    assert "error" not in answer, f"{panel.title}: {answer}"
    return [column for frame in answer["frames"] for column in frame["data"]["values"]]
