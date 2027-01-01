"""The system dashboards, with Prometheus and the exporters running for real.

These need the `metrics` profile, and one run of `deploy/host/server_report.py` into the folder `CODECOURT_FIGURES`
names once the containers are up.
"""

from __future__ import annotations

import re
import time

import httpx
import pytest

from tests.support.dashboards import SYSTEM, boards, drawn
from tests.support.grafana import sign_in


pytestmark = pytest.mark.dashboards

GATEWAY = "http://gateway"
PROMETHEUS = "http://prometheus:9090"
FOUR_SCRAPES = 130
SOURCES = ('caddy_http_request_duration_seconds_count{server="site"}', "pg_stat_database_blks_hit", "node_cpu_seconds_total", "container_cpu_seconds_total")
COUNTED = re.compile(r'^caddy_http_request_duration_seconds_count\{code="(\d+)",handler="headers",method="\w+",server="site"\} (\d+)$', re.MULTILINE)
NEEDS_AN_EVENT = {"Restarts by container", "Days until the disk is full"}
HOUR = 3600 * 1000


@pytest.fixture(scope="module")
def owner() -> httpx.Client:
    return sign_in("alice")


@pytest.fixture(scope="module")
def scraped() -> None:
    """Send one request, then wait until a rate exists for every source half a minute back, where a chart's last point lies."""
    httpx.get(f"{GATEWAY}:8080/api/health")
    waiting = " and ".join(f"count(rate({name}[2m])) > 0" for name in SOURCES)
    deadline = time.monotonic() + FOUR_SCRAPES
    while time.monotonic() < deadline:
        answer = httpx.get(f"{PROMETHEUS}/api/v1/query", params={"query": waiting, "time": time.time() - 30}).json()
        if answer["data"]["result"]:
            return
        time.sleep(2)
    targets = httpx.get(f"{PROMETHEUS}/api/v1/targets").json()["data"]["activeTargets"]
    pytest.fail(f"Prometheus lacks figures: {[(target['labels']['job'], target['health'], target['lastError']) for target in targets]}")


def counted() -> dict[str, int]:
    return {code: int(total) for code, total in COUNTED.findall(httpx.get(f"{GATEWAY}:9180/metrics").text)}


def test_a_request_counts_once_with_its_code_and_a_health_check_never_does():
    before = counted()
    for address in (f"{GATEWAY}:8080/api/health", f"{GATEWAY}:8080/api/no-such-route", f"{GATEWAY}:8083/api/health"):
        httpx.get(address)
    after = counted()
    assert after["200"] - before.get("200", 0) == 1
    assert after["404"] - before.get("404", 0) == 1


def query(target: dict) -> dict:
    expression = target["expr"].replace("$__rate_interval", "2m").replace("$__range", "1h").replace("$project", ".*")
    return {**target, "expr": expression, "intervalMs": 30_000, "maxDataPoints": 200}


def test_every_system_panel_shows_figures(owner, scraped):
    now = int(time.time() * 1000)
    empty = []
    for board in boards(SYSTEM).values():
        for panel in drawn(board):
            queries = [query(target) for target in panel["targets"]]
            reply = owner.post("/api/ds/query", json={"from": str(now - HOUR), "to": str(now), "queries": queries})
            assert reply.status_code == 200, f"{panel['title']}: {reply.text}"
            for name, answer in reply.json()["results"].items():
                assert "error" not in answer, f"{panel['title']}: {answer}"
                if not any(frame["data"]["values"] and frame["data"]["values"][0] for frame in answer["frames"]):
                    empty.append((panel["title"], name))
    assert [title for title, _ in empty if title not in NEEDS_AN_EVENT] == []


def test_prometheus_keeps_a_month_within_two_gigabytes():
    flags = httpx.get(f"{PROMETHEUS}/api/v1/status/flags").json()["data"]
    assert (flags["storage.tsdb.retention.time"], flags["storage.tsdb.retention.size"]) == ("30d", "2GiB")
    assert flags["web.enable-admin-api"] == "false"
