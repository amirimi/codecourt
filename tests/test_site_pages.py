from unittest.mock import Mock

import httpx
import pytest

from app.addresses import CasePage, Missing, Moved, SitePage, address_of, indexable_pages
from app.practice import find_case
from app.search_copy import site_page_title
from app.search_pages import search_page
from app.site_pages import (
    CONTACT_ADDRESS,
    SITE_PAGE_KEYS,
    WRITTEN_KEYS,
    CodeBlock,
    Paragraph,
    Segment,
    SitePageError,
    parse_pages,
    segments,
    site_page_payload,
    site_pages,
)
from tests.support.browser import BASE_URL
from tests.support.tags import plain, read


WITH_FOOTER = [page.path for page in indexable_pages().values() if not isinstance(page, CasePage)]
FOOTER_LINKS = ("/about", "/contact", "/privacy", "/terms")
PERSONAL_MAIL = "gmail.com"
POLICY_PAGES = ("contact", "privacy", "terms")
GUIDE = "how-to-practice-code-review"


def every_segment(key: str) -> list[Segment]:
    blocks = [block for section in site_pages()[key].sections for block in section.blocks]
    return [segment for block in blocks if isinstance(block, Paragraph) for segment in block.segments]


@pytest.mark.parametrize("key", SITE_PAGE_KEYS)
def test_a_site_page_is_an_indexable_page(key):
    assert address_of(f"/{key}") == SitePage(key)
    assert f"/{key}" in indexable_pages()


@pytest.mark.parametrize("key", SITE_PAGE_KEYS)
def test_the_server_text_holds_every_word_the_payload_does(key):
    text = read(search_page(f"/{key}").visible).visible_text
    payload = site_page_payload(key, site_page_title(key))
    assert payload["heading"] in text
    for section in payload["sections"]:
        assert section["heading"] is None or section["heading"] in text
        for block in section["blocks"]:
            if block["kind"] == "paragraph":
                assert plain("".join(segment["text"] for segment in block["segments"])) in text
            else:
                assert plain(block["code"]) in text and block["label"] in text


@pytest.mark.parametrize("key", SITE_PAGE_KEYS)
def test_a_site_page_links_the_address_a_page_has_now(key):
    linked = [segment.href for segment in every_segment(key) if segment.href is not None and segment.href.startswith("/")]
    assert [href for href in linked if isinstance(address_of(href), (Moved, Missing))] == []


@pytest.mark.parametrize("key", POLICY_PAGES)
def test_every_policy_page_gives_the_contact_address_and_no_personal_one(key):
    found = every_segment(key)
    assert any(segment.href == f"mailto:{CONTACT_ADDRESS}" for segment in found)
    assert all(PERSONAL_MAIL not in segment.text for segment in found)


def test_privacy_and_terms_are_dated_and_contact_is_not():
    assert site_pages()["privacy"].updated is not None
    assert site_pages()["terms"].updated is not None
    assert site_pages()["contact"].updated is None


def test_a_link_splits_its_paragraph():
    assert segments("Write to [a@b.test](mailto:a@b.test) first.") == (
        Segment("Write to ", None),
        Segment("a@b.test", "mailto:a@b.test"),
        Segment(" first.", None),
    )
    assert segments("No link.") == (Segment("No link.", None),)


@pytest.mark.parametrize("target", ["javascript:alert(1)", "http://plain.test", "//other.test"])
def test_a_link_to_an_unsafe_target_is_refused(target):
    with pytest.raises(SitePageError, match="link"):
        segments(f"[here]({target})")


def test_every_page_must_be_written_and_no_other():
    written = {key: {"heading": "H", "sections": [{"paragraphs": ["p"]}]} for key in WRITTEN_KEYS}
    assert parse_pages(written)["contact"].sections[0].blocks == (Paragraph((Segment("p", None),)),)
    with pytest.raises(SitePageError, match="contact"):
        parse_pages({key: page for key, page in written.items() if key != "contact"})
    with pytest.raises(SitePageError, match="extra"):
        parse_pages({**written, "extra": written["contact"]})


def test_the_guide_shows_a_whole_worked_example_with_its_author_and_date():
    guide = site_pages()[GUIDE]
    assert guide.author == "Amir Karimi" and guide.updated is not None
    diff, test = [block for section in guide.sections for block in section.blocks if isinstance(block, CodeBlock)][:2]
    assert "+    for attempt in range(retries + 1):" in diff.code
    assert "(0, 1), (3, 4)" in test.code
    exercises = {segment.href for segment in every_segment(GUIDE) if segment.href is not None and segment.href.startswith("/cases/")}
    assert len(exercises) >= 2


def patched(diff: str) -> str:
    return "\n".join(line[1:] for line in diff.splitlines() if not line.startswith("-"))


def original(diff: str) -> str:
    return "\n".join(line[1:] for line in diff.splitlines() if not line.startswith("+"))


@pytest.mark.parametrize(
    "side, retries, calls, raises",
    [(original, 0, 0, False), (original, 3, 3, True), (patched, 0, 1, True), (patched, 3, 4, True)],
)
def test_the_guides_trace_is_what_its_code_does(side, retries, calls, raises):
    code = next(block.code for section in site_pages()[GUIDE].sections for block in section.blocks if isinstance(block, CodeBlock))
    names: dict[str, object] = {}
    exec(side(code), names)
    operation = Mock(side_effect=TimeoutError)
    helper = names["call_with_retries"]
    assert callable(helper)
    if raises:
        with pytest.raises(TimeoutError):
            helper(operation, retries)
    else:
        assert helper(operation, retries) is None
    assert operation.call_count == calls


def test_the_class_exercise_has_its_own_address_and_gives_no_answer():
    exercise = next(section for section in site_pages()[GUIDE].sections if section.anchor == "exercise")
    case = find_case("taskgroup-batch")
    assert case is not None
    words = " ".join(segment.text for block in exercise.blocks if isinstance(block, Paragraph) for segment in block.segments)
    assert case.lesson not in words
    assert all(event.text not in words for event in case.unwind)
    assert 'id="exercise"' in search_page(f"/{GUIDE}").visible


@pytest.mark.parametrize("path", WITH_FOOTER)
def test_the_server_text_ends_with_the_footer_links(path):
    assert set(FOOTER_LINKS) <= set(read(search_page(path).visible).links)


def test_no_case_carries_the_footer():
    for page in indexable_pages().values():
        if isinstance(page, CasePage):
            assert "/privacy" not in read(search_page(page.path).visible).links


def test_the_api_serves_a_site_page_and_refuses_another():
    found = httpx.get(f"{BASE_URL}/api/pages/privacy", timeout=10)
    assert found.status_code == 200
    assert found.json() == site_page_payload("privacy", site_page_title("privacy"))
    assert httpx.get(f"{BASE_URL}/api/pages/no-such-page", timeout=10).status_code == 422
