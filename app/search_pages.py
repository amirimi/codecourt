"""The text of each indexable page as the server writes it, for readers that run no scripts.

What a person may read before a call goes beside the empty `#root` in `.prerender`, which stays readable until the
interactive page is ready and removes it. A case's outcome goes into `.gated`, which the stylesheet hides. Every client
receives the same bytes. The outcome holds only what the page shows a person after a signed-in call.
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
    LanguagePage,
    SitePage,
    indexable_pages,
)
from app.case_payloads import catalog_listing, language_groups, specimen_payload, taken_heading, unwind_payload
from app.language_pages import language_pages, page_for
from app.patches import patch_summary
from app.practice import journeys
from app.search_copy import PageCopy, search_copy, tab_title
from app.site_pages import site_pages
from app.structured_data import as_script_text, structured_data


TEMPLATES = Path(__file__).parent / "templates"
INLINE_CODE = re.compile(r"(`+)(.+?)\1")
FEED_PATH = "/cases.atom"
FEED_TITLE = "New cases on CodeCourt"
PROPOSITION = "AI writes the code. You still answer for it."
HOME_EYEBROW = "Code review practice on CodeCourt"
HOME_LEDE = "Keep your judgment sharp on real pull requests in Python and Go. Read one, make your call, then see what happened. Free and open source."
JOURNEYS_HEADING = "Code review exercises"
JOURNEYS_LEDE = "Each journey is a run of related changes, taken one call at a time."


@dataclass(frozen=True)
class SearchPage:
    title: str
    description: str
    visible: str
    gated: str


def inline_code(text: str) -> Markup:
    """Authored text with its backticked code marked up, as the page renders it."""
    return Markup(INLINE_CODE.sub(r"<code>\2</code>", escape(text)))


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
        case SitePage() | LanguagePage():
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
            return render("home.html", {"eyebrow": HOME_EYEBROW, "heading": PROPOSITION, "lede": HOME_LEDE, "specimen": specimen})
        case JourneysPage():
            return render("journeys.html", {"heading": JOURNEYS_HEADING, "lede": JOURNEYS_LEDE, "journeys": catalog_listing()})
        case AboutPage():
            return render("about.html", {"page": site_pages()["about"], "journeys": catalog_listing()})
        case SitePage():
            return render("site_page.html", {"page": site_pages()[page.key]})
        case LanguagePage():
            return render("language.html", {"page": language_pages()[page.key], "groups": language_groups(page.key)})
        case JourneyPage():
            return render("journey.html", {"journey": page.journey, "language_page": page_for(page.journey.language)})
        case CasePage():
            patch = patch_summary(page.case.files)["patch"]
            context = {
                "journey": page.journey,
                "case": page.case,
                "patch": patch,
                "language_page": page_for(page.case.language),
            }
            return render("case.html", context)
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
        case HomePage() | JourneysPage() | AboutPage() | SitePage() | LanguagePage() | JourneyPage():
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


def shows_its_subject(page: IndexablePage) -> bool:
    """Whether the page's preview image shows this page, so a search engine may show it large. The other site pages
    share Home's card."""
    match page:
        case HomePage() | JourneyPage() | CasePage():
            return True
        case JourneysPage() | AboutPage() | SitePage() | LanguagePage():
            return False
        case _:
            assert_never(page)


def lists_new_cases(page: IndexablePage) -> bool:
    match page:
        case HomePage() | JourneysPage():
            return True
        case AboutPage() | SitePage() | LanguagePage() | JourneyPage() | CasePage():
            return False
        case _:
            assert_never(page)


def indexable_head(page: IndexablePage, origin: str | None) -> str:
    """The tags only an indexable page has. A canonical, the feed and JSON-LD need the public origin."""
    found = search_page(page.path)
    tags = [
        f"<title>{escape(found.title)}</title>",
        f'<meta name="description" content="{escape(found.description)}" />',
    ]
    if shows_its_subject(page):
        tags.append('<meta name="robots" content="max-image-preview:large" />')
    if origin is not None and lists_new_cases(page):
        tags.append(f'<link rel="alternate" type="application/atom+xml" title="{FEED_TITLE}" href="{escape(origin + FEED_PATH)}" />')
    if origin is not None:
        tags.append(f'<link rel="canonical" href="{escape(origin + page.path)}" />')
        tags.extend(
            f'<script type="application/ld+json">{as_script_text(document)}</script>'
            for document in structured_data(page, origin)
        )
    return "\n    ".join(tags)
