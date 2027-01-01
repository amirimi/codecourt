"""The figures on the owner's dashboards, read by the queries the dashboard files hold.

Each figure is checked against a known set of learners. The queries run in a transaction that first deletes everyone
else and is then rolled back, so they read the real views and leave nothing behind.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import psycopg
import pytest
from psycopg.errors import InsufficientPrivilege, ReadOnlySqlTransaction
from sqlalchemy import Connection, text

from app.db import engine
from app.grafana_setup import MONITOR, READER, REQUIRED, prepare_monitor, prepare_reader, publish, setting_problem
from app.practice import find_journey, journeys
from app.reporting import rebuild_reporting
from app.traffic import rebuild_traffic
from tests.support.browser import Browser, delete_owners
from tests.support.dashboards import DASHBOARDS, SYSTEM, boards, drawn, over, panels


JOURNEY = "cancel-cleanly"
CASES = find_journey(JOURNEY).cases
FIRST = CASES[0]
PRIVATE = {"city", "screen", "visit_id", "email", "name", "picture_url", "login", "note", "account_id", "session_id", "subject", "issuer", "owner_id"}

Rows = list[tuple]


def figures(connection: Connection) -> dict[str, Rows]:
    """Every panel over the last 90 days and the next 30, so activity a test moves forward still counts."""
    now = datetime.now(UTC)
    starts, ends = now - timedelta(days=90), now + timedelta(days=30)
    return {panel.title: [tuple(row) for row in connection.exec_driver_sql(over(panel.query, starts, ends).replace("%", "%%"))] for panel in panels(FIRST.key)}


def busy(found: Rows) -> Rows:
    """A weekly chart's figures, without the weeks that hold nothing."""
    return [row[1:] for row in found if any(row[1:])]


def figures_for(owners: list[str], excluded: list[str] | None = None) -> dict[str, Rows]:
    with engine.connect() as connection:
        rebuild_traffic(connection, from_umami=False)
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
    assert found["Engaged guests"] == [(1,)]
    assert found["Accounts opened"] == [(2,)]
    assert found["Calls made"] == [(7,)]
    assert found["Journeys finished"] == [(1,)]
    assert busy(found["New accounts by week"]) == [(2,)]
    assert busy(found["Active learners by week"]) == [(2, 1, 0)]
    assert busy(found["Accounts that came back"]) == []
    assert busy(found["Calls by week"]) == [(7,)]
    assert len(found["New accounts by week"]) >= 17, "A week with nothing still has a row, so a lone bar stays one week wide."
    assert {row[0]: row[1:] for row in found["Against the period before"]} == {
        "Engaged visitors": (0, 0, 0),
        "All visitors": (0, 0, 0),
        "New accounts": (2, 0, 2),
        "People who opened context or went further": (3, 0, 3),
        "Calls kept": (7, 0, 7),
        "Journeys finished": (1, 0, 1),
        "Reports sent": (1, 0, 1),
    }
    assert found["Accounts by sign-in method"] == [("Google", 2)]
    assert rows(found["Started and finished by journey"], title) == [(5, 3, 1)]
    assert found["Where people stop (best effort)"] == [(FIRST.title, "Chose a direction", 1)]
    assert [row[2] for row in rows(found["Completions by position"], title)] == [2, 2, 1, 1, 1]
    assert [row[1:] for row in found["Time to a call"] if row[0] == FIRST.title] == [(2, 10, 10)]
    assert rows(found["Directions people took"], FIRST.title) == [("Carry", 1, 0.5), ("Narrow", 1, 0.5)]
    assert found["Context opened before the call"] == [(FIRST.title, "Caller", 1)]
    assert found["Reports by reason"] == [(FIRST.title, "The record is wrong", 1)]
    assert found["Signed in"] == [(2,)]
    assert found["Sign-ins by method"] == [("Google", 2)]
    assert sum(row[1] for row in found["What happened to guest work"]) == 2
    assert busy(found["One Tap and sign-ins by week"]) == [(0, 2)]


def test_the_case_picker_shows_only_that_case(learners):
    found = figures_for(list(learners))
    assert [row[2:4] for row in found["The case"]] == [(FIRST.repository, FIRST.language)]
    assert found["Opened it"] == [(3,)]
    assert found["Went past opening"] == [(3,)]
    assert found["Kept a call"] == [(2,)]
    assert found["Completed it"] == [(2,)]
    assert found["Median time to a call"] == [(10,)]
    assert busy(found["Opens and calls by week"]) == [(2, 1)]
    assert found["Where people stopped"] == [("Chose a direction", 1), ("Completed", 2)]
    assert found["Directions on this case"] == [("Carry", 1), ("Narrow", 1)]
    assert found["Context read on this case"] == [("Caller", 1)]
    assert found["Reports on this case"] == [("The record is wrong", 1)]


def test_a_person_who_only_saw_google_s_prompt_counts_once():
    visitor = Browser()
    try:
        for _ in range(2):
            shown = visitor.post("/api/interactions", json={"kind": "one_tap_shown"})
            assert shown.status_code == 204, shown.text
        found = figures_for([visitor.owner_id])
        assert found["Saw Google One Tap"] == [(1,)]
        assert found["Signed in"] == [(0,)]
    finally:
        delete_owners(visitor.owner_id)


def test_coverage_gaps_lists_popular_topics_without_two_cases():
    covered = next(topic for journey in journeys() for topic in journey.topics if len(journey.cases) > 1)
    with engine.connect() as connection:
        rebuild_traffic(connection, from_umami=False)
        connection.execute(text("DELETE FROM topic_counts"))
        connection.execute(
            text("INSERT INTO topic_counts (tag, repositories, counted_at) VALUES ('no-such-topic', 900, now()), (:covered, 5000, now())"), {"covered": covered}
        )
        found = figures(connection)
        connection.rollback()
    assert found["Topics with one case or none"] == [("no-such-topic", 900, 0)]
    assert [row[0] for row in found["Journeys with one or two cases"]] == [
        journey.title for journey in sorted(journeys(), key=lambda journey: len(journey.cases)) if len(journey.cases) < 3
    ]
    assert sum(row[1] for row in found["Languages by what happened"]) == sum(len(journey.cases) for journey in journeys())


def test_an_account_active_in_a_later_week_counts_as_come_back(learners):
    explorer = learners[0]
    with engine.connect() as connection:
        rebuild_traffic(connection, from_umami=False)
        connection.execute(text("DELETE FROM sessions WHERE id <> :owner"), {"owner": explorer})
        connection.execute(text("UPDATE case_attempts SET created_at = created_at + interval '7 days' WHERE case_key = :case"), {"case": CASES[1].key})
        assert busy(figures(connection)["Accounts that came back"]) == [(1,)]
        connection.rollback()


def test_an_excluded_account_changes_no_figure(learners):
    explorer, finisher, leaver = learners
    assert figures_for([explorer, finisher, leaver], excluded=[finisher]) == figures_for([explorer, leaver])


def test_activity_before_the_first_counted_day_is_left_out(learners):
    with engine.connect() as connection:
        rebuild_traffic(connection, from_umami=False)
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
        rebuild_traffic(connection, from_umami=False)
        prepare_reader(connection, "a-password-for-this-test")
        connection.exec_driver_sql(f"SET LOCAL ROLE {READER}")
        yield connection
        connection.rollback()


def test_the_reader_runs_every_panel(reader):
    assert set(figures(reader)) == {panel.title for panel in panels()}


@pytest.mark.parametrize("table", ["public.accounts", "public.case_attempts", "public.sessions", "reporting.excluded_accounts", "reporting.excluded_devices", "reporting.scope", "reporting.umami_session", "reporting.umami_website_event"])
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
    assert {name for name, _ in columns} >= {"calls", "steps", "catalogue_cases", "traffic", "visits"}
    assert {name for name, _ in columns}.isdisjoint({"scope", "excluded_accounts", "excluded_devices", "umami_session", "umami_website_event"})
    assert [column for column in columns if column[1] in PRIVATE] == []


def test_every_panel_reads_only_the_reporting_schema_through_the_provisioned_source():
    assert all(board["editable"] is False for board in boards().values())
    for panel in panels():
        assert panel.datasource == "codecourt"
        tables = re.findall(r"\b(?:FROM|JOIN)\s+([a-z_]+\.[a-z_]+)", panel.query)
        assert tables, f"{panel.title} reads a table"
        assert all(name.startswith("reporting.") for name in tables), panel.title


def test_no_two_panels_or_dashboards_share_a_name():
    titles = [panel.title for panel in panels()]
    assert len(titles) == len(set(titles))
    assert len({board["uid"] for board in boards().values()}) == len(boards())


def test_publishing_replaces_what_an_earlier_release_left(tmp_path):
    volume = tmp_path / "volume"
    (volume / "dashboards").mkdir(parents=True)
    (volume / "dashboards" / "retired.json").write_text("{}")
    publish(DASHBOARDS.parent, volume, with_system=False)
    assert {path.stem for path in (volume / "dashboards").iterdir()} == set(boards())
    assert [path.name for path in (volume / "provisioning" / "datasources").iterdir()] == ["codecourt.yaml"]


def test_the_system_dashboards_come_and_go_with_the_figures_they_read(tmp_path):
    publish(DASHBOARDS.parent, tmp_path, with_system=True)
    assert {path.stem for path in (tmp_path / "dashboards").iterdir()} == {*boards(), "server", "containers", "requests", "database", "curator"}
    assert {path.name for path in (tmp_path / "provisioning" / "datasources").iterdir()} == {"codecourt.yaml", "prometheus.yaml"}
    publish(DASHBOARDS.parent, tmp_path, with_system=False)
    assert {path.stem for path in (tmp_path / "dashboards").iterdir()} == set(boards())
    assert [path.name for path in (tmp_path / "provisioning" / "datasources").iterdir()] == ["codecourt.yaml"]


def test_every_system_panel_reads_prometheus_and_marks_deploys():
    everything = [*boards().values(), *boards(SYSTEM).values()]
    assert len({board["uid"] for board in everything}) == len(everything)
    for board in boards(SYSTEM).values():
        assert board["editable"] is False
        assert [mark["name"] for mark in board["annotations"]["list"]] == ["Deploys"]
        assert {panel["datasource"]["uid"] for panel in drawn(board)} == {"prometheus"}


def test_the_exporter_s_role_reads_statistics_and_no_table():
    with engine.connect() as connection:
        prepare_monitor(connection, "a-password-for-this-test")
        connection.exec_driver_sql(f"SET LOCAL ROLE {MONITOR}")
        assert connection.exec_driver_sql("SELECT pg_database_size(current_database())").scalar_one() > 0
        with pytest.raises(Exception) as refused:
            connection.exec_driver_sql("SELECT * FROM public.accounts")
        assert isinstance(refused.value.__cause__, InsufficientPrivilege)
        connection.rollback()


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


MEDIUM: dict[str | None, str] = {"copy": "share"}
EVENT = text(
    """
    INSERT INTO reporting.umami_website_event (session_id, visit_id, created_at, event_type, event_name, url_path, referrer_domain, utm_source, utm_medium)
    VALUES (:session, :visit, :at, :type, :event, :path, :referrer, :source, :medium)
    """
)


class Umami:
    """Visits written the way Umami stores them, into the empty tables that stand in for its own."""

    def __init__(self, connection: Connection) -> None:
        self.connection = connection
        self.now = datetime.now(UTC) - timedelta(days=1)

    def session(self, os: str, screen: str | None, country: str) -> str:
        key = str(uuid4())
        self.connection.execute(
            text("INSERT INTO reporting.umami_session VALUES (:key, :os, :screen, 'laptop', 'chrome', :country)"),
            {"key": key, "os": os, "screen": screen, "country": country},
        )
        return key

    def visit(self, session: str, pages: list[str], event: str | None = None, referrer: str = "", source: str | None = None, days_ago: int = 0) -> None:
        visit, start = str(uuid4()), self.now - timedelta(days=days_ago)
        shared = {"session": session, "visit": visit, "referrer": referrer, "source": source, "medium": MEDIUM.get(source)}
        for minute, path in enumerate(pages):
            self.connection.execute(EVENT, {**shared, "at": start + timedelta(minutes=minute), "type": 1, "event": None, "path": path})
        if event is not None:
            self.connection.execute(EVENT, {**shared, "at": start + timedelta(minutes=len(pages)), "type": 2, "event": event, "path": pages[-1]})


@pytest.fixture
def umami() -> Iterator[Umami]:
    """A reader who sees two pages, a passer-by who sees one, someone back from a share, and the owner's desktop."""
    with engine.connect() as connection:
        rebuild_traffic(connection, from_umami=False)
        connection.execute(text("DELETE FROM reporting.excluded_devices"))
        written = Umami(connection)
        written.visit(written.session("Mac OS", "1512x982", "DE"), ["/", "/cases/a"], referrer="github.com")
        written.visit(written.session("Windows 10", "1920x1080", "US"), ["/"])
        written.visit(written.session("iOS", "393x852", "GB"), ["/cases/a"], event="visit-from-share", source="copy")
        written.visit(written.session("Linux", "2560x1440", "DE"), ["/", "/", "/", "/settings"], event="share")
        yield written
        connection.rollback()


def test_every_visit_figure_matches_what_the_visitors_did(umami):
    found = figures(umami.connection)
    assert found["Visitors"] == [(4,)]
    assert found["Visitors who engaged"] == found["Engaged visitors"] == [(3,)]
    assert found["Visits"] == [(4,)]
    assert found["Page views"] == [(8,)]
    assert found["One-page visits"] == [(0.5,)]
    assert busy(found["Visitors over time"]) == [(3, 1)]
    assert sum(row[0] for row in busy(found["Page views over time"])) == 8
    assert busy(found["Engaged visitors by week"]) == [(3,)]
    assert found["Pages"] == [("/", 5, 3), ("/cases/a", 2, 2), ("/settings", 1, 1)]
    assert found["Visit length"] == [("One page, unknown", 1), ("30 seconds to 3 minutes", 2), ("3 to 15 minutes", 1)]
    assert found["Countries"] == [("DE", 2), ("GB", 1), ("US", 1)]
    assert found["Where visits come from"] == [("Direct", 3, 2, 3), ("github.com", 1, 1, 1)]
    assert found["First page of a visit"] == [("/", 3, 2), ("/cases/a", 1, 1)]
    assert found["Campaign and share links"] == [("copy", "share", "None", 1, 1)]
    assert busy(found["Shares and the visits they brought"]) == [(1, 1)]


def test_an_excluded_device_leaves_every_visit_figure(umami):
    umami.connection.execute(text("INSERT INTO reporting.excluded_devices VALUES ('Linux', '2560x1440')"))
    found = figures(umami.connection)
    assert found["Visitors"] == [(3,)]
    assert found["Page views"] == [(4,)]
    assert found["Engaged visitors"] == [(2,)]
    assert busy(found["Shares and the visits they brought"]) == [(0, 1)]


@pytest.mark.parametrize(("os", "screen"), [("Windows 10", "800x600"), ("Linux", "800x600"), ("iOS", "800x600"), ("iOS", "1920x1080"), ("iOS", "1366x768")])
def test_an_automated_browser_s_screen_leaves_every_visit_figure(umami, os, screen):
    before = figures(umami.connection)
    umami.visit(umami.session(os, screen, "US"), ["/", "/cases/a"], event="share")
    assert figures(umami.connection) == before


@pytest.mark.parametrize(("os", "screen"), [("iOS", "393x852"), ("iOS", "1024x1366"), ("Windows 10", "1920x1080"), ("Windows 10", None), ("iOS", None)])
def test_a_person_s_screen_or_an_unknown_one_stays_in_the_figures(umami, os, screen):
    umami.visit(umami.session(os, screen, "US"), ["/"])
    assert figures(umami.connection)["Visitors"] == [(5,)]


def test_a_visitor_with_one_page_in_each_of_two_visits_is_engaged(umami):
    returning = umami.session("Android", "412x915", "FR")
    umami.visit(returning, ["/"])
    umami.visit(returning, ["/"], days_ago=3)
    assert figures(umami.connection)["Engaged visitors"] == [(4,)]


def test_the_visit_views_can_be_rebuilt_over_themselves(umami):
    rebuild_traffic(umami.connection, from_umami=False)
    assert figures(umami.connection)["Visitors"] == [(0,)]
