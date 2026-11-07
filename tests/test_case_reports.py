"""Case reports: one per submission, replaced in place, only on the owner's own answers, exported and deleted with them."""

import re
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest

from app.case_reports import MAX_REPORTS_PER_OWNER
from app.practice import find_track
from tests.support.browser import Browser, database_url, delete_owners


QUERIES = Path(__file__).parent.parent / "docs" / "case-reports.sql"
ITEM = "kubernetes-bounded-event-workers"
TRACK = "cancel-cleanly"
CASE = find_track(TRACK).cases[0].key
OTHER_CASE = find_track(TRACK).cases[1].key


def signed_in() -> Browser:
    browser = Browser()
    browser.sign_in(f"reporter-{uuid4().hex[:12]}", keep=False)
    return browser


@pytest.fixture
def people():
    owners: list[str] = []

    def make() -> Browser:
        browser = signed_in()
        owners.append(browser.owner_id)
        return browser

    yield make
    delete_owners(*owners)


def attempt(browser: Browser, client_id: str | None = None, case_key: str = CASE) -> dict:
    response = browser.post(
        f"/api/cases/{case_key}/attempts",
        json={
            "attempt_id": client_id or str(uuid4()),
            "direction": find_track(TRACK).case(case_key).directions[0].key,
            "opened_views": [],
            "elapsed_ms": 9_000,
        },
    )
    assert response.status_code == 200, response.text
    return response.json()["attempt"]


def report(browser: Browser, body: dict, expected: int = 200) -> dict:
    response = browser.put("/api/reports", json=body)
    assert response.status_code == expected, response.text
    return response.json()


def stored(owner_id: str) -> list[tuple]:
    with psycopg.connect(database_url()) as connection:
        return connection.execute(
            "SELECT judgment_id, attempt_id, reason, note FROM case_reports WHERE session_id = %s", (owner_id,)
        ).fetchall()


def test_a_practice_report_is_kept_once_and_replaced_in_place(people):
    alice = people()
    judgment_id = alice.judge(ITEM)
    assert alice.get(f"/api/items/{ITEM}/reveal").json()["report"] is None

    sent = report(alice, {"judgment_id": judgment_id, "reason": "record_wrong"})
    assert sent["report"] == {"reason": "record_wrong", "note": None}
    report(alice, {"judgment_id": judgment_id, "reason": "several_answers", "note": "  Both calls hold.  "})

    assert alice.get(f"/api/items/{ITEM}/reveal").json()["report"] == {"reason": "several_answers", "note": "Both calls hold."}
    assert stored(alice.owner_id) == [(judgment_id, None, "several_answers", "Both calls hold.")]


def test_a_track_report_follows_its_attempt_into_every_payload(people):
    alice = people()
    client_id = str(uuid4())
    first = attempt(alice, client_id)
    assert first["report"] is None

    report(alice, {"attempt_id": first["id"], "reason": "too_much_context"})

    kept = alice.get(f"/api/cases/{CASE}").json()["attempt"]
    assert kept["report"] == {"reason": "too_much_context", "note": None}
    assert attempt(alice, client_id)["report"] == {"reason": "too_much_context", "note": None}
    assert attempt(alice, case_key=OTHER_CASE)["report"] is None


def test_a_track_report_cannot_say_more_than_one_answer_holds(people):
    alice = people()
    kept = attempt(alice)
    report(alice, {"attempt_id": kept["id"], "reason": "several_answers"}, expected=422)
    assert stored(alice.owner_id) == []


@pytest.mark.parametrize(
    "body",
    [
        {"reason": "other"},
        {"reason": "other", "note": "   "},
        {"reason": "angry"},
        {"reason": "record_wrong", "note": "x" * 601},
        {"reason": "record_wrong", "attempt_id": "both"},
        {"reason": "record_wrong", "judgment_id": None},
    ],
)
def test_a_malformed_report_is_refused(people, body):
    alice = people()
    judgment_id = alice.judge(ITEM)
    if "judgment_id" not in body:
        body = {"judgment_id": judgment_id, **body}
    report(alice, body, expected=422)
    assert stored(alice.owner_id) == []


def test_something_else_with_a_note_is_kept(people):
    alice = people()
    judgment_id = alice.judge(ITEM)
    report(alice, {"judgment_id": judgment_id, "reason": "other", "note": "The diff is cut short."})
    assert stored(alice.owner_id) == [(judgment_id, None, "other", "The diff is cut short.")]


def test_nobody_reports_on_an_answer_they_do_not_hold(people):
    alice, bob = people(), people()
    judgment_id = alice.judge(ITEM)
    attempt_id = attempt(alice)["id"]
    report(bob, {"judgment_id": judgment_id, "reason": "record_wrong"}, expected=404)
    report(bob, {"attempt_id": attempt_id, "reason": "record_wrong"}, expected=404)
    report(bob, {"attempt_id": str(uuid4()), "reason": "record_wrong"}, expected=404)
    guest = Browser()
    response = guest.put("/api/reports", json={"judgment_id": judgment_id, "reason": "record_wrong"})
    assert response.status_code == 401
    guest.forget()
    assert stored(alice.owner_id) == [] and stored(bob.owner_id) == []


def test_past_the_owner_cap_a_new_report_is_refused_and_a_kept_one_still_changes(people):
    alice = people()
    kept = attempt(alice)["id"]
    report(alice, {"attempt_id": kept, "reason": "record_wrong"})
    with psycopg.connect(database_url()) as connection:
        for number in range(MAX_REPORTS_PER_OWNER - 1):
            attempt_id = str(uuid4())
            connection.execute(
                "INSERT INTO case_attempts (id, session_id, client_id, case_key, direction_key, opened_views, "
                "elapsed_ms, created_at) VALUES (%s, %s, %s, %s, 'filler', '[]', 0, now())",
                (attempt_id, alice.owner_id, str(uuid4()), f"filler-{number}"),
            )
            connection.execute(
                "INSERT INTO case_reports (id, session_id, attempt_id, reason, created_at, updated_at) "
                "VALUES (%s, %s, %s, 'record_wrong', now(), now())",
                (str(uuid4()), alice.owner_id, attempt_id),
            )
    fresh = attempt(alice, case_key=OTHER_CASE)["id"]

    report(alice, {"attempt_id": fresh, "reason": "record_wrong"}, expected=429)
    report(alice, {"attempt_id": kept, "reason": "too_much_context"})

    assert len(stored(alice.owner_id)) == MAX_REPORTS_PER_OWNER


def test_reports_leave_in_the_export_and_go_with_the_account(people):
    alice = people()
    judgment_id = alice.judge(ITEM)
    attempt_id = attempt(alice)["id"]
    report(alice, {"judgment_id": judgment_id, "reason": "other", "note": "alice's private note"})
    report(alice, {"attempt_id": attempt_id, "reason": "record_wrong"})

    exported = alice.get("/api/account/export").json()["reports"]
    assert [(entry["case"], entry["reason"], entry["note"]) for entry in exported] == [
        (ITEM, "other", "alice's private note"),
        (CASE, "record_wrong", None),
    ]
    owner_id = alice.owner_id
    deleted = alice.post("/api/account/delete", json={"confirm": "delete my activity"})
    assert deleted.status_code == 200, deleted.text
    assert stored(owner_id) == []


def queries() -> dict[str, str]:
    blocks = re.split(r"^-- name: ", QUERIES.read_text(), flags=re.MULTILINE)[1:]
    return {block.split("\n", 1)[0].strip(): block.split("\n", 1)[1] for block in blocks}


def test_the_reports_file_reads_reports_per_case(people):
    alice, bob = people(), people()
    report(alice, {"judgment_id": alice.judge(ITEM), "reason": "record_wrong"})
    report(bob, {"judgment_id": bob.judge(ITEM), "reason": "other", "note": "bob's note"})
    report(alice, {"attempt_id": attempt(alice)["id"], "reason": "too_much_context"})
    owners = [alice.owner_id, bob.owner_id]

    results = {}
    with psycopg.connect(database_url()) as connection:
        for table in ("case_reports", "judgments", "case_attempts"):
            connection.execute(f"CREATE TEMP TABLE {table} AS SELECT * FROM public.{table} WHERE session_id = ANY(%s)", (owners,))
        for name, sql in queries().items():
            results[name] = connection.execute(sql).fetchall()
        connection.rollback()

    assert sorted(results["reports_per_case"]) == [
        (ITEM, 2, 1, 0, 0, 1),
        (CASE, 1, 0, 0, 1, 0),
    ]
    assert [(entry[0], entry[1], entry[2]) for entry in results["notes"]] == [(ITEM, "other", "bob's note")]
