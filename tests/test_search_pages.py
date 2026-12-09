import json
from datetime import UTC, datetime
from xml.etree import ElementTree

import httpx
import pytest

from app.addresses import CasePage, Missing, Moved, PrivatePage, address_of, indexable_pages
from app.case_payloads import attempt_payload
from app.crawl_files import llms, robots, sitemap
from app.db import CaseAttempt
from app.link_preview import case_card
from app.practice import Case, journeys
from app.search_copy import search_copy
from app.search_pages import indexable_head, inline_code, search_page
from app.structured_data import as_script_text
from tests.support.browser import BASE_URL, Browser
from tests.support.tags import Document, plain, read


ORIGIN = "https://licode.example.test"
PAGES = list(indexable_pages().values())
CASE_PAGES = [page for page in PAGES if isinstance(page, CasePage)]
FIRST = CASE_PAGES[0]
AGENTS = (
    "Mozilla/5.0 (compatible; Googlebot/2.1)",
    "Mozilla/5.0 (compatible; GPTBot/1.2)",
    "Mozilla/5.0 (compatible; ClaudeBot/1.0)",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/140.0 Safari/537.36",
)


def page_id(page) -> str:
    return page.path


def body(page) -> Document:
    found = search_page(page.path)
    return read(f"<html><body>{found.visible}{found.gated}</body></html>")


def head(page) -> Document:
    return read(f"<html><head>{indexable_head(page, ORIGIN)}</head></html>")


def kept(case: Case) -> dict:
    attempt = CaseAttempt(
        id="0", direction_key=case.taken.key, note=None, seen_at=datetime(2026, 1, 1, tzinfo=UTC)
    )
    return attempt_payload(case, attempt, None)


def served(path: str, agent: str = AGENTS[-1]) -> httpx.Response:
    return httpx.get(f"{BASE_URL}{path}", headers={"User-Agent": agent}, timeout=10)


def secrets_of(case: Case) -> list[str]:
    return [case.lesson, case.provenance.note, *(event.text for event in case.unwind), *(event.title for event in case.unwind)]


def test_the_indexable_pages_are_the_six_site_pages_and_every_journey_and_case():
    cases = sum(len(journey.cases) for journey in journeys())
    assert len(PAGES) == 6 + len(journeys()) + cases == 35


@pytest.mark.parametrize("page", CASE_PAGES, ids=page_id)
def test_a_case_shows_its_change_and_gates_its_outcome(page):
    document = body(page)
    assert plain(page.case.situation) in document.visible_text
    for changed in page.case.files:
        for line in changed["diff"].splitlines():
            assert plain(line).strip() in plain(document.visible_text)
    for secret in secrets_of(page.case):
        assert plain(secret) in document.gated_text
        assert plain(secret) not in document.visible_text


@pytest.mark.parametrize("page", CASE_PAGES, ids=page_id)
def test_the_gate_holds_exactly_what_a_kept_call_returns(page):
    document = body(page)
    call = kept(page.case)
    shown = [call["lesson"], call["unwind"]["heading"], call["taken"]["heading"], call["taken"]["label"]]
    shown += [call["provenance"]["label"], call["provenance"]["note"], call["provenance"]["link_label"]]
    links = [call["provenance"]["link_url"]]
    for event in call["unwind"]["events"]:
        shown += [event["title"], event["text"], event["aside"] or ""]
        for source in event["sources"]:
            shown += [source["label"], source["quote"]]
            links.append(source["url"])
    for text in shown:
        assert plain(text) in document.gated_text
    assert sorted(document.gated_links) == sorted(links)


@pytest.mark.parametrize("page", [page for page in PAGES if not isinstance(page, CasePage)], ids=page_id)
def test_no_other_page_holds_an_outcome(page):
    found = search_page(page.path)
    assert found.gated == ""
    for case_page in CASE_PAGES:
        for secret in secrets_of(case_page.case):
            assert plain(secret) not in body(page).visible_text


@pytest.mark.parametrize("page", PAGES, ids=page_id)
def test_a_page_has_one_heading_one_title_and_one_canonical(page):
    assert len(body(page).headings) == 1
    tags = head(page)
    assert tags.titles == [search_page(page.path).title]
    assert tags.canonicals == [f"{ORIGIN}{page.path}"]
    assert tags.meta["description"] == search_page(page.path).description
    assert "robots" not in tags.meta


@pytest.mark.parametrize("page", PAGES, ids=page_id)
def test_every_internal_link_reaches_an_indexable_page(page):
    internal = [link for link in body(page).links if link.startswith("/")]
    assert internal
    assert all(link in indexable_pages() for link in internal if not isinstance(page, CasePage) or link != page.path)


def test_about_links_every_case():
    about = body(indexable_pages()["/about"])
    assert {page.path for page in CASE_PAGES} <= set(about.links)


@pytest.mark.parametrize("page", CASE_PAGES, ids=page_id)
def test_a_cases_structured_data_marks_only_the_gate_as_not_free(page):
    article, trail = head(page).json_ld
    copy = search_copy().cases[page.case.key]
    assert article["@type"] == "Article"
    assert article["isAccessibleForFree"] is False
    assert article["hasPart"] == {"@type": "WebPageElement", "isAccessibleForFree": False, "cssSelector": ".gated"}
    assert article["datePublished"] == f"{copy.published.isoformat()}T00:00:00+00:00"
    assert article["dateModified"] == f"{copy.modified(page.case).isoformat()}T00:00:00+00:00"
    assert article["image"] == f"{ORIGIN}/og/{case_card(page.case).image_name}"
    assert [item["position"] for item in trail["itemListElement"]] == [1, 2, 3]


def test_without_a_public_origin_a_page_names_no_address():
    tags = read(f"<html><head>{indexable_head(FIRST, None)}</head></html>")
    assert tags.canonicals == []
    assert tags.json_ld == []
    assert tags.titles == [search_page(FIRST.path).title]


def test_authored_text_cannot_leave_its_element():
    assert str(inline_code("<b> & `x<y`")) == "&lt;b&gt; &amp; <code>x&lt;y</code>"
    script = as_script_text({"name": "</script><script>alert(1)</script> & more"})
    assert "<" not in script and ">" not in script
    assert json.loads(script)["name"] == "</script><script>alert(1)</script> & more"


@pytest.mark.parametrize(
    "path, expected",
    [
        ("/weekly", "/"),
        ("/archive", "/journeys"),
        ("/settings/connections", "/settings"),
        ("/settings/stack", "/settings"),
        (f"/items/{FIRST.case.key}", FIRST.path),
        (f"/items/{FIRST.case.key}/reveal", FIRST.path),
        (f"/items/{FIRST.case.key}/carry", FIRST.path),
        (f"/tracks/{FIRST.journey.key}", f"/journeys/{FIRST.journey.key}"),
    ],
)
def test_a_retired_address_moves_once(path, expected):
    assert address_of(path) == Moved(expected)
    assert not isinstance(address_of(expected), (Moved, Missing))


@pytest.mark.parametrize(
    "path",
    [
        "/nowhere",
        "/items/no-such-change",
        "/tracks/no-such-track",
        "/journeys/no-such-journey",
        "/cases/no-such-case",
        "/investigate/tenant-profile-cache",
        "/investigate",
        "/checks",
        "/checks/abc",
        "/patterns",
        "/personal",
        f"/journeys/{FIRST.journey.key}/{FIRST.case.key}",
    ],
)
def test_an_unknown_address_is_missing(path):
    assert address_of(path) == Missing(path)


@pytest.mark.parametrize(
    "path",
    ["/history", "/settings", "/settings/topics", "/settings/data", "/welcome", "/welcome/topics"],
)
def test_a_private_address_is_private(path):
    assert address_of(path) == PrivatePage(path)


def test_a_trailing_slash_names_the_same_page():
    assert address_of(f"{FIRST.path}/") == address_of(FIRST.path)


def test_the_sitemap_lists_exactly_the_indexable_pages():
    root = ElementTree.fromstring(sitemap(ORIGIN))
    listed = [node.text for node in root.iter("{http://www.sitemaps.org/schemas/sitemap/0.9}loc")]
    assert listed == [f"{ORIGIN}{page.path}" for page in PAGES]


def test_robots_allows_everything_and_names_the_sitemap():
    assert robots(ORIGIN) == f"User-agent: *\nAllow: /\n\nSitemap: {ORIGIN}/sitemap.xml\n"
    assert "Sitemap" not in robots(None)


def test_llms_lists_every_case():
    text = llms(ORIGIN)
    assert all(f"({ORIGIN}{page.path})" in text for page in CASE_PAGES)


def test_every_client_is_served_the_same_bytes():
    bodies = {served(FIRST.path, agent).content for agent in AGENTS}
    assert len(bodies) == 1


@pytest.mark.parametrize("page", PAGES, ids=page_id)
def test_a_served_page_is_whole(page):
    response = served(f"{page.path}?utm_source=x")
    document = read(response.text)
    assert response.status_code == 200
    assert document.titles == [search_page(page.path).title]
    assert document.canonicals == [f"{BASE_URL}{page.path}"]
    assert len(document.headings) == 1
    assert "robots" not in document.meta


def test_a_served_retired_address_moves_permanently_and_keeps_its_query():
    response = served(f"/items/{FIRST.case.key}?utm_source=x")
    assert response.status_code == 301
    assert response.headers["location"] == f"{FIRST.path}?utm_source=x"


@pytest.mark.parametrize("path, status", [("/nowhere", 404), ("/cases/no-such-case", 404), ("/history", 200), ("/patterns", 404), ("/investigate/tenant-profile-cache", 404), ("/checks/abc", 404)])
def test_a_page_not_for_search_asks_not_to_be_indexed(path, status):
    response = served(path)
    document = read(response.text)
    assert response.status_code == status
    assert document.meta["robots"] == "noindex"
    assert document.canonicals == []
    assert "abc" not in "".join(document.titles)


@pytest.mark.parametrize(
    "path, media", [("/robots.txt", "text/plain"), ("/llms.txt", "text/plain"), ("/sitemap.xml", "application/xml")]
)
def test_a_crawl_file_is_served_as_itself(path, media):
    response = served(path)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith(media)
    assert "<html" not in response.text


def test_the_api_still_withholds_the_outcome_before_a_call():
    visitor = Browser()
    try:
        payload = json.dumps(visitor.get(f"/api/cases/{FIRST.case.key}").json())
        for secret in secrets_of(FIRST.case):
            assert secret not in payload
    finally:
        visitor.discard()


def test_about_lists_every_case_and_no_outcome():
    payload = httpx.get(f"{BASE_URL}/api/about", timeout=10).json()
    listed = [entry["url"] for journey in payload["journeys"] for entry in journey["cases"]]
    assert listed == [page.path for page in CASE_PAGES]
