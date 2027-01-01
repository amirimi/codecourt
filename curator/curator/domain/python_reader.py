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
TYPING = frozenset({"typing", "typing_extensions", "__future__"})
CHECKING = frozenset({"TYPE_CHECKING", "typing.TYPE_CHECKING"})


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


class Untyped(ast.NodeTransformer):
    """A module's tree without what only a reader or a type checker uses."""

    def visit_arg(self, node: ast.arg) -> ast.arg:
        node.annotation = None
        return node

    def visit_FunctionDef(self, node: ast.FunctionDef) -> ast.AST:
        node.returns = None
        return self.generic_visit(without_docstring(node))

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> ast.AST:
        node.returns = None
        return self.generic_visit(without_docstring(node))

    def visit_AnnAssign(self, node: ast.AnnAssign) -> ast.AST:
        if node.value is None:
            node.annotation = ast.Constant(None)
            return node
        return self.generic_visit(ast.Assign(targets=[node.target], value=node.value))

    def visit_Expr(self, node: ast.Expr) -> ast.AST | None:
        if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            return None
        return self.generic_visit(node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> ast.AST | None:
        if node.module in TYPING:
            return None
        return node

    def visit_Import(self, node: ast.Import) -> ast.AST | None:
        if all(name.name in TYPING for name in node.names):
            return None
        return node

    def visit_If(self, node: ast.If) -> ast.AST | None:
        if ast.unparse(node.test) in CHECKING and not node.orelse:
            return None
        return self.generic_visit(node)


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

    def code(self, source: str) -> str | None:
        tree = python_shape.parse(source)
        if tree is None:
            return None
        return ast.dump(Untyped().visit(tree), annotate_fields=False, include_attributes=False)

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
