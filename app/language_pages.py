"""The code review page of each language: an authored guide, then every journey in that language grouped by theme.

The words live in `language_pages.yaml`. A journey joins the first theme that names one of its topics and otherwise the
closing group, so a new journey appears here without an edit.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Literal, get_args

import yaml

from app.practice import Journey, journeys
from app.site_pages import Section, parse_section


LanguageKey = Literal["python-code-review", "go-code-review"]
LANGUAGE_KEYS: tuple[LanguageKey, ...] = get_args(LanguageKey)
SOURCE = Path(__file__).parent / "language_pages.yaml"


class LanguagePageError(RuntimeError):
    pass


@dataclass(frozen=True)
class Theme:
    heading: str
    text: str
    topics: frozenset[str]


@dataclass(frozen=True)
class LanguageText:
    key: LanguageKey
    language: str
    link: str
    heading: str
    sections: tuple[Section, ...]
    themes: tuple[Theme, ...]
    others: str

    @property
    def path(self) -> str:
        return f"/{self.key}"


@dataclass(frozen=True)
class Group:
    heading: str
    text: str | None
    journeys: tuple[Journey, ...]


def parse_language(key: LanguageKey, entry: dict) -> LanguageText:
    return LanguageText(
        key=key,
        language=entry["language"],
        link=entry["link"],
        heading=entry["heading"],
        sections=tuple(parse_section(section) for section in entry["sections"]),
        themes=tuple(
            Theme(heading=theme["heading"], text=theme["text"], topics=frozenset(theme["topics"])) for theme in entry["themes"]
        ),
        others=entry["others"],
    )


def parse_languages(document: dict[str, dict]) -> dict[LanguageKey, LanguageText]:
    mismatched = sorted(set(document) ^ set(LANGUAGE_KEYS))
    if mismatched:
        raise LanguagePageError(f"The language pages are {', '.join(LANGUAGE_KEYS)}, and {mismatched[0]} does not match.")
    return {key: parse_language(key, document[key]) for key in LANGUAGE_KEYS}


@cache
def language_pages() -> dict[LanguageKey, LanguageText]:
    return parse_languages(yaml.safe_load(SOURCE.read_text()))


def page_for(language: str) -> LanguageText | None:
    """The page of a language, or None while that language has no page."""
    return next((page for page in language_pages().values() if page.language == language), None)


def journeys_in(page: LanguageText) -> tuple[Journey, ...]:
    return tuple(journey for journey in journeys() if journey.language == page.language)


def theme_of(journey: Journey, themes: tuple[Theme, ...]) -> Theme | None:
    return next((theme for theme in themes if not theme.topics.isdisjoint(journey.topics)), None)


def grouped(page: LanguageText, held: Iterable[Journey]) -> tuple[Group, ...]:
    """Each journey once, under its theme, in the order the page and the catalog give. A group with no journey is left out."""
    placed = [(theme_of(journey, page.themes), journey) for journey in held]
    groups = [
        Group(theme.heading, theme.text, tuple(journey for found, journey in placed if found is theme)) for theme in page.themes
    ]
    groups.append(Group(page.others, None, tuple(journey for found, journey in placed if found is None)))
    return tuple(group for group in groups if group.journeys)
