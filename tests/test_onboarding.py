"""Onboarding topics over HTTP against the controlled providers: what a new account is offered, saving a choice, Home
following it, and the account's export and deletion. Every test removes the accounts it created.

The controlled GitHub gives every login two Python repositories, one tagged `asyncio` and `http`, and one Go
repository tagged `cli`, all pushed in the last two years. A GitHub account therefore ranks `python` first, then the
tags of the most recently pushed repository. Their root dependency files name `fastapi`, `six` and `pydantic`, `gin`,
and `django`, which a background read adds at half a point each, except `six`, which is no featured topic."""

import time
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import psycopg
import pytest

from app.topics import CANDIDATE_CAP
from app.dependency_reader import Reading, keep_dependencies
from tests.support.browser import Browser, database_url


ASYNC_TRACK = "cancel-cleanly"
REQUESTS_TRACK = "requests-credentials"
REQUESTS_CASE = "netrc-hostname-lookup"


@pytest.fixture
def browsers():
    opened: list[Browser] = []
    yield opened
    for browser in opened:
        browser.discard()


def google_account(browsers: list[Browser]) -> Browser:
    browser = Browser()
    browser.sign_in(f"topics-{uuid4().hex[:10]}", keep=False)
    browsers.append(browser)
    return browser


def github_account(browsers: list[Browser], prefix: str = "octo") -> Browser:
    browser = Browser()
    browser.sign_in_with_github(f"{prefix}-{uuid4().hex[:10]}", keep=False)
    browsers.append(browser)
    return browser


def read_in_full(browser: Browser) -> dict:
    """The topics once the background dependency read has finished, which takes seconds at most."""
    deadline = time.monotonic() + 20
    while True:
        payload = offered(browser)
        if not payload["dependencies_pending"] or time.monotonic() > deadline:
            return payload
        time.sleep(0.25)


def offered(browser: Browser) -> dict:
    response = browser.get("/api/account/topics")
    assert response.status_code == 200, response.text
    return response.json()


def choose(browser: Browser, topics: list[str], expected: int = 200) -> dict:
    response = browser.put("/api/account/topics", json={"topics": topics})
    assert response.status_code == expected, response.text
    return response.json()


def keys(payload: dict) -> list[str]:
    return [topic["key"] for topic in payload["topics"]]


def stored_topics(browser: Browser) -> list[str]:
    with psycopg.connect(database_url()) as connection:
        rows = connection.execute(
            "SELECT tag FROM account_tags WHERE account_id = "
            "(SELECT account_id FROM sessions WHERE id = %s) ORDER BY tag",
            (browser.owner_id,),
        ).fetchall()
    return [row[0] for row in rows]


def home(browser: Browser) -> dict:
    response = browser.get("/api/home")
    assert response.status_code == 200, response.text
    return response.json()


def test_a_new_account_has_not_finished_onboarding(browsers):
    assert google_account(browsers).me["account"]["onboarded"] is False


def test_a_google_account_without_github_is_offered_the_tags_tracks_use_with_nothing_selected(browsers):
    payload = offered(google_account(browsers))
    assert payload["source"] == "licode"
    assert payload["github_connected"] is False
    assert keys(payload) == ["python", "asyncio", "authentication", "concurrency", "error-handling", "http-client", "requests", "tls"]
    assert {topic["group"] for topic in payload["topics"]} == {"licode"}
    assert payload["selected"] == []


def test_a_github_account_is_offered_its_own_tags_first_with_the_strongest_selected(browsers):
    payload = read_in_full(github_account(browsers))
    assert payload["source"] == "github"
    assert payload["github_connected"] is True
    assert payload["dependencies_pending"] is False
    mine = [topic["key"] for topic in payload["topics"] if topic["group"] == "repositories"]
    assert mine == ["python", "asyncio", "http", "cli", "go", "fastapi", "pydantic", "gin", "django"]
    assert payload["selected"] == mine[:5]
    assert payload["topics"][0] == {"key": "python", "label": "Python", "group": "repositories"}
    assert {"key": "cli", "label": "Command-line interface", "group": "repositories"} in payload["topics"]
    on_licode = [topic["key"] for topic in payload["topics"] if topic["group"] == "licode"]
    assert on_licode == ["authentication", "concurrency", "error-handling", "http-client", "requests", "tls"]


def test_connecting_github_from_the_wizard_returns_to_the_topics_step_with_matches(browsers):
    browser = google_account(browsers)
    outcome = browser.connect_github(f"octo-{uuid4().hex[:10]}", return_to="/welcome/topics?next=%2Fcases%2Fx")
    assert outcome["status"] == "connected"
    assert browser.landed == "/welcome/topics?next=%2Fcases%2Fx&signin=1"
    assert offered(browser)["source"] == "github"


def test_saving_topics_finishes_onboarding_and_saving_again_changes_nothing(browsers):
    browser = google_account(browsers)
    saved = choose(browser, ["go", "python", "go"])
    assert saved["selected"] == ["go", "python"]
    assert browser.identify()["account"]["onboarded"] is True
    assert choose(browser, ["python", "go"]) == saved
    assert stored_topics(browser) == ["go", "python"]


def test_skipping_saves_no_topics_and_still_finishes_onboarding(browsers):
    browser = google_account(browsers)
    assert choose(browser, [])["selected"] == []
    assert browser.identify()["account"]["onboarded"] is True
    assert stored_topics(browser) == []


def test_an_alias_or_a_malformed_tag_is_refused_and_nothing_is_saved(browsers):
    browser = google_account(browsers)
    choose(browser, ["python", "golang"], expected=422)
    choose(browser, ["python", "Not A Tag"], expected=422)
    assert browser.identify()["account"]["onboarded"] is False
    assert stored_topics(browser) == []


def test_more_topics_than_the_list_can_show_are_refused(browsers):
    browser = google_account(browsers)
    choose(browser, [f"tag-{index}" for index in range(CANDIDATE_CAP + 1)], expected=422)


def test_a_guest_can_neither_read_nor_save_topics():
    guest = Browser()
    try:
        assert guest.get("/api/account/topics").status_code == 409
        assert guest.put("/api/account/topics", json={"topics": []}).status_code == 409
    finally:
        guest.forget()


def test_a_chosen_topic_outside_the_candidates_stays_listed_and_selected(browsers):
    browser = github_account(browsers)
    assert "php" not in keys(offered(browser))
    choose(browser, ["php", "go"])
    payload = offered(browser)
    assert payload["selected"] == ["go", "php"]
    assert payload["topics"][-1] == {"key": "php", "label": "PHP", "group": "saved"}
    assert len(payload["topics"]) <= CANDIDATE_CAP


def test_home_features_the_track_that_shares_the_most_topics_and_shows_them(browsers):
    browser = google_account(browsers)
    assert home(browser)["track"]["key"] == REQUESTS_TRACK
    assert home(browser)["topics"] == []
    choose(browser, ["asyncio", "python"])
    page = home(browser)
    assert page["track"]["key"] == ASYNC_TRACK
    assert [other["key"] for other in page["other_tracks"]] == [REQUESTS_TRACK]
    assert page["topics"] == [{"key": "asyncio", "label": "asyncio"}, {"key": "python", "label": "Python"}]


def test_the_latest_attempt_still_decides_the_featured_track(browsers):
    browser = google_account(browsers)
    choose(browser, ["asyncio"])
    answer = browser.get(f"/api/cases/{REQUESTS_CASE}").json()["case"]["answers"][0]["key"]
    attempt = {"attempt_id": str(uuid4()), "answer": answer, "hint_open": False, "opened_views": [], "elapsed_ms": 9_000}
    assert browser.post(f"/api/cases/{REQUESTS_CASE}/attempts", json=attempt).status_code == 200
    assert home(browser)["track"]["key"] == REQUESTS_TRACK


def test_the_export_lists_the_topics_and_deleting_the_account_removes_them(browsers):
    browser = google_account(browsers)
    choose(browser, ["tls", "python"])
    account = browser.get("/api/account/export").json()["owner"]["account"]
    assert account["topics"] == ["python", "tls"]
    assert account["onboarded_at"] is not None
    with psycopg.connect(database_url()) as connection:
        account_id = connection.execute("SELECT account_id FROM sessions WHERE id = %s", (browser.owner_id,)).fetchone()[0]
    assert browser.post("/api/account/delete", json={"confirm": "delete my activity"}).status_code == 200
    browsers.remove(browser)
    browser.close()
    with psycopg.connect(database_url()) as connection:
        left = connection.execute("SELECT count(*) FROM account_topics WHERE account_id = %s", (account_id,)).fetchone()
    assert left == (0,)


def test_dependencies_arrive_in_the_background_without_slowing_the_sign_in(browsers):
    started = time.monotonic()
    browser = github_account(browsers)
    assert time.monotonic() - started < 5
    mine = [topic["key"] for topic in read_in_full(browser)["topics"] if topic["group"] == "repositories"]
    assert "fastapi" in mine and "gin" in mine
    assert "six" not in mine


def test_a_repository_listing_that_fails_once_is_read_after_a_cool_down(browsers):
    payload = read_in_full(github_account(browsers, prefix="flaky"))
    assert payload["dependencies_pending"] is False
    assert "fastapi" in [topic["key"] for topic in payload["topics"]]


def test_a_read_that_finishes_after_a_newer_snapshot_changes_nothing(browsers):
    browser = github_account(browsers)
    read_in_full(browser)
    with psycopg.connect(database_url()) as connection:
        identity, fetched_at, before = connection.execute(
            "SELECT i.id, s.fetched_at, s.repositories::text FROM github_snapshots s JOIN account_identities i ON i.id = s.identity_id "
            "WHERE i.account_id = (SELECT account_id FROM sessions WHERE id = %s)",
            (browser.owner_id,),
        ).fetchone()
    stale = Reading(identity_id=identity, login="octo", fetched_at=fetched_at - timedelta(minutes=1), repositories=("service",))
    assert keep_dependencies(stale, {"service": frozenset({"cobol"})}, datetime.now(timezone.utc)) is False
    with psycopg.connect(database_url()) as connection:
        after = connection.execute("SELECT repositories::text FROM github_snapshots WHERE identity_id = %s", (identity,)).fetchone()[0]
    assert after == before
