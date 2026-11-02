"""GitHub sign-in and connection over HTTP against the controlled GitHub: accounts, identities, the repository
snapshot, refusals, disconnection, export and deletion. Every test removes the accounts it created."""

import json
import time
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import psycopg
import pytest
from fastapi import HTTPException

from app import github_sign_in
from tests.support.browser import Browser, database_url


TENANT = "tenant-profile-cache"


class People:
    def __init__(self) -> None:
        self.names: list[str] = []
        self.browsers: list[Browser] = []

    def name(self, prefix: str) -> str:
        chosen = f"{prefix}-{uuid4().hex[:10]}"
        self.names.append(chosen)
        return chosen

    def browser(self) -> Browser:
        opened = Browser()
        self.browsers.append(opened)
        return opened


@pytest.fixture
def people():
    known = People()
    yield known
    for opened in known.browsers:
        opened.forget()
    with psycopg.connect(database_url()) as connection:
        connection.execute(
            "DELETE FROM accounts WHERE id IN (SELECT account_id FROM account_identities "
            "WHERE login = ANY(%s) OR subject = ANY(%s))",
            (known.names, known.names),
        )


def query(sql: str, parameters: tuple = ()) -> list[tuple]:
    with psycopg.connect(database_url()) as connection:
        return connection.execute(sql, parameters).fetchall()


def account_of_login(login: str) -> str:
    rows = query("SELECT account_id FROM account_identities WHERE provider = 'github' AND login = %s", (login,))
    assert len(rows) == 1
    return rows[0][0]


def snapshot_of(login: str) -> tuple | None:
    rows = query(
        "SELECT s.public_repos, s.repositories::text, s.fetched_at FROM github_snapshots s "
        "JOIN account_identities i ON i.id = s.identity_id WHERE i.login = %s",
        (login,),
    )
    if not rows:
        return None
    return rows[0]


def test_a_guest_signs_in_with_github_keeps_their_work_and_returns_where_they_started(people):
    login = people.name("octo")
    guest = people.browser()
    investigation_id = guest.open(TENANT)["investigation"]["id"]
    guest.command(investigation_id, {"kind": "skip_prediction"})

    outcome = guest.sign_in_with_github(login, keep=True, return_to="/archive")

    assert outcome["status"] == "signed_in"
    assert outcome["claim"]["mode"] == "attached"
    assert outcome["claim"]["moved"]["investigations"] == 1
    assert guest.landed == "/archive?signin=1"
    account = guest.me["account"]
    assert account["email"] is None
    assert account["name"] == login.replace("-", " ").title()
    assert account["picture_url"] == f"https://avatars.example.test/{login}.png"
    assert account["providers"] == ["github"]
    assert account["github"]["login"] == login
    assert account["github"]["languages"] == ["Python", "Go"]
    assert account["github"]["repositories"] == 3
    assert account["github"]["public_repos"] == 5


def test_the_same_github_identity_reaches_the_same_account_and_replaces_its_snapshot(people):
    login = people.name("octo")
    first = people.browser()
    first.sign_in_with_github(login, keep=False)
    account_id = account_of_login(login)
    before = snapshot_of(login)

    second = people.browser()
    second.sign_in_with_github(login, keep=False)

    assert account_of_login(login) == account_id
    after = snapshot_of(login)
    assert after is not None and before is not None
    assert after[2] > before[2]
    names = [repository["name"] for repository in json.loads(after[1])]
    assert names == ["service", "cli", "scripts"]


def test_competing_first_sign_ins_with_one_github_identity_create_one_account(people):
    login = people.name("octo")
    tabs = [people.browser(), people.browser()]
    callbacks = [tab.choose_on_github(tab.start_github(False), login) for tab in tabs]
    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(lambda pair: pair[0].complete(pair[1]), zip(tabs, callbacks)))
    assert [outcome["status"] for outcome in outcomes] == ["signed_in", "signed_in"]
    assert len(query("SELECT 1 FROM account_identities WHERE login = %s", (login,))) == 1


def test_a_google_account_connects_github_and_either_provider_then_signs_in_to_it(people):
    subject = people.name("google")
    login = people.name("octo")
    google = people.browser()
    google.sign_in(subject, keep=False)

    outcome = google.connect_github(login)

    assert outcome == {"status": "connected", "login": login}
    assert google.landed == "/settings?signin=1"
    assert google.me["account"]["providers"] == ["google", "github"]
    assert google.me["account"]["github"]["languages"] == ["Python", "Go"]
    other_device = people.browser()
    other_device.sign_in_with_github(login, keep=False)
    assert other_device.me["account"]["email"] == f"{subject}@example.test"
    assert other_device.me["account"]["providers"] == ["google", "github"]
    assert account_of_login(login) == query("SELECT account_id FROM account_identities WHERE subject = %s", (subject,))[0][0]


def test_connecting_a_github_identity_that_belongs_to_another_account_is_refused(people):
    login = people.name("octo")
    owner = people.browser()
    owner.sign_in_with_github(login, keep=False)
    account_id = account_of_login(login)
    google = people.browser()
    google.sign_in(people.name("google"), keep=False)

    outcome = google.connect_github(login)

    assert outcome == {"status": "connect_refused", "reason": "taken"}
    assert account_of_login(login) == account_id
    assert google.me["account"]["providers"] == ["google"]


def test_connecting_a_second_github_identity_is_refused_until_the_first_is_disconnected(people):
    first = people.name("octo")
    second = people.name("octo")
    google = people.browser()
    google.sign_in(people.name("google"), keep=False)
    google.connect_github(first)

    assert google.connect_github(second) == {"status": "connect_refused", "reason": "other_connected"}
    assert google.me["account"]["github"]["login"] == first


def test_a_failed_repository_read_still_signs_in_and_keeps_the_previous_snapshot(people):
    login = people.name("repos-down")
    tab = people.browser()
    assert tab.sign_in_with_github(login, keep=False)["status"] == "signed_in"
    assert snapshot_of(login) is None
    with psycopg.connect(database_url()) as connection:
        connection.execute(
            "INSERT INTO github_snapshots (identity_id, public_repos, repositories, fetched_at) "
            "SELECT id, 1, '[{\"name\": \"kept\"}]', now() - interval '1 day' FROM account_identities WHERE login = %s",
            (login,),
        )
    kept = snapshot_of(login)

    again = people.browser()
    assert again.sign_in_with_github(login, keep=False)["status"] == "signed_in"

    assert snapshot_of(login) == kept


def test_a_failed_user_read_fails_the_sign_in_and_creates_nothing(people):
    login = people.name("user-down")
    guest = people.browser()
    assert guest.sign_in_with_github(login)["status"] == "failed"
    assert guest.me["owner"]["kind"] == "guest"
    assert query("SELECT 1 FROM account_identities WHERE login = %s", (login,)) == []


def test_cancelling_on_github_leaves_the_guest_unchanged(people):
    guest = people.browser()
    owner_ref = guest.me["owner"]["ref"]
    assert guest.sign_in_with_github("cancel")["status"] == "cancelled"
    assert guest.me["owner"]["ref"] == owner_ref


def test_no_github_token_is_stored_returned_or_exported(people):
    login = people.name("octo")
    tab = people.browser()
    tab.sign_in_with_github(login, keep=False)
    deadline = time.monotonic() + 20
    while tab.get("/api/account/topics").json()["dependencies_pending"] and time.monotonic() < deadline:
        time.sleep(0.25)
    exported = tab.get("/api/account/export").text
    assert "fastapi" in exported
    tables = ("accounts", "account_identities", "github_snapshots", "interaction_records")
    stored = "".join(str(query(f"SELECT t::text FROM {table} t")) for table in tables)
    for text in (exported, json.dumps(tab.me), stored):
        assert "gho_" not in text


def test_disconnecting_removes_the_identity_and_its_snapshot(people):
    login = people.name("octo")
    google = people.browser()
    google.sign_in(people.name("google"), keep=False)
    google.connect_github(login)

    response = google.post("/api/account/github/disconnect")

    assert response.status_code == 200, response.text
    assert response.json()["account"]["providers"] == ["google"]
    assert response.json()["account"]["github"] is None
    assert query("SELECT 1 FROM account_identities WHERE login = %s", (login,)) == []
    assert query("SELECT 1 FROM github_snapshots s LEFT JOIN account_identities i ON i.id = s.identity_id WHERE i.id IS NULL") == []


def test_an_account_reached_only_through_github_cannot_disconnect_it(people):
    login = people.name("octo")
    tab = people.browser()
    tab.sign_in_with_github(login, keep=False)

    response = tab.post("/api/account/github/disconnect")

    assert response.status_code == 409
    assert "Delete the account instead" in response.json()["detail"]
    assert snapshot_of(login) is not None


def test_the_export_holds_the_identities_and_deletion_removes_them(people):
    login = people.name("octo")
    tab = people.browser()
    tab.sign_in_with_github(login, keep=False)
    identities = tab.get("/api/account/export").json()["owner"]["account"]["identities"]
    assert [identity["provider"] for identity in identities] == ["github"]
    assert identities[0]["login"] == login
    assert [repository["name"] for repository in identities[0]["github_snapshot"]["repositories"]] == ["service", "cli", "scripts"]

    deleted = tab.post("/api/account/delete", json={"confirm": "delete my activity"})

    assert deleted.status_code == 200, deleted.text
    assert query("SELECT 1 FROM account_identities WHERE login = %s", (login,)) == []
    assert snapshot_of(login) is None


def test_each_flow_needs_the_right_kind_of_browser(people):
    guest = people.browser()
    assert guest.post("/api/auth/github/connect", json={"return_to": "/settings"}).status_code == 409
    signed_in = people.browser()
    signed_in.sign_in_with_github(people.name("octo"), keep=False)
    refused = signed_in.post("/api/auth/github/login", json={"return_to": "/", "keep_guest_work": False})
    assert refused.status_code == 409


def test_the_server_offers_github_while_it_is_configured():
    assert Browser().me["github_available"] is True


def test_a_server_without_github_answers_its_routes_with_not_found(monkeypatch):
    monkeypatch.setattr(github_sign_in, "CLIENT", None)
    with pytest.raises(HTTPException) as refused:
        github_sign_in.configured()
    assert refused.value.status_code == 404


@pytest.mark.parametrize(
    ("payload", "kept"),
    [
        ({"name": "a", "language": "Go", "topics": ["x", 1], "stargazers_count": 2, "fork": False, "archived": False}, True),
        ({"name": "a", "language": None, "topics": [], "stargazers_count": 0, "fork": True, "archived": False}, False),
        ({"name": "a", "language": None, "topics": [], "stargazers_count": 0, "fork": False, "archived": True}, False),
        ({"name": 3, "topics": [], "stargazers_count": 0, "fork": False, "archived": False}, False),
    ],
)
def test_the_snapshot_keeps_only_owned_active_well_formed_repositories(payload, kept):
    parsed = github_sign_in.parse_repository(payload)
    assert (parsed is not None) == kept
    if parsed is not None:
        assert parsed["topics"] == ["x"]
