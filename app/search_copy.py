"""The title and description each indexable page offers to a search engine.

The copy lives in `search_copy.yaml`, apart from the cases, because it is written for searchers and the case format is
shared with the curator. A browser tab shows the title before a call, so no title names an outcome. A description
appears only in search results and may. Every case and journey has an entry, and nothing else does.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from functools import cache
from pathlib import Path

import yaml

from app.case_contract import MAX_SEARCH_DESCRIPTION, MAX_SEARCH_TITLE
from app.practice import Case, Journey, journeys
from app.site_pages import SITE_PAGE_KEYS, SitePageKey


SOURCE = Path(__file__).parent / "search_copy.yaml"
SITE_NAME = "LiCode"
MAX_TITLE = MAX_SEARCH_TITLE
MAX_DESCRIPTION = MAX_SEARCH_DESCRIPTION
PAGES = ("home", "journeys", "about", *SITE_PAGE_KEYS)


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
    page: PageCopy
    published: date

    def modified(self, case: Case) -> date:
        """The later of the day the case went up and the day its history was last checked."""
        if case.record is None:
            return self.published
        return max(self.published, date.fromisoformat(case.record.checked_through))


@dataclass(frozen=True)
class SearchCopy:
    pages: dict[str, PageCopy]
    journeys: dict[str, PageCopy]
    cases: dict[str, CaseCopy]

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


def parse_copy(document: dict[str, dict[str, dict]], held: tuple[Journey, ...]) -> SearchCopy:
    refuse_mismatch("page", set(document["pages"]), set(PAGES))
    refuse_mismatch("journey", set(document["journeys"]), {journey.key for journey in held})
    refuse_mismatch("case", set(document["cases"]), {case.key for journey in held for case in journey.cases})
    copy = SearchCopy(
        pages={key: page_copy(entry) for key, entry in document["pages"].items()},
        journeys={key: page_copy(entry) for key, entry in document["journeys"].items()},
        cases={
            key: CaseCopy(page=page_copy(entry), published=entry["published"])
            for key, entry in document["cases"].items()
        },
    )
    refuse_repeats(copy)
    return copy


@cache
def search_copy() -> SearchCopy:
    return parse_copy(yaml.safe_load(SOURCE.read_text()), tuple(journeys()))


def tab_title(title: str) -> str:
    """The tab names the page first and the site last. Home's title already opens with the site's name."""
    if title.startswith(f"{SITE_NAME}: "):
        return title
    return f"{title} · {SITE_NAME}"


def case_title(case: Case) -> str:
    return tab_title(search_copy().cases[case.key].page.title)


def site_page_title(key: SitePageKey) -> str:
    return tab_title(search_copy().pages[key].title)


def journey_title(journey: Journey) -> str:
    return tab_title(search_copy().journeys[journey.key].title)
