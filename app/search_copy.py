"""The title and description each indexable page offers to a search engine, and to a social app for a site page.

The copy lives in `search_copy.yaml`, apart from the cases, because it is written for searchers and the case format is
shared with the curator. A browser tab shows the title before a call, so no title names an outcome. A description
appears only in search results and may, so a link preview never carries a case's description. Every case and journey has
an entry, and nothing else does. A page may word its link preview apart from its search result with `share`.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from functools import cache
from pathlib import Path
from typing import Literal

import yaml

from app.case_contract import MAX_SEARCH_DESCRIPTION, MAX_SEARCH_TITLE
from app.language_pages import LANGUAGE_KEYS, LanguageKey
from app.practice import Case, Journey, journeys
from app.site_pages import WRITTEN_KEYS, WrittenKey


SOURCE = Path(__file__).parent / "search_copy.yaml"
SITE_NAME = "CodeCourt"
MAX_TITLE = MAX_SEARCH_TITLE
MAX_DESCRIPTION = MAX_SEARCH_DESCRIPTION
PageKey = Literal["home", "journeys"] | WrittenKey | LanguageKey
PAGES: tuple[PageKey, ...] = ("home", "journeys", *WRITTEN_KEYS, *LANGUAGE_KEYS)


class SearchCopyError(RuntimeError):
    pass


@dataclass(frozen=True)
class PageCopy:
    title: str
    description: str

    def __post_init__(self) -> None:
        if len(self.title) > MAX_TITLE:
            raise SearchCopyError(f"The title {self.title!r} is longer than {MAX_TITLE} characters.")
        if len(self.description) > MAX_DESCRIPTION:
            raise SearchCopyError(f"The description of {self.title!r} is longer than {MAX_DESCRIPTION} characters.")


@dataclass(frozen=True)
class CaseCopy:
    """A case's copy with the day it went up and, once its content was materially edited, the reviewed day of that edit.
    Checking a history again without changing what it says is no edit."""

    page: PageCopy
    published: date
    revised: date | None

    def __post_init__(self) -> None:
        if self.revised is not None and self.revised < self.published:
            raise SearchCopyError(f"{self.page.title!r} was revised before it was published.")

    @property
    def modified(self) -> date:
        return self.revised or self.published


@dataclass(frozen=True)
class SearchCopy:
    pages: dict[PageKey, PageCopy]
    shares: dict[PageKey, PageCopy]
    journeys: dict[str, PageCopy]
    cases: dict[str, CaseCopy]
    catalog_revised: date

    def share(self, key: PageKey) -> PageCopy:
        """What a link preview of a site page says."""
        return self.shares.get(key, self.pages[key])

    def every_page(self) -> list[PageCopy]:
        return [*self.pages.values(), *self.journeys.values(), *(entry.page for entry in self.cases.values())]


def refuse_mismatch(kind: str, written: set[str], expected: set[str]) -> None:
    if missing := sorted(expected - written):
        raise SearchCopyError(f"No search copy for the {kind} {missing[0]}.")
    if unknown := sorted(written - expected):
        raise SearchCopyError(f"Search copy names the {kind} {unknown[0]}, which does not exist.")


def refuse_repeats(copy: SearchCopy) -> None:
    for texts in ([page.title for page in copy.every_page()], [page.description for page in copy.every_page()]):
        repeated = sorted({text for text in texts if texts.count(text) > 1})
        if repeated:
            raise SearchCopyError(f"Two pages share the search copy {repeated[0]!r}.")


def page_copy(entry: dict[str, str]) -> PageCopy:
    return PageCopy(title=entry["title"], description=entry["description"])


def parse_copy(document: dict, held: tuple[Journey, ...]) -> SearchCopy:
    refuse_mismatch("page", set(document["pages"]), set(PAGES))
    refuse_mismatch("journey", set(document["journeys"]), {journey.key for journey in held})
    refuse_mismatch("case", set(document["cases"]), {case.key for journey in held for case in journey.cases})
    copy = SearchCopy(
        pages={key: page_copy(document["pages"][key]) for key in PAGES},
        shares={key: page_copy(document["pages"][key]["share"]) for key in PAGES if "share" in document["pages"][key]},
        journeys={key: page_copy(entry) for key, entry in document["journeys"].items()},
        cases={
            key: CaseCopy(page=page_copy(entry), published=entry["published"], revised=entry.get("revised"))
            for key, entry in document["cases"].items()
        },
        catalog_revised=document["catalog_revised"],
    )
    refuse_repeats(copy)
    return copy


@cache
def search_copy() -> SearchCopy:
    return parse_copy(yaml.safe_load(SOURCE.read_text()), tuple(journeys()))


def tab_title(title: str) -> str:
    """The tab names the page first and the site last, and never names the site twice."""
    if SITE_NAME in title:
        return title
    return f"{title} · {SITE_NAME}"


def case_title(case: Case) -> str:
    return tab_title(search_copy().cases[case.key].page.title)


def site_page_title(key: WrittenKey | LanguageKey) -> str:
    return tab_title(search_copy().pages[key].title)


def journey_title(journey: Journey) -> str:
    return tab_title(search_copy().journeys[journey.key].title)
