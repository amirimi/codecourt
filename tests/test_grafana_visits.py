"""Grafana and Umami count the same visits, with Umami's real image and its real tables."""

from __future__ import annotations

import time

import httpx
import psycopg
import pytest

from tests.support.browser import database_url
from tests.support.dashboards import panels
from tests.support.grafana import ask, sign_in


pytestmark = pytest.mark.dashboards

UMAMI = "http://umami:3000"
MAC = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0.0.0 Safari/537.36"
WINDOWS = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:146.0) Gecko/20100101 Firefox/146.0"
LINUX = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0.0.0 Safari/537.36"


@pytest.fixture(scope="module")
def umami() -> httpx.Client:
    client = httpx.Client(base_url=UMAMI, timeout=30)
    login = client.post("/api/auth/login", json={"username": "admin", "password": "umami"})
    assert login.status_code == 200, login.text
    client.headers["authorization"] = f"Bearer {login.json()['token']}"
    return client


@pytest.fixture(scope="module")
def website(umami) -> str:
    created = umami.post("/api/websites", json={"name": "CodeCourt", "domain": "codecourt.org"})
    assert created.status_code == 200, created.text
    return created.json()["id"]


@pytest.fixture(scope="module")
def visits(umami, website) -> None:
    def send(agent: str, screen: str, url: str, name: str | None) -> None:
        payload = {"website": website, "hostname": "codecourt.org", "screen": screen, "language": "en", "title": "CodeCourt", "url": url, "referrer": ""}
        if name is not None:
            payload["name"] = name
        sent = httpx.post(f"{UMAMI}/e", json={"type": "event", "payload": payload}, headers={"user-agent": agent})
        assert sent.status_code == 200, sent.text

    send(MAC, "1512x982", "/", None)
    send(MAC, "1512x982", "/cases/a", None)
    send(MAC, "1512x982", "/cases/a", "answer")
    send(WINDOWS, "1920x1080", "/", None)
    send(LINUX, "2560x1440", "/", None)
    send(LINUX, "2560x1440", "/settings", None)


@pytest.fixture(scope="module")
def owner() -> httpx.Client:
    return sign_in("alice")


def single(owner: httpx.Client, title: str) -> object:
    (panel,) = [panel for panel in panels() if panel.title == title]
    return ask(owner, panel)[0][0]


def test_grafana_and_umami_count_the_same_visits(umami, website, visits, owner):
    now = int(time.time() * 1000)
    reply = umami.get(f"/api/websites/{website}/stats", params={"startAt": now - 24 * 3600 * 1000, "endAt": now + 60_000})
    assert reply.status_code == 200, reply.text
    stats = reply.json()
    counted = {"visitors": single(owner, "Visitors"), "visits": single(owner, "Visits"), "pageviews": single(owner, "Page views")}
    assert counted == {name: stats[name] for name in counted}
    assert counted == {"visitors": 3, "visits": 3, "pageviews": 5}
    assert single(owner, "Visitors who engaged") == 2


def test_an_excluded_device_leaves_the_dashboards_at_once(visits, owner):
    with psycopg.connect(database_url()) as connection:
        connection.execute("INSERT INTO reporting.excluded_devices VALUES ('Linux', '2560x1440')")
    try:
        assert single(owner, "Visitors") == 2
        assert single(owner, "Page views") == 3
    finally:
        with psycopg.connect(database_url()) as connection:
            connection.execute("DELETE FROM reporting.excluded_devices")


def test_the_umami_reader_sees_only_the_columns_the_views_use():
    with psycopg.connect(database_url()) as connection:
        connection.execute("CREATE FOREIGN TABLE reporting.probe (city text) SERVER umami OPTIONS (schema_name 'public', table_name 'session')")
        with pytest.raises(psycopg.Error, match="permission denied"):
            connection.execute("SELECT city FROM reporting.probe")
        connection.rollback()
