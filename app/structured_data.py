"""The JSON-LD each indexable page carries.

A case marks `.gated` as not free. Its outcome is in the page for every client, and the page shows it to a person only
after a signed-in call. This is the declaration Google asks of a page whose text needs registration.
"""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, time
from typing import assert_never

from app.addresses import AboutPage, CasePage, HomePage, IndexablePage, JourneyPage, JourneysPage, SitePage
from app.link_preview import case_card, image_address
from app.practice import Journey
from app.search_copy import SITE_NAME, search_copy


AUTHOR = {"@type": "Person", "name": "Amir Karimi", "url": "https://github.com/amirimi"}
GATED_SELECTOR = ".gated"
CONTEXT = "https://schema.org"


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
        "name": SITE_NAME,
        "url": f"{origin}/",
        "description": search_copy().pages["home"].description,
        "author": AUTHOR,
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
        "author": AUTHOR,
        "datePublished": start_of(copy.published),
        "dateModified": start_of(copy.modified(page.case)),
        "mainEntityOfPage": f"{origin}{page.path}",
        "isAccessibleForFree": False,
        "hasPart": {"@type": "WebPageElement", "isAccessibleForFree": False, "cssSelector": GATED_SELECTOR},
    }


def structured_data(page: IndexablePage, origin: str) -> list[dict[str, object]]:
    match page:
        case HomePage():
            return [website(origin)]
        case JourneyPage():
            return [breadcrumbs(origin, journey_trail(page.journey))]
        case CasePage():
            trail = [*journey_trail(page.journey), (page.case.title, page.path)]
            return [article(origin, page), breadcrumbs(origin, trail)]
        case JourneysPage() | AboutPage() | SitePage():
            return []
        case _:
            assert_never(page)


def as_script_text(document: dict[str, object]) -> str:
    """JSON that cannot close the script element it sits in."""
    text = json.dumps(document, ensure_ascii=False)
    return text.replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e")
