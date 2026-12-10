"""LiCode's search copy as a delivery extends it: one title and description for each new journey and case, held to
the limits the case contract names.

The copy file is written by hand, so entries are added as text at the end of their section and every existing line
stays as it was. Values are written as double-quoted scalars, which YAML reads with JSON's escapes, all in ASCII so a
Unicode line break in a value cannot fold to a space. Lines split only at line feeds, so an existing value holding
such a character is kept."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from typing import Literal

import yaml

from curator.domain.contracts import Frozen

CopyKind = Literal["journey", "case"]
JOURNEYS = "journeys"
CASES = "cases"
INDENT = "  "


class SearchEntry(Frozen):
    title: str
    description: str

    def fields(self) -> dict[str, str]:
        return {"title": self.title, "description": self.description}


@dataclass(frozen=True)
class SearchLimits:
    title: int
    description: int


def overrun(entry: SearchEntry, limits: SearchLimits) -> str | None:
    """The first field longer than the contract allows, named with its length, or None when both fit."""
    if len(entry.title) > limits.title:
        return f"the title runs {len(entry.title)} characters, past {limits.title}"
    if len(entry.description) > limits.description:
        return f"the description runs {len(entry.description)} characters, past {limits.description}"
    return None


def quoted(value: str) -> str:
    return json.dumps(value, ensure_ascii=True)


def entry_lines(key: str, entry: SearchEntry, published: date | None) -> list[str]:
    lines = [f"{INDENT}{key}:", f"{INDENT * 2}title: {quoted(entry.title)}", f"{INDENT * 2}description: {quoted(entry.description)}"]
    if published is not None:
        lines.append(f"{INDENT * 2}published: {published.isoformat()}")
    return lines


def section_end(lines: list[str], section: str) -> int:
    """The index just past the last non-blank line of a top-level section."""
    start = lines.index(f"{section}:")
    end = start + 1
    while end < len(lines) and (not lines[end] or lines[end].startswith(" ")):
        end += 1
    while end > start + 1 and not lines[end - 1].strip():
        end -= 1
    return end


def inserted(lines: list[str], section: str, added: list[str]) -> list[str]:
    end = section_end(lines, section)
    return [*lines[:end], *added, *lines[end:]]


def with_entries(text: str, journeys: dict[str, SearchEntry], cases: dict[str, SearchEntry], published: date) -> str:
    """The copy with each journey's and case's entry added at the end of its section. A case carries the day it is
    published. A key the copy already holds is a bug in the caller, because a delivery only adds."""
    held = yaml.safe_load(text)
    for section, entries in ((JOURNEYS, journeys), (CASES, cases)):
        repeated = sorted(set(entries) & set(held[section]))
        assert not repeated, f"the search copy already holds the {section[:-1]} {repeated[0]}"
    if not journeys and not cases:
        return text
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    lines = inserted(lines, JOURNEYS, [line for key, entry in journeys.items() for line in entry_lines(key, entry, None)])
    lines = inserted(lines, CASES, [line for key, entry in cases.items() for line in entry_lines(key, entry, published)])
    written = "\n".join(lines) + "\n"
    document = yaml.safe_load(written)
    for key, entry in journeys.items():
        assert document[JOURNEYS][key] == entry.fields(), f"the journey entry {key} did not read back as written"
    for key, entry in cases.items():
        assert document[CASES][key] == {**entry.fields(), "published": published}, f"the case entry {key} did not read back as written"
    return written
