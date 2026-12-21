"""Hunks inside a member (section 8). A case whose evidence is tests cannot rerun them on its own files, so a kept
function shows what the original reviewer read: its signature, every changed line with three lines of context, every
line gate E7 names, and the header of every block around a shown line. A run of eight or more other lines becomes one
marker line. A member that is no function is kept whole."""

from __future__ import annotations

import difflib
from dataclasses import dataclass

from curator.domain.elision import common_classes, common_units, unshown_runs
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


@dataclass(frozen=True)
class LinePairs:
    """One member's lines that both revisions hold, paired in order, and the lines only one of them holds."""

    after_of: dict[int, int]
    before_of: dict[int, int]
    only_before: frozenset[int]
    only_after: frozenset[int]


def line_pairs(before: list[str], after: list[str], old: Unit, new: Unit) -> LinePairs:
    old_lines, new_lines = before[old.start - 1:old.end], after[new.start - 1:new.end]
    matcher = difflib.SequenceMatcher(a=old_lines, b=new_lines, autojunk=False)
    after_of = {old.start + block.a + step: new.start + block.b + step for block in matcher.get_matching_blocks() for step in range(block.size)}
    before_of = {line: other for other, line in after_of.items()}
    return LinePairs(
        after_of=after_of,
        before_of=before_of,
        only_before=frozenset(old.lines()) - after_of.keys(),
        only_after=frozenset(new.lines()) - before_of.keys(),
    )


def evened(reader: SourceReader, before: str, after: str, old: Unit, new: Unit, shown_before: frozenset[int], shown_after: frozenset[int]) -> tuple[frozenset[int], frozenset[int]]:
    """The lines each side shows of one member once every line both revisions hold is shown on both sides or on
    neither, and every other line is shown. It shows what either side needs, and the runs left hidden are the same."""
    pairs = line_pairs(before.splitlines(), after.splitlines(), old, new)
    while True:
        needed_after = shown_after | pairs.only_after | {pairs.after_of[line] for line in shown_before if line in pairs.after_of}
        grown_after = member_lines(reader, after, new, frozenset(), needed_after)
        needed_before = shown_before | pairs.only_before | {pairs.before_of[line] for line in grown_after if line in pairs.before_of}
        grown_before = member_lines(reader, before, old, frozenset(), needed_before)
        if (grown_before, grown_after) == (shown_before, shown_after):
            return shown_before, shown_after
        shown_before, shown_after = grown_before, grown_after


def uneven_members(reader: SourceReader, before: str, after: str, kept_before: frozenset[int], kept_after: frozenset[int]) -> tuple[str, ...]:
    """The members with a line both revisions hold that one side shows and the other does not, which a diff of the
    sides would mark as the change's own. A class header both revisions hold counts as such a line."""
    before_lines, after_lines = before.splitlines(), after.splitlines()
    uneven = [new.name for old, new in common_classes(reader, before, after) if (old.start in kept_before) != (new.start in kept_after)]
    for old, new in common_units(reader, before, after):
        if not kept_before & frozenset(old.lines()) and not kept_after & frozenset(new.lines()):
            continue
        pairs = line_pairs(before_lines, after_lines, old, new)
        if any((line in kept_before) != (other in kept_after) for line, other in pairs.after_of.items()):
            uneven.append(new.name)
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
