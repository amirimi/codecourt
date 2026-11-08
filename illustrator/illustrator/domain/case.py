"""A case as the illustrator reads it: the code before and after the change, the lines the diff shows, the context
views, and the Unwind events with their sources. Citations resolve by LiCode's rules, which `app/check_fixtures.py`
confirms on every draft."""

from __future__ import annotations

import difflib
import re
from typing import Literal

from pydantic import Field

from illustrator.domain.frozen import Frozen
from illustrator.domain.plan import Cite


HUNK = re.compile(r"^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@")
CONTEXT_LINES = 3

Side = Literal["old", "new"]
SIDES: tuple[Side, ...] = ("old", "new")


class ChangedFile(Frozen):
    path: str
    old: tuple[str, ...]
    new: tuple[str, ...]
    shown_old: frozenset[int]
    shown_new: frozenset[int]
    diff: str

    def lines(self, side: Side) -> tuple[str, ...]:
        match side:
            case "old":
                return self.old
            case "new":
                return self.new

    def shown(self, side: Side) -> frozenset[int]:
        match side:
            case "old":
                return self.shown_old
            case "new":
                return self.shown_new


class View(Frozen):
    key: str
    label: str
    path: str
    lines: tuple[str, ...]
    code: bool


class Source(Frozen):
    label: str
    url: str
    quote: str
    saved: str


class Event(Frozen):
    position: int
    date: str | None
    tab: str | None
    title: str
    text: str
    aside: str | None
    sources: tuple[Source, ...]


class Direction(Frozen):
    label: str
    detail: str


class Case(Frozen):
    key: str
    title: str
    situation: str
    question: str
    directions: tuple[Direction, ...]
    files: tuple[ChangedFile, ...]
    views: tuple[View, ...]
    events: tuple[Event, ...]
    provenance: str = Field(description="How the case adapts the change its Unwind sources describe.")
    illustrated: bool

    def file(self, path: str) -> ChangedFile | None:
        return next((changed for changed in self.files if changed.path == path), None)

    def view(self, key: str) -> View | None:
        return next((view for view in self.views if view.key == key), None)

    def source_urls(self) -> frozenset[str]:
        return frozenset(source.url for event in self.events for source in event.sources)

    def shown_lines(self) -> tuple[str, ...]:
        """Every line a learner can read: each line the diff shows, on either side, and every line of a code view."""
        shown = [changed.lines(side)[number - 1] for changed in self.files for side in SIDES for number in sorted(changed.shown(side))]
        viewed = [line for view in self.views if view.code for line in view.lines]
        return tuple(shown + viewed)

    def resolve(self, cite: Cite) -> str | None:
        """Why a citation names no line a learner can read, or None when it names exactly one."""
        if cite.view is not None and cite.path is None and cite.side is None:
            return self.resolve_view(cite.view, cite.text)
        if cite.view is None and cite.path is not None and cite.side is not None:
            return self.resolve_diff(cite.path, cite.side, cite.text)
        return f"cites {cite.text!r} with neither a path and side nor a view alone"

    def resolve_view(self, key: str, text: str) -> str | None:
        view = self.view(key)
        if view is None or not view.code:
            return f"cites {text!r} in {key}, which is no code view of this case"
        return exactly_once(view.lines, text, key)

    def resolve_diff(self, path: str, side: Side, text: str) -> str | None:
        changed = self.file(path)
        if changed is None:
            return f"cites {text!r} in {path}, which the change does not touch"
        problem = exactly_once(changed.lines(side), text, f"{path} {side}")
        if problem is not None:
            return problem
        number = next(index for index, line in enumerate(changed.lines(side), start=1) if line.strip() == text)
        if number not in changed.shown(side):
            return f"cites {text!r} in {path} {side}, a line the diff does not show"
        return None


def exactly_once(lines: tuple[str, ...], text: str, where: str) -> str | None:
    count = sum(line.strip() == text for line in lines)
    if count == 1:
        return None
    return f"cites {text!r} in {where}, found {count} times instead of once"


def shown_numbers(diff_lines: list[str]) -> tuple[frozenset[int], frozenset[int]]:
    """The line numbers a unified diff shows on each side, read from its hunk headers and line markers."""
    old: set[int] = set()
    new: set[int] = set()
    old_line = new_line = 0
    for line in diff_lines:
        header = HUNK.match(line)
        if header is not None:
            old_line, new_line = int(header.group(1)), int(header.group(2))
            continue
        if line.startswith("-"):
            old.add(old_line)
            old_line += 1
        elif line.startswith("+"):
            new.add(new_line)
            new_line += 1
        elif line.startswith(" "):
            old.add(old_line)
            new.add(new_line)
            old_line += 1
            new_line += 1
    return frozenset(old), frozenset(new)


def changed_file(path: str, before: str, after: str) -> ChangedFile:
    """One changed file, diffed the way LiCode diffs it, with three lines of context."""
    lines = list(difflib.unified_diff(before.splitlines(keepends=True), after.splitlines(keepends=True), n=CONTEXT_LINES))
    body = lines[2:]
    shown_old, shown_new = shown_numbers(body)
    return ChangedFile(
        path=path,
        old=tuple(before.splitlines()),
        new=tuple(after.splitlines()),
        shown_old=shown_old,
        shown_new=shown_new,
        diff="".join(body),
    )
