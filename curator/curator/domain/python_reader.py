"""Reading Python: a module's functions and methods by qualified name, each as its syntax tree with the docstring
removed, so a change to a comment, a docstring or the layout leaves the function as it was."""

from __future__ import annotations

import ast
import warnings
from dataclasses import dataclass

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
    def is_source(self, path: str) -> bool:
        return path.endswith(SUFFIX)

    def is_test_file(self, path: str) -> bool:
        name = path.rsplit("/", 1)[-1]
        return name.startswith("test_") or name.endswith(f"_test{SUFFIX}")

    def function_trees(self, source: str) -> dict[str, str]:
        return function_trees(source)
