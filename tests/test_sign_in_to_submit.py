import psycopg

from tests.support.browser import Browser, database_url, delete_owners


ITEM = "kubernetes-bounded-event-workers"
CASE = "inference-request-cancellation"


def judgments_of(owner_id: str) -> list[tuple]:
    with psycopg.connect(database_url()) as connection:
        return connection.execute(
            "SELECT decision, reason, confidence FROM judgments WHERE session_id = %s", (owner_id,)
        ).fetchall()


def test_a_guest_can_read_a_case_but_not_submit_a_judgment():
    guest = Browser()
    try:
        assert guest.get(f"/api/items/{ITEM}").status_code == 200
        refused = guest.post(
            f"/api/items/{ITEM}/judgments",
            json={"decision": "merge", "reason": "fine", "confidence": 2, "time_to_judgment_ms": 9_000, "opened_contexts": []},
        )
        assert refused.status_code == 401
        assert refused.json()["detail"] == {"code": "sign_in_required", "message": "Sign in to submit your answer."}
        assert judgments_of(guest.owner_id) == []
    finally:
        guest.forget()


def test_a_signed_in_answer_is_submitted_once_with_its_reason_and_confidence_and_the_outcome_follows():
    browser = Browser()
    browser.sign_in("submitter-subject", keep=False)
    try:
        browser.judge(ITEM, "request_changes", reason="the lock is released too early")
        assert judgments_of(browser.owner_id) == [("request_changes", "the lock is released too early", 3)]
        outcome = browser.get(f"/api/items/{ITEM}/reveal").json()
        assert outcome["judgment"]["reason"] == "the lock is released too early"
        assert outcome["next_url"].startswith("/items/")
        assert browser.post("/api/judgments/anything/reflection", json={}).status_code in (404, 405)
        browser.judge(ITEM, "merge", expected=409)
    finally:
        delete_owners(browser.owner_id)


def test_an_investigation_call_needs_an_account_but_every_other_step_stays_open_to_guests():
    guest = Browser()
    try:
        investigation_id = guest.open(CASE)["investigation"]["id"]
        guest.command(investigation_id, {"kind": "skip_prediction"})
        guest.run(investigation_id, "cancel")
        refused = guest.command(investigation_id, {"kind": "decide", "decision": "merge"}, expected=401)
        assert refused["detail"]["code"] == "sign_in_required"
        run = guest.get(f"/api/investigations/{investigation_id}").json()["investigation"]["runs"][-1]
        guest.command(investigation_id, {"kind": "keep", "run": run["seq"]})
        guest.sign_in("caller-subject", keep=True)
        decided = guest.command(investigation_id, {"kind": "decide", "decision": "request_changes"})
        assert decided["investigation"]["call"]["status"] == "current"
    finally:
        delete_owners(guest.owner_id)
