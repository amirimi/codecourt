"""A test file's imports, held to the tests that need them (docs/curator.md, "The scan").

A fix's test file laid over an older revision often imports a name that revision lacks, for tests the fix did not
touch. The whole file then fails to load and its other tests say nothing. The rewritten file binds each missing name to
a stand-in that raises the error its import gave on any use, and a test raises that error when it, or anything of the
file it reaches, uses the name. A top-level statement that uses one while the file loads leaves a stand-in for what it
would have defined, and a test or test class it would have defined raises the error instead."""

from __future__ import annotations

import ast
import textwrap
from dataclasses import dataclass


KEPT = "_curator_missing"
NEEDS = "_curator_needs"
STAND_IN = "_CuratorMissing"
USES = (
    "call", "getitem", "iter", "len", "bool", "contains", "enter", "mro_entries", "add", "radd", "sub", "rsub", "mul", "rmul",
    "truediv", "rtruediv", "mod", "rmod", "or", "ror", "and", "rand", "lt", "le", "gt", "ge", "neg", "int", "float", "index", "fspath",
)
PRELUDE = f"""
{KEPT} = {{}}

class {STAND_IN}:
    def __init__(self, error):
        self._error = error

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        raise self._error

    def _used(self, *values):
        raise self._error

    {" = ".join(f"__{use}__" for use in USES)} = _used

def {NEEDS}(*names):
    for name in names:
        if name in {KEPT}:
            raise {KEPT}[name]
"""
Function = ast.FunctionDef | ast.AsyncFunctionDef


@dataclass(frozen=True)
class Reach:
    """What each top-level name of a file uses, so a test's needs follow through the helpers it calls."""

    uses: dict[str, frozenset[str]]

    def from_names(self, names: frozenset[str]) -> frozenset[str]:
        found: set[str] = set()
        pending = list(names)
        while pending:
            name = pending.pop()
            if name not in found:
                found.add(name)
                pending.extend(self.uses.get(name, ()))
        return frozenset(found)


def names_in(node: ast.AST) -> frozenset[str]:
    """Every name a piece of code reads, and every argument, since pytest passes a fixture by its name."""
    read = {found.id for found in ast.walk(node) if isinstance(found, ast.Name)}
    return frozenset(read | {found.arg for found in ast.walk(node) if isinstance(found, ast.arg)})


def assigned(node: ast.stmt) -> tuple[str, ...]:
    match node:
        case ast.FunctionDef() | ast.AsyncFunctionDef() | ast.ClassDef():
            return (node.name,)
        case ast.Assign() | ast.AnnAssign() | ast.AugAssign():
            return tuple(found.id for found in ast.walk(node) if isinstance(found, ast.Name) and isinstance(found.ctx, ast.Store))
        case _:
            return ()


def reach_of(tree: ast.Module) -> Reach:
    uses: dict[str, frozenset[str]] = {}
    for node in tree.body:
        for name in assigned(node):
            uses[name] = uses.get(name, frozenset()) | names_in(node)
    return Reach(uses=uses)


def bound(alias: ast.alias) -> str:
    return alias.asname or alias.name.split(".", 1)[0]


def guarded(node: ast.Import | ast.ImportFrom, alias: ast.alias) -> ast.stmt:
    """One imported name, or the error its import gave kept under that name."""
    if isinstance(node, ast.Import):
        single: ast.stmt = ast.Import(names=[alias])
    else:
        single = ast.ImportFrom(module=node.module, names=[alias], level=node.level)
    kept = ast.parse(f"try:\n    pass\nexcept ImportError as error:\n    {KEPT}[{bound(alias)!r}] = error\n    {bound(alias)} = {STAND_IN}(error)").body[0]
    assert isinstance(kept, ast.Try)
    kept.body = [single]
    return kept


def stopped_test(name: str) -> str:
    return f"def {name}(*values, **named):\n    raise {KEPT}[{name!r}]"


def stood_in(node: ast.stmt) -> str:
    """What a statement leaves when a missing name stops it: its tests raise the error, and its names are stand-ins."""
    if is_test(node):
        return stopped_test(assigned(node)[0])
    if isinstance(node, ast.ClassDef) and any(is_test(item) for item in node.body):
        methods = "\n".join(stopped_test(name).replace(f"[{name!r}]", f"[{node.name!r}]") for item in node.body if is_test(item) for name in assigned(item))
        return f"class {node.name}:\n{textwrap.indent(methods, '    ')}"
    return "\n".join(f"{name} = {STAND_IN}(error)" for name in assigned(node)) or "pass"


def loaded_safely(node: ast.stmt) -> ast.stmt:
    """A top-level statement that defines names, kept from stopping the file when it uses a missing one."""
    kept = "\n".join(f"{KEPT}[{name!r}] = error" for name in assigned(node))
    stopped = ast.parse(f"try:\n    pass\nexcept ImportError as error:\n{textwrap.indent(kept, '    ')}\n{textwrap.indent(stood_in(node), '    ')}").body[0]
    assert isinstance(stopped, ast.Try)
    stopped.body = [node]
    return stopped


def splits(node: ast.stmt) -> bool:
    if isinstance(node, ast.ImportFrom):
        return node.module != "__future__" and node.names[0].name != "*"
    return isinstance(node, ast.Import)


def held(function: Function, needed: frozenset[str]) -> None:
    """The function raises first when a name it needs is missing."""
    if needed:
        function.body.insert(0, ast.parse(f"{NEEDS}({', '.join(repr(name) for name in sorted(needed))})").body[0])


def is_test(function: ast.stmt) -> bool:
    return isinstance(function, Function) and function.name.startswith("test")


def shared_by_methods(node: ast.ClassDef) -> frozenset[str]:
    """What a class uses outside its test methods, such as its bases, decorators and setup."""
    parts = (*node.bases, *node.decorator_list, *(item for item in node.body if not is_test(item)))
    return frozenset(name for part in parts for name in names_in(part))


def hold_tests(tree: ast.Module, reach: Reach, imported: frozenset[str]) -> None:
    for node in tree.body:
        if isinstance(node, Function) and is_test(node):
            held(node, reach.from_names(names_in(node)) & imported)
        if isinstance(node, ast.ClassDef):
            shared = shared_by_methods(node)
            for item in node.body:
                if isinstance(item, Function) and is_test(item):
                    held(item, reach.from_names(names_in(item) | shared) & imported)


def held_imports(text: str) -> str:
    """The file with each top-level import held to the tests that need it."""
    tree = ast.parse(text)
    split = tuple(node for node in tree.body if isinstance(node, ast.Import | ast.ImportFrom) and splits(node))
    reach = reach_of(tree)
    imported = frozenset(bound(alias) for node in split for alias in node.names)
    hold_tests(tree, reach, imported)
    body: list[ast.stmt] = []
    for node in tree.body:
        if isinstance(node, ast.Import | ast.ImportFrom) and node in split:
            body.extend(guarded(node, alias) for alias in node.names)
        elif assigned(node) and imported & reach.from_names(names_in(node)):
            body.append(loaded_safely(node))
        else:
            body.append(node)
    first = next((index for index, node in enumerate(body) if isinstance(node, ast.Try)), len(body))
    tree.body = [*body[:first], *ast.parse(PRELUDE).body, *body[first:]]
    return ast.unparse(ast.fix_missing_locations(tree))


def own_attributes(text: str) -> frozenset[str]:
    """Each attribute a class of the test file gives its own instances, as `Class.name`."""
    found: set[str] = set()
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.ClassDef):
            names = {name for item in node.body for name in assigned(item)}
            names |= {item.attr for item in ast.walk(node) if isinstance(item, ast.Attribute) and isinstance(item.ctx, ast.Store)}
            found |= {f"{node.name}.{name}" for name in names}
    return frozenset(found)
