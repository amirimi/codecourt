"""Every query in docs/track-stats.sql runs, and returns the figures a known set of learners produced.

The queries run against temporary copies of their tables that hold only this test's learners. PostgreSQL resolves
a temporary table before a permanent one of the same name, so each query runs exactly as written.
"""

import re
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest

from app.practice import find_track, tracks
from tests.support.browser import Browser, database_url, delete_owners


STATS = Path(__file__).parent.parent / "docs" / "track-stats.sql"
TRACK = "cancel-cleanly"
CASES = [case.key for case in find_track(TRACK).cases]
FIRST = CASES[0]
COPIED = ("case_attempts", "interaction_records", "investigations", "investigation_events")


def queries() -> dict[str, str]:
    blocks = re.split(r"^-- name: ", STATS.read_text(), flags=re.MULTILINE)[1:]
    return {block.split("\n", 1)[0].strip(): block.split("\n", 1)[1] for block in blocks}


def correct_key(case_key: str) -> str:
    return find_track(TRACK).case(case_key).correct_answer.key


def wrong_key(case_key: str) -> str:
    return next(answer.key for answer in find_track(TRACK).case(case_key).answers if not answer.correct)


def step(browser: Browser, kind: str, case_key: str, **detail) -> None:
    response = browser.post("/api/interactions", json={"kind": kind, "subject": case_key, "detail": {"track": TRACK, **detail}})
    assert response.status_code == 204, response.text


def answer(browser: Browser, case_key: str, key: str, hint_open: bool = False, views: list[str] | None = None) -> None:
    response = browser.post(
        f"/api/cases/{case_key}/attempts",
        json={
            "attempt_id": str(uuid4()),
            "answer": key,
            "hint_open": hint_open,
            "opened_views": views or [],
            "elapsed_ms": 10_000,
        },
    )
    assert response.status_code == 200, response.text
    seen = browser.post(f"/api/attempts/{response.json()['attempt']['id']}/seen")
    assert seen.status_code == 200, seen.text


def signed_in() -> Browser:
    browser = Browser()
    browser.sign_in(f"stats-{uuid4().hex[:12]}", keep=False)
    return browser


@pytest.fixture
def learners():
    retrier = signed_in()
    finisher = signed_in()
    leaver = Browser()
    for browser in (retrier, finisher, leaver):
        step(browser, "track_case_opened", FIRST)
    step(retrier, "track_view_opened", FIRST, view="caller")
    step(retrier, "track_hint_opened", FIRST)
    step(retrier, "track_answer_chosen", FIRST, answer=wrong_key(FIRST))
    answer(retrier, FIRST, wrong_key(FIRST), hint_open=True, views=["caller"])
    answer(retrier, FIRST, correct_key(FIRST))
    answer(retrier, CASES[1], correct_key(CASES[1]))
    for case_key in CASES:
        answer(finisher, case_key, correct_key(case_key))
    step(leaver, "track_answer_chosen", FIRST, answer=correct_key(FIRST))
    owners = [retrier.owner_id, finisher.owner_id, leaver.owner_id]
    yield owners
    delete_owners(*owners)


def run(owners: list[str]) -> dict[str, list[tuple]]:
    results = {}
    with psycopg.connect(database_url()) as connection:
        for table in COPIED:
            source = f"SELECT * FROM public.{table} WHERE session_id = ANY(%s)"
            if table == "investigation_events":
                source = (
                    "SELECT e.* FROM public.investigation_events e JOIN public.investigations i "
                    "ON i.id = e.investigation_id WHERE i.session_id = ANY(%s)"
                )
            connection.execute(f"CREATE TEMP TABLE {table} AS {source}", (owners,))
        for name, sql in queries().items():
            results[name] = connection.execute(sql).fetchall()
        connection.rollback()
    return results


def row(rows: list[tuple], *key) -> tuple:
    return next(candidate for candidate in rows if candidate[: len(key)] == key)


def test_every_figure_matches_what_the_learners_did(learners):
    results = run(learners)
    assert row(results["case_funnel"], FIRST) == (FIRST, 3, 2, 3, 2)
    assert row(results["first_try_correct"], FIRST)[1:3] == (2, 1)
    assert row(results["answer_distribution"], FIRST, wrong_key(FIRST))[2:] == (False, 1, 0)
    assert row(results["answer_distribution"], FIRST, correct_key(FIRST))[2:] == (True, 1, 1)
    assert row(results["retries"], FIRST)[1:3] == (1, 1)
    assert row(results["retries"], CASES[1])[1:3] == (0, 0)
    assert row(results["hint_usage"], FIRST)[1:] == (1, 1, 0)
    assert row(results["context_opened"], FIRST, "caller")[2] == 1
    assert row(results["time_to_first_attempt"], FIRST)[1] == 2
    assert results["left_at"] == [(FIRST, "chose an answer", 1)]
    summary = row(results["track_summary"], TRACK)
    assert summary[1:3] == (3, 1)
    assert summary[3] == {"5": 1}
    completed = [entry[3] for entry in results["dropoff_by_position"] if entry[0] == TRACK]
    assert completed == [2, 2, 1, 1, 1]


def test_the_stats_file_keeps_every_track_in_fixture_order():
    text = STATS.read_text()
    for track in tracks():
        listed = re.findall(rf"\('{track.key}', (\d), '([a-z-]+)'\)", text)
        assert [key for _, key in listed] == [case.key for case in track.cases]
        assert [int(position) for position, _ in listed] == list(range(1, len(track.cases) + 1))
        members = re.findall(rf"\('{track.key}', '([a-z-]+)'\)", text)
        assert members == [case.key for case in track.cases]
