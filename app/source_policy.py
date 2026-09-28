from __future__ import annotations

import ast


MAX_CHARACTERS = 2_000
MAX_LINES = 40
MAX_STRING_LENGTH = 200
FUNCTION_NAME = "run_request"
PARAMETERS = ["worker", "audit"]

ALLOWED_NODES: tuple[type[ast.AST], ...] = (
    ast.Module,
    ast.AsyncFunctionDef,
    ast.arguments,
    ast.arg,
    ast.Expr,
    ast.Assign,
    ast.Name,
    ast.Load,
    ast.Store,
    ast.Await,
    ast.Call,
    ast.keyword,
    ast.Attribute,
    ast.Try,
    ast.ExceptHandler,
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

ALLOWED_ATTRIBUTES = frozenset(
    {
        "CancelledError",
        "append",
        "cancel",
        "cancelled",
        "cancelling",
        "create_task",
        "done",
        "exception",
        "gather",
        "generate",
        "result",
        "shield",
        "sleep",
        "wait",
        "wait_for",
    }
)
ALLOWED_KEYWORDS = frozenset({"return_exceptions", "timeout"})


class SourceRejected(ValueError):
    pass


def validate_run_request(source: str) -> None:
    """Admit only a small subset of Python for the one function under review, or say which line is outside it."""
    if len(source) > MAX_CHARACTERS:
        raise SourceRejected(f"Keep the edit within {MAX_CHARACTERS:,} characters.")
    if len(source.splitlines()) > MAX_LINES:
        raise SourceRejected(f"Keep the edit within {MAX_LINES} lines.")
    try:
        tree = ast.parse(source)
    except SyntaxError as error:
        raise SourceRejected(f"Line {error.lineno} does not parse: {error.msg}") from error
    validate_shape(tree)
    for node in ast.walk(tree):
        validate_node(node)


def validate_shape(tree: ast.Module) -> None:
    if len(tree.body) != 1:
        raise SourceRejected("Define exactly one function: async def run_request(worker, audit).")
    function = tree.body[0]
    if not isinstance(function, ast.AsyncFunctionDef) or function.name != FUNCTION_NAME:
        raise SourceRejected("Define exactly one function: async def run_request(worker, audit).")
    if function.decorator_list:
        raise SourceRejected("run_request must not be decorated.")
    arguments = function.args
    names = [argument.arg for argument in arguments.args]
    if (
        names != PARAMETERS
        or arguments.posonlyargs
        or arguments.kwonlyargs
        or arguments.vararg
        or arguments.kwarg
        or arguments.defaults
    ):
        raise SourceRejected("run_request must take exactly (worker, audit).")


def validate_node(node: ast.AST) -> None:
    line = line_of(node)
    if not isinstance(node, ALLOWED_NODES):
        raise SourceRejected(f"Line {line} uses {type(node).__name__}, which this check does not run.")
    match node:
        case ast.Name(id=name) if name.startswith("_"):
            raise SourceRejected(f"Line {line} names {name}, which this check does not allow.")
        case ast.Attribute(value=ast.Name(id=owner), attr=attribute):
            if attribute not in ALLOWED_ATTRIBUTES:
                raise SourceRejected(f"Line {line} reads {owner}.{attribute}, which this check does not allow.")
        case ast.Attribute():
            raise SourceRejected(f"Line {line} uses a chained attribute, which this check does not allow.")
        case ast.keyword(arg=keyword) if keyword not in ALLOWED_KEYWORDS:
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
