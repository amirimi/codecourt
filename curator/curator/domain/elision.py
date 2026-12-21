"""Elision at the granularity of whole module statements and whole class members (section 8, "Distilling").

A source file is read as units: the module docstring, each module-level statement, each class's header, and each
member of a class. An excerpt keeps whole units and drops the rest, and it is described entirely by the upstream line
ranges it keeps, so its text is a subsequence of upstream lines and every kept member is byte-identical. A kept unit
brings the blank lines that precede it upstream, which keeps upstream's spacing without writing a line of its own.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from types import MappingProxyType

from curator.domain.contracts import Frozen
from curator.domain.source_shape import Ranges, SourceReader, Unit

MARKER = re.compile(r"^(?P<indent>\s*)(?:#|//) \[(?P<count>\d+) lines not shown\]$")
CLOSERS = ("}", ")", "]")
NOTHING_INSIDE: Mapping[str, frozenset[int]] = MappingProxyType({})


class Cutting(Frozen):
    """An excerpt of one blob: the upstream ranges it keeps, the runs inside a kept member that one marker line each
    stands for, the statements and members they hold (class headers implied), and the text they make."""

    kept: Ranges
    markers: Ranges = ()
    names: tuple[str, ...]
    text: str

    def marked(self, reader: SourceReader, source: str) -> tuple[str, ...]:
        """The members that hold a marker."""
        found = reader.units(source)
        return tuple(unit.name for unit in found if unit.kind in ("statement", "member") and any(unit.start <= start <= unit.end for start, _ in self.markers))


def marker_line(comment: str, indent: str, count: int) -> str:
    return f"{indent}{comment} [{count} lines not shown]\n"


def marker_count(line: str) -> int | None:
    found = MARKER.match(line.rstrip("\n"))
    if found is None:
        return None
    return int(found.group("count"))


def holds_marker(text: str) -> bool:
    return any(marker_count(line) is not None for line in text.splitlines())


def indentation(line: str) -> str:
    return line[: len(line) - len(line.lstrip())]


def closes_a_block(line: str) -> bool:
    return line.lstrip()[:1] in CLOSERS


def marker_indent(lines: list[str], kept: Ranges, marked_start: int, marked_end: int) -> str:
    """A marker sits at the indentation of the shown line right after its run, or, when its run ends its member,
    of the last shown line before it. A bracket that closes the run's block sits one level out, so a run before one
    takes the indentation of its own outermost line."""
    following = next((start for start, _ in kept if start == marked_end + 1), None)
    if following is not None:
        for line in lines[following - 1:]:
            if line.strip() and closes_a_block(line):
                return min((indentation(hidden) for hidden in lines[marked_start - 1:marked_end] if hidden.strip()), key=len, default=indentation(line))
            if line.strip():
                return indentation(line)
    before = [line for start, end in kept if end < marked_end for line in lines[start - 1:end] if line.strip()]
    if before:
        return indentation(before[-1])
    return ""


def rendered(reader: SourceReader, lines: list[str], kept: Ranges, markers: Ranges) -> str:
    """The excerpt text of kept upstream lines, with one marker line for each marked run."""
    pending = sorted(markers)
    out = []
    for start, end in kept:
        while pending and pending[0][1] < start:
            marked_start, marked_end = pending.pop(0)
            out.append(marker_line(reader.comment, marker_indent(lines, kept, marked_start, marked_end), marked_end - marked_start + 1))
        out.append("".join(lines[start - 1:end]))
    for marked_start, marked_end in pending:
        out.append(marker_line(reader.comment, marker_indent(lines, kept, marked_start, marked_end), marked_end - marked_start + 1))
    return "".join(out)


def unshown_runs(shown: Iterable[int], start: int, end: int) -> list[tuple[int, int]]:
    """The runs of lines from start to end that are not shown, in order."""
    visible = set(shown)
    found = []
    run_start = None
    for line in range(start, end + 1):
        if line in visible:
            if run_start is not None:
                found.append((run_start, line - 1))
                run_start = None
        elif run_start is None:
            run_start = line
    if run_start is not None:
        found.append((run_start, end))
    return found


def by_name(found: Iterable[Unit]) -> dict[str, Unit]:
    return {unit.name: unit for unit in found}


def unit_text(source_lines: list[str], unit: Unit) -> str:
    return "".join(source_lines[unit.start - 1:unit.end])


def member_texts(reader: SourceReader, source: str, names: Iterable[str]) -> dict[str, str]:
    """The exact upstream text of each named unit that the source holds."""
    lines = source.splitlines(keepends=True)
    present = by_name(reader.units(source))
    return {name: unit_text(lines, present[name]) for name in names if name in present}


def with_headers(found: tuple[Unit, ...], names: Iterable[str]) -> set[str]:
    """The names, with the header of every class that owns one of them, which a member needs to parse."""
    present = by_name(found)
    kept = {name for name in names if name in present}
    for name in list(kept):
        owner = present[name].owner
        if present[name].kind == "member" and owner is not None and owner in present:
            kept.add(owner)
    return kept


def cut(reader: SourceReader, source: str, names: Iterable[str], inside: Mapping[str, frozenset[int]] = NOTHING_INSIDE) -> Cutting:
    """The excerpt that keeps exactly the named units, with each class header a kept member needs. A unit named in
    `inside` shows only those of its lines, and each run of its other lines is marked."""
    lines = source.splitlines(keepends=True)
    found = reader.units(source)
    kept_names = with_headers(found, names)
    chosen = sorted((unit for unit in found if unit.name in kept_names), key=lambda unit: unit.start)
    ranges: list[tuple[int, int]] = []
    markers: list[tuple[int, int]] = []
    previous_end = 0
    for unit in chosen:
        spacing: Ranges = ()
        if ranges:
            spacing = reader.spacing(lines, unit.start, previous_end)
        runs: list[tuple[int, int]] = []
        if unit.name in inside:
            runs = unshown_runs(inside[unit.name], unit.start, unit.end)
        markers.extend(runs)
        pieces = unshown_runs({line for run_start, run_end in runs for line in range(run_start, run_end + 1)}, unit.start, unit.end)
        for piece_start, piece_end in (*spacing, *pieces):
            if ranges and piece_start <= ranges[-1][1] + 1:
                ranges[-1] = (ranges[-1][0], piece_end)
            else:
                ranges.append((piece_start, piece_end))
        previous_end = unit.end
    members = tuple(unit.name for unit in chosen if unit.kind != "class_header")
    return Cutting(kept=tuple(ranges), markers=tuple(markers), names=members, text=rendered(reader, lines, tuple(ranges), tuple(markers)))


def names_in_lines(found: tuple[Unit, ...], lines: set[int]) -> set[str]:
    """The members and statements that hold any of the lines. A class header is never selected this way."""
    return {unit.name for unit in found if unit.kind in ("statement", "member") and lines.intersection(unit.lines())}


def names_in_ranges(found: tuple[Unit, ...], ranges: Ranges) -> set[str]:
    lines = {line for start, end in ranges for line in range(start, end + 1)}
    return names_in_lines(found, lines)


def statement_texts(reader: SourceReader, source: str) -> dict[str, str]:
    lines = source.splitlines(keepends=True)
    return {unit.name: unit_text(lines, unit) for unit in reader.units(source) if unit.kind in ("statement", "member")}


def changed_names(reader: SourceReader, before: str | None, after: str) -> tuple[set[str], set[str]]:
    """Units added or altered at `after`, and units present only at `before`, compared by name and exact text."""
    after_texts = statement_texts(reader, after)
    before_texts: dict[str, str] = {}
    if before is not None:
        before_texts = statement_texts(reader, before)
    altered = {name for name, text in after_texts.items() if before_texts.get(name) != text}
    removed = {name for name in before_texts if name not in after_texts}
    return altered, removed


def common_units(reader: SourceReader, before: str, after: str) -> tuple[tuple[Unit, Unit], ...]:
    """Each statement and member both revisions hold, as its unit at either one."""
    old, new = by_name(reader.units(before)), by_name(reader.units(after))
    return tuple((old[name], unit) for name, unit in new.items() if name in old and unit.kind != "class_header")


def common_classes(reader: SourceReader, before: str, after: str) -> tuple[tuple[Unit, Unit], ...]:
    """The header of each class both revisions hold, as its unit at either one."""
    old, new = by_name(reader.units(before)), by_name(reader.units(after))
    return tuple((old[name], unit) for name, unit in new.items() if unit.kind == "class_header" and name in old and old[name].kind == "class_header")


def is_elided_from(excerpt: str, source: str) -> bool:
    """Every line of the excerpt appears in the source, in order."""
    remaining = iter(source.splitlines())
    return all(any(line == upstream for upstream in remaining) for line in excerpt.splitlines())


def line_count(text: str) -> int:
    return len(text.splitlines())
