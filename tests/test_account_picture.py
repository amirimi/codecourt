from uuid import uuid4

import httpx
import psycopg
import pytest

from app.accounts import MAX_PICTURE_URL, picture_url
from tests.support.browser import PROVIDER_INTERNAL_BASE, Browser, database_url, delete_owners
from tests.support.oidc_provider import PHOTOS


def stored_picture(subject: str) -> str | None:
    with psycopg.connect(database_url()) as connection:
        row = connection.execute("SELECT a.picture_url FROM accounts a JOIN account_identities i ON i.account_id = a.id WHERE i.subject = %s", (subject,)).fetchone()
    assert row is not None, "The account exists."
    return row[0]


@pytest.fixture
def subject():
    name = f"photo-{uuid4().hex[:12]}"
    browsers: list[Browser] = []
    yield name, browsers
    delete_owners(*(browser.owner_id for browser in browsers))


def signed_in(subject: str, browsers: list[Browser], picture: str) -> Browser:
    browser = Browser()
    browser.sign_in(subject, keep=False, picture=picture)
    browsers.append(browser)
    return browser


@pytest.mark.parametrize(
    "claim",
    [
        "http://photos.example.test/a.png",
        "https://someone:secret@photos.example.test/a.png",
        "https:///a.png",
        "javascript:alert(1)",
        "/relative.png",
        f"https://photos.example.test/{'a' * MAX_PICTURE_URL}",
        42,
        None,
    ],
)
def test_only_a_plain_https_address_is_kept(claim):
    assert picture_url(claim) is None


def test_a_plain_https_address_is_kept_exactly():
    address = "https://lh3.googleusercontent.com/a/abc=s96-c"
    assert picture_url(address) == address


def test_a_redirect_sign_in_stores_the_photo_and_me_returns_it(subject):
    name, browsers = subject
    browser = signed_in(name, browsers, f"{PHOTOS}/first.png")
    assert stored_picture(name) == f"{PHOTOS}/first.png"
    assert browser.me["account"]["picture_url"] == f"{PHOTOS}/first.png"


def test_a_later_sign_in_replaces_the_photo_and_one_without_a_photo_clears_it(subject):
    name, browsers = subject
    signed_in(name, browsers, f"{PHOTOS}/first.png")
    signed_in(name, browsers, f"{PHOTOS}/second.png")
    assert stored_picture(name) == f"{PHOTOS}/second.png"
    latest = signed_in(name, browsers, "")
    assert stored_picture(name) is None
    assert latest.me["account"]["picture_url"] is None


def test_a_malformed_photo_is_stored_as_nothing(subject):
    name, browsers = subject
    browser = signed_in(name, browsers, "http://photos.example.test/plain.png")
    assert stored_picture(name) is None
    assert browser.me["account"]["picture_url"] is None


def test_one_tap_stores_the_photo(subject):
    name, browsers = subject
    browser = Browser()
    browsers.append(browser)
    nonce = browser.get("/api/auth/one-tap").json()["nonce"]
    credential = httpx.post(
        f"{PROVIDER_INTERNAL_BASE}/one-tap",
        json={"subject": name, "nonce": nonce, "picture": f"{PHOTOS}/tap.png"},
        timeout=10,
    ).json()["credential"]
    response = browser.post("/api/auth/one-tap", json={"credential": credential})
    assert response.status_code == 200, response.text
    assert response.json()["me"]["account"]["picture_url"] == f"{PHOTOS}/tap.png"
    assert stored_picture(name) == f"{PHOTOS}/tap.png"


def test_the_export_holds_the_photo_and_deletion_removes_it(subject):
    name, browsers = subject
    browser = signed_in(name, browsers, f"{PHOTOS}/export.png")
    exported = browser.get("/api/account/export").json()
    assert exported["owner"]["account"]["picture_url"] == f"{PHOTOS}/export.png"
    deleted = browser.post("/api/account/delete", json={"confirm": "delete my activity"})
    assert deleted.status_code == 200, deleted.text
    with psycopg.connect(database_url()) as connection:
        assert connection.execute("SELECT 1 FROM account_identities WHERE subject = %s", (name,)).fetchone() is None

