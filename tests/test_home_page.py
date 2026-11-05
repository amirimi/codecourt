import copy
import json

import pytest
from unidiff import PatchSet

from app.patches import EXCERPT_LINES, SPECIMEN_LEAD_LINES, excerpt, parse_patch
from app.seed import load_fixture, validate_items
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


@pytest.mark.parametrize("item", FIXTURE["items"], ids=lambda item: item["slug"])
def test_the_specimen_opens_just_before_the_first_edit_of_the_first_hunk(item):
    specimen = excerpt(item["files"])

    parsed = PatchSet.from_string(specimen["patch"])
    hunk = parsed[0][0]
    shown = [str(line) for line in hunk]
    whole = parse_patch(item["files"][:1])[0][0]
    original = [line for line in whole if line.line_type in ("+", "-", " ")]
    first_edit = next(index for index, line in enumerate(original) if line.is_added or line.is_removed)
    start = max(first_edit - SPECIMEN_LEAD_LINES, 0)
    assert specimen["path"] == item["files"][0]["path"]
    assert len(parsed) == 1 and len(parsed[0]) == 1
    assert 0 < len(shown) <= EXCERPT_LINES
    assert shown == [str(line) for line in original[start : start + len(shown)]]
    assert hunk.source_start == original[start].source_line_no or original[start].is_added
    assert hunk.target_start == original[start].target_line_no or original[start].is_removed
    assert specimen["additions"] + specimen["deletions"] > 0
    assert specimen["additions"] == parsed[0].added
    assert specimen["deletions"] == parsed[0].removed


def test_home_opens_with_the_featured_change_its_question_and_code_and_nothing_about_its_outcome():
    visitor = Browser()
    try:
        home = visitor.get("/api/home").json()
        specimen = home["specimen"]
        assert specimen["slug"] == "django-message-header-parser"
        assert specimen["shown_lines"] == EXCERPT_LINES
        assert specimen["additions"] + specimen["deletions"] > 0
        assert home["practice"]["waiting"]["slug"] == specimen["slug"]
        assert specimen["path"] == "django/utils/http.py"
        assert specimen["introduction"]["question"] == "Should Django parse header parameters with the standard library?"
        assert specimen["introduction"]["changed_lines"] == 45

        served = json.dumps({"specimen": specimen, "practice": home["practice"]})
        for secret in secrets_of(fixture_item(specimen["slug"])):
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


def test_the_seed_refuses_a_fixture_without_exactly_one_featured_change():
    items = copy.deepcopy(FIXTURE["items"])
    for item in items:
        item["featured"] = True
    with pytest.raises(RuntimeError, match="Exactly one item must be featured"):
        validate_items(items, {motif["key"] for motif in FIXTURE["motifs"]})


@pytest.mark.parametrize(
    ("tags", "refusal"),
    [
        ([], "must have one or more unique tags"),
        (["go", "go"], "must have one or more unique tags"),
        (["golang"], "has tags that are not canonical"),
    ],
)
def test_the_seed_refuses_an_item_whose_tags_cannot_match_anyone(tags, refusal):
    items = copy.deepcopy(FIXTURE["items"])
    items[0]["tags"] = tags
    with pytest.raises(RuntimeError, match=refusal):
        validate_items(items, {motif["key"] for motif in FIXTURE["motifs"]})
