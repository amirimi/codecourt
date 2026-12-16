"""The shape of Python source: module statements and class members with the lines they span, and the blocks inside a
function. Excerpts are cut by it and gates check them against it, so a kept member stays whole and a removed one goes
whole."""

from __future__ import annotations

import ast
import re
from collections.abc import Iterator

from curator.domain.source_shape import Block, FunctionShape, Member, Unit, merged, numbered, owning_unit, span

ELSE_LINE = re.compile(r"^\s*else\s*:")
FINALLY_LINE = re.compile(r"^\s*finally\s*:")

FunctionNode = ast.FunctionDef | ast.AsyncFunctionDef


def parse(source: str) -> ast.Module | None:
    try:
        return ast.parse(source)
    except SyntaxError:
        return None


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


def is_filler(line: str) -> bool:
    stripped = line.strip()
    return not stripped or stripped.startswith("#")


def header_end(node: ast.ClassDef, lines: list[str]) -> int:
    """The last line of a class's header: up to its first member, without the blank and comment lines before it."""
    end = first_line(node.body[0]) - 1
    while end > node.lineno and is_filler(lines[end - 1]):
        end -= 1
    return end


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
    for member, label in zip(node.body, numbered(labels), strict=True):
        found.append(Unit(name=f"{node.name}.{label}", kind="member", owner=node.name, start=first_line(member), end=last_line(member)))
    return found


def units(source: str) -> tuple[Unit, ...]:
    """Every elidable unit of a module that parses, in upstream order."""
    tree = ast.parse(source)
    lines = source.splitlines()
    labels = []
    for node in tree.body:
        if is_docstring(node) and node is tree.body[0]:
            labels.append("<docstring>")
        else:
            labels.append(statement_label(node))
    found: list[Unit] = []
    for node, name in zip(tree.body, numbered(labels), strict=True):
        if name == "<docstring>":
            found.append(Unit(name=name, kind="docstring", owner=None, start=first_line(node), end=last_line(node)))
        elif isinstance(node, ast.ClassDef):
            found.extend(class_units(node, lines))
        else:
            found.append(Unit(name=name, kind="statement", owner=None, start=first_line(node), end=last_line(node)))
    return tuple(found)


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
    return tuple(level_members(tree.body, source.splitlines(keepends=True), ""))


def whole_statements(source: str, ranges: tuple[tuple[int, int], ...]) -> tuple[tuple[int, int], ...] | None:
    """The smallest elision that keeps the given lines: each module statement or class member they touch, whole, with
    the header of any class whose members are kept. None when the source does not parse."""
    tree = parse(source)
    if tree is None:
        return None
    wanted = {line for start, end in ranges for line in range(start, end + 1)}
    spans = level_spans(tree.body, wanted, source.splitlines(keepends=True))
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


def elision_problem(source: str, kept: frozenset[int]) -> str | None:
    """Why the kept lines are not whole module statements and whole class members, or None."""
    tree = parse(source)
    if tree is None:
        return "the upstream blob does not parse"
    return level_problem(tree.body, kept, source.splitlines(keepends=True))


def level_problem(body: list[ast.stmt], kept: frozenset[int], lines: list[str]) -> str | None:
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
    return Block(header=span(keyword, start - 1), enclosed=statements_span(body))


def is_elif(node: ast.If, lines: list[str]) -> bool:
    return len(node.orelse) == 1 and isinstance(node.orelse[0], ast.If) and lines[node.orelse[0].lineno - 1].lstrip().startswith("elif")


def blocks(body: list[ast.stmt], lines: list[str]) -> Iterator[Block]:
    """Every block inside a function body, as its header lines and the lines it encloses."""
    for node in body:
        match node:
            case ast.If():
                yield Block(header=opening(node.lineno, node.body), enclosed=statements_span(node.body))
                yield from blocks(node.body, lines)
                if is_elif(node, lines):
                    yield from blocks(node.orelse, lines)
                elif node.orelse:
                    yield clause(lines, node.orelse, ELSE_LINE)
                    yield from blocks(node.orelse, lines)
            case ast.For() | ast.AsyncFor() | ast.While():
                yield Block(header=opening(node.lineno, node.body), enclosed=statements_span(node.body))
                yield from blocks(node.body, lines)
                if node.orelse:
                    yield clause(lines, node.orelse, ELSE_LINE)
                    yield from blocks(node.orelse, lines)
            case ast.With() | ast.AsyncWith():
                yield Block(header=opening(node.lineno, node.body), enclosed=statements_span(node.body))
                yield from blocks(node.body, lines)
            case ast.Try() | ast.TryStar():
                yield Block(header=opening(node.lineno, node.body), enclosed=statements_span(node.body))
                yield from blocks(node.body, lines)
                for handler in node.handlers:
                    yield Block(header=opening(handler.lineno, handler.body), enclosed=statements_span(handler.body))
                    yield from blocks(handler.body, lines)
                if node.orelse:
                    yield clause(lines, node.orelse, ELSE_LINE)
                    yield from blocks(node.orelse, lines)
                if node.finalbody:
                    yield clause(lines, node.finalbody, FINALLY_LINE)
                    yield from blocks(node.finalbody, lines)
            case ast.Match():
                yield Block(header=opening(node.lineno, node.cases[0].body), enclosed=span(node.lineno, last_line(node)))
                for case in node.cases:
                    yield Block(header=opening(case.pattern.lineno, case.body), enclosed=statements_span(case.body))
                    yield from blocks(case.body, lines)
            case ast.FunctionDef() | ast.AsyncFunctionDef() | ast.ClassDef():
                yield Block(header=opening(first_line(node), node.body), enclosed=statements_span(node.body))
                yield from blocks(node.body, lines)
            case _:
                continue


def signature(node: FunctionNode) -> frozenset[int]:
    return opening(first_line(node), node.body)


def function_shape(source: str, unit: Unit) -> FunctionShape | None:
    """The signature and blocks of the function a unit is, when it is one."""
    node = function_of(ast.parse(source), unit)
    if node is None:
        return None
    return FunctionShape(signature=signature(node), blocks=tuple(blocks(node.body, source.splitlines())))
