"""Accounts over HTTP with the controlled provider: claims, merges, devices, sign-out, expiry, callbacks, export
and deletion. Every test starts and ends with no account for the provider's test people."""

from concurrent.futures import ThreadPoolExecutor

import httpx
import psycopg
import pytest

from app.capacity import MAX_EVENTS_PER_OWNER
from tests.support.browser import BASE_URL, Browser, database_url, token_hash
from tests.support.storage import add_investigations


CASE = "netrc-hostname-lookup"
TENANT = "tenant-profile-cache"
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


def kept_check(tab: Browser) -> tuple[str, str]:
    investigation_id = tab.open(TENANT)["investigation"]["id"]
    tab.command(investigation_id, {"kind": "skip_prediction"})
    run = tab.run(investigation_id, "two_tenants")["investigation"]["runs"][-1]
    kept = tab.command(investigation_id, {"kind": "keep", "run": run["seq"]})
    return investigation_id, kept["event"]["id"]


def stored(investigation_id: str) -> dict[str, list[tuple]]:
    with psycopg.connect(database_url()) as connection:
        return {
            "investigation": connection.execute(
                "SELECT id, case_key, created_at FROM investigations WHERE id = %s", (investigation_id,)
            ).fetchall(),
            "events": connection.execute(
                "SELECT id, seq, kind, payload::text, created_at FROM investigation_events "
                "WHERE investigation_id = %s ORDER BY seq",
                (investigation_id,),
            ).fetchall(),
        }


def started(owner_id: str) -> str:
    """One started investigation for this owner, as guest work a claim at sign-in moves."""
    return add_investigations(owner_id, 1, events_each=1)[0]


def investigation_owners(investigation_id: str) -> list[str]:
    with psycopg.connect(database_url()) as connection:
        rows = connection.execute("SELECT session_id FROM investigations WHERE id = %s", (investigation_id,)).fetchall()
    return [row[0] for row in rows]


def investigation_count(owner_id: str) -> int:
    with psycopg.connect(database_url()) as connection:
        return connection.execute("SELECT count(*) FROM investigations WHERE session_id = %s", (owner_id,)).fetchone()[0]


def kept_call(tab: Browser) -> dict | None:
    return tab.get(f"/api/cases/{CASE}").json()["attempt"]


def test_a_guest_keeps_investigations_and_kept_checks_when_signing_up(no_accounts):
    guest = browser(no_accounts)
    investigation_id, check_id = kept_check(guest)
    guest_token = guest.token
    record = stored(investigation_id)

    outcome = guest.sign_in("alice", keep=True, return_to=f"/investigate/{TENANT}?investigation={investigation_id}")

    assert outcome["status"] == "signed_in"
    assert outcome["claim"]["mode"] == "attached"
    assert outcome["claim"]["moved"] == {"calls": 0, "investigations": 1, "kept_checks": 1}
    assert guest.landed == f"/investigate/{TENANT}?investigation={investigation_id}&signin=1"
    assert guest.me["owner"]["kind"] == "account"
    assert guest.me["account"]["email"] == "alice@example.test"
    assert guest.token != guest_token
    assert stored(investigation_id) == record
    assert guest.get(f"/api/checks/{check_id}").status_code == 200
    assert [entry["id"] for entry in guest.get("/api/history").json()["investigations"]] == [investigation_id]
    revoked = httpx.get(f"{BASE_URL}/api/history", cookies={"licode_session": guest_token}, timeout=10)
    assert revoked.status_code == 401


def test_signing_into_an_existing_account_adds_the_guests_work_and_keeps_its_calls(no_accounts):
    device = browser(no_accounts)
    device.sign_in("alice", keep=False)
    device.call(CASE)

    guest = browser(no_accounts)
    investigation_id, _ = kept_check(guest)

    outcome = guest.sign_in("alice", keep=True)

    claim = outcome["claim"]
    assert claim["mode"] == "merged"
    assert claim["moved"] == {"calls": 0, "investigations": 1, "kept_checks": 1}
    assert guest.me["owner"]["ref"] == device.identify()["owner"]["ref"]
    assert device.get(f"/api/investigations/{investigation_id}").status_code == 200
    assert kept_call(guest) is not None


def test_guest_work_that_would_pass_the_owner_cap_stays_with_the_guest(no_accounts):
    device = browser(no_accounts)
    device.sign_in("alice", keep=False)
    add_investigations(device.owner_id, 3, events_each=MAX_EVENTS_PER_OWNER // 3)

    guest = browser(no_accounts)
    investigation_id, _ = kept_check(guest)
    guest_ref = guest.me["owner"]["ref"]

    outcome = guest.sign_in("alice", keep=True)

    assert outcome["claim"]["mode"] == "over_limit"
    assert guest.me["owner"]["ref"] == device.identify()["owner"]["ref"]
    assert guest.get(f"/api/investigations/{investigation_id}").status_code == 404
    signed_out = guest.sign_out()
    assert signed_out["owner"] == {"ref": guest_ref, "kind": "guest"}
    assert guest.get(f"/api/investigations/{investigation_id}").status_code == 200


def test_declining_leaves_the_guest_work_in_this_browser_for_after_sign_out(no_accounts):
    guest = browser(no_accounts)
    started(guest.owner_id)
    guest_ref = guest.me["owner"]["ref"]

    outcome = guest.sign_in("bob", keep=False)

    assert outcome["claim"]["mode"] == "declined"
    assert guest.get("/api/history").json()["investigations"] == []
    signed_out = guest.sign_out()
    assert signed_out["owner"] == {"ref": guest_ref, "kind": "guest"}
    assert len(guest.get("/api/history").json()["investigations"]) == 1


def test_a_second_device_resumes_the_same_work(no_accounts):
    laptop = browser(no_accounts)
    laptop.sign_in("alice", keep=True)
    laptop.call(CASE, note="shared state")
    kept_check(laptop)

    phone = browser(no_accounts)
    phone.sign_in("alice", keep=False)

    assert phone.me["owner"]["ref"] == laptop.me["owner"]["ref"]
    for page in ("/api/home", "/api/history", "/api/patterns", "/api/settings", "/api/investigate"):
        assert phone.get(page).json() == laptop.get(page).json(), page
    assert kept_call(phone) == kept_call(laptop) is not None


def test_signing_out_revokes_the_credential_it_used(no_accounts):
    tab = browser(no_accounts)
    tab.sign_in("alice", keep=False)
    token = tab.token

    tab.sign_out()

    stale = httpx.Client(base_url=BASE_URL, cookies={"licode_session": token}, timeout=10)
    refused = stale.get("/api/history")
    assert refused.status_code == 401
    assert refused.json()["detail"]["code"] == "session_ended"
    assert stale.get("/api/me").json()["owner"]["kind"] == "guest"
    stale.close()


def test_signing_out_everywhere_ends_every_device(no_accounts):
    laptop, phone = browser(no_accounts), browser(no_accounts)
    laptop.sign_in("alice", keep=False)
    phone.sign_in("alice", keep=False)

    assert laptop.post("/api/auth/logout-everywhere").status_code == 200

    assert phone.get("/api/history").status_code == 401
    assert phone.identify()["notice"] == "session_ended"


@pytest.mark.parametrize("column", ["idle_expires_at", "absolute_expires_at"])
def test_an_expired_credential_is_refused_and_reported(no_accounts, column):
    tab = browser(no_accounts)
    tab.sign_in("alice", keep=False)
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
def test_cancelled_and_invalid_sign_ins_leave_the_guest_and_its_work(no_accounts, person):
    guest = browser(no_accounts)
    started(guest.owner_id)
    before = guest.me["owner"]

    outcome = guest.sign_in(person, keep=True)

    expected = "failed"
    if person == "cancel":
        expected = "cancelled"
    assert outcome == {"status": expected}
    assert guest.me["owner"] == before
    assert len(guest.get("/api/history").json()["investigations"]) == 1
    with psycopg.connect(database_url()) as connection:
        assert connection.execute("SELECT count(*) FROM account_identities WHERE subject = 'mallory-subject'").fetchone() == (0,)


def test_a_replayed_or_foreign_callback_signs_nobody_in(no_accounts):
    tab = browser(no_accounts)
    callback = tab.choose(tab.start_sign_in(keep=False), "alice")
    assert tab.complete(callback)["status"] == "signed_in"
    signed_in_token = tab.token

    assert tab.complete(callback) == {"status": "failed"}
    assert tab.token == signed_in_token

    attacker = browser(no_accounts)
    planted = attacker.choose(attacker.start_sign_in(keep=True), "bob")
    victim = browser(no_accounts)
    assert victim.complete(planted) == {"status": "failed"}
    assert victim.me["owner"]["kind"] == "guest"
    forged = victim.get("/api/auth/callback?code=forged&state=forged")
    assert forged.status_code == 303 and victim.me["owner"]["kind"] == "guest"


def test_competing_claims_attach_one_guest_to_exactly_one_account(no_accounts):
    guest = browser(no_accounts)
    investigation_id = started(guest.owner_id)
    first, second = browser(no_accounts, guest.token), browser(no_accounts, guest.token)
    to_alice = first.choose(first.start_sign_in(keep=True), "alice")
    to_bob = second.choose(second.start_sign_in(keep=True), "bob")

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(lambda pair: pair[0].complete(pair[1]), [(first, to_alice), (second, to_bob)]))

    modes = [outcome["claim"]["mode"] for outcome in outcomes]
    assert modes.count("attached") == 1
    assert set(modes) - {"attached"} <= {"claimed_elsewhere", "none"}
    owners = investigation_owners(investigation_id)
    assert len(owners) == 1
    winner = [tab for tab, outcome in zip((first, second), outcomes) if outcome["claim"]["mode"] == "attached"][0]
    assert owners[0] == winner.owner_id


def test_repeated_claims_into_one_account_attach_once(no_accounts):
    guest = browser(no_accounts)
    started(guest.owner_id)
    first, second = browser(no_accounts, guest.token), browser(no_accounts, guest.token)
    urls = [tab.choose(tab.start_sign_in(keep=True), "alice") for tab in (first, second)]

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(lambda pair: pair[0].complete(pair[1]), zip((first, second), urls)))

    modes = [outcome["claim"]["mode"] for outcome in outcomes]
    assert modes.count("attached") == 1
    assert set(modes) - {"attached"} <= {"already_claimed", "none"}
    assert first.owner_id == second.owner_id
    assert investigation_count(first.owner_id) == 1


def test_an_unknown_id_is_not_a_credential(no_accounts):
    raw = httpx.Client(base_url=BASE_URL, cookies={"licode_session": "33333333-3333-4333-8333-333333333333"}, timeout=10)
    assert raw.get("/api/history").status_code == 401
    assert raw.get("/api/me").json()["guest_work"] == {"calls": 0, "investigations": 0, "kept_checks": 0}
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
    started(old.owner_id)
    assert old.me["guest_work"] == {"calls": 0, "investigations": 0, "kept_checks": 0}
    assert old.identify()["guest_work"]["investigations"] == 1

    old.sign_in("alice", keep=True)

    reused = httpx.Client(base_url=BASE_URL, cookies={"licode_session": legacy}, timeout=10)
    assert reused.get("/api/history").status_code == 401
    reused.close()


def test_export_holds_everything_saved_and_nothing_of_anyone_else(no_accounts):
    alice, bob = browser(no_accounts), browser(no_accounts)
    alice.sign_in("alice", keep=False)
    bob.sign_in("bob", keep=False)
    alice.call(CASE, note="alice's private note")
    investigation_id, check_id = kept_check(alice)

    exported = alice.get("/api/account/export")

    assert exported.status_code == 200
    assert exported.headers["content-disposition"].startswith("attachment;")
    payload = exported.json()
    assert payload["owner"]["account"]["email"] == "alice@example.test"
    assert [call["note"] for call in payload["case_attempts"]] == ["alice's private note"]
    assert alice.get("/api/settings").json()["activity"] == {"calls": 1, "investigations": 1, "kept_checks": 1}
    assert {"practice", "carries"}.isdisjoint(payload)
    events = payload["investigations"][0]["events"]
    assert payload["investigations"][0]["id"] == investigation_id
    assert check_id in [event["id"] for event in events if event["kind"] == "kept"]
    other = bob.get("/api/account/export").text
    assert investigation_id not in other and "alice's private note" not in other


def test_deleting_removes_only_the_owner_and_ends_every_session(no_accounts):
    alice, phone, bob = browser(no_accounts), browser(no_accounts), browser(no_accounts)
    alice.sign_in("alice", keep=False)
    phone.sign_in("alice", keep=False)
    bob.sign_in("bob", keep=False)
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
    started(guest.owner_id)
    owner = guest.owner_id

    guest.adopt(guest.post("/api/account/delete", json={"confirm": "delete my activity"}).json())

    assert guest.owner_id != owner
    assert investigation_count(owner) == 0
