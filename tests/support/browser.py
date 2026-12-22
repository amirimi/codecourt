"""One simulated browser for HTTP tests: a cookie jar, the CSRF header, and the controlled sign-in provider.

A `Browser` starts the way the page does, by asking `/api/me` for its identity, and sends that identity's CSRF
token with every request, as the page does for every unsafe one. `sign_in` walks the provider's authorization page as a person would, following
the redirects by hand so each hop can be inspected.
"""

from __future__ import annotations

import hashlib
import os
import time
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import httpx
import psycopg

from tests.support.oidc_provider import PEOPLE


BASE_URL = os.environ.get("CODECOURT_TEST_BASE_URL", "http://127.0.0.1:8000")
PROVIDER_PUBLIC_BASE = os.environ.get("OIDC_PUBLIC_BASE", "http://127.0.0.1:9400")
PROVIDER_INTERNAL_BASE = os.environ.get("OIDC_INTERNAL_BASE", PROVIDER_PUBLIC_BASE)
GITHUB_PUBLIC_BASE = os.environ.get("CODECOURT_GITHUB_PUBLIC_BASE", "http://127.0.0.1:9500")
GITHUB_INTERNAL_BASE = os.environ.get("CODECOURT_GITHUB_INTERNAL_BASE", GITHUB_PUBLIC_BASE)
SESSION_COOKIE = "codecourt_session"


def database_url() -> str:
    return os.environ["DATABASE_URL"].replace("postgresql+psycopg://", "postgresql://")


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def wait_for_app(client: httpx.Client) -> None:
    deadline = time.monotonic() + 10
    while True:
        try:
            client.get("/api/health").raise_for_status()
            return
        except httpx.ConnectError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.1)


class Browser:
    def __init__(self, cookie: str | None = None) -> None:
        self.client = httpx.Client(base_url=BASE_URL, timeout=30)
        wait_for_app(self.client)
        if cookie is not None:
            self.client.cookies.set(SESSION_COOKIE, cookie, domain=urlsplit(BASE_URL).hostname or "", path="/")
        self.me = self.identify()

    def identify(self) -> dict:
        response = self.client.get("/api/me")
        response.raise_for_status()
        return self.adopt(response.json())

    def adopt(self, me: dict) -> dict:
        self.me = me
        self.client.headers["X-CSRF-Token"] = me["csrf_token"]
        return me

    @property
    def token(self) -> str:
        value = self.client.cookies.get(SESSION_COOKIE, path="/")
        assert value, "The browser holds a session cookie."
        return value

    @property
    def owner_id(self) -> str:
        with psycopg.connect(database_url()) as connection:
            row = connection.execute(
                "SELECT owner_id FROM auth_sessions WHERE token_hash = %s", (token_hash(self.token),)
            ).fetchone()
        assert row is not None, "The browser's credential is stored."
        return row[0]

    def call(self, case_key: str, direction: str = "carry", note: str | None = None, expected: int = 200) -> str:
        """Keep a call on a case in one request, as the page does, and return the kept call's id. Only a signed-in
        browser can."""
        body: dict[str, object] = {"attempt_id": str(uuid4()), "direction": direction, "opened_views": [], "elapsed_ms": 12_000}
        if note is not None:
            body["note"] = note
        response = self.client.post(f"/api/cases/{case_key}/attempts", json=body)
        assert response.status_code == expected, response.text
        if expected != 200:
            return ""
        return response.json()["attempt"]["id"]

    def get(self, url: str, **kwargs) -> httpx.Response:
        return self.client.get(url, **kwargs)

    def post(self, url: str, **kwargs) -> httpx.Response:
        return self.client.post(url, **kwargs)

    def put(self, url: str, **kwargs) -> httpx.Response:
        return self.client.put(url, **kwargs)

    def start_sign_in(self, return_to: str = "/") -> str:
        response = self.post("/api/auth/login", json={"return_to": return_to})
        assert response.status_code == 200, response.text
        return response.json()["authorize_url"]

    def choose(self, authorize_url: str, person: str, picture: str = "") -> str:
        """Act on the provider's page and return the callback URL it sends the browser to."""
        internal = authorize_url.replace(PROVIDER_PUBLIC_BASE, PROVIDER_INTERNAL_BASE, 1)
        page = httpx.get(internal, timeout=10)
        assert page.status_code == 200, page.text
        query = {key: values[0] for key, values in parse_qs(urlsplit(authorize_url).query).items()}
        choice = {"person": person}
        if person not in PEOPLE and person != "cancel":
            choice = {"person": "custom", "subject": person, "picture": picture}
        decided = httpx.post(
            f"{PROVIDER_INTERNAL_BASE}/authorize/decide",
            data={
                **choice,
                "state": query["state"],
                "nonce": query.get("nonce", ""),
                "code_challenge": query["code_challenge"],
                "redirect_uri": query["redirect_uri"],
            },
            timeout=10,
        )
        assert decided.status_code == 303, decided.text
        return decided.headers["location"]

    def complete(self, callback_url: str) -> dict:
        parts = urlsplit(callback_url)
        response = self.client.get(f"{parts.path}?{parts.query}")
        assert response.status_code == 303, response.text
        self.landed = response.headers["location"]
        outcome = self.client.get("/api/auth/outcome").json()
        self.identify()
        return outcome

    def sign_in(self, person: str, return_to: str = "/", picture: str = "") -> dict:
        return self.complete(self.choose(self.start_sign_in(return_to), person, picture))

    def start_github(self, return_to: str = "/") -> str:
        response = self.post("/api/auth/github/login", json={"return_to": return_to})
        assert response.status_code == 200, response.text
        return response.json()["authorize_url"]

    def start_connect(self, return_to: str = "/settings") -> str:
        response = self.post("/api/auth/github/connect", json={"return_to": return_to})
        assert response.status_code == 200, response.text
        return response.json()["authorize_url"]

    def choose_on_github(self, authorize_url: str, login: str) -> str:
        """Act on GitHub's authorize page as `login`, or cancel, and return the callback URL it sends the browser to."""
        internal = authorize_url.replace(GITHUB_PUBLIC_BASE, GITHUB_INTERNAL_BASE, 1)
        page = httpx.get(internal, timeout=10)
        assert page.status_code == 200, page.text
        query = {key: values[0] for key, values in parse_qs(urlsplit(authorize_url).query).items()}
        choice = "authorize"
        if login == "cancel":
            choice = "cancel"
        decided = httpx.post(
            f"{GITHUB_INTERNAL_BASE}/login/oauth/decide",
            data={
                "choice": choice,
                "login": login,
                "state": query["state"],
                "code_challenge": query["code_challenge"],
                "redirect_uri": query["redirect_uri"],
            },
            timeout=10,
        )
        assert decided.status_code == 303, decided.text
        return decided.headers["location"]

    def sign_in_with_github(self, login: str, return_to: str = "/") -> dict:
        return self.complete(self.choose_on_github(self.start_github(return_to), login))

    def connect_github(self, login: str, return_to: str = "/settings") -> dict:
        return self.complete(self.choose_on_github(self.start_connect(return_to), login))

    def sign_out(self) -> dict:
        response = self.post("/api/auth/logout")
        assert response.status_code == 200, response.text
        return self.adopt(response.json())

    def discard(self) -> None:
        """Delete everything this browser's owner saved, then close it."""
        with psycopg.connect(database_url()) as connection:
            account = connection.execute(
                "SELECT account_id FROM sessions WHERE id = %s", (self.owner_id,)
            ).fetchone()
            connection.execute("DELETE FROM sessions WHERE id = %s", (self.owner_id,))
            if account is not None and account[0] is not None:
                connection.execute("DELETE FROM accounts WHERE id = %s", (account[0],))
        self.client.close()

    def forget(self) -> None:
        """Delete the guests this browser holds credentials for, then close it. Accounts are removed by their tests."""
        tokens = [token for token in (self.client.cookies.get(SESSION_COOKIE, path="/"),) if token]
        with psycopg.connect(database_url()) as connection:
            connection.execute(
                "DELETE FROM sessions WHERE account_id IS NULL AND id IN "
                "(SELECT owner_id FROM auth_sessions WHERE token_hash = ANY(%s))",
                ([token_hash(token) for token in tokens],),
            )
        self.client.close()

    def close(self) -> None:
        self.client.close()


def guest_client() -> tuple[httpx.Client, str]:
    """A fresh guest as tests used to make one: its client, which carries the credential, and its owner id."""
    browser = Browser()
    return browser.client, browser.owner_id


def account_client() -> tuple[httpx.Client, str]:
    """A browser signed in to a new account, as every call needs: its client and its owner id."""
    browser = Browser()
    browser.sign_in(f"tester-{uuid4().hex[:12]}")
    return browser.client, browser.owner_id


def delete_owners(*owner_ids: str) -> None:
    """Delete these owners, and the accounts any of them belong to."""
    with psycopg.connect(database_url()) as connection:
        connection.execute(
            "DELETE FROM accounts WHERE id IN (SELECT account_id FROM sessions WHERE id = ANY(%s))", (list(owner_ids),)
        )
        connection.execute("DELETE FROM sessions WHERE id = ANY(%s)", (list(owner_ids),))
