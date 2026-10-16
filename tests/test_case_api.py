import json
from uuid import uuid4

import psycopg
import pytest

from app.practice import find_track, tracks
from tests.support.browser import Browser, database_url, delete_owners


TRACK = "cancel-cleanly"
CASES = [case.key for case in find_track(TRACK).cases]
FIRST = CASES[0]


def correct_key(case_key: str) -> str:
    return find_track(TRACK).case(case_key).correct_answer.key


def wrong_key(case_key: str) -> str:
    return next(answer.key for answer in find_track(TRACK).case(case_key).answers if not answer.correct)


def rows_of(owner_id: str) -> list[tuple]:
    with psycopg.connect(database_url()) as connection:
        return connection.execute(
            "SELECT case_key, number, answer_key, correct, seen_at IS NOT NULL, local_date, timezone "
            "FROM case_attempts WHERE session_id = %s ORDER BY created_at, number",
            (owner_id,),
        ).fetchall()


def submit(browser: Browser, case_key: str, answer: str, attempt_id: str | None = None, expected: int = 200, **extra) -> dict:
    body = {
        "attempt_id": attempt_id or str(uuid4()),
        "answer": answer,
        "hint_open": False,
        "opened_views": [],
        "elapsed_ms": 12_000,
        **extra,
    }
    response = browser.post(f"/api/cases/{case_key}/attempts", json=body)
    assert response.status_code == expected, response.text
    return response.json()


def acknowledge(browser: Browser, attempt_id: str, zone: str = "UTC", expected: int = 200) -> dict:
    response = browser.post(f"/api/attempts/{attempt_id}/seen", headers={"X-LiCode-Timezone": zone})
    assert response.status_code == expected, response.text
    return response.json()


def progress(browser: Browser, zone: str = "UTC") -> dict:
    response = browser.get(f"/api/tracks/{TRACK}", headers={"X-LiCode-Timezone": zone})
    assert response.status_code == 200, response.text
    return response.json()["progress"]


@pytest.fixture
def learner():
    browser = Browser()
    browser.sign_in(f"learner-{uuid4().hex[:12]}", keep=False)
    yield browser
    delete_owners(browser.owner_id)


def test_a_case_is_read_at_its_own_address_and_the_track_case_address_is_gone(learner):
    payload = learner.get(f"/api/cases/{FIRST}").json()
    assert payload["case"]["key"] == FIRST
    assert payload["case"]["position"] == 1
    assert payload["track"]["key"] == TRACK
    assert payload["progress"]["steps"][0]["url"] == f"/cases/{FIRST}"
    assert learner.get(f"/api/tracks/{TRACK}/cases/{FIRST}").status_code == 404
    assert learner.get("/api/cases/no-such-case").status_code == 404
    submit(learner, "no-such-case", "sound", expected=404)


def test_a_guest_reads_the_track_and_a_case_but_cannot_submit():
    guest = Browser()
    try:
        assert guest.get(f"/api/tracks/{TRACK}").status_code == 200
        assert guest.get(f"/api/cases/{FIRST}").status_code == 200
        refused = submit(guest, FIRST, correct_key(FIRST), expected=401)
        assert refused["detail"]["code"] == "sign_in_required"
        assert rows_of(guest.owner_id) == []
    finally:
        guest.forget()


def test_the_case_payload_carries_no_answer_key_before_an_attempt(learner):
    payload = learner.get(f"/api/cases/{FIRST}").json()
    text = json.dumps(payload)
    case = find_track(TRACK).case(FIRST)
    assert payload["latest"] is None
    assert '"correct"' not in text
    for answer in case.answers:
        assert answer.result not in text
        assert answer.explanation not in text
    assert case.provenance.note not in text
    assert [answer["key"] for answer in payload["case"]["answers"]] == [answer.key for answer in case.answers]


def test_the_lesson_and_the_record_appear_only_in_an_attempt(learner):
    case = find_track(TRACK).case(CASES[1])
    assert case.record is not None
    before = json.dumps(learner.get(f"/api/cases/{CASES[1]}").json())
    assert case.lesson not in before
    assert case.record.summary not in before
    attempt = submit(learner, CASES[1], correct_key(CASES[1]))["attempt"]
    assert attempt["lesson"] == case.lesson
    assert attempt["record"]["outcome_label"] == "Merged"
    assert attempt["record"]["evidence"][0]["url"].startswith("https://")
    assert "base" not in attempt["record"]
    assert "review_notes" not in attempt["record"]


def test_a_wrong_answer_shows_its_explanation_and_completes_once_it_is_seen(learner):
    attempt = submit(learner, FIRST, wrong_key(FIRST))["attempt"]
    assert attempt["correct"] is False
    assert attempt["result"].startswith("Not quite.")
    assert attempt["cites"]
    assert attempt["provenance"]["kind"] == "authored"
    assert progress(learner)["completed"] == 0
    seen = acknowledge(learner, attempt["id"])
    assert seen["progress"]["completed"] == 1
    assert seen["progress"]["streak"] == 1
    assert seen["progress"]["next"]["key"] == CASES[1]


def test_a_correct_answer_reads_as_a_catch(learner):
    attempt = submit(learner, FIRST, correct_key(FIRST))["attempt"]
    assert attempt["correct"] is True
    assert attempt["result"] == "Good catch. That worker would keep running."


def test_a_repeated_submission_and_a_repeated_acknowledgement_count_once(learner):
    attempt_id = str(uuid4())
    first = submit(learner, FIRST, wrong_key(FIRST), attempt_id=attempt_id)["attempt"]
    again = submit(learner, FIRST, correct_key(FIRST), attempt_id=attempt_id)["attempt"]
    assert again["id"] == first["id"]
    assert again["correct"] is False
    acknowledge(learner, first["id"])
    acknowledge(learner, first["id"], zone="Asia/Tokyo")
    rows = rows_of(learner.owner_id)
    assert len(rows) == 1
    assert rows[0][6] == "UTC"
    assert progress(learner)["completed"] == 1


def test_an_attempt_id_cannot_be_reused_for_another_case(learner):
    attempt_id = str(uuid4())
    submit(learner, FIRST, wrong_key(FIRST), attempt_id=attempt_id)
    submit(learner, CASES[1], wrong_key(CASES[1]), attempt_id=attempt_id, expected=409)


def test_a_retry_adds_an_attempt_keeps_the_first_and_leaves_completion_alone(learner):
    first = submit(learner, FIRST, wrong_key(FIRST))["attempt"]
    acknowledge(learner, first["id"])
    retry = submit(learner, FIRST, correct_key(FIRST))["attempt"]
    acknowledge(learner, retry["id"])
    rows = rows_of(learner.owner_id)
    assert [(row[1], row[3]) for row in rows] == [(1, False), (2, True)]
    assert retry["number"] == 2
    summary = progress(learner)
    assert summary["completed"] == 1
    assert summary["first_try_correct"] == 0
    latest = learner.get(f"/api/cases/{FIRST}").json()["latest"]
    assert latest["id"] == retry["id"]


def test_an_unknown_answer_or_view_is_refused(learner):
    submit(learner, FIRST, "maybe", expected=422)
    submit(learner, FIRST, correct_key(FIRST), expected=422, opened_views=["secrets"])
    assert rows_of(learner.owner_id) == []


def test_another_account_cannot_acknowledge_an_attempt(learner):
    attempt = submit(learner, FIRST, wrong_key(FIRST))["attempt"]
    other = Browser()
    other.sign_in(f"other-{uuid4().hex[:12]}", keep=False)
    try:
        acknowledge(other, attempt["id"], expected=404)
    finally:
        delete_owners(other.owner_id)
    assert progress(learner)["completed"] == 0


def test_the_day_is_the_learners_and_a_missed_day_resets_only_the_streak(learner):
    attempt = submit(learner, FIRST, correct_key(FIRST))["attempt"]
    acknowledge(learner, attempt["id"], zone="Asia/Tokyo")
    assert rows_of(learner.owner_id)[0][6] == "Asia/Tokyo"
    second = submit(learner, CASES[1], correct_key(CASES[1]))["attempt"]
    acknowledge(learner, second["id"], zone="Asia/Tokyo")
    with psycopg.connect(database_url()) as connection:
        connection.execute(
            "UPDATE case_attempts SET local_date = local_date - 1 WHERE session_id = %s AND case_key = %s",
            (learner.owner_id, FIRST),
        )
    assert progress(learner, zone="Asia/Tokyo")["streak"] == 2
    with psycopg.connect(database_url()) as connection:
        connection.execute(
            "UPDATE case_attempts SET local_date = local_date - 3 WHERE session_id = %s", (learner.owner_id,)
        )
    summary = progress(learner, zone="Asia/Tokyo")
    assert summary["streak"] == 0
    assert summary["completed"] == 2


def test_finishing_the_track_reports_the_first_attempt_result_and_the_next_step(learner):
    for index, case_key in enumerate(CASES):
        answer = correct_key(case_key)
        if index == 2:
            answer = wrong_key(case_key)
        attempt = submit(learner, case_key, answer)["attempt"]
        seen = acknowledge(learner, attempt["id"])
    retry = submit(learner, CASES[2], correct_key(CASES[2]))["attempt"]
    acknowledge(learner, retry["id"])
    summary = seen["progress"]
    assert summary["finished"] is True
    assert summary["completed"] == 5
    assert summary["next"] is None
    final = progress(learner)
    assert final["first_try_correct"] == 4
    track = learner.get(f"/api/tracks/{TRACK}").json()["track"]
    assert track["next_step"]["url"] == "/investigate/inference-request-cancellation"


def test_home_features_the_track_being_worked_on_and_names_the_others(learner):
    home = learner.get("/api/home").json()
    assert home["track"]["key"] == tracks()[0].key
    assert [other["key"] for other in home["other_tracks"]] == [track.key for track in tracks()[1:]]

    attempt = submit(learner, FIRST, correct_key(FIRST))["attempt"]
    acknowledge(learner, attempt["id"])
    home = learner.get("/api/home").json()
    assert home["track"]["key"] == TRACK
    assert home["track"]["progress"]["completed"] == 1
    assert home["track"]["progress"]["next"]["url"] == f"/cases/{CASES[1]}"
    assert TRACK not in [other["key"] for other in home["other_tracks"]]


def test_archive_lists_every_track_with_its_progress(learner):
    attempt = submit(learner, FIRST, correct_key(FIRST))["attempt"]
    acknowledge(learner, attempt["id"])
    listed = learner.get("/api/archive").json()["tracks"]
    assert [summary["key"] for summary in listed] == [track.key for track in tracks()]
    ours = next(summary for summary in listed if summary["key"] == TRACK)
    assert ours["progress"]["completed"] == 1


def test_past_the_attempt_cap_the_result_still_shows_and_nothing_more_is_stored(learner):
    for _ in range(20):
        submit(learner, FIRST, wrong_key(FIRST))
    over = submit(learner, FIRST, correct_key(FIRST))["attempt"]
    assert over["id"] is None
    assert over["correct"] is True
    assert len(rows_of(learner.owner_id)) == 20


def test_the_export_holds_case_attempts_and_deletion_removes_them():
    browser = Browser()
    browser.sign_in(f"exporter-{uuid4().hex[:12]}", keep=False)
    owner_id = browser.owner_id
    try:
        attempt = submit(browser, FIRST, correct_key(FIRST), hint_open=True, opened_views=["caller"])["attempt"]
        acknowledge(browser, attempt["id"])
        exported = browser.get("/api/account/export").json()["case_attempts"]
        assert exported[0]["case"] == FIRST
        assert "track" not in exported[0]
        assert exported[0]["hint_open"] is True
        assert exported[0]["opened_views"] == ["caller"]
        deleted = browser.post("/api/account/delete", json={"confirm": "delete my activity"})
        assert deleted.status_code == 200, deleted.text
        assert rows_of(owner_id) == []
    finally:
        delete_owners(owner_id)
