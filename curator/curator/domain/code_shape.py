"""What the code gates compare between two versions of a file, and between an excerpt and its blob: the members that
changed, the lines in order, and the diff's changed lines."""

from __future__ import annotations

import difflib

from curator.domain.elision import marker_count
from curator.domain.source_shape import SourceReader


def member_sources(reader: SourceReader, source: str) -> dict[str, str] | None:
    found = reader.members(source)
    if found is None:
        return None
    return {member.key: member.source for member in found}


def changed_members(reader: SourceReader, before: str, after: str) -> tuple[str, ...] | None:
    """Keys of the members whose source differs between two versions, or that only one of them holds."""
    old, new = member_sources(reader, before), member_sources(reader, after)
    if old is None or new is None:
        return None
    keys = list(dict.fromkeys([*old, *new]))
    return tuple(key for key in keys if old.get(key) != new.get(key))


def in_order_with_markers(reader: SourceReader, excerpt: str, blob: str) -> int | None:
    """The first excerpt line, counting from 1, that is not in the blob in order, or None when all are. A marker line
    stands for exactly its count of upstream lines inside one member. When member lines follow its run, the next
    excerpt line is the first of them."""
    upstream = blob.splitlines()
    ends: list[tuple[int, int]] = []
    if reader.parses(blob):
        ends = [(unit.start, unit.end) for unit in reader.units(blob) if unit.kind in ("statement", "member")]
    position = 0
    exact = False
    for number, line in enumerate(excerpt.splitlines(), start=1):
        count = marker_count(line)
        if count is not None:
            owner = next((end for start, end in ends if start <= position + 1 <= end), None)
            if owner is None or position + count > owner:
                return number
            position += count
            exact = position < owner
            continue
        if exact:
            if position >= len(upstream) or upstream[position] != line:
                return number
            position += 1
            exact = False
            continue
        while position < len(upstream) and upstream[position] != line:
            position += 1
        if position == len(upstream):
            return number
        position += 1
    return None


def changed_lines(before: str, after: str) -> frozenset[str]:
    """The diff's changed lines, each as its sign and its stripped text, blank lines left out."""
    found = set()
    for line in difflib.unified_diff(before.splitlines(), after.splitlines(), n=0, lineterm=""):
        if line.startswith(("---", "+++", "@@")):
            continue
        if line[1:].strip():
            found.add(f"{line[0]}{line[1:].strip()}")
    return frozenset(found)


def replaced_lines(before: str, after: str, comment: str) -> tuple[int, ...]:
    """The 1-based lines of `before` that `after` removes or rewrites, without blank lines and whole-line comments."""
    old = before.splitlines()
    found: list[int] = []
    matcher = difflib.SequenceMatcher(a=old, b=after.splitlines(), autojunk=False)
    for tag, start, end, _, _ in matcher.get_opcodes():
        if tag in ("replace", "delete"):
            found.extend(range(start + 1, end + 1))
    return tuple(line for line in found if old[line - 1].strip() and not old[line - 1].strip().startswith(comment))


def changed_line_count(before: str, after: str) -> int:
    count = 0
    for line in difflib.unified_diff(before.splitlines(), after.splitlines(), n=0, lineterm=""):
        if line.startswith(("---", "+++", "@@")):
            continue
        count += 1
    return count
