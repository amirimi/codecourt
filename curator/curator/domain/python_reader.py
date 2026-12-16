"""Reading Python with `ast`: a module's functions and methods by qualified name, each as its syntax tree with the
docstring removed, so a change to a comment, a docstring or the layout leaves the function as it was. Its shape comes
from `python_shape` and its tests from `proposal`."""

from __future__ import annotations

import ast
import warnings
from dataclasses import dataclass

from curator.domain import proposal, python_shape
from curator.domain.proposal import ChangedTest, ProposedCall
from curator.domain.source_shape import FunctionShape, Member, Ranges, Unit, blanks_above

SUFFIX = ".py"


def without_docstring(node: ast.FunctionDef | ast.AsyncFunctionDef) -> ast.FunctionDef | ast.AsyncFunctionDef:
    body = node.body
    first = body[0]
    if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
        rest: list[ast.stmt] = body[1:]
        if not rest:
            rest = [ast.Pass()]
        node.body = rest
    return node


def function_trees(source: str) -> dict[str, str]:
    """Each function and method of a module by qualified name, as its syntax tree with the docstring removed."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SyntaxWarning)
            tree = ast.parse(source)
    except SyntaxError:
        return {}
    found: dict[str, str] = {}

    def visit(body: list[ast.stmt], prefix: str) -> None:
        for node in body:
            if isinstance(node, ast.ClassDef):
                visit(node.body, f"{prefix}{node.name}.")
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                found[f"{prefix}{node.name}"] = ast.dump(without_docstring(node), annotate_fields=False, include_attributes=False)

    visit(tree.body, "")
    return found


@dataclass(frozen=True)
class PythonReader:
    @property
    def comment(self) -> str:
        return "#"

    def is_source(self, path: str) -> bool:
        return path.endswith(SUFFIX)

    def is_test_file(self, path: str) -> bool:
        name = path.rsplit("/", 1)[-1]
        return name.startswith("test_") or name.endswith(f"_test{SUFFIX}")

    def function_trees(self, source: str) -> dict[str, str]:
        return function_trees(source)

    def parses(self, source: str) -> bool:
        return python_shape.parse(source) is not None

    def units(self, source: str) -> tuple[Unit, ...]:
        return python_shape.units(source)

    def members(self, source: str) -> tuple[Member, ...] | None:
        return python_shape.members(source)

    def function_shape(self, source: str, unit: Unit) -> FunctionShape | None:
        return python_shape.function_shape(source, unit)

    def whole_statements(self, source: str, ranges: Ranges) -> Ranges | None:
        return python_shape.whole_statements(source, ranges)

    def spacing(self, lines: list[str], start: int, floor: int) -> Ranges:
        return blanks_above(lines, start, floor)

    def elision_problem(self, source: str, kept: frozenset[int]) -> str | None:
        return python_shape.elision_problem(source, kept)

    def identifiers(self, source: str, calls_only: bool) -> dict[str, set[str]]:
        return python_shape.identifiers(source, calls_only)

    def test_calls(self, test_source: str, name: str, added: frozenset[int], limit: int) -> tuple[ProposedCall, ...]:
        return proposal.proposed_calls(test_source, {name: name}, added, limit)

    def changed_tests(self, path: str, before: str | None, after: str) -> tuple[ChangedTest, ...]:
        return proposal.changed_tests(path, before, after)
