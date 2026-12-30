"""Grafana with the real image: who gets in, and whether the panels answer once they do.

These need the `dashboards` profile, so a plain run leaves them out:

    docker compose --profile dashboards -f compose.yaml -f compose.test.yaml up --detach --no-build --wait grafana
    docker compose -f compose.yaml -f compose.test.yaml exec -T app python -m pytest -m dashboards
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from tests.support.browser import PROVIDER_INTERNAL_BASE, PROVIDER_PUBLIC_BASE


pytestmark = pytest.mark.dashboards

GRAFANA = "http://grafana:3000"
CALLBACK = "http://localhost:3003/login/google"
DASHBOARDS = Path(__file__).parent.parent / "deploy" / "grafana" / "dashboards"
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


@pytest.fixture(scope="module")
def owner() -> httpx.Client:
    return sign_in("alice")


def test_the_owner_signs_in_with_google_as_an_admin(owner):
    account = owner.get("/api/user")
    assert account.status_code == 200, account.text
    assert account.json()["email"] == "alice@example.test"
    assert [(user["email"], user["role"]) for user in owner.get("/api/org/users").json()] == [("alice@example.test", "Admin")]


def test_another_google_account_is_refused_and_leaves_no_user(owner):
    assert sign_in("bob").get("/api/user").status_code == 401
    assert [user["email"] for user in owner.get("/api/org/users").json()] == ["alice@example.test"]


def test_there_is_no_way_in_without_google():
    assert visitor().get("/api/search").status_code == 401
    assert visitor().get("/api/user", auth=("admin", "admin")).status_code == 401
    assert visitor().post("/login", json={"user": "admin", "password": "admin"}).status_code != 200


def test_every_panel_answers_through_the_data_source(owner):
    connected = owner.get("/api/datasources/uid/codecourt/health")
    assert connected.status_code == 200, connected.text
    now = int(time.time() * 1000)
    panels = [panel for path in sorted(DASHBOARDS.glob("*.json")) for panel in json.loads(path.read_text())["panels"]]
    assert panels
    for panel in panels:
        reply = owner.post("/api/ds/query", json={"from": str(now - QUARTER), "to": str(now), "queries": panel["targets"]})
        assert reply.status_code == 200, f"{panel['title']}: {reply.text}"
        assert "error" not in reply.json()["results"]["A"], panel["title"]
