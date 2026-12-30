import json
from collections import deque
from dataclasses import replace
from datetime import UTC, date, datetime
from xml.etree import ElementTree

import httpx
import pytest

from app.addresses import AboutPage, CasePage, HomePage, JourneyPage, JourneysPage, LanguagePage, Missing, Moved, PrivatePage, address_of, indexable_pages
from app.case_payloads import attempt_payload
from app.crawl_files import FEED_LENGTH, entity_tag, feed, llms, modified_on, names_tag, robots, sitemap
from app.db import CaseAttempt
from app.link_preview import case_card
from app.language_pages import LANGUAGE_KEYS, page_for
from app.practice import Case, journey_moves, journeys
from app.search_copy import search_copy
from app.search_pages import FEED_PATH, indexable_head, inline_code, search_page
from app.site_pages import SITE_PAGE_KEYS, site_pages
from app.structured_data import as_script_text, structured_data
from tests.support.browser import BASE_URL, Browser
from tests.support.tags import Document, plain, read


ORIGIN = "https://codecourt.example.test"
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


def test_the_indexable_pages_are_the_site_pages_and_every_journey_and_case():
    cases = sum(len(journey.cases) for journey in journeys())
    assert len(PAGES) == len(("/", "/journeys", "/about")) + len(SITE_PAGE_KEYS) + len(LANGUAGE_KEYS) + len(journeys()) + cases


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
    assert tags.meta.get("robots") in (None, "max-image-preview:large")


@pytest.mark.parametrize("page", PAGES, ids=page_id)
def test_every_internal_link_reaches_an_indexable_page(page):
    internal = [link for link in body(page).links if link.startswith("/") and link != FEED_PATH]
    assert internal
    assert all(link in indexable_pages() for link in internal if not isinstance(page, CasePage) or link != page.path)


@pytest.mark.parametrize("path", ["/about", "/journeys"])
def test_the_directory_and_the_catalog_each_link_every_case(path):
    assert {page.path for page in CASE_PAGES} <= set(body(indexable_pages()[path]).links)


def reached_from_home(without: str | None) -> dict[str, int]:
    """Clicks from Home to each page over the links the server writes, as if one page did not exist."""
    distance = {"/": 0}
    waiting = deque(["/"])
    while waiting:
        path = waiting.popleft()
        for link in body(indexable_pages()[path]).links:
            if link in indexable_pages() and link not in distance and link != without:
                distance[link] = distance[path] + 1
                waiting.append(link)
    return distance


def test_every_case_is_two_clicks_from_home_and_none_depends_on_about():
    whole, without_about = reached_from_home(None), reached_from_home("/about")
    assert set(whole) == set(indexable_pages())
    assert all(whole[page.path] <= 2 and page.path in without_about for page in CASE_PAGES)


@pytest.mark.parametrize("page", PAGES, ids=page_id)
def test_every_page_has_a_visible_way_home_and_to_the_catalog(page):
    document = body(page)
    assert {"/", "/journeys"} <= set(document.links)
    assert document.link_labels["/"] == "CodeCourt home"
    assert "/logo.svg#logo" in document.drawings


def test_the_guide_is_linked_from_home_about_and_the_catalog():
    for path in ("/", "/about", "/journeys"):
        assert "/how-to-practice-code-review" in body(indexable_pages()[path]).links


def test_the_language_pages_are_linked_from_home_the_catalog_the_guide_and_every_case_and_journey():
    for path in ("/", "/journeys", "/how-to-practice-code-review"):
        assert {f"/{key}" for key in LANGUAGE_KEYS} <= set(body(indexable_pages()[path]).links)
    for page in PAGES:
        if isinstance(page, CasePage | JourneyPage):
            assert page_for(page.journey.language).path in body(page).links


def test_the_website_is_one_entity_every_article_belongs_to():
    website, = head(indexable_pages()["/"]).json_ld
    assert website["@id"] == f"{ORIGIN}/#website"
    assert (website["name"], website["url"], website["inLanguage"]) == ("CodeCourt", f"{ORIGIN}/", "en")
    article = head(FIRST).json_ld[0]
    assert article["isPartOf"] == {"@id": website["@id"]}
    assert article["author"] == website["author"]
    guide, = head(indexable_pages()["/how-to-practice-code-review"]).json_ld
    assert guide["isAccessibleForFree"] is True and guide["author"] == website["author"]


def test_only_a_page_whose_card_shows_it_offers_a_large_image():
    for page in PAGES:
        large = head(page).meta.get("robots") == "max-image-preview:large"
        assert large == isinstance(page, HomePage | JourneyPage | CasePage)


@pytest.mark.parametrize("page", CASE_PAGES, ids=page_id)
def test_a_cases_structured_data_marks_only_the_gate_as_not_free(page):
    article, trail = head(page).json_ld
    copy = search_copy().cases[page.case.key]
    assert article["@type"] == "Article"
    assert article["isAccessibleForFree"] is False
    assert article["hasPart"] == {"@type": "WebPageElement", "isAccessibleForFree": False, "cssSelector": ".gated"}
    assert article["datePublished"] == f"{copy.published.isoformat()}T00:00:00+00:00"
    assert article["dateModified"] == f"{copy.modified.isoformat()}T00:00:00+00:00"
    assert article["image"] == f"{ORIGIN}/og/{case_card(page.case).image_name}"
    assert [item["position"] for item in trail["itemListElement"]] == [1, 2, 3]


def test_structured_data_names_each_case_without_backticks():
    marked = [page for page in CASE_PAGES if "`" in page.case.title]
    assert marked
    for page in marked:
        assert "`" not in json.dumps(structured_data(page, ORIGIN))


def test_without_a_public_origin_a_page_names_no_address():
    tags = read(f"<html><head>{indexable_head(FIRST, None)}</head></html>")
    assert tags.canonicals == []
    assert tags.json_ld == []
    assert tags.titles == [search_page(FIRST.path).title]


def test_authored_text_cannot_leave_its_element():
    assert str(inline_code("<b> & `x<y`")) == "&lt;b&gt; &amp; <code>x&lt;y</code>"
    assert str(inline_code("Warn if ``x`` is `y`, not a lone ` mark")) == "Warn if <code>x</code> is <code>y</code>, not a lone ` mark"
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
        *((f"/{place}/{retired}", f"/journeys/{current}") for retired, current in journey_moves().items() for place in ("journeys", "tracks")),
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


@pytest.mark.parametrize("path", [FIRST.path, "/journeys", "/about", "/history", "/welcome/topics"])
def test_a_trailing_slash_moves_to_the_pages_own_address(path):
    assert address_of(f"{path}/") == Moved(path)


@pytest.mark.parametrize("path, expected", [("/index.html", "/"), ("/archive/", "/journeys"), (f"/items/{FIRST.case.key}/", FIRST.path)])
def test_an_alias_resolves_in_one_step(path, expected):
    assert address_of(path) == Moved(expected)


@pytest.mark.parametrize("path", ["//evil.test/", "/%2Fevil.test", "/nowhere/"])
def test_an_unknown_path_never_becomes_a_destination(path):
    assert isinstance(address_of(path), Missing)


def test_the_sitemap_lists_exactly_the_indexable_pages():
    root = ElementTree.fromstring(sitemap(ORIGIN))
    listed = [node.text for node in root.iter("{http://www.sitemaps.org/schemas/sitemap/0.9}loc")]
    assert listed == [f"{ORIGIN}{page.path}" for page in PAGES]


def test_a_page_is_dated_by_what_it_shows_and_undated_when_nothing_records_it():
    copy = search_copy()
    newer = replace(copy, cases={**copy.cases, FIRST.case.key: replace(copy.cases[FIRST.case.key], revised=date(2030, 2, 2))})
    language = indexable_pages()[page_for(FIRST.case.language).path]
    for page in (FIRST, JourneyPage(FIRST.journey), JourneysPage(), language):
        assert modified_on(page, newer) == date(2030, 2, 2)
    other = next(page for page in PAGES if isinstance(page, LanguagePage) and page != language)
    assert modified_on(other, newer) == modified_on(other, copy)
    removed = replace(copy, catalog_revised=date(2031, 1, 1))
    assert modified_on(JourneysPage(), removed) == modified_on(language, removed) == date(2031, 1, 1)
    assert modified_on(indexable_pages()["/privacy"], copy) == site_pages()["privacy"].updated
    assert [modified_on(page, copy) for page in (HomePage(), AboutPage(), indexable_pages()["/contact"])] == [None, None, None]


def test_robots_allows_everything_and_names_the_sitemap():
    assert robots(ORIGIN) == f"User-agent: *\nAllow: /\n\nSitemap: {ORIGIN}/sitemap.xml\n"
    assert "Sitemap" not in robots(None)


def test_llms_lists_every_page_and_labels_the_copy_that_names_outcomes():
    text = llms(ORIGIN)
    assert all(f"({ORIGIN}{page.path})" in text for page in PAGES)
    assert "https://github.com/amirimi/codecourt" in text
    assert text.index("can name a case's documented outcome") < text.index(f"{ORIGIN}{FIRST.path}")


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
    assert document.meta.get("robots") in (None, "max-image-preview:large")
    start, end = response.text.index("<!--email_off-->"), response.text.index("<!--/email_off-->")
    assert start < response.text.index('<div class="prerender">') < end
    assert "@" not in read(response.text[end:]).visible_text
    if isinstance(page, CasePage):
        assert start < response.text.index('<section class="gated">') < end


def test_a_served_retired_address_moves_permanently_and_keeps_its_query():
    for path, expected in ((f"/items/{FIRST.case.key}", FIRST.path), ("/index.html", "/"), ("/journeys/", "/journeys"), ("/archive", "/journeys"), ("/journeys/grpc-go-connections-2/", "/journeys/what-goroutines-share")):
        for method in ("GET", "HEAD"):
            response = httpx.request(method, f"{BASE_URL}{path}?utm_source=x", timeout=10)
            assert response.status_code == 301
            assert response.headers["location"] == f"{expected}?utm_source=x"
        assert served(expected).status_code == 200


def test_a_host_the_site_does_not_own_is_refused():
    for host in ("licode.agentfolio.cloud", "evil.test"):
        response = httpx.get(f"{BASE_URL}/", headers={"Host": host}, timeout=10)
        assert response.status_code == 400
        assert "<html" not in response.text


def test_an_api_response_asks_not_to_be_indexed():
    for path in ("/api/about", "/api/journeys", "/api/nowhere"):
        assert served(path).headers["x-robots-tag"] == "noindex"
    refused = httpx.post(f"{BASE_URL}/api/auth/logout", timeout=10)
    assert refused.status_code == 403
    assert refused.headers["x-robots-tag"] == "noindex"
    assert "x-robots-tag" not in served("/").headers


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


ATOM = {"a": "http://www.w3.org/2005/Atom"}


def parsed_feed(pages, copy) -> ElementTree.Element:
    return ElementTree.fromstring(feed(ORIGIN, pages, copy))


def entry_keys(root: ElementTree.Element) -> list[str]:
    return [node.text.rsplit("/", 1)[1] for node in root.findall("a:entry/a:id", ATOM)]


def test_the_feed_lists_the_newest_cases_in_a_stable_order():
    copy = search_copy()
    keys = entry_keys(parsed_feed(CASE_PAGES, copy))
    assert keys == entry_keys(parsed_feed(CASE_PAGES[::-1], copy))
    assert len(keys) == len(set(keys)) == min(FEED_LENGTH, len(CASE_PAGES))
    order = [(-copy.cases[key].published.toordinal(), key) for key in keys]
    assert order == sorted(order)


def test_a_new_case_enters_the_feed_first_and_a_reviewed_edit_moves_its_date():
    copy = search_copy()
    added = replace(copy, cases={**copy.cases, FIRST.case.key: replace(copy.cases[FIRST.case.key], published=date(2030, 1, 1))})
    root = parsed_feed(CASE_PAGES, added)
    assert entry_keys(root)[0] == FIRST.case.key
    assert root.findtext("a:updated", namespaces=ATOM) == "2030-01-01T00:00:00+00:00"
    edited = replace(copy, cases={**added.cases, FIRST.case.key: replace(added.cases[FIRST.case.key], revised=date(2030, 2, 2))})
    entry = parsed_feed(CASE_PAGES, edited).find("a:entry", ATOM)
    assert entry.findtext("a:published", namespaces=ATOM) == "2030-01-01T00:00:00+00:00"
    assert entry.findtext("a:updated", namespaces=ATOM) == "2030-02-02T00:00:00+00:00"


def test_a_removal_leaves_the_feed_dated_by_the_catalogs_revision():
    copy = replace(search_copy(), catalog_revised=date(2031, 5, 6))
    root = parsed_feed(CASE_PAGES[1:], copy)
    assert root.findtext("a:updated", namespaces=ATOM) == "2031-05-06T00:00:00+00:00"
    empty = parsed_feed([], copy)
    assert empty.findall("a:entry", ATOM) == []
    assert empty.findtext("a:updated", namespaces=ATOM) == "2031-05-06T00:00:00+00:00"


def test_a_feed_entry_escapes_its_text_and_tells_no_outcome():
    text = feed(ORIGIN, CASE_PAGES, search_copy()).decode()
    for page in CASE_PAGES:
        assert search_copy().cases[page.case.key].page.description not in text
        for secret in secrets_of(page.case):
            assert plain(secret) not in text
    hostile = replace(FIRST, case=replace(FIRST.case, title="<b> & more"))
    assert parsed_feed([hostile], search_copy()).findtext("a:entry/a:title", namespaces=ATOM) == "<b> & more"


def test_an_entity_tag_matches_weakly_and_in_a_list():
    tag = entity_tag(b"feed")
    assert names_tag(tag, tag) and names_tag(f'"other", W/{tag}', tag) and names_tag("*", tag)
    assert not names_tag(None, tag) and not names_tag('"other"', tag)


def test_the_served_feed_answers_conditional_and_head_requests_the_same_for_everyone():
    first = served("/cases.atom")
    assert first.status_code == 200
    assert first.headers["content-type"].startswith("application/atom+xml")
    unchanged = httpx.get(f"{BASE_URL}/cases.atom", headers={"If-None-Match": first.headers["etag"]}, timeout=10)
    assert (unchanged.status_code, unchanged.content) == (304, b"")
    head_only = httpx.head(f"{BASE_URL}/cases.atom", timeout=10)
    assert head_only.status_code == 200 and head_only.headers["etag"] == first.headers["etag"]
    visitor = Browser()
    try:
        assert visitor.get("/cases.atom").content == first.content
    finally:
        visitor.discard()
    for node in ElementTree.fromstring(first.content).findall("a:entry/a:id", ATOM):
        assert served(node.text.removeprefix(BASE_URL)).status_code == 200


@pytest.mark.parametrize("page", PAGES, ids=page_id)
def test_only_home_and_the_catalog_announce_the_feed(page):
    announced = f'href="{ORIGIN}/cases.atom"' in indexable_head(page, ORIGIN)
    assert announced == isinstance(page, HomePage | JourneysPage)


def test_a_code_name_in_a_case_title_is_marked_as_code_in_its_heading():
    page = search_page("/cases/httpx-866-add-content-length-header-for-empty-bytestream")
    assert "<h1>Add <code>Content-Length</code> header for empty bytestream</h1>" in page.visible
