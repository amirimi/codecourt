"""What each address outside the API answers: a page search engines may index, a private page, a move, or nothing.

React renders every page, but the server decides the status, so an unknown address is a real 404 and a retired one
moves permanently. A private page holds one person's records or an interactive session and asks not to be indexed.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import cache

from app.language_pages import LANGUAGE_KEYS, LanguageKey
from app.practice import Case, Journey, find_case, find_journey, journey_moves, journeys
from app.site_pages import SITE_PAGE_KEYS, SitePageKey


@dataclass(frozen=True)
class HomePage:
    path: str = "/"


@dataclass(frozen=True)
class JourneysPage:
    path: str = "/journeys"


@dataclass(frozen=True)
class AboutPage:
    path: str = "/about"


@dataclass(frozen=True)
class SitePage:
    key: SitePageKey

    @property
    def path(self) -> str:
        return f"/{self.key}"


@dataclass(frozen=True)
class LanguagePage:
    key: LanguageKey

    @property
    def path(self) -> str:
        return f"/{self.key}"


@dataclass(frozen=True)
class JourneyPage:
    journey: Journey

    @property
    def path(self) -> str:
        return f"/journeys/{self.journey.key}"


@dataclass(frozen=True)
class CasePage:
    journey: Journey
    case: Case

    @property
    def path(self) -> str:
        return f"/cases/{self.case.key}"


@dataclass(frozen=True)
class PrivatePage:
    path: str


@dataclass(frozen=True)
class Moved:
    to: str


@dataclass(frozen=True)
class Missing:
    path: str


IndexablePage = HomePage | JourneysPage | AboutPage | SitePage | LanguagePage | JourneyPage | CasePage
Address = IndexablePage | PrivatePage | Moved | Missing

PRIVATE_PATHS = frozenset(
    {"/history", "/settings", "/settings/topics", "/settings/data", "/welcome"}
)
PRIVATE_PATTERNS = (re.compile(r"^/welcome/[^/]+$"),)
FIXED_MOVES = {
    "/index.html": "/",
    "/weekly": "/",
    "/archive": "/journeys",
    "/settings/connections": "/settings",
    "/settings/stack": "/settings",
}
FORMER_CASE = re.compile(r"^/items/([^/]+)(?:/reveal|/carry)?$")
JOURNEY_ADDRESS = re.compile(r"^/(?:journeys|tracks)/([^/]+)$")


@cache
def indexable_pages() -> dict[str, IndexablePage]:
    pages: list[IndexablePage] = [
        HomePage(),
        JourneysPage(),
        AboutPage(),
        *(SitePage(key) for key in SITE_PAGE_KEYS),
        *(LanguagePage(key) for key in LANGUAGE_KEYS),
    ]
    for journey in journeys():
        pages.append(JourneyPage(journey))
        pages.extend(CasePage(journey, case) for case in journey.cases)
    return {page.path: page for page in pages}


def is_private(path: str) -> bool:
    return path in PRIVATE_PATHS or any(pattern.match(path) for pattern in PRIVATE_PATTERNS)


def move_of(path: str) -> str | None:
    """Where a retired address went. A former case moves only when its key still names one. A retired journey moves to
    the one that took its cases."""
    if path in FIXED_MOVES:
        return FIXED_MOVES[path]
    former_case = FORMER_CASE.match(path)
    if former_case is not None and find_case(former_case.group(1)) is not None:
        return f"/cases/{former_case.group(1)}"
    asked = JOURNEY_ADDRESS.match(path)
    if asked is None:
        return None
    current = find_journey(journey_moves().get(asked.group(1), asked.group(1)))
    if current is None or JourneyPage(current).path == path:
        return None
    return JourneyPage(current).path


def without_trailing_slash(path: str) -> str:
    return path.rstrip("/") or "/"


def address_of(requested: str) -> Address:
    """What a requested path answers. A known page answers only at its own spelling, so a trailing slash moves to it."""
    path = without_trailing_slash(requested)
    moved = move_of(path)
    if moved is not None:
        return Moved(moved)
    page = indexable_pages().get(path)
    known = page is not None or is_private(path)
    if known and path != requested:
        return Moved(path)
    if page is not None:
        return page
    if known:
        return PrivatePage(path)
    return Missing(path)
