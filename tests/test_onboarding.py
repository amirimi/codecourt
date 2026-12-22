"""Onboarding topics over HTTP against the controlled providers: what a new account is offered, saving a choice, Home
following it, and the account's export and deletion. Every test removes the accounts it created.

The controlled GitHub gives every login two Python repositories, one tagged `asyncio` and `http`, and one Go
repository tagged `cli` and `open-source-contributions`, all pushed in the last two years. Their root dependency files
name `fastapi`, `six` and `pydantic`, `gin`, and `django`, which a background read adds at half a point each, except
`six`, which is no featured topic. The same read counts each tag through the controlled search, which puts `python`,
`go` and `fastapi` at 100,000 repositories or more, `open-source-contributions` below the floor at 57, and the rest in
between. A GitHub account therefore ranks `python` first, drops `open-source-contributions`, and weighs the rest by
their counts."""

import gc
import json
import time
from collections.abc import Sequence
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import psycopg
import pytest

from app import account_topics
from app.db import Account, SessionLocal
from app.practice import Journey, journeys
from app.topics import CANDIDATE_CAP, SAVE_CAP, codecourt_tags
from app.dependency_reader import Reading, keep_dependencies
from tests.support.browser import Browser, database_url
from tests.support.catalogue import curated_journeys, hand_written


ASYNC_JOURNEY = "cancel-cleanly"
REQUESTS_JOURNEY = "requests-credentials"
REQUESTS_CASE = "netrc-hostname-lookup"
DJANGO_JOURNEY = "django-message-header-parser"
DJANGO_CACHE_JOURNEY = "django-cache-sentinel-header"
KUBERNETES_JOURNEY = "kubernetes-bounded-event-workers"
GRPC_JOURNEY = "grpc-close-outside-pool-lock"
PROMETHEUS_JOURNEY = "prometheus-fresh-label-map"
TENANT_JOURNEY = "tenant-profile-cache"


@pytest.fixture
def browsers():
    opened: list[Browser] = []
    yield opened
    for browser in opened:
        browser.discard()


def google_account(browsers: list[Browser]) -> Browser:
    browser = Browser()
    browser.sign_in(f"topics-{uuid4().hex[:10]}")
    browsers.append(browser)
    return browser


def github_account(browsers: list[Browser], prefix: str = "octo") -> Browser:
    browser = Browser()
    browser.sign_in_with_github(f"{prefix}-{uuid4().hex[:10]}")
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


def catalogue_topics(listed: Sequence[Journey]) -> list[tuple[str, ...]]:
    return [tuple(journey.topics) for journey in listed]


def hand_written_journeys() -> list[Journey]:
    curated = set(curated_journeys())
    return [journey for journey in journeys() if journey.key not in curated]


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


def test_a_google_account_without_github_is_offered_the_tags_journeys_use_with_nothing_selected(browsers):
    payload = offered(google_account(browsers))
    assert payload["source"] == "codecourt"
    assert payload["github_connected"] is False
    assert keys(payload) == codecourt_tags(catalogue_topics(journeys()))[:CANDIDATE_CAP]
    assert codecourt_tags(catalogue_topics(hand_written_journeys())) == [
        "python", "concurrency", "go", "http", "caching", "django", "observability", "performance", "asyncio", "authentication",
        "error-handling", "grpc", "http-client", "kubernetes", "locking", "monitoring", "prometheus", "requests", "security",
        "tls",
    ]
    assert {topic["group"] for topic in payload["topics"]} == {"codecourt"}
    assert payload["selected"] == []
    assert payload["save_cap"] == SAVE_CAP


def test_a_github_account_is_offered_its_own_tags_first_with_the_strongest_selected(browsers):
    payload = read_in_full(github_account(browsers))
    assert payload["source"] == "github"
    assert payload["github_connected"] is True
    assert payload["dependencies_pending"] is False
    mine = [topic["key"] for topic in payload["topics"] if topic["group"] == "repositories"]
    assert mine == ["python", "go", "http", "cli", "asyncio", "fastapi", "django", "gin", "pydantic"]
    assert payload["selected"] == mine[:5]
    assert "open-source-contributions" not in keys(payload)
    assert [topic["key"] for topic in payload["topics"] if topic["group"] == "more"] == []
    assert payload["topics"][0] == {"key": "python", "label": "Python", "group": "repositories"}
    assert {"key": "cli", "label": "Command-line interface", "group": "repositories"} in payload["topics"]
    on_codecourt = [topic["key"] for topic in payload["topics"] if topic["group"] == "codecourt"]
    assert on_codecourt == [tag for tag in codecourt_tags(catalogue_topics(journeys())) if tag not in mine][: CANDIDATE_CAP - len(mine)]
    assert [tag for tag in codecourt_tags(catalogue_topics(hand_written_journeys())) if tag not in mine] == [
        "concurrency", "caching", "observability", "performance", "authentication", "error-handling", "grpc", "http-client",
        "kubernetes", "locking", "monitoring", "prometheus", "requests", "security", "tls",
    ]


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


def test_saving_accepts_up_to_a_hundred_topics_and_refuses_more(browsers):
    browser = google_account(browsers)
    choose(browser, [f"tag-{index}" for index in range(SAVE_CAP + 1)], expected=422)
    assert len(choose(browser, [f"tag-{index}" for index in range(SAVE_CAP)])["selected"]) == SAVE_CAP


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
    assert payload["topics"][-1] == {"key": "php", "label": "PHP", "group": "added"}
    assert len([topic for topic in payload["topics"] if topic["group"] == "repositories"]) <= CANDIDATE_CAP


def resolve(browser: Browser, text: str, expected: int = 200) -> dict:
    response = browser.post("/api/account/topics/resolve", json={"text": text})
    assert response.status_code == expected, response.text
    return response.json()


def test_a_typed_topic_folds_into_its_tag_and_text_that_is_no_topic_is_refused(browsers):
    browser = google_account(browsers)
    assert resolve(browser, " Golang ") == {"key": "go", "label": "Go", "suggestion": None}
    assert "letters, digits and hyphens" in resolve(browser, "Not A Tag", expected=422)["detail"]
    assert "names no technology" in resolve(browser, "hacktoberfest", expected=422)["detail"]
    assert stored_topics(browser) == []


def test_a_typo_suggests_the_known_tag_it_most_likely_meant(browsers):
    browser = google_account(browsers)
    assert resolve(browser, "kubernetez") == {
        "key": "kubernetez",
        "label": "kubernetez",
        "suggestion": {"key": "kubernetes", "label": "Kubernetes"},
    }


def test_a_typed_niche_topic_is_saved_even_below_the_floor(browsers):
    browser = github_account(browsers)
    read_in_full(browser)
    choose(browser, ["open-source-contributions", "python"])
    payload = offered(browser)
    assert payload["selected"] == ["open-source-contributions", "python"]
    assert {"key": "open-source-contributions", "label": "open-source-contributions", "group": "added"} in payload["topics"]


def test_a_guest_cannot_resolve_a_typed_topic():
    guest = Browser()
    try:
        assert guest.post("/api/account/topics/resolve", json={"text": "go"}).status_code == 409
    finally:
        guest.forget()


def test_counts_are_shared_by_topic_and_never_reach_an_export(browsers):
    browser = github_account(browsers)
    read_in_full(browser)
    with psycopg.connect(database_url()) as connection:
        rows = dict(connection.execute("SELECT tag, repositories FROM topic_counts WHERE tag IN ('python', 'open-source-contributions')").fetchall())
    assert rows == {"python": 998_532, "open-source-contributions": 57}
    exported = browser.get("/api/account/export")
    assert exported.status_code == 200, exported.text
    assert "998532" not in exported.text and "topic_counts" not in exported.text


def test_home_features_the_journey_that_shares_the_most_topics_and_shows_them(browsers):
    browser = google_account(browsers)
    assert home(browser)["journey"]["key"] == REQUESTS_JOURNEY
    assert home(browser)["topics"] == []
    choose(browser, ["asyncio", "python"])
    page = home(browser)
    assert page["journey"]["key"] == ASYNC_JOURNEY
    assert hand_written([other["key"] for other in page["other_journeys"]], frozenset(curated_journeys())) == [
        REQUESTS_JOURNEY,
        DJANGO_JOURNEY,
        DJANGO_CACHE_JOURNEY,
        TENANT_JOURNEY,
        KUBERNETES_JOURNEY,
        GRPC_JOURNEY,
        PROMETHEUS_JOURNEY,
    ]
    assert page["topics"] == [{"key": "asyncio", "label": "asyncio"}, {"key": "python", "label": "Python"}]


def test_the_latest_attempt_still_decides_the_featured_journey(browsers):
    browser = google_account(browsers)
    choose(browser, ["asyncio"])
    direction = browser.get(f"/api/cases/{REQUESTS_CASE}").json()["case"]["directions"][0]["key"]
    attempt = {"attempt_id": str(uuid4()), "direction": direction, "opened_views": [], "elapsed_ms": 9_000}
    assert browser.post(f"/api/cases/{REQUESTS_CASE}/attempts", json=attempt).status_code == 200
    assert home(browser)["journey"]["key"] == REQUESTS_JOURNEY


def featured(browser: Browser) -> str:
    return home(browser)["journey"]["key"]


def finish(browser: Browser, journey_key: str) -> None:
    """Keep a call on the only case of a journey of one and report its Unwind shown, which finishes it."""
    attempt_id = browser.call(journey_key)
    assert browser.post(f"/api/attempts/{attempt_id}/seen").status_code == 200


def test_a_person_with_no_topics_and_no_github_keeps_the_catalog_order(browsers):
    browser = google_account(browsers)
    assert featured(browser) == REQUESTS_JOURNEY
    others = [other["key"] for other in home(browser)["other_journeys"]]
    assert hand_written(others, frozenset(curated_journeys())) == [
        ASYNC_JOURNEY,
        DJANGO_JOURNEY,
        KUBERNETES_JOURNEY,
        GRPC_JOURNEY,
        PROMETHEUS_JOURNEY,
        DJANGO_CACHE_JOURNEY,
        TENANT_JOURNEY,
    ]
    assert set(curated_journeys()) <= set(others)


def test_home_follows_a_chosen_topic_and_moves_on_once_a_journey_of_one_is_finished(browsers):
    browser = google_account(browsers)
    choose(browser, ["go"])
    assert featured(browser) == KUBERNETES_JOURNEY
    finish(browser, KUBERNETES_JOURNEY)
    assert featured(browser) == GRPC_JOURNEY
    finish(browser, GRPC_JOURNEY)
    assert featured(browser) == PROMETHEUS_JOURNEY


def test_tags_found_on_github_count_when_nothing_is_chosen(browsers):
    browser = github_account(browsers)
    read_in_full(browser)
    choose(browser, [])
    assert featured(browser) == DJANGO_JOURNEY
    finish(browser, DJANGO_JOURNEY)
    assert featured(browser) == DJANGO_CACHE_JOURNEY


def test_choosing_a_tag_tips_an_even_match_and_removing_it_tips_it_back(browsers):
    browser = github_account(browsers)
    read_in_full(browser)
    choose(browser, [])
    assert featured(browser) == DJANGO_JOURNEY
    choose(browser, ["caching"])
    assert featured(browser) == DJANGO_CACHE_JOURNEY
    choose(browser, [])
    assert featured(browser) == DJANGO_JOURNEY


def test_disconnecting_github_leaves_only_the_chosen_topics(browsers):
    browser = google_account(browsers)
    browser.connect_github(f"octo-{uuid4().hex[:10]}")
    choose(browser, ["go"])
    assert featured(browser) == DJANGO_JOURNEY
    assert browser.post("/api/account/github/disconnect").status_code == 200
    assert featured(browser) == KUBERNETES_JOURNEY


def test_home_never_serves_a_changes_tags(browsers):
    browser = google_account(browsers)
    choose(browser, ["go"])
    assert '"tags"' not in json.dumps(home(browser))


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


def test_a_read_finishing_while_the_topics_are_answered_never_reports_finished_with_the_old_list(browsers, monkeypatch):
    browser = github_account(browsers)
    read_in_full(browser)
    unread = json.dumps([{"name": "service", "language": "Python", "topics": [], "pushed_at": datetime.now(timezone.utc).isoformat()}])
    with psycopg.connect(database_url()) as connection:
        account_id, identity, fetched_at = connection.execute(
            "SELECT i.account_id, i.id, s.fetched_at FROM github_snapshots s JOIN account_identities i ON i.id = s.identity_id "
            "WHERE i.account_id = (SELECT account_id FROM sessions WHERE id = %s)",
            (browser.owner_id,),
        ).fetchone()
        connection.execute("UPDATE github_snapshots SET repositories = %s, dependencies_read_at = NULL WHERE identity_id = %s", (unread, identity))
    reading = Reading(identity_id=identity, login="octo", fetched_at=fetched_at, repositories=("service",))
    counts = account_topics.stored_counts

    def finish_the_read_then_count(db, tags):
        assert keep_dependencies(reading, {"service": frozenset({"fastapi"})}, datetime.now(timezone.utc)) is True
        gc.collect()
        return counts(db, tags)

    monkeypatch.setattr(account_topics, "stored_counts", finish_the_read_then_count)
    with SessionLocal() as db:
        payload = account_topics.topics_payload(db, db.get(Account, account_id))
    assert "fastapi" not in keys(payload)
    assert payload["dependencies_pending"] is True
