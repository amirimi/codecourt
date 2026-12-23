"""About, Contact, Privacy, Terms and the guide.

Their text lives once in `site_pages.yaml`. The server template and the page's screen both read it, so a crawler and a
person get the same words. A paragraph may hold links written as `[label](target)` and code in backticks. A section may
also show a block of code, and an `anchor` gives it an address of its own. About has its own screen, which lists every
case under this text, so it is not one of the `SitePageKey` addresses.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from functools import cache
from pathlib import Path
from typing import Literal, assert_never, get_args

import yaml


SitePageKey = Literal["contact", "privacy", "terms", "how-to-practice-code-review"]
WrittenKey = Literal["about", "contact", "privacy", "terms", "how-to-practice-code-review"]
SITE_PAGE_KEYS: tuple[SitePageKey, ...] = get_args(SitePageKey)
WRITTEN_KEYS: tuple[WrittenKey, ...] = get_args(WrittenKey)
SOURCE = Path(__file__).parent / "site_pages.yaml"
CONTACT_ADDRESS = "hello@codecourt.org"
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
class Paragraph:
    segments: tuple[Segment, ...]


@dataclass(frozen=True)
class CodeBlock:
    label: str
    code: str


Block = Paragraph | CodeBlock


@dataclass(frozen=True)
class Section:
    heading: str | None
    anchor: str | None
    blocks: tuple[Block, ...]


@dataclass(frozen=True)
class SitePageText:
    heading: str
    author: str | None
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


def parse_block(entry: str | dict[str, str]) -> Block:
    if isinstance(entry, str):
        return Paragraph(segments(entry))
    return CodeBlock(label=entry["label"], code=entry["code"].rstrip("\n"))


def parse_section(entry: dict) -> Section:
    return Section(
        heading=entry.get("heading"),
        anchor=entry.get("anchor"),
        blocks=tuple(parse_block(block) for block in entry["paragraphs"]),
    )


def parse_pages(document: dict[str, dict]) -> dict[WrittenKey, SitePageText]:
    mismatched = sorted(set(document) ^ set(WRITTEN_KEYS))
    if mismatched:
        raise SitePageError(f"The site pages are {', '.join(WRITTEN_KEYS)}, and {mismatched[0]} does not match.")
    return {
        key: SitePageText(
            heading=document[key]["heading"],
            author=document[key].get("author"),
            updated=document[key].get("updated"),
            sections=tuple(parse_section(entry) for entry in document[key]["sections"]),
        )
        for key in WRITTEN_KEYS
    }


@cache
def site_pages() -> dict[WrittenKey, SitePageText]:
    return parse_pages(yaml.safe_load(SOURCE.read_text()))


def block_payload(block: Block) -> dict[str, object]:
    match block:
        case Paragraph():
            return {"kind": "paragraph", "segments": [{"text": segment.text, "href": segment.href} for segment in block.segments]}
        case CodeBlock():
            return {"kind": "code", "label": block.label, "code": block.code}
        case _:
            assert_never(block)


def section_payload(section: Section) -> dict[str, object]:
    return {
        "heading": section.heading,
        "anchor": section.anchor,
        "blocks": [block_payload(block) for block in section.blocks],
    }


def site_page_payload(key: WrittenKey, page_title: str) -> dict[str, object]:
    page = site_pages()[key]
    updated: str | None = None
    if page.updated is not None:
        updated = page.updated.isoformat()
    return {
        "page_title": page_title,
        "heading": page.heading,
        "author": page.author,
        "updated": updated,
        "sections": [section_payload(section) for section in page.sections],
    }
