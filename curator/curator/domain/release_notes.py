"""One release's section of a project's changelog: where its heading is, where its text starts and ends, and the date
the heading states.

A heading is a line that opens with a version, or with one name and then a version, and is set apart as a heading: by
Markdown's marks, by bold, by an underline on the next line, or by a bracket or dash after the version. Its section
runs to the next heading that names a version, whatever its style, because a project may change its underline from one
release to the next."""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime

VERSION = r"v?(?P<version>\d+\.\d+(?:[.\-]?[0-9A-Za-z]+)*)"
TITLE = re.compile(rf"(?:[A-Za-z][\w-]*\s+)?[\[`]?{VERSION}(?=$|[\s\]`,:)])")
MARKDOWN = re.compile(r"#{1,6}\s+")
BOLD = re.compile(r"\*\*(?P<title>[^*]+)\*\*$")
UNDERLINE = re.compile(r"(?P<mark>[=\-~^*#+\"'`.:_])(?P=mark){2,}$")
DATED = re.compile(rf"{VERSION}\s+(?:\(|-\s)")
DATE = re.compile(r"\((\d{4})-(\d{2})-(\d{2})\)")


@dataclass(frozen=True)
class ReleaseHeading:
    version: str
    title: str
    start: int
    body: int


@dataclass(frozen=True)
class ReleaseSection:
    """The character offsets of one release's section. `start` is its heading and `body` is the text below it."""

    title: str
    start: int
    body: int
    end: int


def is_underline(line: str) -> bool:
    return UNDERLINE.match(line.strip()) is not None


def heading_title(line: str, underlined: bool) -> str | None:
    """The words of a heading line without its marks, or None for a line that is no heading."""
    stripped = line.strip()
    marked = MARKDOWN.match(line)
    if marked is not None:
        return line[marked.end():].strip()
    bold = BOLD.match(line.rstrip())
    if bold is not None:
        return bold.group("title").strip()
    if line[:1].isspace():
        return None
    if underlined or DATED.match(line) is not None:
        return stripped
    return None


def release_headings(text: str) -> Iterator[ReleaseHeading]:
    lines = text.splitlines(keepends=True)
    start = 0
    for index, line in enumerate(lines):
        following = "".join(lines[index + 1:index + 2])
        underlined = is_underline(following)
        title = heading_title(line, underlined)
        body = start + len(line)
        if title is not None:
            named = TITLE.match(title)
            if named is not None:
                if underlined:
                    body += len(following)
                yield ReleaseHeading(version=named.group("version"), title=title, start=start, body=body)
        start += len(line)


def release_section(text: str, tag: str) -> ReleaseSection | None:
    """The section of the version a tag names, or None when no heading names exactly that version."""
    version = tag.removeprefix("v")
    headings = list(release_headings(text))
    for index, heading in enumerate(headings):
        if heading.version == version:
            end = len(text)
            for later in headings[index + 1:]:
                if later.version != version:
                    end = later.start
                    break
            return ReleaseSection(title=heading.title, start=heading.start, body=heading.body, end=end)
    return None


def release_date(text: str, tag: str) -> datetime | None:
    """The date a release's heading states in brackets, or None when it states none."""
    section = release_section(text, tag)
    if section is None:
        return None
    stated = DATE.search(section.title)
    if stated is None:
        return None
    return datetime(int(stated.group(1)), int(stated.group(2)), int(stated.group(3)), tzinfo=UTC)
