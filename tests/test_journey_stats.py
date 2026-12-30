"""Every query in docs/journey-stats.sql runs, and returns the figures a known set of learners produced.

The queries run against temporary copies of their tables that hold only this test's learners. PostgreSQL resolves
a temporary table before a permanent one of the same name, so each query runs exactly as written.
"""

import re
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest

from app.practice import find_journey, journeys
from tests.support.browser import Browser, database_url, delete_owners


STATS = Path(__file__).parent.parent / "docs" / "journey-stats.sql"
JOURNEY = "cancel-cleanly"
CASES = [case.key for case in find_journey(JOURNEY).cases]
FIRST = CASES[0]
COPIED = ("case_attempts", "interaction_records")


def queries() -> dict[str, str]:
    blocks = re.split(r"^-- name: ", STATS.read_text(), flags=re.MULTILINE)[1:]
    return {block.split("\n", 1)[0].strip(): block.split("\n", 1)[1] for block in blocks}


def direction(case_key: str, index: int = 0) -> str:
    return find_journey(JOURNEY).case(case_key).directions[index].key


def step(browser: Browser, kind: str, case_key: str, journey_key: str = JOURNEY, **detail) -> None:
    response = browser.post("/api/interactions", json={"kind": kind, "subject": case_key, "detail": {"journey": journey_key, **detail}})
    assert response.status_code == 204, response.text


def keep(browser: Browser, case_key: str, key: str, views: list[str] | None = None) -> None:
    response = browser.post(
        f"/api/cases/{case_key}/attempts",
        json={"attempt_id": str(uuid4()), "direction": key, "opened_views": views or [], "elapsed_ms": 10_000},
    )
    assert response.status_code == 200, response.text
    seen = browser.post(f"/api/attempts/{response.json()['attempt']['id']}/seen")
    assert seen.status_code == 200, seen.text


def signed_in() -> Browser:
    browser = Browser()
    browser.sign_in(f"stats-{uuid4().hex[:12]}")
    return browser


@pytest.fixture
def learners():
    explorer = signed_in()
    finisher = signed_in()
    leaver = Browser()
    for browser in (explorer, finisher, leaver):
        step(browser, "journey_case_opened", FIRST)
    step(explorer, "journey_view_opened", FIRST, view="caller")
    step(explorer, "journey_answer_chosen", FIRST, answer=direction(FIRST, 1))
    keep(explorer, FIRST, direction(FIRST, 1), views=["caller"])
    keep(explorer, CASES[1], direction(CASES[1]))
    for case_key in CASES:
        keep(finisher, case_key, direction(case_key))
    step(leaver, "journey_answer_chosen", FIRST, answer=direction(FIRST))
    owners = [explorer.owner_id, finisher.owner_id, leaver.owner_id]
    yield owners
    delete_owners(*owners)


def run(owners: list[str]) -> dict[str, list[tuple]]:
    results = {}
    with psycopg.connect(database_url()) as connection:
        for table in COPIED:
            source = f"SELECT * FROM public.{table} WHERE session_id = ANY(%s)"
            connection.execute(f"CREATE TEMP TABLE {table} AS {source}", (owners,))
        for name, sql in queries().items():
            results[name] = connection.execute(sql).fetchall()
        connection.rollback()
    return results


def row(rows: list[tuple], *key) -> tuple:
    return next(candidate for candidate in rows if candidate[: len(key)] == key)


def test_every_figure_matches_what_the_learners_did(learners):
    results = run(learners)
    assert set(results) == {
        "case_funnel",
        "direction_distribution",
        "context_opened",
        "time_to_call",
        "left_at",
        "journey_summary",
        "dropoff_by_position",
    }
    assert row(results["case_funnel"], FIRST) == (FIRST, 3, 2, 2)
    assert row(results["direction_distribution"], FIRST, direction(FIRST, 1))[2] == 1
    assert row(results["direction_distribution"], FIRST, direction(FIRST))[2] == 1
    assert row(results["context_opened"], FIRST, "caller")[2] == 1
    assert row(results["time_to_call"], FIRST)[1] == 2
    assert results["left_at"] == [(FIRST, "chose a direction", 1)]
    assert row(results["journey_summary"], JOURNEY)[1:] == (3, 1)
    completed = [entry[3] for entry in results["dropoff_by_position"] if entry[0] == JOURNEY]
    assert completed == [2, 2, 1, 1, 1]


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
        assert row(run([visitor.owner_id])["journey_summary"], current)[1:] == (1, 0)
    finally:
        delete_owners(visitor.owner_id)


def test_the_stats_file_keeps_every_journey_in_fixture_order():
    text = STATS.read_text()
    for journey in journeys():
        listed = re.findall(rf"\('{journey.key}', (\d+), '([a-z0-9-]+)'\)", text)
        assert [key for _, key in listed] == [case.key for case in journey.cases]
        assert [int(position) for position, _ in listed] == list(range(1, len(journey.cases) + 1))
        members = re.findall(rf"\('{journey.key}', '([a-z0-9-]+)'\)", text)
        assert members == [case.key for case in journey.cases]
