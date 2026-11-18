"""Owner B reaches none of owner A's records: not by URL, not by id, not through lists, exports or aggregates."""

import httpx
import psycopg
import pytest

from app.runtime import pinned_runtime
from tests.support.browser import BASE_URL, Browser, database_url


CASE = "netrc-hostname-lookup"
JOURNEY = "requests-credentials"
TENANT = "tenant-profile-cache"
REASON = "a private reason only alice wrote"
SUBJECTS = ["alice-subject", "bob-subject"]


def forget_people() -> None:
    with psycopg.connect(database_url()) as connection:
        connection.execute("DELETE FROM accounts WHERE id IN (SELECT account_id FROM account_identities WHERE subject = ANY(%s))", (SUBJECTS,))


@pytest.fixture(scope="module")
def owners():
    forget_people()
    alice, bob = Browser(), Browser()
    alice.sign_in("alice", keep=False)
    bob.sign_in("bob", keep=False)
    attempt_id = alice.call(CASE, note=REASON)
    investigation_id = alice.open(TENANT)["investigation"]["id"]
    alice.command(investigation_id, {"kind": "predict", "expectation": "leaks", "confidence": 4, "note": REASON})
    run = alice.run(investigation_id, "two_tenants")["investigation"]["runs"][-1]
    check_id = alice.command(investigation_id, {"kind": "keep", "run": run["seq"]})["event"]["id"]
    yield {
        "alice": alice,
        "bob": bob,
        "attempt": attempt_id,
        "investigation": investigation_id,
        "check": check_id,
        "view": alice.views[investigation_id],
    }
    alice.close()
    bob.close()
    forget_people()


EXECUTION = {
    "script_sha256": "0" * 64,
    "runtime": pinned_runtime().record(),
    "duration_ms": 1,
    "result": {"kind": "timed_out"},
}


def secrets_of(owners: dict) -> tuple[str, ...]:
    return (owners["attempt"], owners["investigation"], owners["check"], REASON)


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/api/investigations/{investigation}"),
        ("POST", "/api/investigations/{investigation}/commands"),
        ("POST", "/api/investigations/{investigation}/runs/prepare"),
        ("GET", "/api/checks/{check}"),
        ("POST", "/api/checks/{check}/reproduce"),
        ("GET", "/api/checks/{check}/record.json"),
        ("GET", "/api/checks/{check}/check.py"),
    ],
)
def test_another_owner_cannot_reach_a_record_by_its_id(owners, method, path):
    url = path.format(**owners)
    body = {"kind": "skip_prediction", "view": owners["view"]}
    if "prepare" in path:
        body = {"check": "two_tenants", "view": owners["view"]}
    if "reproduce" in path:
        body = {"execution": EXECUTION}

    response = owners["bob"].client.request(method, url, json=body if method == "POST" else None)

    assert response.status_code == 404
    assert REASON not in response.text


@pytest.mark.parametrize(
    "path",
    [
        "/api/investigations/{investigation}",
        "/api/checks/{check}",
        "/api/checks/{check}/record.json",
        "/api/checks/{check}/check.py",
    ],
)
def test_the_owner_reaches_the_same_records(owners, path):
    assert owners["alice"].get(path.format(**owners)).status_code == 200


@pytest.mark.parametrize(
    "path",
    [
        "/api/home",
        "/api/history",
        "/api/patterns",
        "/api/settings",
        "/api/investigate",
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
    assert bob.get("/api/settings").json()["activity"] == {"calls": 0, "investigations": 0, "kept_checks": 0}


@pytest.mark.parametrize(
    "path", ["/api/home", "/api/history", "/api/settings", "/api/investigations/{investigation}", "/api/account/export"]
)
def test_a_request_without_a_live_credential_is_refused(owners, path):
    response = httpx.get(f"{BASE_URL}{path.format(**owners)}", timeout=10)
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "session_ended"


def test_unsafe_requests_need_this_credentials_token_and_this_origin(owners):
    alice, bob = owners["alice"], owners["bob"]
    url = f"/api/investigations/{owners['investigation']}/commands"
    body = {"kind": "skip_prediction", "view": owners["view"]}

    missing = alice.client.post(url, json=body, headers={"X-CSRF-Token": ""})
    borrowed = alice.client.post(url, json=body, headers={"X-CSRF-Token": bob.me["csrf_token"]})
    foreign = alice.client.post(url, json=body, headers={"Origin": "https://evil.example"})

    assert [missing.status_code, borrowed.status_code, foreign.status_code] == [403, 403, 403]
    assert alice.get(f"/api/investigations/{owners['investigation']}").json()["investigation"]["prediction"] is not None


def test_every_private_response_names_the_owner_it_was_served_for(owners):
    alice, bob = owners["alice"], owners["bob"]
    assert alice.get("/api/history").headers["x-licode-owner"] == alice.me["owner"]["ref"]
    assert bob.get("/api/history").headers["x-licode-owner"] == bob.me["owner"]["ref"]
    assert alice.me["owner"]["ref"] != bob.me["owner"]["ref"]
    assert alice.get("/api/history").headers["cache-control"] == "no-store"
