"""Grafana with the real image: who gets in, and whether the panels answer once they do.

These need the `dashboards` profile, so a plain run leaves them out:

    docker compose --profile dashboards --profile analytics -f compose.yaml -f compose.test.yaml up --detach --no-build --wait grafana
    docker compose -f compose.yaml -f compose.test.yaml exec -T app python -m pytest -m dashboards
"""

from __future__ import annotations

import httpx
import pytest

from tests.support.dashboards import panels
from tests.support.grafana import ask, sign_in, visitor


pytestmark = pytest.mark.dashboards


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
    for panel in panels():
        ask(owner, panel)
