import json
from uuid import uuid4

import psycopg
import pytest

from app.case_progress import OVER_TWO_HOURS_MS, retire_stale_calls
from app.db import SessionLocal
from app.practice import find_journey, journeys
from tests.support.browser import Browser, database_url, delete_owners


JOURNEY = "cancel-cleanly"
CASES = [case.key for case in find_journey(JOURNEY).cases]
FIRST = CASES[0]


def a_direction(case_key: str, index: int = 0) -> str:
    case = next(case for journey in journeys() for case in journey.cases if case.key == case_key)
    return case.directions[index].key


def rows_of(owner_id: str) -> list[tuple]:
    with psycopg.connect(database_url()) as connection:
        return connection.execute(
            "SELECT case_key, direction_key, note, seen_at IS NOT NULL, local_date, timezone "
            "FROM case_attempts WHERE session_id = %s ORDER BY created_at",
            (owner_id,),
        ).fetchall()


def submit(browser: Browser, case_key: str, direction: str, attempt_id: str | None = None, expected: int = 200, **extra) -> dict:
    body = {
        "attempt_id": attempt_id or str(uuid4()),
        "direction": direction,
        "opened_views": [],
        "elapsed_ms": 12_000,
        **extra,
    }
    response = browser.post(f"/api/cases/{case_key}/attempts", json=body)
    assert response.status_code == expected, response.text
    return response.json()


def acknowledge(browser: Browser, attempt_id: str, zone: str = "UTC", expected: int = 200) -> dict:
    response = browser.post(f"/api/attempts/{attempt_id}/seen", headers={"X-CodeCourt-Timezone": zone})
    assert response.status_code == expected, response.text
    return response.json()


def progress(browser: Browser, zone: str = "UTC") -> dict:
    response = browser.get(f"/api/journeys/{JOURNEY}", headers={"X-CodeCourt-Timezone": zone})
    assert response.status_code == 200, response.text
    return response.json()["progress"]


@pytest.fixture
def learner():
    browser = Browser()
    browser.sign_in(f"learner-{uuid4().hex[:12]}")
    yield browser
    delete_owners(browser.owner_id)


def test_a_case_is_read_at_its_own_address_and_the_journey_case_address_is_gone(learner):
    payload = learner.get(f"/api/cases/{FIRST}").json()
    assert payload["case"]["key"] == FIRST
    assert payload["case"]["position"] == 1
    assert payload["journey"]["key"] == JOURNEY
    assert payload["progress"]["steps"][0]["url"] == f"/cases/{FIRST}"
    assert learner.get(f"/api/journeys/{JOURNEY}/cases/{FIRST}").status_code == 404
    assert learner.get("/api/cases/no-such-case").status_code == 404
    submit(learner, "no-such-case", "carry", expected=404)


def test_a_guest_reads_the_journey_and_a_case_but_cannot_keep_a_call():
    guest = Browser()
    try:
        assert guest.get(f"/api/journeys/{JOURNEY}").status_code == 200
        assert guest.get(f"/api/cases/{FIRST}").status_code == 200
        refused = submit(guest, FIRST, a_direction(FIRST), expected=401)
        assert refused["detail"]["code"] == "sign_in_required"
        assert rows_of(guest.owner_id) == []
    finally:
        guest.forget()


@pytest.mark.parametrize("case_key", [case.key for journey in journeys() for case in journey.cases])
def test_nothing_from_after_the_call_reaches_the_page_before_it(learner, case_key):
    case = next(case for journey in journeys() for case in journey.cases if case.key == case_key)
    payload = learner.get(f"/api/cases/{case_key}").json()
    text = json.dumps(payload, ensure_ascii=False)
    assert payload["attempt"] is None
    assert "hint" not in payload["case"]
    assert payload["case"]["directions"] == [
        {"key": direction.key, "label": direction.label, "detail": direction.detail} for direction in case.directions
    ]
    assert "taken" not in payload["case"]
    for direction in case.directions:
        assert direction.echo not in text
    for event in case.unwind:
        assert event.title not in text
        assert event.text not in text
        for source in event.sources:
            assert source.quote not in text
            assert source.url not in text
    assert case.lesson not in text
    assert case.provenance.note not in text
    if case.illustration is not None:
        for scene in case.illustration.scenes:
            if scene.when == "after_call":
                assert scene.label not in text
                assert all(step.title not in text for step in scene.steps)
        assert "after-call" not in text


def test_the_illustration_before_the_call_offers_only_its_before_call_scenes_and_parts(learner):
    payload = learner.get("/api/cases/shared-ssl-context").json()
    illustration = payload["case"]["illustration"]
    assert illustration["label"].startswith("How a verify=True request reaches its TLS context")
    assert illustration["svg"].startswith("<svg")
    assert "client.pem" not in json.dumps(payload)
    assert [scene["key"] for scene in illustration["scenes"]] == ["before", "after"]
    assert illustration["scenes"][0]["hide"] == ["ctx-shared"]
    handed = illustration["scenes"][1]["steps"][2]
    assert handed["title"] == "Every `verify=True` request is handed that context."
    assert handed["cite"] == {"kind": "diff", "path": "src/requests/adapters.py", "side": "new", "line": 25}
    assert handed["warn"] == []


def test_the_certificate_scene_arrives_with_its_event_after_the_call(learner):
    attempt = submit(learner, "shared-ssl-context", "carry")["attempt"]
    unwind = attempt["unwind"]
    assert "client.pem" in unwind["illustration"]
    scenes = [event["scene"] for event in unwind["events"]]
    assert [scene and scene["key"] for scene in scenes] == [None, None, "certificate", None]
    certificate = scenes[2]
    assert certificate["label"] == "With a client certificate"
    assert certificate["steps"][1]["cite"] == {"kind": "view", "view": "urllib3", "line": 17}
    assert certificate["steps"][2]["warn"] == ["ctx-shared", "ctx-cert", "server", "server-cert"]


@pytest.mark.parametrize("case_key", [case.key for journey in journeys() for case in journey.cases if case.illustration is None])
def test_a_case_without_a_drawing_sends_none_before_or_after_the_call(learner, case_key):
    assert learner.get(f"/api/cases/{case_key}").json()["case"]["illustration"] is None
    unwind = submit(learner, case_key, a_direction(case_key))["attempt"]["unwind"]
    assert unwind["illustration"] is None
    assert all(event["scene"] is None for event in unwind["events"])


def test_keeping_a_call_returns_the_echo_the_unwind_and_the_note(learner):
    case = find_journey("requests-credentials").case("shared-ssl-context")
    chosen = case.directions[1]
    attempt = submit(learner, case.key, chosen.key, note="  Only if certificates never reach it  ")["attempt"]
    assert attempt["direction"] == chosen.key
    assert attempt["direction_label"] == chosen.label
    assert attempt["note"] == "Only if certificates never reach it"
    assert attempt["echo"] == chosen.echo
    assert attempt["lesson"] == case.lesson
    unwind = attempt["unwind"]
    assert unwind["heading"] == "Merged, then reverted"
    assert unwind["outcome"] == "merged_then_reverted"
    assert unwind["checked_through"] == case.record.checked_through
    assert [event["date"] for event in unwind["events"]] == ["2024-05-20", "2024-05-24", "2024-05-29", "2025-08-18"]
    crossing = unwind["events"][2]
    assert crossing["tab"] == "A certificate crosses over"
    assert crossing["sources"][0] == {
        "label": "Issue 6726",
        "url": "https://github.com/psf/requests/issues/6726",
        "quote": case.unwind[2].sources[0].quote,
        "kind": "issue",
    }
    assert {"kind": "view", "view": "urllib3", "line": 17} in crossing["cites"]
    assert any(cite["kind"] == "diff" and cite["side"] == "new" for cite in crossing["cites"])
    for retired in ("correct", "correct_answer", "result", "explanation", "number", "record"):
        assert retired not in attempt


def test_an_authored_case_unwinds_through_what_its_code_does(learner):
    attempt = submit(learner, FIRST, a_direction(FIRST))["attempt"]
    assert attempt["unwind"]["heading"] == "What this code does"
    assert attempt["unwind"]["checked_through"] is None
    [event] = attempt["unwind"]["events"]
    assert event["date"] is None
    assert event["cites"] == [{"kind": "diff", "path": "service/inference.py", "side": "new", "line": event["cites"][0]["line"]}]
    assert attempt["provenance"]["kind"] == "authored"
    assert attempt["note"] is None


def test_a_call_completes_its_case_once_it_is_seen(learner):
    attempt = submit(learner, FIRST, a_direction(FIRST))["attempt"]
    assert progress(learner)["completed"] == 0
    seen = acknowledge(learner, attempt["id"])
    assert seen["progress"]["completed"] == 1
    assert seen["progress"]["streak"] == 1
    assert seen["progress"]["next"]["key"] == CASES[1]
    assert "first_try_correct" not in seen["progress"]


def test_a_repeated_submission_and_a_repeated_acknowledgement_count_once(learner):
    attempt_id = str(uuid4())
    first = submit(learner, FIRST, a_direction(FIRST, 0), attempt_id=attempt_id)["attempt"]
    again = submit(learner, FIRST, a_direction(FIRST, 1), attempt_id=attempt_id)["attempt"]
    assert again["id"] == first["id"]
    assert again["direction"] == a_direction(FIRST, 0)
    acknowledge(learner, first["id"])
    acknowledge(learner, first["id"], zone="Asia/Tokyo")
    rows = rows_of(learner.owner_id)
    assert len(rows) == 1
    assert rows[0][5] == "UTC"
    assert progress(learner)["completed"] == 1


def test_a_case_takes_one_call_and_a_second_is_refused(learner):
    kept = submit(learner, FIRST, a_direction(FIRST, 0))["attempt"]
    refused = submit(learner, FIRST, a_direction(FIRST, 2), expected=409)
    assert refused["detail"] == "You already kept a call on this case."
    assert [row[1] for row in rows_of(learner.owner_id)] == [a_direction(FIRST, 0)]
    assert learner.get(f"/api/cases/{FIRST}").json()["attempt"]["id"] == kept["id"]


def test_an_attempt_id_cannot_be_reused_for_another_case(learner):
    attempt_id = str(uuid4())
    submit(learner, FIRST, a_direction(FIRST), attempt_id=attempt_id)
    submit(learner, CASES[1], a_direction(CASES[1]), attempt_id=attempt_id, expected=409)


def test_an_unknown_direction_or_view_a_long_note_or_a_hint_is_refused(learner):
    submit(learner, FIRST, "maybe", expected=422)
    submit(learner, FIRST, a_direction(FIRST), expected=422, opened_views=["secrets"])
    submit(learner, FIRST, a_direction(FIRST), expected=422, note="x" * 281)
    submit(learner, FIRST, a_direction(FIRST), expected=422, hint_open=True)
    assert rows_of(learner.owner_id) == []


def elapsed_of(owner_id: str) -> list[int]:
    with psycopg.connect(database_url()) as connection:
        rows = connection.execute(
            "SELECT elapsed_ms FROM case_attempts WHERE session_id = %s ORDER BY created_at", (owner_id,)
        ).fetchall()
    return [row[0] for row in rows]


def test_a_wait_of_two_hours_is_kept_and_a_longer_one_is_marked_as_over_two_hours(learner):
    submit(learner, CASES[0], a_direction(CASES[0]), elapsed_ms=7_200_000)
    submit(learner, CASES[1], a_direction(CASES[1]), elapsed_ms=30 * 86_400_000)
    assert elapsed_of(learner.owner_id) == [7_200_000, OVER_TWO_HOURS_MS]


def test_a_negative_wait_is_refused(learner):
    submit(learner, FIRST, a_direction(FIRST), expected=422, elapsed_ms=-1)
    assert rows_of(learner.owner_id) == []


def test_another_account_cannot_acknowledge_an_attempt(learner):
    attempt = submit(learner, FIRST, a_direction(FIRST))["attempt"]
    other = Browser()
    other.sign_in(f"other-{uuid4().hex[:12]}")
    try:
        acknowledge(other, attempt["id"], expected=404)
    finally:
        delete_owners(other.owner_id)
    assert progress(learner)["completed"] == 0


def test_the_day_is_the_learners_and_a_missed_day_resets_only_the_streak(learner):
    attempt = submit(learner, FIRST, a_direction(FIRST))["attempt"]
    acknowledge(learner, attempt["id"], zone="Asia/Tokyo")
    assert rows_of(learner.owner_id)[0][5] == "Asia/Tokyo"
    second = submit(learner, CASES[1], a_direction(CASES[1]))["attempt"]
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


def test_finishing_the_journey_reports_completion_and_the_next_journey_with_no_score(learner):
    for case_key in CASES:
        attempt = submit(learner, case_key, a_direction(case_key, 3))["attempt"]
        seen = acknowledge(learner, attempt["id"])
    summary = seen["progress"]
    assert summary["finished"] is True
    assert summary["completed"] == 5
    assert summary["next"] is None
    assert "first_try_correct" not in progress(learner)
    following = seen["following"]
    assert following["url"] == "/cases/aiohttp-14007-ignore-rsv1-on-websocket-control-frames"
    assert learner.get(f"/api/journeys/{JOURNEY}").json()["following"] == following
    assert learner.get(f"/api/cases/{FIRST}").json()["following"] == following


def test_no_journey_follows_until_one_is_finished_nor_after_the_last(learner):
    assert learner.get(f"/api/journeys/{JOURNEY}").json()["following"] is None
    held = [case.key for journey in journeys() for case in journey.cases]
    for case_key in held[:-1]:
        acknowledge(learner, submit(learner, case_key, a_direction(case_key))["attempt"]["id"])
    last = journeys()[-1]
    assert learner.get(f"/api/journeys/{JOURNEY}").json()["following"]["title"] == last.title
    seen = acknowledge(learner, submit(learner, held[-1], a_direction(held[-1]))["attempt"]["id"])
    assert seen["following"] is None
    assert learner.get(f"/api/journeys/{JOURNEY}").json()["following"] is None


def test_home_features_the_journey_being_worked_on_and_names_the_others(learner):
    home = learner.get("/api/home").json()
    assert home["journey"]["key"] == journeys()[0].key
    assert [other["key"] for other in home["other_journeys"]] == [journey.key for journey in journeys()[1:]]

    attempt = submit(learner, FIRST, a_direction(FIRST))["attempt"]
    acknowledge(learner, attempt["id"])
    home = learner.get("/api/home").json()
    assert home["journey"]["key"] == JOURNEY
    assert home["journey"]["progress"]["completed"] == 1
    assert home["journey"]["progress"]["next"]["url"] == f"/cases/{CASES[1]}"
    assert JOURNEY not in [other["key"] for other in home["other_journeys"]]


def test_journeys_lists_every_journey_with_its_progress(learner):
    attempt = submit(learner, FIRST, a_direction(FIRST))["attempt"]
    acknowledge(learner, attempt["id"])
    listed = learner.get("/api/journeys").json()["journeys"]
    assert [summary["key"] for summary in listed] == [journey.key for journey in journeys()]
    ours = next(summary for summary in listed if summary["key"] == JOURNEY)
    assert ours["progress"]["completed"] == 1


def test_the_export_holds_case_attempts_with_their_note_and_deletion_removes_them():
    browser = Browser()
    browser.sign_in(f"exporter-{uuid4().hex[:12]}")
    owner_id = browser.owner_id
    try:
        attempt = submit(browser, FIRST, a_direction(FIRST), opened_views=["caller"], note="Only with an owner")["attempt"]
        acknowledge(browser, attempt["id"])
        exported = browser.get("/api/account/export").json()["case_attempts"]
        assert exported[0]["case"] == FIRST
        assert exported[0]["direction"] == a_direction(FIRST)
        assert exported[0]["note"] == "Only with an owner"
        assert exported[0]["opened_views"] == ["caller"]
        assert "journey" not in exported[0]
        assert "hint_open" not in exported[0]
        deleted = browser.post("/api/account/delete", json={"confirm": "delete my activity"})
        assert deleted.status_code == 200, deleted.text
        assert rows_of(owner_id) == []
    finally:
        delete_owners(owner_id)


def test_only_the_public_catalog_names_a_challenge_the_learner_has_not_reached(learner):
    unreached = CASES[2:]
    for path in ("/api/home", f"/api/journeys/{JOURNEY}", f"/api/cases/{FIRST}"):
        text = learner.get(path).text
        for key in unreached:
            assert key not in text, (path, key)
    summary = next(entry for entry in learner.get("/api/journeys").json()["journeys"] if entry["key"] == JOURNEY)
    assert [case["key"] for case in summary["cases"]] == list(CASES)
    assert "entry_url" not in summary
    assert [step["key"] for step in summary["progress"]["steps"]] == [FIRST]
    progress = learner.get(f"/api/journeys/{JOURNEY}").json()["progress"]
    assert progress["total"] == len(CASES)
    assert [(step["key"], step["state"]) for step in progress["steps"]] == [(FIRST, "next")]

    attempt = submit(learner, FIRST, a_direction(FIRST))["attempt"]
    acknowledge(learner, attempt["id"])
    steps = learner.get(f"/api/journeys/{JOURNEY}").json()["progress"]["steps"]
    assert [(step["key"], step["state"]) for step in steps] == [(FIRST, "done"), (CASES[1], "next")]


@pytest.mark.parametrize(
    ("regrouped", "retired", "current"),
    [
        ("kubernetes-bounded-event-workers", "kubernetes-bounded-event-workers", "what-goroutines-share"),
        ("django-cache-sentinel-header", "django-cache-sentinel-header", "what-a-cache-shares"),
        ("requests-7315-preserve-leading-slashes-in-request-path-url", "requests-credentials-3", "what-a-request-sends"),
    ],
)
def test_a_call_kept_on_a_regrouped_case_counts_in_the_journey_that_holds_it_now(learner, regrouped, retired, current):
    attempt = submit(learner, regrouped, a_direction(regrouped))["attempt"]
    acknowledge(learner, attempt["id"])
    held = [case.key for case in find_journey(current).cases]
    found = learner.get(f"/api/journeys/{current}").json()["progress"]
    assert (found["completed"], found["total"]) == (1, len(held))
    assert [(step["key"], step["state"]) for step in found["steps"]] == [(held[0], "next"), (regrouped, "done")]
    assert learner.get(f"/api/journeys/{retired}").status_code == 404


@pytest.mark.parametrize("journey_key", ["what-goroutines-share", "what-a-request-sends"])
def test_the_journey_names_the_revert_only_once_the_change_it_reverts_is_done(learner, journey_key):
    *earlier, reverted, revert = [case.key for case in find_journey(journey_key).cases]
    for key in earlier:
        acknowledge(learner, submit(learner, key, a_direction(key))["attempt"]["id"])
    assert revert not in learner.get(f"/api/journeys/{journey_key}").text
    acknowledge(learner, submit(learner, reverted, a_direction(reverted))["attempt"]["id"])
    assert revert in learner.get(f"/api/journeys/{journey_key}").text


def test_entering_a_journey_opens_its_first_uncalled_challenge_and_old_addresses_go_nowhere_else(learner):
    summary = next(entry for entry in learner.get("/api/journeys").json()["journeys"] if entry["key"] == JOURNEY)
    assert summary["progress"]["next"]["url"] == f"/cases/{FIRST}"
    attempt = submit(learner, FIRST, a_direction(FIRST))["attempt"]
    acknowledge(learner, attempt["id"])
    summary = next(entry for entry in learner.get("/api/journeys").json()["journeys"] if entry["key"] == JOURNEY)
    assert summary["progress"]["next"]["url"] == f"/cases/{CASES[1]}"
    assert learner.get(f"/api/tracks/{JOURNEY}").status_code == 404
    assert learner.get("/api/archive").status_code == 404


def test_history_lists_kept_calls_newest_first(learner):
    submit(learner, FIRST, a_direction(FIRST))
    submit(learner, CASES[1], a_direction(CASES[1]))
    entries = learner.get("/api/history").json()["entries"]
    assert [entry["url"] for entry in entries] == [f"/cases/{CASES[1]}", f"/cases/{FIRST}"]
    call = entries[1]
    assert call["kind"] == "call"
    assert call["title"] == find_journey(JOURNEY).cases[0].title
    assert call["journey"] == find_journey(JOURNEY).title
    assert call["url"] == f"/cases/{FIRST}"


@pytest.mark.parametrize(("case_key", "taken", "heading"), [("shared-ssl-context", "keep", "What the project did"), ("tenant-profile-cache", "narrow", "What the requirement asks")])
def test_a_kept_call_comes_back_with_the_direction_taken_and_how_to_name_it(learner, case_key, taken, heading):
    case = next(case for journey in journeys() for case in journey.cases if case.key == case_key)
    attempt = submit(learner, case_key, a_direction(case_key))["attempt"]
    assert attempt["taken"] == {"key": taken, "label": case.direction(taken).label, "heading": heading}


def test_a_call_on_a_direction_a_case_update_retired_is_retired_so_the_rewritten_case_takes_a_new_call(learner):
    second = CASES[1]
    submit(learner, FIRST, a_direction(FIRST))
    submit(learner, second, a_direction(second))
    with psycopg.connect(database_url()) as connection:
        connection.execute("UPDATE case_attempts SET direction_key = 'retired' WHERE session_id = %s AND case_key = %s", (learner.owner_id, FIRST))
    with SessionLocal() as db:
        assert retire_stale_calls(db) >= 1
        db.commit()
    assert [row[0] for row in rows_of(learner.owner_id)] == [second]
    assert learner.get(f"/api/cases/{FIRST}").json()["attempt"] is None
    assert learner.get("/api/history").status_code == 200
    submit(learner, FIRST, a_direction(FIRST, 1))
    assert sorted(row[0] for row in rows_of(learner.owner_id)) == sorted([FIRST, second])
