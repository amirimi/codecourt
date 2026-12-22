"""Monitoring: what an event keeps and loses, repeat and rate limits, configuration, and the page's tunnel."""

import dataclasses
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import monitoring
from app.config import ConfigurationError, load_config, parse_dsn
from tests.support.browser import Browser


API_DSN = "https://apikey@o1.ingest.de.sentry.io/11"
WEB_DSN = "https://webkey@o1.ingest.de.sentry.io/22"


def configured() -> monitoring.Monitoring:
    found = load_config({"CODECOURT_API_DSN": API_DSN, "CODECOURT_WEB_DSN": WEB_DSN, "CODECOURT_RELEASE": "abc123"}).monitoring
    assert found is not None
    return found


def test_an_event_keeps_the_failure_and_loses_people_and_what_they_sent():
    event = {
        "user": {"id": "owner-1", "email": "a@example.test", "ip_address": "203.0.113.9"},
        "request": {
            "method": "POST",
            "url": "https://codecourt.example/api/cases/x/attempts?stack=1#top",
            "query_string": "stack=1",
            "cookies": {"codecourt_session": "secret"},
            "data": {"reason": "my private reasoning", "note": "my private report note"},
            "headers": {"Cookie": "codecourt_session=secret", "X-CSRF-Token": "t", "User-Agent": "Browser/1"},
        },
        "exception": {
            "values": [
                {"type": "KeyError", "value": "'x'", "stacktrace": {"frames": [{"filename": "app/main.py", "vars": {"reason": "private"}}]}}
            ]
        },
        "breadcrumbs": {"values": [{"category": "httpx", "data": {"url": "https://api.github.com/user?access_token=gho_x"}}]},
    }

    scrubbed = monitoring.scrub_event(event)

    assert "user" not in scrubbed
    assert scrubbed["request"] == {
        "method": "POST",
        "url": "https://codecourt.example/api/cases/x/attempts",
        "headers": {"User-Agent": "Browser/1"},
    }
    assert "vars" not in scrubbed["exception"]["values"][0]["stacktrace"]["frames"][0]
    assert scrubbed["breadcrumbs"]["values"][0]["data"]["url"] == "https://api.github.com/user"
    text = json.dumps(scrubbed)
    for secret in ("secret", "private", "owner-1", "a@example.test", "203.0.113.9", "gho_x"):
        assert secret not in text


def test_an_address_loses_its_query_and_fragment():
    assert monitoring.scrub_url("https://codecourt.example/cases/a?x=1#y") == "https://codecourt.example/cases/a"
    assert monitoring.scrub_breadcrumb({"data": {"from": "/cases/a?signin=1", "to": "/history#top"}})["data"] == {
        "from": "/cases/a",
        "to": "/history",
    }


def test_a_failure_is_reported_once_an_hour():
    repeats = monitoring.Repeats()
    event = {"exception": {"values": [{"type": "KeyError", "value": "x", "stacktrace": {"frames": [{"filename": "a.py", "lineno": 3}]}}]}}
    other = {"exception": {"values": [{"type": "KeyError", "value": "x", "stacktrace": {"frames": [{"filename": "a.py", "lineno": 4}]}}]}}
    key = monitoring.signature(event)
    assert repeats.first_sighting(key, 0)
    assert not repeats.first_sighting(key, 10)
    assert repeats.first_sighting(monitoring.signature(other), 10)
    assert repeats.first_sighting(key, monitoring.REPEAT_SECONDS + 1)


def test_a_browser_sends_at_most_thirty_reports_a_minute():
    admission = monitoring.Admission()
    assert all(admission.admit("browser", 0) for _ in range(monitoring.ENVELOPES_PER_MINUTE))
    assert not admission.admit("browser", 1)
    assert admission.admit("another", 1)
    assert admission.admit("browser", monitoring.WINDOW_SECONDS + 1)


def test_monitoring_needs_both_projects_and_well_formed_dsns():
    assert load_config({}).monitoring is None
    assert configured().release == "abc123"
    assert configured().web_dsn.envelope_url == "https://o1.ingest.de.sentry.io/api/22/envelope/"
    with pytest.raises(ConfigurationError, match="partly configured"):
        load_config({"CODECOURT_API_DSN": API_DSN})
    with pytest.raises(ConfigurationError, match="two different"):
        load_config({"CODECOURT_API_DSN": API_DSN, "CODECOURT_WEB_DSN": API_DSN})
    with pytest.raises(ConfigurationError, match="CODECOURT_WEB_DSN must be a Sentry DSN"):
        load_config({"CODECOURT_API_DSN": API_DSN, "CODECOURT_WEB_DSN": "http://o1.ingest.de.sentry.io/22"})


def test_the_page_carries_the_web_dsn_only_when_monitoring_is_on():
    assert monitoring.page_tags(None) == ""
    tags = monitoring.page_tags(configured())
    assert WEB_DSN in tags
    assert API_DSN not in tags
    assert 'content="abc123"' in tags


def test_this_server_without_dsns_serves_no_dsn_and_no_tunnel():
    visitor = Browser()
    assert "codecourt-monitoring-dsn" not in visitor.get("/").text
    response = visitor.post("/api/monitoring", content=b"{}\n")
    assert response.status_code == 404
    visitor.forget()


@pytest.fixture
def tunnel(monkeypatch):
    forwarded: list[bytes] = []

    async def record(envelope: bytes, settings: monitoring.Monitoring) -> int:
        forwarded.append(envelope)
        return 200

    monkeypatch.setattr(monitoring, "CONFIG", dataclasses.replace(monitoring.CONFIG, monitoring=configured()))
    monkeypatch.setattr(monitoring, "forward", record)
    monkeypatch.setattr(monitoring, "ADMISSION", monitoring.Admission())
    app = FastAPI()
    app.include_router(monitoring.router)
    return TestClient(app), forwarded


def envelope(dsn: str, size: int = 10) -> bytes:
    return json.dumps({"dsn": dsn}).encode() + b"\n" + b'{"type":"event"}\n' + b"x" * size


def test_the_tunnel_forwards_reports_for_the_page_project(tunnel):
    client, forwarded = tunnel
    sent = envelope(WEB_DSN)
    assert client.post("/api/monitoring", content=sent).status_code == 200
    assert forwarded == [sent]


@pytest.mark.parametrize(
    ("dsn", "status"),
    [
        (API_DSN, 403),
        ("https://webkey@o9.ingest.us.sentry.io/22", 403),
        ("https://otherkey@o1.ingest.de.sentry.io/22", 403),
        ("not a dsn", 400),
    ],
)
def test_the_tunnel_refuses_reports_for_anywhere_else(tunnel, dsn, status):
    client, forwarded = tunnel
    assert client.post("/api/monitoring", content=envelope(dsn)).status_code == status
    assert forwarded == []


def test_the_tunnel_refuses_a_report_too_large_and_a_flood(tunnel):
    client, forwarded = tunnel
    assert client.post("/api/monitoring", content=envelope(WEB_DSN, monitoring.MAX_ENVELOPE_BYTES)).status_code == 413
    statuses = [client.post("/api/monitoring", content=envelope(WEB_DSN)).status_code for _ in range(monitoring.ENVELOPES_PER_MINUTE)]
    assert statuses.count(200) == monitoring.ENVELOPES_PER_MINUTE - 1
    assert statuses[-1] == 429
    assert len(forwarded) == monitoring.ENVELOPES_PER_MINUTE - 1


def test_a_dsn_is_parsed_into_its_project():
    dsn = parse_dsn("x", WEB_DSN)
    assert (dsn.public_key, dsn.host, dsn.project_id) == ("webkey", "o1.ingest.de.sentry.io", "22")
