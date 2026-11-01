"""Onboarding topics over HTTP against the controlled providers: what a new account is offered, saving a choice, Home
following it, and the account's export and deletion. Every test removes the accounts it created.

The controlled GitHub gives every login two Python repositories, one tagged `asyncio` and `http`, and one Go
repository, so a GitHub account matches Python, Go, async and HTTP clients."""

from uuid import uuid4

import psycopg
import pytest

from app.topics import CANDIDATE_CAP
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


def github_account(browsers: list[Browser]) -> Browser:
    browser = Browser()
    browser.sign_in_with_github(f"octo-{uuid4().hex[:10]}", keep=False)
    browsers.append(browser)
    return browser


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
            "SELECT topic_key FROM account_topics WHERE account_id = "
            "(SELECT account_id FROM sessions WHERE id = %s) ORDER BY topic_key",
            (browser.owner_id,),
        ).fetchall()
    return [row[0] for row in rows]


def home(browser: Browser) -> dict:
    response = browser.get("/api/home")
    assert response.status_code == 200, response.text
    return response.json()


def test_a_new_account_has_not_finished_onboarding(browsers):
    assert google_account(browsers).me["account"]["onboarded"] is False


def test_a_google_account_without_github_gets_a_stable_random_batch_with_nothing_selected(browsers):
    browser = google_account(browsers)
    first = offered(browser)
    assert first["source"] == "random"
    assert first["github_connected"] is False
    assert len(first["topics"]) == CANDIDATE_CAP
    assert first["selected"] == []
    assert {topic["group"] for topic in first["topics"]} == {"other"}
    assert keys(offered(browser)) == keys(first)


def test_a_github_account_is_offered_its_matches_first_with_the_strongest_selected(browsers):
    payload = offered(github_account(browsers))
    assert payload["source"] == "github"
    assert payload["github_connected"] is True
    matched = [topic["key"] for topic in payload["topics"] if topic["group"] == "matched"]
    assert matched == ["python", "go", "async-cancellation", "http-clients"]
    assert payload["selected"] == matched
    assert keys(payload)[:4] == matched
    assert "django" in keys(payload)
    assert "rust" not in keys(payload)
    assert payload["topics"][0] == {"key": "python", "label": "Python", "group": "matched"}


def test_connecting_github_from_the_wizard_returns_to_the_topics_step_with_matches(browsers):
    browser = google_account(browsers)
    outcome = browser.connect_github(f"octo-{uuid4().hex[:10]}", return_to="/welcome/topics?next=%2Fcases%2Fx")
    assert outcome["status"] == "connected"
    assert browser.landed == "/welcome/topics?next=%2Fcases%2Fx&signin=1"
    assert offered(browser)["source"] == "github"


def test_saving_topics_finishes_onboarding_and_saving_again_changes_nothing(browsers):
    browser = google_account(browsers)
    saved = choose(browser, ["go", "python", "go"])
    assert saved["selected"] == ["python", "go"]
    assert browser.identify()["account"]["onboarded"] is True
    assert choose(browser, ["python", "go"]) == saved
    assert stored_topics(browser) == ["go", "python"]


def test_skipping_saves_no_topics_and_still_finishes_onboarding(browsers):
    browser = google_account(browsers)
    assert choose(browser, [])["selected"] == []
    assert browser.identify()["account"]["onboarded"] is True
    assert stored_topics(browser) == []


def test_an_unknown_topic_is_refused_and_nothing_is_saved(browsers):
    browser = google_account(browsers)
    choose(browser, ["python", "cobol"], expected=422)
    assert browser.identify()["account"]["onboarded"] is False
    assert stored_topics(browser) == []


def test_more_topics_than_the_list_can_show_are_refused(browsers):
    browser = google_account(browsers)
    choose(browser, keys(offered(browser)) + ["php", "ruby"], expected=422)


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
    assert {"key": "php", "label": "PHP", "group": "other"} in payload["topics"]
    assert len(payload["topics"]) <= CANDIDATE_CAP


def test_home_features_the_track_that_shares_the_most_topics_and_shows_them(browsers):
    browser = google_account(browsers)
    assert home(browser)["track"]["key"] == REQUESTS_TRACK
    assert home(browser)["topics"] == []
    choose(browser, ["async-cancellation", "python"])
    page = home(browser)
    assert page["track"]["key"] == ASYNC_TRACK
    assert [other["key"] for other in page["other_tracks"]] == [REQUESTS_TRACK]
    assert page["topics"] == [
        {"key": "python", "label": "Python"},
        {"key": "async-cancellation", "label": "Async and cancellation"},
    ]


def test_the_latest_attempt_still_decides_the_featured_track(browsers):
    browser = google_account(browsers)
    choose(browser, ["async-cancellation"])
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
