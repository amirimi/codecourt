import httpx
import psycopg
import pytest

from tests.support.browser import PROVIDER_INTERNAL_BASE, Browser, database_url, delete_owners


CASE = "tenant-profile-cache"


def credential(person: str, nonce: str) -> str:
    response = httpx.post(f"{PROVIDER_INTERNAL_BASE}/one-tap", json={"person": person, "nonce": nonce}, timeout=10)
    response.raise_for_status()
    return response.json()["credential"]


def sign_ins(owner_id: str) -> list[str]:
    with psycopg.connect(database_url()) as connection:
        rows = connection.execute(
            "SELECT detail::text FROM interaction_records WHERE session_id = %s AND kind = 'sign_in_completed'",
            (owner_id,),
        ).fetchall()
    return [row[0] for row in rows]


@pytest.fixture
def guest():
    browser = Browser()
    yield browser
    delete_owners(browser.owner_id)
    with psycopg.connect(database_url()) as connection:
        connection.execute("DELETE FROM accounts WHERE id IN (SELECT account_id FROM account_identities WHERE subject = ANY(%s))", (["alice-subject", "bob-subject"],))


def nonce(browser: Browser) -> str:
    response = browser.get("/api/auth/one-tap")
    assert response.status_code == 200, response.text
    return response.json()["nonce"]


def test_one_tap_signs_a_guest_in_without_leaving_the_page_and_keeps_its_work(guest):
    investigation_id = guest.open(CASE)["investigation"]["id"]
    guest.command(investigation_id, {"kind": "skip_prediction"})
    issued = nonce(guest)
    response = guest.post("/api/auth/one-tap", json={"credential": credential("alice", issued)})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["me"]["account"]["email"] == "alice@example.test"
    assert body["claim"]["mode"] == "attached"
    guest.adopt(body["me"])
    assert guest.get(f"/api/investigations/{investigation_id}").status_code == 200
    assert sign_ins(guest.owner_id) == ['{"method": "one_tap", "claim": "attached"}']


@pytest.mark.parametrize("flaw", ["wrong-audience", "wrong-issuer", "expired", "bad-signature"])
def test_a_flawed_credential_signs_nobody_in(guest, flaw):
    response = guest.post("/api/auth/one-tap", json={"credential": credential(flaw, nonce(guest))})
    assert response.status_code == 401
    assert guest.identify()["owner"]["kind"] == "guest"


def test_a_credential_without_this_browsers_nonce_is_refused_and_a_nonce_works_once(guest):
    nonce(guest)
    stolen = credential("alice", "someone-elses-nonce")
    assert guest.post("/api/auth/one-tap", json={"credential": stolen}).status_code == 401
    issued = nonce(guest)
    token = credential("alice", issued)
    assert guest.post("/api/auth/one-tap", json={"credential": token}).status_code == 200
    guest.identify()
    assert guest.post("/api/auth/one-tap", json={"credential": token}).status_code == 409


def test_the_page_learns_whether_one_tap_can_be_offered(guest):
    assert guest.me["one_tap_client_id"] == "licode-test-client"
