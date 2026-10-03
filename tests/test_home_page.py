import copy
import json

import pytest

from app.seed import load_fixture, validate_start_here
from tests.support.browser import Browser


FIXTURE = load_fixture()
INTRODUCTION_KEYS = {
    "question",
    "heading",
    "situation",
    "area",
    "background",
    "language",
    "file_count",
    "changed_lines",
    "project",
    "version_context",
    "original_title",
}


def fixture_item(slug: str) -> dict:
    return next(item for item in FIXTURE["items"] if item["slug"] == slug)


def secrets_of(item: dict) -> list[str]:
    motif = next(entry for entry in FIXTURE["motifs"] if entry["key"] == item["motif_key"])
    return [item["outcome"], item["explanation"], item["comparison_note"], motif["name"], item["classification"]]


def test_home_offers_one_start_case_per_language_with_python_first_and_nothing_about_outcomes():
    visitor = Browser()
    try:
        home = visitor.get("/api/home").json()
        assert "specimen" not in home
        picks = home["start_here"]
        assert [pick["language"] for pick in picks] == ["Python", "Go"]
        assert [pick["card"]["slug"] for pick in picks] == ["requests-root-uri-auth", "prometheus-fresh-label-map"]
        requests = picks[0]
        assert requests["reason"].startswith("One function and its call site")
        assert requests["card"]["introduction"] == {
            "question": "When should authentication survive a redirect?",
            "heading": "When should authentication survive a redirect?",
            "situation": fixture_item("requests-root-uri-auth")["introduction"]["situation"],
            "area": "HTTP redirects",
            "background": "Python and basic HTTP authentication.",
            "language": "Python",
            "file_count": 1,
            "changed_lines": 25,
            "project": "psf/requests",
            "version_context": "Requests 2.20.0",
            "original_title": "Strip Authorization whenever the root URI changes",
        }
        assert picks[1]["card"]["introduction"]["changed_lines"] == 9
        assert home["practice"]["waiting"]["slug"] == "requests-root-uri-auth"

        served = json.dumps(picks)
        for pick in picks:
            for secret in secrets_of(fixture_item(pick["card"]["slug"])):
                assert secret not in served
    finally:
        visitor.discard()


def test_every_listing_and_the_review_page_introduce_a_case_the_same_way():
    visitor = Browser()
    try:
        archive = visitor.get("/api/archive").json()["items"]
        assert len(archive) == len(FIXTURE["items"])
        for card in archive:
            assert set(card["introduction"]) == INTRODUCTION_KEYS
            assert "tier" not in card and "response_count" not in card
            page = visitor.get(f"/api/items/{card['slug']}").json()["item"]
            assert page["introduction"] == card["introduction"]
            served = json.dumps(card["introduction"])
            for secret in secrets_of(fixture_item(card["slug"])):
                assert secret not in served

        django = next(card for card in archive if card["slug"] == "django-message-header-parser")
        assert django["introduction"]["question"] == "Should Django parse header parameters with the standard library?"
        assert django["introduction"]["area"] == "HTTP headers"
    finally:
        visitor.discard()


def test_a_case_without_written_copy_falls_back_to_its_title_purpose_and_first_topic():
    visitor = Browser()
    try:
        item = fixture_item("kubernetes-bounded-event-workers")
        introduction = visitor.get(f"/api/items/{item['slug']}").json()["item"]["introduction"]
        assert introduction["question"] is None
        assert introduction["heading"] == item["title"]
        assert introduction["situation"] == item["purpose"]
        assert introduction["area"] == item["topics"][0]
        assert introduction["background"] is None
        assert introduction["original_title"] == item["title"]
    finally:
        visitor.discard()


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda picks: picks[0].update(item="no-such-case"), "names an unknown case"),
        (lambda picks: picks[1].update(language="Python", item="django-message-header-parser"), "more than once"),
        (lambda picks: picks[0].update(language="Go"), "is written in Python"),
        (lambda picks: picks[0].update(reason=" "), "needs a reason"),
    ],
)
def test_the_seed_refuses_a_start_here_section_it_cannot_honour(change, message):
    picks = copy.deepcopy(FIXTURE["start_here"])
    change(picks)
    with pytest.raises(RuntimeError, match=message):
        validate_start_here(picks, FIXTURE["items"])
