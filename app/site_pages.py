"""Contact, Privacy and Terms.

Their text lives once in `site_pages.yaml`. The server template and the page's screen both read it, so a crawler and a
person get the same words. A paragraph may hold links written as `[label](target)`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from functools import cache
from pathlib import Path
from typing import Literal, get_args

import yaml


SitePageKey = Literal["contact", "privacy", "terms"]
SITE_PAGE_KEYS: tuple[SitePageKey, ...] = get_args(SitePageKey)
SOURCE = Path(__file__).parent / "site_pages.yaml"
CONTACT_ADDRESS = "licode@agentfolio.cloud"
LINK = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")
SAFE_TARGET = re.compile(r"^(?:https://|mailto:|/(?!/))")


class SitePageError(RuntimeError):
    pass


@dataclass(frozen=True)
class Segment:
    """A run of text in a paragraph, with where it leads when it is a link."""

    text: str
    href: str | None


@dataclass(frozen=True)
class Section:
    heading: str | None
    paragraphs: tuple[tuple[Segment, ...], ...]


@dataclass(frozen=True)
class SitePageText:
    heading: str
    updated: date | None
    sections: tuple[Section, ...]


def segments(paragraph: str) -> tuple[Segment, ...]:
    found: list[Segment] = []
    position = 0
    for link in LINK.finditer(paragraph):
        if link.start() > position:
            found.append(Segment(paragraph[position : link.start()], None))
        label, target = link.groups()
        if SAFE_TARGET.match(target) is None:
            raise SitePageError(f"The link to {target!r} is neither https, an email address nor a path.")
        found.append(Segment(label, target))
        position = link.end()
    if position < len(paragraph):
        found.append(Segment(paragraph[position:], None))
    return tuple(found)


def parse_section(entry: dict) -> Section:
    return Section(
        heading=entry.get("heading"),
        paragraphs=tuple(segments(paragraph) for paragraph in entry["paragraphs"]),
    )


def parse_pages(document: dict[str, dict]) -> dict[SitePageKey, SitePageText]:
    mismatched = sorted(set(document) ^ set(SITE_PAGE_KEYS))
    if mismatched:
        raise SitePageError(f"The site pages are {', '.join(SITE_PAGE_KEYS)}, and {mismatched[0]} does not match.")
    return {
        key: SitePageText(
            heading=document[key]["heading"],
            updated=document[key].get("updated"),
            sections=tuple(parse_section(entry) for entry in document[key]["sections"]),
        )
        for key in SITE_PAGE_KEYS
    }


@cache
def site_pages() -> dict[SitePageKey, SitePageText]:
    return parse_pages(yaml.safe_load(SOURCE.read_text()))


def site_page_payload(key: SitePageKey, page_title: str) -> dict[str, object]:
    page = site_pages()[key]
    updated: str | None = None
    if page.updated is not None:
        updated = page.updated.isoformat()
    return {
        "page_title": page_title,
        "heading": page.heading,
        "updated": updated,
        "sections": [
            {
                "heading": section.heading,
                "paragraphs": [
                    [{"text": segment.text, "href": segment.href} for segment in paragraph]
                    for paragraph in section.paragraphs
                ],
            }
            for section in page.sections
        ],
    }
