import psycopg
import pytest

from app.interactions import MAX_RECORDS_PER_OWNER
from tests.support.browser import Browser, database_url


CASE = "netrc-hostname-lookup"
JOURNEY = "requests-credentials"
SUBJECTS = ["alice-subject"]


def records(owner_id: str) -> list[tuple]:
    with psycopg.connect(database_url()) as connection:
        return connection.execute(
            "SELECT kind, subject, detail::text FROM interaction_records WHERE session_id = %s ORDER BY created_at, id",
            (owner_id,),
        ).fetchall()


@pytest.fixture
def guest():
    browser = Browser()
    yield browser
    browser.forget()
    with psycopg.connect(database_url()) as connection:
        connection.execute("DELETE FROM accounts WHERE id IN (SELECT account_id FROM account_identities WHERE subject = ANY(%s))", (SUBJECTS,))


def test_a_guest_step_is_recorded_with_its_subject_and_nothing_identifying(guest):
    steps = (
        ("visit", None, {}),
        ("journey_case_opened", CASE, {"journey": JOURNEY}),
        ("journey_view_opened", CASE, {"journey": JOURNEY, "view": "caller"}),
    )
    for kind, subject, detail in steps:
        assert guest.post("/api/interactions", json={"kind": kind, "subject": subject, "detail": detail}).status_code == 204
    assert records(guest.owner_id) == [
        ("visit", None, "{}"),
        ("journey_case_opened", CASE, '{"journey": "requests-credentials"}'),
        ("journey_view_opened", CASE, '{"journey": "requests-credentials", "view": "caller"}'),
    ]


@pytest.mark.parametrize(
    "body",
    [
        {"kind": "sign_in_completed", "subject": None, "detail": {}},
        {"kind": "anything", "subject": None, "detail": {}},
        {"kind": "case_opened", "subject": CASE, "detail": {}},
        {"kind": "journey_case_opened", "subject": "Not A Slug!", "detail": {}},
        {"kind": "journey_case_opened", "subject": CASE, "detail": {"nested": {"x": 1}}},
        {"kind": "journey_case_opened", "subject": CASE, "detail": {f"k{index}": index for index in range(9)}},
        {"kind": "journey_case_opened", "subject": CASE, "detail": {"long": "x" * 201}},
    ],
)
def test_a_step_the_page_may_not_record_is_refused(guest, body):
    assert guest.post("/api/interactions", json=body).status_code == 422
    assert records(guest.owner_id) == []


def test_recording_stops_at_the_per_owner_cap(guest):
    with psycopg.connect(database_url()) as connection:
        connection.execute(
            "INSERT INTO interaction_records (id, session_id, kind, subject, detail, created_at) "
            "SELECT gen_random_uuid()::text, %s, 'visit', NULL, '{}', now() FROM generate_series(1, %s)",
            (guest.owner_id, MAX_RECORDS_PER_OWNER),
        )
    assert guest.post("/api/interactions", json={"kind": "visit", "subject": None, "detail": {}}).status_code == 204
    assert len(records(guest.owner_id)) == MAX_RECORDS_PER_OWNER


def test_a_guests_records_follow_it_into_an_account_and_sign_in_is_recorded(guest):
    guest.post("/api/interactions", json={"kind": "journey_case_opened", "subject": CASE, "detail": {}})
    account = Browser()
    try:
        account.sign_in("alice", keep=False)
        guest.sign_in("alice", keep=True)
        kinds = [kind for kind, _, _ in records(guest.owner_id)]
        assert "journey_case_opened" in kinds
        assert kinds[-1] == "sign_in_completed"
        assert records(guest.owner_id)[-1][2] == '{"method": "redirect", "claim": "merged"}'
        exported = guest.get("/api/account/export").json()
        assert [entry["kind"] for entry in exported["interactions"]] == kinds
        owner_id = guest.owner_id
        assert guest.post("/api/account/delete", json={"confirm": "delete my activity"}).status_code == 200
        assert records(owner_id) == []
    finally:
        account.close()
