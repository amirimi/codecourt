"""The text of each indexable page as the server writes it, for readers that run no scripts.

What a person may read before a call goes inside `#root`, where React replaces it with the interactive page. A case's
outcome goes into `.gated` beside `#root`, which the stylesheet hides. Every client receives the same bytes. The
outcome holds only what the page shows a person after a signed-in call.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import cache
from html import escape
from pathlib import Path
from typing import assert_never

from jinja2 import Environment, FileSystemLoader, StrictUndefined
from markupsafe import Markup

from app.addresses import (
    AboutPage,
    CasePage,
    HomePage,
    IndexablePage,
    JourneyPage,
    JourneysPage,
    SitePage,
    indexable_pages,
)
from app.case_payloads import specimen_payload, taken_heading, unwind_payload
from app.patches import patch_summary
from app.practice import journeys
from app.search_copy import PageCopy, search_copy, tab_title
from app.site_pages import site_pages
from app.structured_data import as_script_text, structured_data


TEMPLATES = Path(__file__).parent / "templates"
INLINE_CODE = re.compile(r"`([^`]*)`")
PROPOSITION = "Make the call before you know how it ended."
HOME_LEDE = "Read a real change, submit your answer, then see what happened."
JOURNEYS_HEADING = "Make the call, then see what happened."
JOURNEYS_LEDE = "Each journey is a run of related changes, taken one call at a time."


@dataclass(frozen=True)
class SearchPage:
    title: str
    description: str
    visible: str
    gated: str


def inline_code(text: str) -> Markup:
    """Authored text with its backticked code marked up, as the page renders it."""
    return Markup(INLINE_CODE.sub(r"<code>\1</code>", escape(text)))


@cache
def templates() -> Environment:
    environment = Environment(
        loader=FileSystemLoader(TEMPLATES),
        autoescape=True,
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
    )
    environment.filters["inline_code"] = inline_code
    return environment


def copy_of(page: IndexablePage) -> PageCopy:
    copy = search_copy()
    match page:
        case HomePage():
            return copy.pages["home"]
        case JourneysPage():
            return copy.pages["journeys"]
        case AboutPage():
            return copy.pages["about"]
        case SitePage():
            return copy.pages[page.key]
        case JourneyPage():
            return copy.journeys[page.journey.key]
        case CasePage():
            return copy.cases[page.case.key].page
        case _:
            assert_never(page)


def visible_text(page: IndexablePage) -> str:
    match page:
        case HomePage():
            specimen = specimen_payload(journeys()[0].cases[0])
            return render("home.html", {"heading": PROPOSITION, "lede": HOME_LEDE, "specimen": specimen})
        case JourneysPage():
            return render("journeys.html", {"heading": JOURNEYS_HEADING, "lede": JOURNEYS_LEDE, "journeys": journeys()})
        case AboutPage():
            return render("about.html", {"journeys": journeys()})
        case SitePage():
            return render("site_page.html", {"page": site_pages()[page.key]})
        case JourneyPage():
            return render("journey.html", {"journey": page.journey})
        case CasePage():
            patch = patch_summary(page.case.files)["patch"]
            return render("case.html", {"journey": page.journey, "case": page.case, "patch": patch})
        case _:
            assert_never(page)


def gated_text(page: IndexablePage) -> str:
    match page:
        case CasePage():
            context = {
                "case": page.case,
                "unwind": unwind_payload(page.case),
                "taken_heading": taken_heading(page.case),
            }
            return render("outcome.html", context)
        case HomePage() | JourneysPage() | AboutPage() | SitePage() | JourneyPage():
            return ""
        case _:
            assert_never(page)


def render(template: str, context: dict[str, object]) -> str:
    return templates().get_template(template).render(context)


@cache
def search_page(path: str) -> SearchPage:
    """One indexable page, rendered once. Its text comes only from the fixtures and the copy, so it never changes."""
    page = indexable_pages()[path]
    copy = copy_of(page)
    return SearchPage(
        title=tab_title(copy.title),
        description=copy.description,
        visible=visible_text(page),
        gated=gated_text(page),
    )


def indexable_head(page: IndexablePage, origin: str | None) -> str:
    """The tags only an indexable page has. A canonical and JSON-LD need the public origin."""
    found = search_page(page.path)
    tags = [
        f"<title>{escape(found.title)}</title>",
        f'<meta name="description" content="{escape(found.description)}" />',
    ]
    if origin is not None:
        tags.append(f'<link rel="canonical" href="{escape(origin + page.path)}" />')
        tags.extend(
            f'<script type="application/ld+json">{as_script_text(document)}</script>'
            for document in structured_data(page, origin)
        )
    return "\n    ".join(tags)
