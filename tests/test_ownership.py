"""Owner B reaches none of owner A's records: not by URL, not by id, not through lists, exports or aggregates."""

import httpx
import psycopg
import pytest

from tests.support.browser import BASE_URL, Browser, database_url


CASE = "netrc-hostname-lookup"
JOURNEY = "requests-credentials"
REASON = "a private reason only alice wrote"
SUBJECTS = ["alice-subject", "bob-subject"]


def forget_people() -> None:
    with psycopg.connect(database_url()) as connection:
        connection.execute("DELETE FROM accounts WHERE id IN (SELECT account_id FROM account_identities WHERE subject = ANY(%s))", (SUBJECTS,))


@pytest.fixture(scope="module")
def owners():
    forget_people()
    alice, bob = Browser(), Browser()
    alice.sign_in("alice")
    bob.sign_in("bob")
    attempt_id = alice.call(CASE, note=REASON)
    yield {"alice": alice, "bob": bob, "attempt": attempt_id}
    alice.close()
    bob.close()
    forget_people()


def secrets_of(owners: dict) -> tuple[str, ...]:
    return (owners["attempt"], REASON)


def test_another_owner_cannot_reach_a_call_by_its_id(owners):
    bob = owners["bob"]
    seen = bob.post(f"/api/attempts/{owners['attempt']}/seen")
    reported = bob.put("/api/reports", json={"attempt_id": owners["attempt"], "reason": "other", "note": REASON})

    assert [seen.status_code, reported.status_code] == [404, 404]
    assert REASON not in seen.text + reported.text


def test_the_owner_reaches_the_same_call(owners):
    assert owners["alice"].post(f"/api/attempts/{owners['attempt']}/seen").status_code == 200


@pytest.mark.parametrize(
    "path",
    [
        "/api/home",
        "/api/history",
        "/api/settings",
        "/api/archive",
        "/api/account/export",
        f"/api/cases/{CASE}",
        f"/api/journeys/{JOURNEY}",
    ],
)
def test_another_owner_sees_none_of_the_first_owners_activity(owners, path):
    text = owners["bob"].get(path).text
    for secret in secrets_of(owners):
        assert secret not in text


def test_another_owner_reads_its_own_state_on_shared_cases(owners):
    bob = owners["bob"]
    assert bob.get(f"/api/cases/{CASE}").json()["attempt"] is None
    assert bob.get("/api/settings").json() == {"calls": 0}


@pytest.mark.parametrize("path", ["/api/home", "/api/history", "/api/settings", "/api/account/export"])
def test_a_request_without_a_live_credential_is_refused(owners, path):
    response = httpx.get(f"{BASE_URL}{path}", timeout=10)
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "session_ended"


def test_unsafe_requests_need_this_credentials_token_and_this_origin(owners):
    alice, bob = owners["alice"], owners["bob"]
    url = "/api/reports"
    body = {"attempt_id": owners["attempt"], "reason": "other", "note": "forged"}

    missing = alice.client.put(url, json=body, headers={"X-CSRF-Token": ""})
    borrowed = alice.client.put(url, json=body, headers={"X-CSRF-Token": bob.me["csrf_token"]})
    foreign = alice.client.put(url, json=body, headers={"Origin": "https://evil.example"})

    assert [missing.status_code, borrowed.status_code, foreign.status_code] == [403, 403, 403]
    assert alice.get(f"/api/cases/{CASE}").json()["attempt"]["report"] is None


def test_every_private_response_names_the_owner_it_was_served_for(owners):
    alice, bob = owners["alice"], owners["bob"]
    assert alice.get("/api/history").headers["x-codecourt-owner"] == alice.me["owner"]["ref"]
    assert bob.get("/api/history").headers["x-codecourt-owner"] == bob.me["owner"]["ref"]
    assert alice.me["owner"]["ref"] != bob.me["owner"]["ref"]
    assert alice.get("/api/history").headers["cache-control"] == "no-store"
