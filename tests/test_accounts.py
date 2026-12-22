"""Accounts over HTTP with the controlled provider: claims, merges, devices, sign-out, expiry, callbacks, export
and deletion. Every test starts and ends with no account for the provider's test people."""

from concurrent.futures import ThreadPoolExecutor

import httpx
import psycopg
import pytest

from tests.support.browser import BASE_URL, Browser, database_url, token_hash


CASE = "netrc-hostname-lookup"
SUBJECTS = ["alice-subject", "bob-subject", "mallory-subject"]


def forget_people() -> None:
    with psycopg.connect(database_url()) as connection:
        connection.execute("DELETE FROM accounts WHERE id IN (SELECT account_id FROM account_identities WHERE subject = ANY(%s))", (SUBJECTS,))


@pytest.fixture(autouse=True)
def no_accounts():
    forget_people()
    browsers: list[Browser] = []
    yield browsers
    for browser in browsers:
        browser.forget()
    forget_people()


def browser(opened: list[Browser], cookie: str | None = None) -> Browser:
    created = Browser(cookie)
    opened.append(created)
    return created


def step(tab: Browser) -> None:
    """One step a guest takes, as the page records it when a case opens."""
    assert tab.post("/api/interactions", json={"kind": "journey_case_opened", "subject": CASE}).status_code == 204


def steps_of(owner_id: str) -> list[str]:
    with psycopg.connect(database_url()) as connection:
        rows = connection.execute(
            "SELECT kind FROM interaction_records WHERE session_id = %s AND kind <> 'sign_in_completed' ORDER BY created_at",
            (owner_id,),
        ).fetchall()
    return [row[0] for row in rows]


def claims_of(owner_id: str) -> list[str]:
    with psycopg.connect(database_url()) as connection:
        rows = connection.execute(
            "SELECT detail->>'claim' FROM interaction_records WHERE session_id = %s AND kind = 'sign_in_completed'",
            (owner_id,),
        ).fetchall()
    return [row[0] for row in rows]


def owner_exists(owner_id: str) -> bool:
    with psycopg.connect(database_url()) as connection:
        return connection.execute("SELECT count(*) FROM sessions WHERE id = %s", (owner_id,)).fetchone() == (1,)


def kept_call(tab: Browser) -> dict | None:
    return tab.get(f"/api/cases/{CASE}").json()["attempt"]


def test_a_first_sign_in_turns_the_guest_into_the_account_owner(no_accounts):
    guest = browser(no_accounts)
    step(guest)
    guest_owner, guest_token = guest.owner_id, guest.token

    outcome = guest.sign_in("alice", return_to=f"/cases/{CASE}")

    assert outcome == {"status": "signed_in", "email": "alice@example.test"}
    assert guest.landed == f"/cases/{CASE}?signin=1"
    assert guest.me["owner"]["kind"] == "account"
    assert guest.me["account"]["email"] == "alice@example.test"
    assert guest.token != guest_token
    assert guest.owner_id == guest_owner
    assert claims_of(guest_owner) == ["attached"]
    assert steps_of(guest_owner) == ["journey_case_opened"]
    revoked = httpx.get(f"{BASE_URL}/api/history", cookies={"codecourt_session": guest_token}, timeout=10)
    assert revoked.status_code == 401


def test_signing_into_an_existing_account_moves_the_guests_steps_and_keeps_its_calls(no_accounts):
    device = browser(no_accounts)
    device.sign_in("alice")
    device.call(CASE)

    guest = browser(no_accounts)
    step(guest)
    guest_owner = guest.owner_id

    guest.sign_in("alice")

    assert guest.me["owner"]["ref"] == device.identify()["owner"]["ref"]
    assert claims_of(guest.owner_id)[-1] == "merged"
    assert steps_of(guest.owner_id) == ["journey_case_opened"]
    assert not owner_exists(guest_owner)
    assert kept_call(guest) is not None


def test_a_second_device_resumes_the_same_work(no_accounts):
    laptop = browser(no_accounts)
    laptop.sign_in("alice")
    laptop.call(CASE, note="shared state")

    phone = browser(no_accounts)
    phone.sign_in("alice")

    assert phone.me["owner"]["ref"] == laptop.me["owner"]["ref"]
    for page in ("/api/home", "/api/history", "/api/settings"):
        assert phone.get(page).json() == laptop.get(page).json(), page
    assert [entry["kind"] for entry in phone.get("/api/history").json()["entries"]] == ["call"]
    assert kept_call(phone) == kept_call(laptop) is not None


def test_signing_out_revokes_the_credential_it_used(no_accounts):
    tab = browser(no_accounts)
    tab.sign_in("alice")
    token = tab.token

    tab.sign_out()

    stale = httpx.Client(base_url=BASE_URL, cookies={"codecourt_session": token}, timeout=10)
    refused = stale.get("/api/history")
    assert refused.status_code == 401
    assert refused.json()["detail"]["code"] == "session_ended"
    assert stale.get("/api/me").json()["owner"]["kind"] == "guest"
    stale.close()


def test_signing_out_everywhere_ends_every_device(no_accounts):
    laptop, phone = browser(no_accounts), browser(no_accounts)
    laptop.sign_in("alice")
    phone.sign_in("alice")

    assert laptop.post("/api/auth/logout-everywhere").status_code == 200

    assert phone.get("/api/history").status_code == 401
    assert phone.identify()["notice"] == "session_ended"


@pytest.mark.parametrize("column", ["idle_expires_at", "absolute_expires_at"])
def test_an_expired_credential_is_refused_and_reported(no_accounts, column):
    tab = browser(no_accounts)
    tab.sign_in("alice")
    with psycopg.connect(database_url()) as connection:
        connection.execute(
            f"UPDATE auth_sessions SET {column} = now() - interval '1 minute' WHERE token_hash = %s",
            (token_hash(tab.token),),
        )

    assert tab.get("/api/history").status_code == 401
    me = tab.identify()
    assert me["notice"] == "session_ended"
    assert me["owner"]["kind"] == "guest"


@pytest.mark.parametrize("person", ["cancel", "wrong-audience", "wrong-issuer", "expired", "bad-signature", "wrong-nonce"])
def test_cancelled_and_invalid_sign_ins_leave_the_guest_and_its_steps(no_accounts, person):
    guest = browser(no_accounts)
    step(guest)
    before = guest.me["owner"]

    outcome = guest.sign_in(person)

    expected = "failed"
    if person == "cancel":
        expected = "cancelled"
    assert outcome == {"status": expected}
    assert guest.me["owner"] == before
    assert steps_of(guest.owner_id) == ["journey_case_opened"]
    with psycopg.connect(database_url()) as connection:
        assert connection.execute("SELECT count(*) FROM account_identities WHERE subject = 'mallory-subject'").fetchone() == (0,)


def test_a_replayed_or_foreign_callback_signs_nobody_in(no_accounts):
    tab = browser(no_accounts)
    callback = tab.choose(tab.start_sign_in(), "alice")
    assert tab.complete(callback)["status"] == "signed_in"
    signed_in_token = tab.token

    assert tab.complete(callback) == {"status": "failed"}
    assert tab.token == signed_in_token

    attacker = browser(no_accounts)
    planted = attacker.choose(attacker.start_sign_in(), "bob")
    victim = browser(no_accounts)
    assert victim.complete(planted) == {"status": "failed"}
    assert victim.me["owner"]["kind"] == "guest"
    forged = victim.get("/api/auth/callback?code=forged&state=forged")
    assert forged.status_code == 303 and victim.me["owner"]["kind"] == "guest"


def test_competing_claims_attach_one_guest_to_exactly_one_account(no_accounts):
    guest = browser(no_accounts)
    guest_owner = guest.owner_id
    first, second = browser(no_accounts, guest.token), browser(no_accounts, guest.token)
    to_alice = first.choose(first.start_sign_in(), "alice")
    to_bob = second.choose(second.start_sign_in(), "bob")

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(lambda pair: pair[0].complete(pair[1]), [(first, to_alice), (second, to_bob)]))

    assert [outcome["status"] for outcome in outcomes] == ["signed_in", "signed_in"]
    owners = [first.owner_id, second.owner_id]
    assert owners.count(guest_owner) == 1
    loser = [owner for owner in owners if owner != guest_owner][0]
    assert claims_of(guest_owner) == ["attached"]
    assert set(claims_of(loser)) <= {"claimed_elsewhere", "none"}


def test_repeated_claims_into_one_account_attach_once(no_accounts):
    guest = browser(no_accounts)
    guest_owner = guest.owner_id
    first, second = browser(no_accounts, guest.token), browser(no_accounts, guest.token)
    urls = [tab.choose(tab.start_sign_in(), "alice") for tab in (first, second)]

    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lambda pair: pair[0].complete(pair[1]), zip((first, second), urls)))

    modes = claims_of(guest_owner)
    assert modes.count("attached") == 1
    assert set(modes) - {"attached"} <= {"already_claimed", "none"}
    assert first.owner_id == second.owner_id == guest_owner


def test_an_unknown_id_is_not_a_credential(no_accounts):
    raw = httpx.Client(base_url=BASE_URL, cookies={"codecourt_session": "33333333-3333-4333-8333-333333333333"}, timeout=10)
    assert raw.get("/api/history").status_code == 401
    assert raw.get("/api/me").json()["owner"]["kind"] == "guest"
    raw.close()


def test_an_old_uuid_cookie_opens_its_guest_until_that_guest_is_claimed(no_accounts):
    legacy = "44444444-4444-4444-8444-444444444444"
    with psycopg.connect(database_url()) as connection:
        connection.execute(
            "INSERT INTO sessions (id, created_at, last_seen_at, direct_dependencies, matched_packages, "
            "manifest_prompt_dismissed, resume_path) "
            "VALUES (%s, now(), now(), '[]', '[]', false, '/')",
            (legacy,),
        )
        connection.execute(
            "INSERT INTO auth_sessions (id, token_hash, owner_id, kind, created_at, last_seen_at, idle_expires_at) "
            "VALUES (gen_random_uuid()::text, encode(sha256(convert_to(%s, 'UTF8')), 'hex'), %s, 'guest', now(), now(), "
            "now() + interval '1 day')",
            (legacy, legacy),
        )
    old = browser(no_accounts, legacy)
    assert old.owner_id == legacy

    old.sign_in("alice")

    reused = httpx.Client(base_url=BASE_URL, cookies={"codecourt_session": legacy}, timeout=10)
    assert reused.get("/api/history").status_code == 401
    reused.close()


def test_export_holds_everything_saved_and_nothing_of_anyone_else(no_accounts):
    alice, bob = browser(no_accounts), browser(no_accounts)
    alice.sign_in("alice")
    bob.sign_in("bob")
    alice.call(CASE, note="alice's private note")

    exported = alice.get("/api/account/export")

    assert exported.status_code == 200
    assert exported.headers["content-disposition"].startswith("attachment;")
    payload = exported.json()
    assert payload["owner"]["account"]["email"] == "alice@example.test"
    assert [call["note"] for call in payload["case_attempts"]] == ["alice's private note"]
    assert alice.get("/api/settings").json() == {"calls": 1}
    assert {"practice", "carries", "investigations", "not_included"}.isdisjoint(payload)
    assert "alice's private note" not in bob.get("/api/account/export").text


def test_deleting_removes_only_the_owner_and_ends_every_session(no_accounts):
    alice, phone, bob = browser(no_accounts), browser(no_accounts), browser(no_accounts)
    alice.sign_in("alice")
    phone.sign_in("alice")
    bob.sign_in("bob")
    alice.call(CASE)
    bob.call(CASE)

    assert alice.post("/api/account/delete", json={"confirm": "delete"}).status_code == 422
    deleted = alice.post("/api/account/delete", json={"confirm": "delete my activity"})

    assert deleted.status_code == 200
    assert deleted.json()["owner"]["kind"] == "guest"
    assert phone.get("/api/history").status_code == 401
    assert kept_call(bob) is not None
    with psycopg.connect(database_url()) as connection:
        assert connection.execute("SELECT count(*) FROM account_identities WHERE subject = 'alice-subject'").fetchone() == (0,)


def test_a_guest_can_delete_its_activity(no_accounts):
    guest = browser(no_accounts)
    step(guest)
    owner = guest.owner_id

    guest.adopt(guest.post("/api/account/delete", json={"confirm": "delete my activity"}).json())

    assert guest.owner_id != owner
    assert not owner_exists(owner)
