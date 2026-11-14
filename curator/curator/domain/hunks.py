"""Hunks inside a member (section 8). A case whose evidence is tests cannot rerun them on its own files, so a kept
function shows what the original reviewer read: its signature, every changed line with three lines of context, every
line gate E7 names, and the header of every block around a shown line. A run of eight or more other lines becomes one
marker line. A member that is no function is kept whole."""

from __future__ import annotations

import ast
import re
from collections.abc import Iterator

from curator.domain.elision import Ranges, Unit, first_line, last_line, units, unshown_runs

CONTEXT_LINES = 3
SHORTEST_MARKED_RUN = 8
ELSE_LINE = re.compile(r"^\s*else\s*:")
FINALLY_LINE = re.compile(r"^\s*finally\s*:")

FunctionNode = ast.FunctionDef | ast.AsyncFunctionDef
Block = tuple[frozenset[int], frozenset[int]]


def nodes_with_bodies(body: list[ast.stmt]) -> Iterator[ast.stmt]:
    for node in body:
        yield node
        if isinstance(node, ast.ClassDef):
            yield from nodes_with_bodies(node.body)


def function_of(tree: ast.Module, unit: Unit) -> FunctionNode | None:
    """The function a unit is, when it is one."""
    for node in nodes_with_bodies(tree.body):
        if isinstance(node, FunctionNode) and first_line(node) == unit.start and last_line(node) == unit.end:
            return node
    return None


def span(start: int, end: int) -> frozenset[int]:
    return frozenset(range(start, end + 1))


def statements_span(body: list[ast.stmt]) -> frozenset[int]:
    return span(first_line(body[0]), last_line(body[-1]))


def opening(node_line: int, body: list[ast.stmt]) -> frozenset[int]:
    """A block's header: from its keyword line through the line before its first statement."""
    return span(node_line, max(node_line, first_line(body[0]) - 1))


def keyword_line(lines: list[str], before: int, pattern: re.Pattern[str]) -> int:
    """The `else:` or `finally:` line above a clause, which the syntax tree does not record."""
    line = before - 1
    while line > 0 and not pattern.match(lines[line - 1]):
        line -= 1
    assert line > 0, "a clause's keyword precedes its first statement"
    return line


def clause(lines: list[str], body: list[ast.stmt], pattern: re.Pattern[str]) -> Block:
    start = first_line(body[0])
    keyword = keyword_line(lines, start, pattern)
    return span(keyword, start - 1), statements_span(body)


def is_elif(node: ast.If, lines: list[str]) -> bool:
    return len(node.orelse) == 1 and isinstance(node.orelse[0], ast.If) and lines[node.orelse[0].lineno - 1].lstrip().startswith("elif")


def blocks(body: list[ast.stmt], lines: list[str]) -> Iterator[Block]:
    """Every block inside a function body, as its header lines and the lines it encloses."""
    for node in body:
        match node:
            case ast.If():
                yield opening(node.lineno, node.body), statements_span(node.body)
                yield from blocks(node.body, lines)
                if is_elif(node, lines):
                    yield from blocks(node.orelse, lines)
                elif node.orelse:
                    yield clause(lines, node.orelse, ELSE_LINE)
                    yield from blocks(node.orelse, lines)
            case ast.For() | ast.AsyncFor() | ast.While():
                yield opening(node.lineno, node.body), statements_span(node.body)
                yield from blocks(node.body, lines)
                if node.orelse:
                    yield clause(lines, node.orelse, ELSE_LINE)
                    yield from blocks(node.orelse, lines)
            case ast.With() | ast.AsyncWith():
                yield opening(node.lineno, node.body), statements_span(node.body)
                yield from blocks(node.body, lines)
            case ast.Try() | ast.TryStar():
                yield opening(node.lineno, node.body), statements_span(node.body)
                yield from blocks(node.body, lines)
                for handler in node.handlers:
                    yield opening(handler.lineno, handler.body), statements_span(handler.body)
                    yield from blocks(handler.body, lines)
                if node.orelse:
                    yield clause(lines, node.orelse, ELSE_LINE)
                    yield from blocks(node.orelse, lines)
                if node.finalbody:
                    yield clause(lines, node.finalbody, FINALLY_LINE)
                    yield from blocks(node.finalbody, lines)
            case ast.Match():
                yield opening(node.lineno, node.cases[0].body), span(node.lineno, last_line(node))
                for case in node.cases:
                    yield opening(case.pattern.lineno, case.body), statements_span(case.body)
                    yield from blocks(case.body, lines)
            case ast.FunctionDef() | ast.AsyncFunctionDef() | ast.ClassDef():
                yield opening(first_line(node), node.body), statements_span(node.body)
                yield from blocks(node.body, lines)
            case _:
                continue


def signature(node: FunctionNode) -> frozenset[int]:
    return opening(first_line(node), node.body)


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


def member_lines(source: str, unit: Unit, changed: frozenset[int], required: frozenset[int]) -> frozenset[int]:
    """The lines of one kept member a tests journey shows. A member that is no function is shown whole."""
    tree = ast.parse(source)
    node = function_of(tree, unit)
    if node is None:
        return frozenset(unit.lines())
    lines = source.splitlines()
    inside = frozenset(unit.lines())
    shown = set(signature(node)) | with_context(changed & inside, unit.start, unit.end) | set(required & inside)
    found = list(blocks(node.body, lines))
    while True:
        grown = filled(shown, unit.start, unit.end)
        for header, enclosed in found:
            if enclosed & grown:
                grown |= header
        if grown == shown:
            return frozenset(shown)
        shown = grown


def marker_problem(source: str, kept: Ranges, markers: Ranges) -> str | None:
    """Why the marked runs are not runs section 8 allows, or None: each lies inside one kept function, holds at least
    eight lines, and covers neither the signature nor the header of a block around a kept line."""
    if not markers:
        return None
    tree = ast.parse(source)
    lines = source.splitlines()
    kept_lines = {line for start, end in kept for line in range(start, end + 1)}
    found = units(source)
    for start, end in markers:
        if end - start + 1 < SHORTEST_MARKED_RUN:
            return f"the marked run {start}-{end} is shorter than {SHORTEST_MARKED_RUN} lines"
        unit = next((candidate for candidate in found if candidate.start <= start and end <= candidate.end), None)
        if unit is None:
            return f"the marked run {start}-{end} lies inside no single member"
        node = function_of(tree, unit)
        if node is None:
            return f"the marked run {start}-{end} lies inside {unit.name}, which is no function"
        marked = span(start, end)
        if marked & signature(node):
            return f"the marked run {start}-{end} covers the signature of {unit.name}"
        for header, enclosed in blocks(node.body, lines):
            if marked & header and enclosed & kept_lines:
                return f"the marked run {start}-{end} covers the header of a block around a shown line"
    return None
