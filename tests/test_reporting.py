"""The figures on the owner's dashboards, read by the queries the dashboard files hold.

Each figure is checked against a known set of learners. The queries run in a transaction that first deletes everyone
else and is then rolled back, so they read the real views and leave nothing behind.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from psycopg.errors import InsufficientPrivilege, ReadOnlySqlTransaction
from sqlalchemy import Connection, text

from app.db import engine
from app.grafana_setup import READER, REQUIRED, prepare_reader, publish, setting_problem
from app.practice import find_journey, journeys
from app.reporting import rebuild_reporting
from tests.support.browser import Browser, delete_owners


DASHBOARDS = Path(__file__).parent.parent / "deploy" / "grafana" / "dashboards"
TIME_FILTER = re.compile(r"\$__timeFilter\([a-z_.]+\)")
JOURNEY = "cancel-cleanly"
CASES = find_journey(JOURNEY).cases
FIRST = CASES[0]
PRIVATE = {"email", "name", "picture_url", "login", "note", "account_id", "session_id", "subject", "issuer", "owner_id"}

Rows = list[tuple]


def boards() -> dict[str, dict]:
    return {path.stem: json.loads(path.read_text()) for path in sorted(DASHBOARDS.glob("*.json"))}


def panels() -> dict[str, str]:
    return {panel["title"]: panel["targets"][0]["rawSql"] for board in boards().values() for panel in board["panels"]}


def figures(connection: Connection) -> dict[str, Rows]:
    return {title: [tuple(row) for row in connection.exec_driver_sql(TIME_FILTER.sub("TRUE", query).replace("%", "%%"))] for title, query in panels().items()}


def figures_for(owners: list[str], excluded: list[str] | None = None) -> dict[str, Rows]:
    with engine.connect() as connection:
        connection.execute(text("DELETE FROM sessions WHERE NOT (id = ANY(:owners))"), {"owners": owners})
        connection.execute(text("DELETE FROM accounts WHERE id NOT IN (SELECT account_id FROM sessions WHERE account_id IS NOT NULL)"))
        connection.execute(
            text("INSERT INTO reporting.excluded_accounts SELECT account_id FROM sessions WHERE id = ANY(:excluded)"), {"excluded": excluded or []}
        )
        found = figures(connection)
        connection.rollback()
    return found


def rows(found: Rows, *start: object) -> Rows:
    return [row[len(start) :] for row in found if row[: len(start)] == start]


def step(browser: Browser, kind: str, case_key: str, journey_key: str = JOURNEY, **detail: str) -> None:
    response = browser.post("/api/interactions", json={"kind": kind, "subject": case_key, "detail": {"journey": journey_key, **detail}})
    assert response.status_code == 204, response.text


def keep(browser: Browser, case_key: str, direction: str, views: list[str]) -> str:
    response = browser.post(
        f"/api/cases/{case_key}/attempts",
        json={"attempt_id": str(uuid4()), "direction": direction, "opened_views": views, "elapsed_ms": 10_000},
    )
    assert response.status_code == 200, response.text
    attempt = response.json()["attempt"]["id"]
    seen = browser.post(f"/api/attempts/{attempt}/seen")
    assert seen.status_code == 200, seen.text
    return attempt


def signed_in() -> Browser:
    browser = Browser()
    browser.sign_in(f"reporting-{uuid4().hex[:12]}")
    return browser


@pytest.fixture
def learners() -> Iterator[tuple[str, str, str]]:
    """An explorer who completes two cases and reports one, a finisher, and a guest who leaves before a call."""
    explorer, finisher, leaver = signed_in(), signed_in(), Browser()
    for browser in (explorer, finisher, leaver):
        step(browser, "journey_case_opened", FIRST.key)
    step(explorer, "journey_view_opened", FIRST.key, view="caller")
    reported = keep(explorer, FIRST.key, FIRST.directions[1].key, ["caller"])
    report = explorer.put("/api/reports", json={"attempt_id": reported, "reason": "record_wrong"})
    assert report.status_code in (200, 201, 204), report.text
    keep(explorer, CASES[1].key, CASES[1].directions[0].key, [])
    for case in CASES:
        keep(finisher, case.key, case.directions[0].key, [])
    step(leaver, "journey_answer_chosen", FIRST.key, answer=FIRST.directions[0].key)
    owners = (explorer.owner_id, finisher.owner_id, leaver.owner_id)
    yield owners
    delete_owners(*owners)


def test_every_learner_figure_matches_what_the_learners_did(learners):
    found = figures_for(list(learners))
    title = find_journey(JOURNEY).title
    assert found["New accounts"] == [(2,)]
    assert found["Active accounts"] == [(2,)]
    assert found["Active guests"] == [(1,)]
    assert found["Calls kept"] == [(7,)]
    assert [row[1:] for row in found["New accounts by week"]] == [(2,)]
    assert [row[1:] for row in found["Active learners by week"]] == [(2, 1)]
    assert found["Accounts that came back"] == []
    assert found["Accounts by sign-in method"] == [("Google", 2)]
    assert rows(found["Started and finished by journey"], title) == [(5, 3, 1)]
    assert found["Where people stop (best effort)"] == [(FIRST.title, "Chose a direction", 1)]
    assert [row[2] for row in rows(found["Completions by position"], title)] == [2, 2, 1, 1, 1]
    assert [row[1:] for row in found["Time to a call"] if row[0] == FIRST.title] == [(2, 10, 10)]
    assert rows(found["Directions people took"], FIRST.title) == [("Carry", 1, 0.5), ("Narrow", 1, 0.5)]
    assert found["Context opened before the call"] == [(FIRST.title, "Caller", 1)]
    assert found["Reports by reason"] == [(FIRST.title, "The record is wrong", 1)]


def test_an_account_active_in_a_later_week_counts_as_come_back(learners):
    explorer = learners[0]
    with engine.connect() as connection:
        connection.execute(text("DELETE FROM sessions WHERE id <> :owner"), {"owner": explorer})
        connection.execute(text("UPDATE case_attempts SET created_at = created_at + interval '7 days' WHERE case_key = :case"), {"case": CASES[1].key})
        assert [row[1:] for row in figures(connection)["Accounts that came back"]] == [(1,)]
        connection.rollback()


def test_an_excluded_account_changes_no_figure(learners):
    explorer, finisher, leaver = learners
    assert figures_for([explorer, finisher, leaver], excluded=[finisher]) == figures_for([explorer, leaver])


def test_activity_before_the_first_counted_day_is_left_out(learners):
    with engine.connect() as connection:
        connection.execute(text("DELETE FROM sessions WHERE NOT (id = ANY(:owners))"), {"owners": list(learners)})
        connection.execute(text("UPDATE case_attempts SET created_at = '2026-11-05T23:59:59Z'"))
        connection.execute(text("UPDATE interaction_records SET created_at = '2026-11-05T23:59:59Z'"))
        found = figures(connection)
        connection.rollback()
    assert found["Calls kept"] == [(0,)]
    assert found["Active accounts"] == [(0,)]


@pytest.mark.parametrize(
    ("opened", "retired", "current"),
    [
        ("kubernetes-bounded-event-workers", "kubernetes-bounded-event-workers", "what-goroutines-share"),
        ("requests-4976-fix-for-response-with-utf-8-bom", "requests-credentials-4", "what-a-reader-accepts"),
    ],
)
def test_a_case_opened_under_a_retired_journey_counts_as_a_start_of_the_journey_that_holds_it_now(opened, retired, current):
    visitor = Browser()
    try:
        step(visitor, "journey_case_opened", opened, journey_key=retired)
        started = rows(figures_for([visitor.owner_id])["Started and finished by journey"], find_journey(current).title)
        assert [row[1:] for row in started] == [(1, 0)]
    finally:
        delete_owners(visitor.owner_id)


def test_the_catalogue_matches_the_fixtures():
    found = figures_for([])
    cases = [case for journey in journeys() for case in journey.cases]
    assert found["Journeys"] == [(len(journeys()),)]
    assert found["Cases"] == [(len(cases),)]
    assert [(row[0], row[1], row[2]) for row in found["Every case"]] == [
        (journey.title, position, case.title) for journey in journeys() for position, case in enumerate(journey.cases, start=1)
    ]
    assert sum(row[1] for row in found["Cases by repository"]) == len(cases)


def test_a_rebuild_follows_the_fixtures_and_keeps_the_excluded_accounts():
    with engine.connect() as connection:
        connection.execute(text("INSERT INTO reporting.excluded_accounts VALUES ('kept')"))
        rebuild_reporting(connection, journeys()[:1])
        rebuild_reporting(connection, journeys()[:1])
        assert connection.execute(text("SELECT journey_key FROM reporting.catalogue_journeys")).scalars().all() == [journeys()[0].key]
        assert "kept" in connection.execute(text("SELECT account_id FROM reporting.excluded_accounts")).scalars().all()
        connection.rollback()


@pytest.fixture
def reader() -> Iterator[Connection]:
    with engine.connect() as connection:
        prepare_reader(connection, "a-password-for-this-test")
        connection.exec_driver_sql(f"SET LOCAL ROLE {READER}")
        yield connection
        connection.rollback()


def test_the_reader_runs_every_panel(reader):
    assert set(figures(reader)) == set(panels())


@pytest.mark.parametrize("table", ["public.accounts", "public.case_attempts", "public.sessions", "reporting.excluded_accounts", "reporting.scope"])
def test_the_reader_is_refused_everything_else(reader, table):
    with pytest.raises(Exception) as refused:
        reader.exec_driver_sql(f"SELECT * FROM {table}")
    assert isinstance(refused.value.__cause__, InsufficientPrivilege)


def test_the_reader_logs_in_with_limits_and_cannot_write():
    password = uuid4().hex
    with engine.begin() as connection:
        prepare_reader(connection, password)
    try:
        address = engine.url.set(drivername="postgresql", username=READER, password=password).render_as_string(hide_password=False)
        with psycopg.connect(address) as connection:
            assert connection.execute("SHOW statement_timeout").fetchone() == ("15s",)
            with pytest.raises(ReadOnlySqlTransaction):
                connection.execute("CREATE TABLE reporting.planted (id int)")
    finally:
        with engine.begin() as connection:
            connection.exec_driver_sql(f"DROP OWNED BY {READER}")
            connection.exec_driver_sql(f"DROP ROLE {READER}")


def test_no_readable_view_names_a_person(reader):
    """`information_schema` lists only the columns the current role may read."""
    columns = reader.execute(text("SELECT table_name, column_name FROM information_schema.columns WHERE table_schema = 'reporting'")).all()
    assert {name for name, _ in columns} >= {"calls", "steps", "catalogue_cases"}
    assert {name for name, _ in columns}.isdisjoint({"scope", "excluded_accounts"})
    assert [column for column in columns if column[1] in PRIVATE] == []


def test_every_panel_reads_only_the_reporting_schema_through_the_provisioned_source():
    for board in boards().values():
        assert board["editable"] is False
        for panel in board["panels"]:
            assert panel["datasource"]["uid"] == "codecourt"
            tables = re.findall(r"\b(?:FROM|JOIN)\s+([a-z_]+\.[a-z_]+)", panel["targets"][0]["rawSql"])
            assert tables, f"{panel['title']} reads a table"
            assert all(name.startswith("reporting.") for name in tables), panel["title"]


def test_no_two_panels_or_dashboards_share_a_name():
    titles = [panel["title"] for board in boards().values() for panel in board["panels"]]
    assert len(titles) == len(set(titles))
    assert len({board["uid"] for board in boards().values()}) == len(boards()) == 4


def test_publishing_replaces_what_an_earlier_release_left(tmp_path):
    volume = tmp_path / "volume"
    (volume / "dashboards").mkdir(parents=True)
    (volume / "dashboards" / "retired.json").write_text("{}")
    publish(DASHBOARDS.parent, volume)
    assert {path.stem for path in (volume / "dashboards").iterdir()} == set(boards())
    assert (volume / "provisioning" / "datasources" / "codecourt.yaml").is_file()


def grafana_settings() -> dict[str, str]:
    return {**dict.fromkeys(REQUIRED, "given"), "GRAFANA_OWNER_EMAIL": "owner@example.test"}


@pytest.mark.parametrize("name", REQUIRED)
def test_grafana_does_not_start_without_a_setting_and_the_message_names_it(name):
    assert setting_problem(grafana_settings()) is None
    problem = setting_problem({**grafana_settings(), name: ""})
    assert problem is not None and name in problem


def test_an_owner_email_that_could_change_the_role_expression_is_refused():
    problem = setting_problem({**grafana_settings(), "GRAFANA_OWNER_EMAIL": "x' || 'Admin"})
    assert problem == "GRAFANA_OWNER_EMAIL is not a plain email address."
