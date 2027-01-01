"""The JSON-LD each indexable page carries.

A case marks `.gated` as not free. Its outcome is in the page for every client, and the page shows it to a person only
after a signed-in call. This is the declaration Google asks of a page whose text needs registration.
"""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, time
from typing import assert_never
from urllib.parse import urlsplit

from app.addresses import AboutPage, CasePage, HomePage, IndexablePage, JourneyPage, JourneysPage, LanguagePage, SitePage
from app.language_pages import language_pages
from app.link_preview import case_card, image_address, plain, site_card
from app.practice import Journey
from app.search_copy import SITE_NAME, search_copy
from app.site_pages import site_pages


GATED_SELECTOR = ".gated"
CONTEXT = "https://schema.org"
LANGUAGE = "en"


def author(origin: str) -> dict[str, object]:
    """The one person every page names, under one identifier."""
    return {
        "@type": "Person",
        "@id": f"{origin}/#author",
        "name": "Amir Karimi",
        "url": "https://amirkarimi.org",
        "sameAs": ["https://github.com/amirimi", "https://amirkarimi.substack.com"],
    }


def website_id(origin: str) -> str:
    return f"{origin}/#website"


def breadcrumbs(origin: str, trail: list[tuple[str, str]]) -> dict[str, object]:
    return {
        "@context": CONTEXT,
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": position, "name": name, "item": f"{origin}{path}"}
            for position, (name, path) in enumerate(trail, start=1)
        ],
    }


def journey_trail(journey: Journey) -> list[tuple[str, str]]:
    return [("Journeys", "/journeys"), (journey.title, f"/journeys/{journey.key}")]


def website(origin: str) -> dict[str, object]:
    return {
        "@context": CONTEXT,
        "@type": "WebSite",
        "@id": website_id(origin),
        "name": SITE_NAME,
        "alternateName": urlsplit(origin).netloc,
        "inLanguage": LANGUAGE,
        "url": f"{origin}/",
        "description": search_copy().pages["home"].description,
        "author": author(origin),
    }


def start_of(day: date) -> str:
    """The first moment of a day in UTC. Google asks for a time and a zone, and the copy keeps only days."""
    return datetime.combine(day, time.min, tzinfo=UTC).isoformat()


def article(origin: str, page: CasePage) -> dict[str, object]:
    copy = search_copy().cases[page.case.key]
    return {
        "@context": CONTEXT,
        "@type": "Article",
        "headline": copy.page.title,
        "description": copy.page.description,
        "image": image_address(case_card(page.case), origin),
        "author": author(origin),
        "datePublished": start_of(copy.published),
        "dateModified": start_of(copy.modified),
        "mainEntityOfPage": f"{origin}{page.path}",
        "isPartOf": {"@id": website_id(origin)},
        "inLanguage": LANGUAGE,
        "isAccessibleForFree": False,
        "hasPart": {"@type": "WebPageElement", "isAccessibleForFree": False, "cssSelector": GATED_SELECTOR},
    }


def written_page(origin: str, page: SitePage) -> list[dict[str, object]]:
    """A site page with an author is an article anyone can read whole. The others describe nothing a schema helps with."""
    text = site_pages()[page.key]
    if text.author is None:
        return []
    assert text.updated is not None, "An authored page carries its date."
    copy = search_copy().pages[page.key]
    return [
        {
            "@context": CONTEXT,
            "@type": "Article",
            "headline": copy.title,
            "description": copy.description,
            "image": image_address(site_card(), origin),
            "author": author(origin),
            "datePublished": start_of(text.updated),
            "dateModified": start_of(text.updated),
            "mainEntityOfPage": f"{origin}{page.path}",
            "isPartOf": {"@id": website_id(origin)},
            "inLanguage": LANGUAGE,
            "isAccessibleForFree": True,
        }
    ]


def collection(origin: str, page: LanguagePage) -> dict[str, object]:
    copy = search_copy().pages[page.key]
    return {
        "@context": CONTEXT,
        "@type": "CollectionPage",
        "name": copy.title,
        "description": copy.description,
        "url": f"{origin}{page.path}",
        "isPartOf": {"@id": website_id(origin)},
        "inLanguage": LANGUAGE,
        "isAccessibleForFree": True,
    }


def structured_data(page: IndexablePage, origin: str) -> list[dict[str, object]]:
    match page:
        case HomePage():
            return [website(origin)]
        case JourneyPage():
            return [breadcrumbs(origin, journey_trail(page.journey))]
        case CasePage():
            trail = [*journey_trail(page.journey), (plain(page.case.title), page.path)]
            return [article(origin, page), breadcrumbs(origin, trail)]
        case LanguagePage():
            trail = [("Journeys", "/journeys"), (language_pages()[page.key].heading, page.path)]
            return [collection(origin, page), breadcrumbs(origin, trail)]
        case SitePage():
            return written_page(origin, page)
        case JourneysPage() | AboutPage():
            return []
        case _:
            assert_never(page)


def as_script_text(document: dict[str, object]) -> str:
    """JSON that cannot close the script element it sits in."""
    text = json.dumps(document, ensure_ascii=False)
    return text.replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e")
