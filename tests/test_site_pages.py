import httpx
import pytest

from app.addresses import CasePage, SitePage, address_of, indexable_pages
from app.search_copy import site_page_title
from app.search_pages import search_page
from app.site_pages import (
    CONTACT_ADDRESS,
    SITE_PAGE_KEYS,
    Segment,
    SitePageError,
    parse_pages,
    segments,
    site_page_payload,
    site_pages,
)
from tests.support.browser import BASE_URL
from tests.support.tags import read


WITH_FOOTER = [page.path for page in indexable_pages().values() if not isinstance(page, CasePage)]
FOOTER_LINKS = ("/about", "/contact", "/privacy", "/terms")
PERSONAL_MAIL = "gmail.com"


def every_segment(key: str) -> list[Segment]:
    return [segment for section in site_pages()[key].sections for paragraph in section.paragraphs for segment in paragraph]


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
        for paragraph in section["paragraphs"]:
            assert "".join(segment["text"] for segment in paragraph) in text


@pytest.mark.parametrize("key", SITE_PAGE_KEYS)
def test_every_site_page_gives_the_contact_address_and_no_personal_one(key):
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
    written = {"heading": "H", "sections": [{"paragraphs": ["p"]}]}
    with pytest.raises(SitePageError, match="contact"):
        parse_pages({"privacy": written, "terms": written})
    with pytest.raises(SitePageError, match="extra"):
        parse_pages({"contact": written, "privacy": written, "terms": written, "extra": written})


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
