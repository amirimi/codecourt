from __future__ import annotations

import ast
from dataclasses import dataclass


MAX_CHARACTERS = 2_000
MAX_LINES = 40
MAX_STRING_LENGTH = 200

BASE_NODES: tuple[type[ast.AST], ...] = (
    ast.Module,
    ast.arguments,
    ast.arg,
    ast.Expr,
    ast.Assign,
    ast.Name,
    ast.Load,
    ast.Store,
    ast.Call,
    ast.keyword,
    ast.Attribute,
    ast.Raise,
    ast.Return,
    ast.Constant,
    ast.Pass,
    ast.If,
    ast.Compare,
    ast.Is,
    ast.IsNot,
    ast.Eq,
    ast.NotEq,
    ast.BoolOp,
    ast.And,
    ast.Or,
    ast.UnaryOp,
    ast.Not,
)


class SourceRejected(ValueError):
    pass


@dataclass(frozen=True)
class SourcePolicy:
    """The small subset of Python an edit of one reviewed function may use, and nothing else."""

    function: str
    parameters: tuple[str, ...]
    asynchronous: bool
    extra_nodes: tuple[type[ast.AST], ...]
    attributes: frozenset[str]
    keywords: frozenset[str]

    @property
    def signature(self) -> str:
        prefix = "async def" if self.asynchronous else "def"
        return f"{prefix} {self.function}({', '.join(self.parameters)})"

    def validate(self, source: str) -> None:
        if len(source) > MAX_CHARACTERS:
            raise SourceRejected(f"Keep the edit within {MAX_CHARACTERS:,} characters.")
        if len(source.splitlines()) > MAX_LINES:
            raise SourceRejected(f"Keep the edit within {MAX_LINES} lines.")
        try:
            tree = ast.parse(source)
        except SyntaxError as error:
            raise SourceRejected(f"Line {error.lineno} does not parse: {error.msg}") from error
        function = self.validate_shape(tree)
        for node in ast.walk(tree):
            if node is not function:
                self.validate_node(node)

    def validate_shape(self, tree: ast.Module) -> ast.FunctionDef | ast.AsyncFunctionDef:
        wrong = SourceRejected(f"Define exactly one function: {self.signature}.")
        if len(tree.body) != 1:
            raise wrong
        function = tree.body[0]
        if not isinstance(function, ast.FunctionDef | ast.AsyncFunctionDef):
            raise wrong
        if isinstance(function, ast.AsyncFunctionDef) != self.asynchronous or function.name != self.function:
            raise wrong
        if function.decorator_list:
            raise SourceRejected(f"{self.function} must not be decorated.")
        arguments = function.args
        names = tuple(argument.arg for argument in arguments.args)
        if (
            names != self.parameters
            or arguments.posonlyargs
            or arguments.kwonlyargs
            or arguments.vararg
            or arguments.kwarg
            or arguments.defaults
        ):
            raise SourceRejected(f"{self.function} must take exactly ({', '.join(self.parameters)}).")
        return function

    def validate_node(self, node: ast.AST) -> None:
        line = line_of(node)
        if not isinstance(node, (*BASE_NODES, *self.extra_nodes)):
            raise SourceRejected(f"Line {line} uses {type(node).__name__}, which this check does not run.")
        match node:
            case ast.Name(id=name) if name.startswith("_"):
                raise SourceRejected(f"Line {line} names {name}, which this check does not allow.")
            case ast.Attribute(value=ast.Name(id=owner), attr=attribute):
                if attribute not in self.attributes:
                    raise SourceRejected(f"Line {line} reads {owner}.{attribute}, which this check does not allow.")
            case ast.Attribute():
                raise SourceRejected(f"Line {line} uses a chained attribute, which this check does not allow.")
            case ast.keyword(arg=keyword) if keyword not in self.keywords:
                raise SourceRejected(f"Line {line} passes {keyword or '**'}, which this check does not allow.")
            case ast.Constant(value=str() as text) if len(text) > MAX_STRING_LENGTH:
                raise SourceRejected(f"Line {line} has a string longer than {MAX_STRING_LENGTH} characters.")
            case ast.Constant(value=bytes()):
                raise SourceRejected(f"Line {line} uses bytes, which this check does not allow.")
            case _:
                return


def line_of(node: ast.AST) -> int:
    if isinstance(node, ast.stmt | ast.expr | ast.excepthandler | ast.arg | ast.keyword):
        return node.lineno
    return 1
