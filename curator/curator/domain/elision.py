"""Elision at the granularity of whole module statements and whole class members (section 8, "Distilling").

A source file is read as units: the module docstring, each module-level statement, each class's header, and each
member of a class. An excerpt keeps whole units and drops the rest, and it is described entirely by the upstream line
ranges it keeps, so its text is a subsequence of upstream lines and every kept member is byte-identical. A kept unit
brings the blank lines that precede it upstream, which keeps upstream's spacing without writing a line of its own.
"""

from __future__ import annotations

import ast
import re
from collections import Counter
from collections.abc import Iterable, Mapping
from types import MappingProxyType
from typing import Literal

from curator.domain.contracts import Frozen


UnitKind = Literal["docstring", "statement", "class_header", "member"]
Ranges = tuple[tuple[int, int], ...]
MARKER = re.compile(r"^(?P<indent>\s*)# \[(?P<count>\d+) lines not shown\]$")
NOTHING_INSIDE: Mapping[str, frozenset[int]] = MappingProxyType({})


class Unit(Frozen):
    """One elidable piece of a file, by its stable name and its 1-based inclusive upstream lines."""

    name: str
    kind: UnitKind
    owner: str | None
    start: int
    end: int

    def lines(self) -> range:
        return range(self.start, self.end + 1)


class Cutting(Frozen):
    """An excerpt of one blob: the upstream ranges it keeps, the runs inside a kept member that one marker line each
    stands for, the statements and members they hold (class headers implied), and the text they make."""

    kept: Ranges
    markers: Ranges = ()
    names: tuple[str, ...]
    text: str

    def marked(self, source: str) -> tuple[str, ...]:
        """The members that hold a marker."""
        found = units(source)
        return tuple(unit.name for unit in found if unit.kind in ("statement", "member") and any(unit.start <= start <= unit.end for start, _ in self.markers))


def marker_line(indent: str, count: int) -> str:
    return f"{indent}# [{count} lines not shown]\n"


def marker_count(line: str) -> int | None:
    found = MARKER.match(line.rstrip("\n"))
    if found is None:
        return None
    return int(found.group("count"))


def holds_marker(text: str) -> bool:
    return any(marker_count(line) is not None for line in text.splitlines())


def indentation(line: str) -> str:
    return line[: len(line) - len(line.lstrip())]


def marker_indent(lines: list[str], kept: Ranges, marked_end: int) -> str:
    """A marker sits at the indentation of the shown line right after its run, or, when its run ends its member,
    of the last shown line before it."""
    following = next((start for start, _ in kept if start == marked_end + 1), None)
    if following is not None:
        for line in lines[following - 1:]:
            if line.strip():
                return indentation(line)
    before = [line for start, end in kept if end < marked_end for line in lines[start - 1:end] if line.strip()]
    if before:
        return indentation(before[-1])
    return ""


def rendered(lines: list[str], kept: Ranges, markers: Ranges) -> str:
    """The excerpt text of kept upstream lines, with one marker line for each marked run."""
    pending = sorted(markers)
    out = []
    for start, end in kept:
        while pending and pending[0][1] < start:
            marked_start, marked_end = pending.pop(0)
            out.append(marker_line(marker_indent(lines, kept, marked_end), marked_end - marked_start + 1))
        out.append("".join(lines[start - 1:end]))
    for marked_start, marked_end in pending:
        out.append(marker_line(marker_indent(lines, kept, marked_end), marked_end - marked_start + 1))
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


def statement_label(node: ast.stmt) -> str:
    match node:
        case ast.FunctionDef() | ast.AsyncFunctionDef() | ast.ClassDef():
            return node.name
        case ast.Assign():
            return ",".join(ast.unparse(target) for target in node.targets)
        case ast.AnnAssign() | ast.AugAssign():
            return ast.unparse(node.target)
        case ast.Import():
            return f"import {node.names[0].name}"
        case ast.ImportFrom():
            return f"from {'.' * node.level}{node.module or ''}"
        case _:
            return type(node).__name__.lower()


def first_line(node: ast.stmt) -> int:
    match node:
        case ast.FunctionDef() | ast.AsyncFunctionDef() | ast.ClassDef():
            return min([node.lineno, *(decorator.lineno for decorator in node.decorator_list)])
        case _:
            return node.lineno


def last_line(node: ast.stmt) -> int:
    assert node.end_lineno is not None, "parsed statements carry their end line"
    return node.end_lineno


def is_docstring(node: ast.stmt) -> bool:
    return isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str)


def disambiguated(labels: list[str]) -> list[str]:
    """Repeated labels take `#2`, `#3` in order of occurrence, so a name stays stable across revisions."""
    seen: Counter[str] = Counter()
    names = []
    for label in labels:
        seen[label] += 1
        if seen[label] == 1:
            names.append(label)
        else:
            names.append(f"{label}#{seen[label]}")
    return names


def is_filler(line: str) -> bool:
    stripped = line.strip()
    return not stripped or stripped.startswith("#")


def header_end(node: ast.ClassDef, lines: list[str]) -> int:
    """The last line of a class's header: up to its first member, without the blank and comment lines before it."""
    end = first_line(node.body[0]) - 1
    while end > node.lineno and is_filler(lines[end - 1]):
        end -= 1
    return end


def class_units(node: ast.ClassDef, lines: list[str]) -> list[Unit]:
    start = first_line(node)
    if node.body[0].lineno == node.lineno:
        return [Unit(name=node.name, kind="statement", owner=None, start=start, end=last_line(node))]
    found = [Unit(name=node.name, kind="class_header", owner=node.name, start=start, end=header_end(node, lines))]
    labels = []
    for member in node.body:
        if is_docstring(member) and member is node.body[0]:
            labels.append("<docstring>")
        else:
            labels.append(statement_label(member))
    for member, label in zip(node.body, disambiguated(labels), strict=True):
        found.append(Unit(name=f"{node.name}.{label}", kind="member", owner=node.name, start=first_line(member), end=last_line(member)))
    return found


def units(source: str) -> tuple[Unit, ...]:
    """Every elidable unit of a Python source, in upstream order."""
    tree = ast.parse(source)
    lines = source.splitlines()
    labels = []
    for node in tree.body:
        if is_docstring(node) and node is tree.body[0]:
            labels.append("<docstring>")
        else:
            labels.append(statement_label(node))
    found: list[Unit] = []
    for node, name in zip(tree.body, disambiguated(labels), strict=True):
        if name == "<docstring>":
            found.append(Unit(name=name, kind="docstring", owner=None, start=first_line(node), end=last_line(node)))
        elif isinstance(node, ast.ClassDef):
            found.extend(class_units(node, lines))
        else:
            found.append(Unit(name=name, kind="statement", owner=None, start=first_line(node), end=last_line(node)))
    return tuple(found)


def by_name(found: Iterable[Unit]) -> dict[str, Unit]:
    return {unit.name: unit for unit in found}


def unit_text(source_lines: list[str], unit: Unit) -> str:
    return "".join(source_lines[unit.start - 1:unit.end])


def member_texts(source: str, names: Iterable[str]) -> dict[str, str]:
    """The exact upstream text of each named unit that the source holds."""
    lines = source.splitlines(keepends=True)
    present = by_name(units(source))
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


def leading_blanks(lines: list[str], start: int, floor: int) -> int:
    """The first line of the run of blank lines directly above `start`, never above `floor`."""
    line = start
    while line - 1 > floor and not lines[line - 2].strip():
        line -= 1
    return line


def cut(source: str, names: Iterable[str], inside: Mapping[str, frozenset[int]] = NOTHING_INSIDE) -> Cutting:
    """The excerpt that keeps exactly the named units, with each class header a kept member needs. A unit named in
    `inside` shows only those of its lines, and each run of its other lines is marked."""
    lines = source.splitlines(keepends=True)
    found = units(source)
    kept_names = with_headers(found, names)
    chosen = sorted((unit for unit in found if unit.name in kept_names), key=lambda unit: unit.start)
    ranges: list[tuple[int, int]] = []
    markers: list[tuple[int, int]] = []
    previous_end = 0
    for unit in chosen:
        start = unit.start
        if ranges:
            start = leading_blanks(lines, unit.start, previous_end)
        runs: list[tuple[int, int]] = []
        if unit.name in inside:
            runs = unshown_runs(inside[unit.name], unit.start, unit.end)
        markers.extend(runs)
        pieces = unshown_runs({line for run_start, run_end in runs for line in range(run_start, run_end + 1)}, start, unit.end)
        for piece_start, piece_end in pieces:
            if ranges and piece_start <= ranges[-1][1] + 1:
                ranges[-1] = (ranges[-1][0], piece_end)
            else:
                ranges.append((piece_start, piece_end))
        previous_end = unit.end
    members = tuple(unit.name for unit in chosen if unit.kind != "class_header")
    return Cutting(kept=tuple(ranges), markers=tuple(markers), names=members, text=rendered(lines, tuple(ranges), tuple(markers)))


def names_in_lines(found: tuple[Unit, ...], lines: set[int]) -> set[str]:
    """The members and statements that hold any of the lines. A class header is never selected this way."""
    return {unit.name for unit in found if unit.kind in ("statement", "member") and lines.intersection(unit.lines())}


def names_in_ranges(found: tuple[Unit, ...], ranges: Ranges) -> set[str]:
    lines = {line for start, end in ranges for line in range(start, end + 1)}
    return names_in_lines(found, lines)


def statement_texts(source: str) -> dict[str, str]:
    lines = source.splitlines(keepends=True)
    return {unit.name: unit_text(lines, unit) for unit in units(source) if unit.kind in ("statement", "member")}


def changed_names(before: str | None, after: str) -> tuple[set[str], set[str]]:
    """Units added or altered at `after`, and units present only at `before`, compared by name and exact text."""
    after_texts = statement_texts(after)
    before_texts: dict[str, str] = {}
    if before is not None:
        before_texts = statement_texts(before)
    altered = {name for name, text in after_texts.items() if before_texts.get(name) != text}
    removed = {name for name in before_texts if name not in after_texts}
    return altered, removed


def is_elided_from(excerpt: str, source: str) -> bool:
    """Every line of the excerpt appears in the source, in order."""
    remaining = iter(source.splitlines())
    return all(any(line == upstream for upstream in remaining) for line in excerpt.splitlines())


def owning_unit(found: tuple[Unit, ...], line: int) -> str | None:
    for unit in found:
        if unit.kind in ("statement", "member") and unit.start <= line <= unit.end:
            return unit.name
    return None


def referenced_name(node: ast.AST, calls_only: bool) -> str | None:
    target = node
    if calls_only:
        if not isinstance(node, ast.Call):
            return None
        target = node.func
    match target:
        case ast.Name(id=identifier):
            return identifier
        case ast.Attribute(attr=identifier):
            return identifier
        case _:
            return None


def identifiers(source: str, calls_only: bool) -> dict[str, set[str]]:
    """For each statement or member, the names it references: every name and attribute, or only those it calls."""
    found = units(source)
    named: dict[str, set[str]] = {unit.name: set() for unit in found}
    for node in ast.walk(ast.parse(source)):
        name = referenced_name(node, calls_only)
        if name is None or not isinstance(node, ast.expr):
            continue
        owner = owning_unit(found, node.lineno)
        if owner is not None:
            named[owner].add(name)
    return named


def line_count(text: str) -> int:
    return len(text.splitlines())
