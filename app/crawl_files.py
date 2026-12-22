"""The files crawlers and feed readers ask for by name. Each lists only indexable pages."""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from datetime import UTC, date, datetime, time
from xml.etree import ElementTree
from xml.sax.saxutils import escape

from app.addresses import AboutPage, CasePage, HomePage, IndexablePage, JourneyPage, JourneysPage, SitePage, indexable_pages
from app.link_preview import plain
from app.search_copy import SITE_NAME, SearchCopy, search_copy
from app.search_pages import FEED_PATH, FEED_TITLE, copy_of


ATOM = "http://www.w3.org/2005/Atom"
FEED_ID = "tag:codecourt.org,2026:cases"
FEED_LENGTH = 20
REPOSITORY = "https://github.com/amirimi/codecourt"
AUTHOR = "Amir Karimi"
OUTCOME_NOTE = "Descriptions can name a case's documented outcome. A reader who wants to decide first should open the case."


def robots(origin: str | None) -> str:
    lines = ["User-agent: *", "Allow: /"]
    if origin is not None:
        lines.extend(("", f"Sitemap: {origin}/sitemap.xml"))
    return "\n".join(lines) + "\n"


def last_modified(page: IndexablePage) -> str:
    """A case's publication or reviewed edit. No other page records when its substance changed, so none gives a date."""
    if not isinstance(page, CasePage):
        return ""
    return f"<lastmod>{search_copy().cases[page.case.key].modified.isoformat()}</lastmod>"


def sitemap(origin: str) -> str:
    entries = "\n".join(
        f"  <url><loc>{escape(origin + page.path)}</loc>{last_modified(page)}</url>" for page in indexable_pages().values()
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"{entries}\n"
        "</urlset>\n"
    )


def listed(origin: str, pages: Sequence[IndexablePage]) -> list[str]:
    copies = [(page, copy_of(page)) for page in pages]
    return [f"- [{copy.title}]({origin}{page.path}): {copy.description}" for page, copy in copies]


def llms(origin: str) -> str:
    """A short directory of the public pages, in the words the pages themselves use."""
    pages = list(indexable_pages().values())
    site = [page for page in pages if isinstance(page, HomePage | JourneysPage | AboutPage | SitePage)]
    lines = [
        f"# {SITE_NAME}",
        "",
        f"> {search_copy().pages['about'].description}",
        "",
        "A guest can read every case and prepare an answer. Submitting an answer needs a free Google or GitHub sign-in, and no answer is graded.",
        f"Adapted cases link the public change and the sources they quote. {AUTHOR} maintains the project at {REPOSITORY}.",
        "",
        "## Site",
        "",
        *listed(origin, site),
        "",
        "## Journeys",
        "",
        *listed(origin, [page for page in pages if isinstance(page, JourneyPage)]),
        "",
        "## Cases",
        "",
        OUTCOME_NOTE,
        "",
        *listed(origin, [page for page in pages if isinstance(page, CasePage)]),
    ]
    return "\n".join(lines) + "\n"


def instant(day: date) -> str:
    """The copy keeps days, so a feed date is that day's midnight in UTC."""
    return datetime.combine(day, time.min, tzinfo=UTC).isoformat()


def newest(pages: Sequence[CasePage], copy: SearchCopy) -> list[CasePage]:
    """The most recently published cases first, and by key within a day."""
    by_key = sorted(pages, key=lambda page: page.case.key)
    return sorted(by_key, key=lambda page: copy.cases[page.case.key].published, reverse=True)[:FEED_LENGTH]


def text_element(parent: ElementTree.Element, name: str, text: str) -> None:
    ElementTree.SubElement(parent, f"{{{ATOM}}}{name}").text = text


def link_element(parent: ElementTree.Element, rel: str, href: str) -> None:
    ElementTree.SubElement(parent, f"{{{ATOM}}}link", {"rel": rel, "href": href})


def origin_label(page: CasePage) -> str:
    if page.case.provenance.kind == "authored":
        return f"Written for {SITE_NAME}."
    return "Adapted from a public change."


def feed(origin: str, pages: Sequence[CasePage], copy: SearchCopy) -> bytes:
    """An Atom feed of the newest cases. An entry says what its page shows before a call and never the search description,
    which may name an outcome. `catalog_revised` moves the feed's date when a removal leaves no entry to carry it."""
    ElementTree.register_namespace("", ATOM)
    root = ElementTree.Element(f"{{{ATOM}}}feed")
    shown = newest(pages, copy)
    text_element(root, "id", FEED_ID)
    text_element(root, "title", FEED_TITLE)
    text_element(root, "updated", instant(max([copy.catalog_revised, *(copy.cases[page.case.key].modified for page in shown)])))
    text_element(ElementTree.SubElement(root, f"{{{ATOM}}}author"), "name", AUTHOR)
    link_element(root, "self", f"{origin}{FEED_PATH}")
    link_element(root, "alternate", f"{origin}/journeys")
    for page in shown:
        entry = ElementTree.SubElement(root, f"{{{ATOM}}}entry")
        written = copy.cases[page.case.key]
        text_element(entry, "id", f"{origin}{page.path}")
        text_element(entry, "title", plain(page.case.title))
        link_element(entry, "alternate", f"{origin}{page.path}")
        text_element(entry, "published", instant(written.published))
        text_element(entry, "updated", instant(written.modified))
        text_element(entry, "summary", f"{plain(page.case.situation)} {origin_label(page)}")
    return ElementTree.tostring(root, encoding="utf-8", xml_declaration=True)


def case_feed(origin: str) -> bytes:
    return feed(origin, [page for page in indexable_pages().values() if isinstance(page, CasePage)], search_copy())


def entity_tag(body: bytes) -> str:
    return f'"{hashlib.sha256(body).hexdigest()[:32]}"'


def names_tag(condition: str | None, tag: str) -> bool:
    """Whether an If-None-Match header names this tag, compared weakly as RFC 9110 asks."""
    if condition is None:
        return False
    return any(given.strip().removeprefix("W/") in ("*", tag) for given in condition.split(","))
