"""What the curator asks of a source file, whatever its language: its paths, its functions, its tests, and the shape
excerpts are cut by. Each language a profile may name answers through one `SourceReader`."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Literal, Protocol

from curator.domain.contracts import Frozen
from curator.domain.proposal import ChangedTest, ProposedCall


UnitKind = Literal["docstring", "statement", "class_header", "member"]
Ranges = tuple[tuple[int, int], ...]


class Unit(Frozen):
    """One elidable piece of a file, by its stable name and its 1-based inclusive upstream lines."""

    name: str
    kind: UnitKind
    owner: str | None
    start: int
    end: int

    def lines(self) -> range:
        return range(self.start, self.end + 1)


@dataclass(frozen=True)
class Member:
    key: str
    start: int
    end: int
    source: str


@dataclass(frozen=True)
class Block:
    """One block inside a function body: its header lines and the lines it encloses."""

    header: frozenset[int]
    enclosed: frozenset[int]


@dataclass(frozen=True)
class FunctionShape:
    """A function's signature lines and every block its body holds."""

    signature: frozenset[int]
    blocks: tuple[Block, ...]


class SourceReader(Protocol):
    @property
    def comment(self) -> str:
        """What begins a line comment, which a marker line is written as."""

    def is_source(self, path: str) -> bool: ...

    def is_test_file(self, path: str) -> bool: ...

    def function_trees(self, source: str) -> dict[str, str]:
        """Each function and method by name, in a form that a change to a comment or the layout leaves as it was."""

    def code(self, source: str) -> str | None:
        """All a source does, in a form that a change to a comment, a docstring, a type hint or the layout leaves as it
        was. None when it does not parse."""

    def parses(self, source: str) -> bool: ...

    def units(self, source: str) -> tuple[Unit, ...]:
        """Every elidable unit of a source that parses, in upstream order."""

    def members(self, source: str) -> tuple[Member, ...] | None:
        """Every elidable piece with a stable key and its text, or None when the source does not parse."""

    def function_shape(self, source: str, unit: Unit) -> FunctionShape | None:
        """The shape of the function a unit is, or None when it is none."""

    def whole_statements(self, source: str, ranges: Ranges) -> Ranges | None:
        """The smallest elision that keeps the given lines, or None when the source does not parse."""

    def spacing(self, lines: list[str], start: int, floor: int) -> Ranges:
        """The blank lines an excerpt keeps above the unit at `start`, none of them at or above `floor`."""

    def elision_problem(self, source: str, kept: frozenset[int]) -> str | None:
        """Why the kept lines are not whole units, or None."""

    def identifiers(self, source: str, calls_only: bool) -> dict[str, set[str]]:
        """For each unit, the names it references: every one, or only those it calls."""

    def test_calls(self, test_source: str, name: str, added: frozenset[int], limit: int) -> tuple[ProposedCall, ...]:
        """The literal arguments a test file passes to a function, which the harness can observe."""

    def changed_tests(self, path: str, before: str | None, after: str) -> tuple[ChangedTest, ...]:
        """The tests one file's change added, in file order, then those whose code it changed."""


def blanks_above(lines: list[str], start: int, floor: int) -> Ranges:
    """The run of blank lines directly above `start` and below `floor`."""
    line = start
    while line - 1 > floor and not lines[line - 2].strip():
        line -= 1
    if line == start:
        return ()
    return ((line, start - 1),)


def numbered(labels: list[str]) -> list[str]:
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


def span(start: int, end: int) -> frozenset[int]:
    return frozenset(range(start, end + 1))


def merged(spans: list[tuple[int, int]]) -> Ranges:
    joined: list[tuple[int, int]] = []
    for start, end in sorted(spans):
        if joined and start <= joined[-1][1] + 1:
            joined[-1] = (joined[-1][0], max(end, joined[-1][1]))
        else:
            joined.append((start, end))
    return tuple(joined)


def owning_unit(found: tuple[Unit, ...], line: int) -> str | None:
    for unit in found:
        if unit.kind in ("statement", "member") and unit.start <= line <= unit.end:
            return unit.name
    return None

