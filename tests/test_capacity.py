from uuid import uuid4

import psycopg
import pytest

from app.capacity import (
    MAX_EVENTS_PER_INVESTIGATION,
    MAX_EVENTS_PER_OWNER,
    MAX_INVESTIGATIONS_PER_OWNER,
    CapacityReached,
    Usage,
    fits_together,
    refuse_event,
    refuse_investigation,
)
from tests.support.browser import Browser, database_url
from tests.support.storage import add_events, add_investigations, event_count


CASE = "inference-request-cancellation"


def test_the_caps_leave_room_far_beyond_real_use():
    assert (MAX_EVENTS_PER_INVESTIGATION, MAX_EVENTS_PER_OWNER, MAX_INVESTIGATIONS_PER_OWNER) == (250, 750, 30)


def test_an_event_is_refused_at_either_event_cap():
    refuse_event(MAX_EVENTS_PER_INVESTIGATION - 1, Usage(investigations=1, events=MAX_EVENTS_PER_OWNER - 1))
    with pytest.raises(CapacityReached, match="This investigation holds"):
        refuse_event(MAX_EVENTS_PER_INVESTIGATION, Usage(investigations=1, events=MAX_EVENTS_PER_INVESTIGATION))
    with pytest.raises(CapacityReached, match="across your investigations"):
        refuse_event(10, Usage(investigations=4, events=MAX_EVENTS_PER_OWNER))


def test_an_investigation_is_refused_at_the_investigation_cap():
    refuse_investigation(Usage(investigations=MAX_INVESTIGATIONS_PER_OWNER - 1, events=0))
    with pytest.raises(CapacityReached, match="investigations"):
        refuse_investigation(Usage(investigations=MAX_INVESTIGATIONS_PER_OWNER, events=0))


def test_two_owners_fit_together_only_within_both_owner_caps():
    assert fits_together(Usage(10, MAX_EVENTS_PER_OWNER - 50), Usage(1, 50))
    assert not fits_together(Usage(10, MAX_EVENTS_PER_OWNER - 50), Usage(1, 51))
    assert not fits_together(Usage(MAX_INVESTIGATIONS_PER_OWNER - 5, 0), Usage(6, 0))


def refused(response) -> str:
    assert response.status_code == 409, response.text
    detail = response.json()["detail"]
    assert detail["code"] == "limit_reached"
    return detail["message"]


def test_an_investigation_at_its_cap_refuses_commands_and_runs_and_records_nothing():
    browser = Browser()
    browser.sign_in(f"capped-{uuid4().hex[:12]}", keep=False)
    try:
        investigation_id = browser.open(CASE)["investigation"]["id"]
        browser.command(investigation_id, {"kind": "skip_prediction"})
        add_events(investigation_id, MAX_EVENTS_PER_INVESTIGATION - 1)
        browser.views.pop(investigation_id)
        view = browser.view_of(investigation_id)
        message = refused(
            browser.post(
                f"/api/investigations/{investigation_id}/commands",
                json={"kind": "decide", "decision": "merge", "view": view},
            )
        )
        assert "Start over" in message
        refused(browser.post(f"/api/investigations/{investigation_id}/runs/prepare", json={"check": "cancel", "view": view}))
        assert event_count(investigation_id) == MAX_EVENTS_PER_INVESTIGATION
        assert browser.get(f"/api/investigations/{investigation_id}").status_code == 200
    finally:
        browser.discard()


def test_an_owner_at_the_event_cap_records_nothing_in_any_investigation():
    browser = Browser()
    browser.sign_in(f"capped-{uuid4().hex[:12]}", keep=False)
    try:
        investigation_id = browser.open(CASE)["investigation"]["id"]
        browser.command(investigation_id, {"kind": "skip_prediction"})
        add_investigations(browser.owner_id, 3, events_each=MAX_EVENTS_PER_OWNER // 3)
        browser.views.pop(investigation_id)
        refused(
            browser.post(
                f"/api/investigations/{investigation_id}/commands",
                json={"kind": "decide", "decision": "merge", "view": browser.view_of(investigation_id)},
            )
        )
        assert event_count(investigation_id) == 1
        assert browser.get("/api/history").status_code == 200
    finally:
        browser.discard()


def test_start_over_is_refused_at_the_investigation_cap():
    browser = Browser()
    try:
        browser.open(CASE)
        add_investigations(browser.owner_id, MAX_INVESTIGATIONS_PER_OWNER - 1)
        refused(browser.post(f"/api/cases/{CASE}/investigations"))
        with psycopg.connect(database_url()) as connection:
            count = connection.execute(
                "SELECT count(*) FROM investigations WHERE session_id = %s", (browser.owner_id,)
            ).fetchone()[0]
        assert count == MAX_INVESTIGATIONS_PER_OWNER
    finally:
        browser.discard()
