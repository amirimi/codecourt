"""The shape of Python source as the code gates read it: module statements and class members, each with the lines it
spans, a stable key and its source. Elision is checked against this shape, so a kept member stays whole and a removed
one goes whole."""

from __future__ import annotations

import ast
import difflib
from collections import Counter
from dataclasses import dataclass

from curator.domain.elision import marker_count, units
from curator.domain.evidence_text import lines_of


@dataclass(frozen=True)
class Member:
    key: str
    start: int
    end: int
    source: str


def parse(source: str) -> ast.Module | None:
    try:
        return ast.parse(source)
    except SyntaxError:
        return None


def first_line(node: ast.stmt) -> int:
    decorators = []
    if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
        decorators = [decorator.lineno for decorator in node.decorator_list]
    return min([node.lineno, *decorators])


def last_line(node: ast.stmt) -> int:
    end = node.end_lineno
    assert end is not None, "a parsed statement carries its end line"
    return end


def statement_key(node: ast.stmt, lines: list[str]) -> str:
    match node:
        case ast.FunctionDef() | ast.AsyncFunctionDef() | ast.ClassDef():
            return node.name
        case ast.Assign():
            return ", ".join(ast.unparse(target) for target in node.targets)
        case ast.AnnAssign() | ast.AugAssign():
            return ast.unparse(node.target)
        case ast.ImportFrom():
            return f"from {'.' * node.level}{node.module or ''} import"
        case ast.Import():
            return f"import {', '.join(alias.name for alias in node.names)}"
        case ast.Expr() if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            return "__doc__"
        case _:
            return lines[node.lineno - 1].strip()


def numbered(keys: list[str]) -> list[str]:
    """Keys made unique by occurrence: the second `from .utils import` becomes `from .utils import#2`."""
    seen: Counter[str] = Counter()
    unique = []
    for key in keys:
        seen[key] += 1
        if seen[key] == 1:
            unique.append(key)
        else:
            unique.append(f"{key}#{seen[key]}")
    return unique


def body_start(node: ast.ClassDef) -> int:
    return min(first_line(child) for child in node.body)


def header_end(node: ast.ClassDef, lines: list[str]) -> int:
    """The last line of a class's header, before any blank or comment line that precedes its first member."""
    end = body_start(node) - 1
    while end > node.lineno and (not lines[end - 1].strip() or lines[end - 1].lstrip().startswith("#")):
        end -= 1
    return end


def level_members(body: list[ast.stmt], lines: list[str], prefix: str) -> list[Member]:
    keys = numbered([statement_key(node, lines) for node in body])
    members = []
    for key, node in zip(keys, body, strict=True):
        start, end = first_line(node), last_line(node)
        if isinstance(node, ast.ClassDef):
            end = header_end(node, lines)
            members.append(Member(key=f"{prefix}{key}", start=start, end=end, source="".join(lines[start - 1:end])))
            members.extend(level_members(node.body, lines, f"{prefix}{key}."))
        else:
            members.append(Member(key=f"{prefix}{key}", start=start, end=end, source="".join(lines[start - 1:end])))
    return members


def members(source: str) -> tuple[Member, ...] | None:
    """Every module statement and class member, a class standing for its header alone, or None when it does not parse."""
    tree = parse(source)
    if tree is None:
        return None
    return tuple(level_members(tree.body, lines_of(source), ""))


def member_sources(source: str) -> dict[str, str] | None:
    found = members(source)
    if found is None:
        return None
    return {member.key: member.source for member in found}


def changed_members(before: str, after: str) -> tuple[str, ...] | None:
    """Keys of the members whose source differs between two versions, or that only one of them holds."""
    old, new = member_sources(before), member_sources(after)
    if old is None or new is None:
        return None
    keys = list(dict.fromkeys([*old, *new]))
    return tuple(key for key in keys if old.get(key) != new.get(key))


def whole_statements(source: str, ranges: tuple[tuple[int, int], ...]) -> tuple[tuple[int, int], ...] | None:
    """The smallest elision that keeps the given lines: each module statement or class member they touch, whole, with
    the header of any class whose members are kept. None when the source does not parse."""
    tree = parse(source)
    if tree is None:
        return None
    wanted = {line for start, end in ranges for line in range(start, end + 1)}
    spans = level_spans(tree.body, wanted, lines_of(source))
    return merged(spans)


def level_spans(body: list[ast.stmt], wanted: set[int], lines: list[str]) -> list[tuple[int, int]]:
    spans = []
    for node in body:
        start, end = first_line(node), last_line(node)
        if not wanted & set(range(start, end + 1)):
            continue
        if isinstance(node, ast.ClassDef):
            spans.append((start, header_end(node, lines)))
            spans.extend(level_spans(node.body, wanted, lines))
        else:
            spans.append((start, end))
    return spans


def merged(spans: list[tuple[int, int]]) -> tuple[tuple[int, int], ...]:
    joined: list[tuple[int, int]] = []
    for start, end in sorted(spans):
        if joined and start <= joined[-1][1] + 1:
            joined[-1] = (joined[-1][0], max(end, joined[-1][1]))
        else:
            joined.append((start, end))
    return tuple(joined)


def elision_problem(blob: str, kept: tuple[tuple[int, int], ...]) -> str | None:
    """Why kept line ranges are not whole module statements and whole class members of the blob, or None."""
    total = len(lines_of(blob))
    previous = 0
    for start, end in kept:
        if not (previous < start <= end <= total):
            return f"the kept range {start}-{end} is out of order or outside the blob's {total} lines"
        previous = end
    tree = parse(blob)
    if tree is None:
        return "the upstream blob does not parse"
    kept_lines = {line for start, end in kept for line in range(start, end + 1)}
    return level_problem(tree.body, kept_lines, lines_of(blob))


def level_problem(body: list[ast.stmt], kept: set[int], lines: list[str]) -> str | None:
    for node in body:
        span = set(range(first_line(node), last_line(node) + 1))
        inside = span & kept
        if not inside:
            continue
        if isinstance(node, ast.ClassDef):
            header = set(range(first_line(node), header_end(node, lines) + 1))
            if not header <= kept:
                return f"the class at line {node.lineno} keeps members without its whole header"
            problem = level_problem(node.body, kept, lines)
            if problem is not None:
                return problem
        elif inside != span:
            return f"the statement at line {first_line(node)} is cut inside, keeping {len(inside)} of its {len(span)} lines"
    return None


def in_order_with_markers(excerpt: str, blob: str) -> int | None:
    """The first excerpt line, counting from 1, that is not in the blob in order, or None when all are. A marker line
    stands for exactly its count of upstream lines inside one member. When member lines follow its run, the next
    excerpt line is the first of them."""
    upstream = blob.splitlines()
    tree = parse(blob)
    ends: list[tuple[int, int]] = []
    if tree is not None:
        ends = [(unit.start, unit.end) for unit in units(blob) if unit.kind in ("statement", "member")]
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


def changed_line_count(before: str, after: str) -> int:
    count = 0
    for line in difflib.unified_diff(before.splitlines(), after.splitlines(), n=0, lineterm=""):
        if line.startswith(("---", "+++", "@@")):
            continue
        count += 1
    return count
