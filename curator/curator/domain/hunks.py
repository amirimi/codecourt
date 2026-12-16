"""Hunks inside a member (section 8). A case whose evidence is tests cannot rerun them on its own files, so a kept
function shows what the original reviewer read: its signature, every changed line with three lines of context, every
line gate E7 names, and the header of every block around a shown line. A run of eight or more other lines becomes one
marker line. A member that is no function is kept whole."""

from __future__ import annotations

from curator.domain.elision import shared_units, unshown_runs
from curator.domain.source_shape import Ranges, SourceReader, Unit, span

CONTEXT_LINES = 3
SHORTEST_MARKED_RUN = 8


def with_context(lines: frozenset[int], floor: int, ceiling: int) -> set[int]:
    found: set[int] = set()
    for line in lines:
        found |= set(range(max(floor, line - CONTEXT_LINES), min(ceiling, line + CONTEXT_LINES) + 1))
    return found


def filled(shown: set[int], start: int, end: int) -> set[int]:
    """The shown lines with every run shorter than a marked run put back."""
    result = set(shown)
    for gap_start, gap_end in unshown_runs(shown, start, end):
        if gap_end - gap_start + 1 < SHORTEST_MARKED_RUN:
            result |= set(range(gap_start, gap_end + 1))
    return result


def member_lines(reader: SourceReader, source: str, unit: Unit, changed: frozenset[int], required: frozenset[int]) -> frozenset[int]:
    """The lines of one kept member a tests journey shows. A member that is no function is shown whole."""
    shape = reader.function_shape(source, unit)
    if shape is None:
        return frozenset(unit.lines())
    inside = frozenset(unit.lines())
    shown = set(shape.signature) | with_context(changed & inside, unit.start, unit.end) | set(required & inside)
    while True:
        grown = filled(shown, unit.start, unit.end)
        for block in shape.blocks:
            if block.enclosed & grown:
                grown |= block.header
        if grown == shown:
            return frozenset(shown)
        shown = grown


def uneven_members(reader: SourceReader, before: str, after: str, kept_before: frozenset[int], kept_after: frozenset[int]) -> tuple[str, ...]:
    """The members with the same text at both revisions that the two sides show with different lines, which a diff of
    the sides would mark as the change's own."""
    uneven: list[str] = []
    for name, old, new in shared_units(reader, before, after):
        shown_before = {line - old.start for line in kept_before & frozenset(old.lines())}
        shown_after = {line - new.start for line in kept_after & frozenset(new.lines())}
        if shown_before != shown_after:
            uneven.append(name)
    return tuple(uneven)


def marker_problem(reader: SourceReader, source: str, kept: Ranges, markers: Ranges) -> str | None:
    """Why the marked runs are not runs section 8 allows, or None: each lies inside one kept function, holds at least
    eight lines, and covers neither the signature nor the header of a block around a kept line."""
    if not markers:
        return None
    kept_lines = {line for start, end in kept for line in range(start, end + 1)}
    found = reader.units(source)
    for start, end in markers:
        if end - start + 1 < SHORTEST_MARKED_RUN:
            return f"the marked run {start}-{end} is shorter than {SHORTEST_MARKED_RUN} lines"
        unit = next((candidate for candidate in found if candidate.start <= start and end <= candidate.end), None)
        if unit is None:
            return f"the marked run {start}-{end} lies inside no single member"
        shape = reader.function_shape(source, unit)
        if shape is None:
            return f"the marked run {start}-{end} lies inside {unit.name}, which is no function"
        marked = span(start, end)
        if marked & shape.signature:
            return f"the marked run {start}-{end} covers the signature of {unit.name}"
        for block in shape.blocks:
            if marked & block.header and block.enclosed & kept_lines:
                return f"the marked run {start}-{end} covers the header of a block around a shown line"
    return None
