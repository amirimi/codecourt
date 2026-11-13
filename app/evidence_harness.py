"""Runs probes against upstream Python files without importing the project. Rules: docs/curator.md section 7.

    python -I app/evidence_harness.py PROBES_JSON ROOT UPSTREAM_PATH=LOCAL_FILE [UPSTREAM_PATH=LOCAL_FILE ...]

PROBES_JSON holds {"stdlib_allow": [...], "probes": [{"id", "target", "args", "self_attrs", "read"}]}. Each local file
is relative to ROOT and stands for the upstream path before it. For each probe the harness parses the target's file,
builds one synthetic module holding the target and only what it needs, refuses that module when it breaks the AST
policy, and runs the target in a forked child under a line trace and a time limit. It prints one JSON document: the
SHA-256 of this file and one result per probe, with the upstream lines that ran in the target's file and the line
ranges it kept from every file it read. Standard library only, Python 3.12 and later.
"""

from __future__ import annotations

import __future__
import ast
import builtins
import hashlib
import importlib
import io
import json
import math
import os
import select
import signal
import symtable
import sys
import time
import tokenize
import types
import warnings
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Literal, NoReturn


PROBE_SECONDS = 10.0
MAX_HOPS = 2
OUTPUT_LIMIT = 8 * 1024 * 1024
JSON_DEPTH = 32
FORBIDDEN_NAMES = frozenset({"eval", "exec", "compile", "open", "input", "breakpoint", "delattr", "vars", "globals", "locals"})
NAMED_ACCESS = frozenset({"getattr", "setattr", "hasattr"})
REMOVED_BUILTINS = FORBIDDEN_NAMES | frozenset({"__import__", "exit", "quit", "help", "copyright", "credits", "license"})
SAFE_BUILTINS = {name: value for name, value in builtins.__dict__.items() if name not in REMOVED_BUILTINS}
FUTURE_ANNOTATIONS = __future__.annotations.compiler_flag
SYNTHETIC_PREFIX = "<upstream:"

Outcome = Literal["value", "raised", "absent", "unharnessable", "harness_error", "timeout"]
Ranges = dict[str, list[tuple[int, int]]]


class UsageError(Exception):
    pass


class SentinelTouched(BaseException):
    """Raised when upstream code touches a name the harness could not resolve. Upstream handlers cannot hide it,
    because every touch is also recorded."""


TOUCHED: list[str] = []
SENTINEL_NAMES: dict[int, str] = {}


def touch(sentinel: object) -> NoReturn:
    name = SENTINEL_NAMES.get(id(sentinel), "an unresolved name")
    TOUCHED.append(name)
    raise SentinelTouched(name)


def set_name(sentinel: object, owner: type, name: str) -> None:
    return None


SENTINEL_DUNDERS = (
    "__getattr__", "__setattr__", "__delattr__", "__call__", "__bool__", "__len__", "__iter__", "__next__",
    "__reversed__", "__contains__", "__getitem__", "__setitem__", "__delitem__", "__eq__", "__ne__", "__lt__",
    "__le__", "__gt__", "__ge__", "__hash__", "__add__", "__radd__", "__sub__", "__rsub__", "__mul__", "__rmul__",
    "__matmul__", "__truediv__", "__rtruediv__", "__floordiv__", "__rfloordiv__", "__mod__", "__rmod__", "__pow__",
    "__rpow__", "__and__", "__rand__", "__or__", "__ror__", "__xor__", "__rxor__", "__lshift__", "__rshift__",
    "__neg__", "__pos__", "__abs__", "__invert__", "__index__", "__int__", "__float__", "__complex__", "__round__",
    "__str__", "__repr__", "__format__", "__bytes__", "__enter__", "__exit__", "__aenter__", "__aexit__",
    "__await__", "__aiter__", "__anext__", "__get__", "__set__", "__delete__", "__instancecheck__",
    "__subclasscheck__", "__mro_entries__", "__class_getitem__", "__fspath__", "__buffer__", "__reduce__",
    "__reduce_ex__", "__copy__", "__deepcopy__", "__dir__", "__sizeof__", "__length_hint__", "__missing__",
)


def sentinel_namespace() -> dict[str, object]:
    """Every special method is a property whose getter records the touch, so any use of a sentinel fails closed."""
    namespace: dict[str, object] = {dunder: property(touch) for dunder in SENTINEL_DUNDERS}
    namespace["__slots__"] = ()
    namespace["__set_name__"] = set_name
    return namespace


Sentinel = type("Sentinel", (), sentinel_namespace())


def sentinel(name: str) -> object:
    made = Sentinel()
    SENTINEL_NAMES[id(made)] = name
    return made


@dataclass(frozen=True)
class Local:
    """The name is bound by statements kept in the same synthetic module."""


@dataclass(frozen=True)
class Builtin:
    pass


@dataclass(frozen=True)
class Stdlib:
    module: str
    attribute: str | None


@dataclass(frozen=True)
class Elsewhere:
    path: str
    name: str


@dataclass(frozen=True)
class Missing:
    name: str
    reason: str


Resolution = Local | Builtin | Stdlib | Elsewhere | Missing
Injection = Stdlib | Elsewhere | Missing


@dataclass(frozen=True)
class Probe:
    id: str
    path: str
    member: tuple[str, ...]
    args: tuple[object, ...]
    self_attrs: dict[str, object]
    read: str


@dataclass(frozen=True)
class Result:
    probe_id: str
    outcome: Outcome
    value: object
    exception: str | None
    lines: tuple[int, ...]
    used: Ranges
    detail: str | None

    def to_json(self) -> dict[str, object]:
        return {
            "probe_id": self.probe_id,
            "outcome": self.outcome,
            "value": self.value,
            "exception": self.exception,
            "lines": list(self.lines),
            "used": {path: [list(span) for span in spans] for path, spans in sorted(self.used.items())},
            "detail": self.detail,
        }


@dataclass(frozen=True)
class Binding:
    statement: ast.stmt
    nested: bool


@dataclass
class ParsedFile:
    path: str
    tree: ast.Module
    table: symtable.SymbolTable
    bindings: dict[str, list[Binding]]


@dataclass
class ModulePlan:
    path: str
    kept: dict[int, ast.stmt] = field(default_factory=dict)
    injections: dict[str, Injection] = field(default_factory=dict)
    ranges: set[tuple[int, int]] = field(default_factory=set)
    synthetic: ast.ClassDef | None = None

    def code(self) -> types.CodeType:
        body = list(self.kept.values())
        if self.synthetic is not None:
            body.append(self.synthetic)
        body.sort(key=lambda statement: (statement.lineno, statement.col_offset))
        module = ast.Module(body=body, type_ignores=[])
        ast.fix_missing_locations(module)
        return compile(module, synthetic_filename(self.path), "exec", flags=FUTURE_ANNOTATIONS, dont_inherit=True)


@dataclass(frozen=True)
class TargetPlan:
    path: str
    member: tuple[str, ...]
    modules: tuple[ModulePlan, ...]
    used: Ranges


@dataclass(frozen=True)
class Stopped:
    outcome: Outcome
    detail: str
    used: Ranges


def synthetic_filename(path: str) -> str:
    return f"{SYNTHETIC_PREFIX}{path}>"


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def decode(data: bytes) -> str:
    encoding, _ = tokenize.detect_encoding(io.BytesIO(data).readline)
    return data.decode(encoding)


def flatten(statements: list[ast.stmt], nested: bool) -> Iterator[Binding]:
    """Module-level statements, descending into `if`, `try` and `with` blocks, which bind names at module level."""
    for statement in statements:
        yield Binding(statement=statement, nested=nested)
        match statement:
            case ast.If(body=body, orelse=orelse):
                yield from flatten(body, True)
                yield from flatten(orelse, True)
            case ast.Try(body=body, handlers=handlers, orelse=orelse, finalbody=finalbody):
                yield from flatten(body, True)
                for handler in handlers:
                    yield from flatten(handler.body, True)
                yield from flatten(orelse, True)
                yield from flatten(finalbody, True)
            case ast.With(body=body):
                yield from flatten(body, True)


def target_names(target: ast.expr) -> Iterator[str]:
    match target:
        case ast.Name(id=name):
            yield name
        case ast.Tuple(elts=elements) | ast.List(elts=elements):
            for element in elements:
                yield from target_names(element)
        case ast.Starred(value=value):
            yield from target_names(value)


def bound_names(statement: ast.stmt) -> Iterator[str]:
    match statement:
        case ast.FunctionDef(name=name) | ast.AsyncFunctionDef(name=name) | ast.ClassDef(name=name):
            yield name
        case ast.Assign(targets=targets):
            for target in targets:
                yield from target_names(target)
        case ast.AnnAssign(target=target, value=value) if value is not None:
            yield from target_names(target)
        case ast.AugAssign(target=target):
            yield from target_names(target)
        case ast.Import(names=aliases):
            for alias in aliases:
                if alias.asname is not None:
                    yield alias.asname
                else:
                    yield alias.name.split(".")[0]
        case ast.ImportFrom(names=aliases):
            for alias in aliases:
                if alias.name != "*":
                    yield alias.asname or alias.name


def index_bindings(tree: ast.Module) -> dict[str, list[Binding]]:
    bindings: dict[str, list[Binding]] = {}
    for binding in flatten(tree.body, False):
        for name in bound_names(binding.statement):
            bindings.setdefault(name, []).append(binding)
    return bindings


def is_import(statement: ast.stmt) -> bool:
    return isinstance(statement, (ast.Import, ast.ImportFrom))


def load_names(nodes: list[ast.AST]) -> set[str]:
    """Names an expression reads from its enclosing scope, leaving out those its lambdas and comprehensions bind."""
    loads: set[str] = set()
    binds: set[str] = set()
    for node in nodes:
        for child in ast.walk(node):
            match child:
                case ast.Name(id=name, ctx=ast.Load()):
                    loads.add(name)
                case ast.Name(id=name):
                    binds.add(name)
                case ast.arg(arg=name):
                    binds.add(name)
    return loads - binds


def function_definition_reads(function: ast.FunctionDef | ast.AsyncFunctionDef) -> list[ast.AST]:
    reads: list[ast.AST] = list(function.decorator_list)
    reads.extend(function.args.defaults)
    reads.extend(default for default in function.args.kw_defaults if default is not None)
    return reads


def class_body_reads(statements: list[ast.stmt]) -> list[ast.AST]:
    reads: list[ast.AST] = []
    for statement in statements:
        match statement:
            case ast.FunctionDef() | ast.AsyncFunctionDef():
                reads.extend(function_definition_reads(statement))
            case ast.ClassDef():
                reads.extend(class_definition_reads(statement))
            case ast.AnnAssign(value=value):
                if value is not None:
                    reads.append(value)
            case _:
                reads.append(statement)
    return reads


def class_definition_reads(node: ast.ClassDef) -> list[ast.AST]:
    reads: list[ast.AST] = list(node.decorator_list)
    reads.extend(node.bases)
    reads.extend(keyword.value for keyword in node.keywords)
    reads.extend(class_body_reads(node.body))
    return reads


def class_locals(node: ast.ClassDef) -> set[str]:
    names: set[str] = set()
    for statement in node.body:
        names.update(bound_names(statement))
    return names


def definition_names(statement: ast.stmt) -> set[str]:
    """Names a statement reads when the module runs it, as opposed to when a function it defines is called.
    Annotations are left out, because the synthetic module never evaluates them."""
    match statement:
        case ast.FunctionDef() | ast.AsyncFunctionDef():
            return load_names(function_definition_reads(statement))
        case ast.ClassDef():
            return load_names(class_definition_reads(statement)) - class_locals(statement)
        case ast.Assign(value=value) | ast.AugAssign(value=value):
            return load_names([value])
        case ast.AnnAssign(value=value) if value is not None:
            return load_names([value])
    return set()


def table_for(parent: symtable.SymbolTable, node: ast.stmt) -> symtable.SymbolTable | None:
    match node:
        case ast.FunctionDef(name=name, lineno=line) | ast.AsyncFunctionDef(name=name, lineno=line) | ast.ClassDef(name=name, lineno=line):
            for child in parent.get_children():
                if child.get_name() == name and child.get_lineno() == line:
                    return child
    return None


def global_names(table: symtable.SymbolTable) -> set[str]:
    names = {symbol.get_name() for symbol in table.get_symbols() if symbol.is_global() and symbol.is_referenced()}
    for child in table.get_children():
        names |= global_names(child)
    return names


def call_names(table: symtable.SymbolTable | None, statement: ast.stmt) -> set[str]:
    """Names the bodies of the functions a statement defines read when they run."""
    if table is None:
        return set()
    match statement:
        case ast.FunctionDef() | ast.AsyncFunctionDef():
            return global_names(table)
        case ast.ClassDef():
            names: set[str] = set()
            for child in table.get_children():
                names |= global_names(child)
            return names
    return set()


def first_parameter(function: ast.FunctionDef | ast.AsyncFunctionDef) -> str | None:
    positional = [*function.args.posonlyargs, *function.args.args]
    if not positional:
        return None
    return positional[0].arg


def self_attributes(statement: ast.stmt) -> set[str]:
    if not isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return set()
    receiver = first_parameter(statement)
    if receiver is None:
        return set()
    found: set[str] = set()
    for node in ast.walk(statement):
        match node:
            case ast.Attribute(value=ast.Name(id=name), attr=attribute, ctx=ast.Load()) if name == receiver:
                found.add(attribute)
    return found


def statement_range(statement: ast.stmt) -> tuple[int, int]:
    starts = [statement.lineno]
    match statement:
        case ast.FunctionDef(decorator_list=decorators) | ast.AsyncFunctionDef(decorator_list=decorators) | ast.ClassDef(decorator_list=decorators):
            starts.extend(decorator.lineno for decorator in decorators)
    end = statement.end_lineno
    assert end is not None
    return (min(starts), end)


def class_header_range(node: ast.ClassDef) -> tuple[int, int]:
    start = min([node.lineno, *(decorator.lineno for decorator in node.decorator_list)])
    ends = [node.lineno]
    for expression in [*node.bases, *(keyword.value for keyword in node.keywords)]:
        if expression.end_lineno is not None:
            ends.append(expression.end_lineno)
    return (start, max(ends))


def permitted_named_access(node: ast.AST) -> set[int]:
    permitted: set[int] = set()
    for child in ast.walk(node):
        match child:
            case ast.Call(func=ast.Name(id=name) as function, args=[_, ast.Constant(value=str() as literal), *_]):
                if name in NAMED_ACCESS and not literal.startswith("__"):
                    permitted.add(id(function))
    return permitted


def node_violation(node: ast.AST, permitted: set[int]) -> str | None:
    match node:
        case ast.Import() | ast.ImportFrom() | ast.Global() | ast.Nonlocal():
            return f"{type(node).__name__} at line {node.lineno}"
        case ast.Name(id=name) if name.startswith("__"):
            return f"name {name} at line {node.lineno}"
        case ast.Name(id=name) if name in FORBIDDEN_NAMES:
            return f"call to {name} at line {node.lineno}"
        case ast.Name(id=name) if name in NAMED_ACCESS and id(node) not in permitted:
            return f"{name} without a literal name at line {node.lineno}"
        case ast.Attribute(attr=attribute) if attribute.startswith("__"):
            return f"attribute {attribute} at line {node.lineno}"
    return None


def violation(node: ast.AST) -> str | None:
    """The first node that breaks the AST policy, named, or None."""
    permitted = permitted_named_access(node)
    for child in ast.walk(node):
        found = node_violation(child, permitted)
        if found is not None:
            return found
    return None


def allowed(module: str, allow: tuple[str, ...]) -> bool:
    return any(module == entry or module.startswith(f"{entry}.") for entry in allow)


def stdlib_available(module: str, attribute: str | None) -> bool:
    try:
        loaded = importlib.import_module(module)
    except ImportError:
        return False
    if attribute is None or attribute in loaded.__dict__:
        return True
    try:
        importlib.import_module(f"{module}.{attribute}")
    except ImportError:
        return False
    return True


def module_candidates(dotted: str) -> tuple[str, ...]:
    base = dotted.replace(".", "/")
    return (f"{base}.py", f"{base}/__init__.py", f"src/{base}.py", f"src/{base}/__init__.py")


def relative_base(path: str, level: int) -> PurePosixPath | None:
    base = PurePosixPath(path).parent
    for _ in range(level - 1):
        if base == PurePosixPath("."):
            return None
        base = base.parent
    return base


def relative_candidates(path: str, level: int, module: str | None) -> tuple[str, ...]:
    base = relative_base(path, level)
    if base is None:
        return ()
    if module is None:
        return (str(base / "__init__.py"),)
    stem = base.joinpath(*module.split("."))
    return (f"{stem}.py", str(stem / "__init__.py"))


@dataclass
class FileSet:
    """Upstream paths mapped to local files, each parsed at most once."""

    mapping: dict[str, Path]
    parsed_files: dict[str, ParsedFile | None] = field(default_factory=dict)

    def has(self, path: str) -> bool:
        return path in self.mapping

    def parsed(self, path: str) -> ParsedFile | None:
        if path not in self.parsed_files:
            self.parsed_files[path] = self.parse(path)
        return self.parsed_files[path]

    def parse(self, path: str) -> ParsedFile | None:
        local = self.mapping.get(path)
        if local is None:
            return None
        try:
            source = decode(local.read_bytes())
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                tree = ast.parse(source, filename=path)
                table = symtable.symtable(source, path, "exec")
        except (SyntaxError, UnicodeDecodeError, ValueError):
            return None
        return ParsedFile(path=path, tree=tree, table=table, bindings=index_bindings(tree))


@dataclass
class Planner:
    """Builds the synthetic modules one target needs, following steps 1 to 4 of section 7."""

    files: FileSet
    allow: tuple[str, ...]
    plans: dict[str, ModulePlan] = field(default_factory=dict)
    memo: dict[tuple[str, str], Resolution] = field(default_factory=dict)
    resolving: set[tuple[str, str]] = field(default_factory=set)
    statements: dict[int, str | None] = field(default_factory=dict)
    generated: int = 0

    def plan(self, path: str) -> ModulePlan:
        if path not in self.plans:
            self.plans[path] = ModulePlan(path=path)
        return self.plans[path]

    def used(self) -> Ranges:
        return {path: sorted(plan.ranges) for path, plan in self.plans.items()}

    def fallback(self, name: str, reason: str) -> Resolution:
        if name in SAFE_BUILTINS:
            return Builtin()
        return Missing(name=name, reason=reason)

    def resolve(self, path: str, name: str, hop: int) -> Resolution:
        key = (path, name)
        if key in self.memo:
            return self.memo[key]
        if key in self.resolving:
            return self.fallback(name, f"{name} depends on itself in {path}")
        self.resolving.add(key)
        try:
            found = self.resolve_fresh(path, name, hop)
        finally:
            self.resolving.discard(key)
        self.memo[key] = found
        return found

    def resolve_fresh(self, path: str, name: str, hop: int) -> Resolution:
        parsed = self.files.parsed(path)
        assert parsed is not None, f"{path} was resolved without being parsed"
        bindings = parsed.bindings.get(name, [])
        direct = [binding.statement for binding in bindings if not binding.nested and not is_import(binding.statement)]
        if direct:
            return self.keep_all(path, name, direct, hop)
        imports = [binding for binding in bindings if is_import(binding.statement)]
        imports.sort(key=lambda binding: binding.nested)
        reason = f"{name} is not defined in {path}"
        for binding in imports:
            found = self.resolve_import(path, binding.statement, name, hop)
            if not isinstance(found, Missing):
                self.plan(path).ranges.add(statement_range(binding.statement))
                return found
            reason = found.reason
        return self.fallback(name, reason)

    def record(self, path: str, name: str, found: Resolution) -> None:
        match found:
            case Stdlib() | Elsewhere() | Missing():
                self.plan(path).injections[name] = found
            case Local() | Builtin():
                pass

    def check(self, path: str, statement: ast.stmt, hop: int) -> str | None:
        """Why a statement cannot run in the synthetic module, or None when it can."""
        key = id(statement)
        if key in self.statements:
            return self.statements[key]
        self.statements[key] = None
        problem = violation(statement)
        if problem is not None:
            reason: str | None = f"refused {problem}"
        else:
            reason = self.check_definition_names(path, statement, hop)
        self.statements[key] = reason
        return reason

    def check_definition_names(self, path: str, statement: ast.stmt, hop: int) -> str | None:
        for name in sorted(definition_names(statement)):
            found = self.resolve(path, name, hop)
            if isinstance(found, Missing):
                return f"needs {name}: {found.reason}"
            self.record(path, name, found)
        return None

    def commit(self, path: str, statement: ast.stmt, table: symtable.SymbolTable | None, hop: int) -> None:
        plan = self.plan(path)
        if id(statement) in plan.kept:
            return
        plan.kept[id(statement)] = statement
        plan.ranges.add(statement_range(statement))
        self.resolve_calls(path, call_names(table, statement), hop)

    def resolve_calls(self, path: str, names: set[str], hop: int) -> None:
        for name in sorted(names):
            self.record(path, name, self.resolve(path, name, hop))

    def keep_all(self, path: str, name: str, statements: list[ast.stmt], hop: int) -> Resolution:
        for statement in statements:
            reason = self.check(path, statement, hop)
            if reason is not None:
                return Missing(name=name, reason=f"{name} in {path}: {reason}")
        parsed = self.files.parsed(path)
        assert parsed is not None
        for statement in statements:
            self.commit(path, statement, table_for(parsed.table, statement), hop)
        return Local()

    def resolve_import(self, path: str, statement: ast.stmt, name: str, hop: int) -> Resolution:
        match statement:
            case ast.Import(names=aliases):
                return self.resolve_plain_import(aliases, name)
            case ast.ImportFrom(module=module, level=level, names=aliases):
                for alias in aliases:
                    if (alias.asname or alias.name) == name:
                        return self.resolve_from_import(path, module, level, alias.name, hop)
        return Missing(name=name, reason=f"{name} is not imported in {path}")

    def resolve_plain_import(self, aliases: list[ast.alias], name: str) -> Resolution:
        for alias in aliases:
            if alias.asname == name:
                module = alias.name
            elif alias.asname is None and alias.name.split(".")[0] == name:
                module = name
            else:
                continue
            if allowed(module, self.allow) and stdlib_available(module, None):
                return Stdlib(module=module, attribute=None)
            return Missing(name=name, reason=f"import {module} is outside stdlib_allow")
        return Missing(name=name, reason=f"{name} is not imported")

    def resolve_from_import(self, path: str, module: str | None, level: int, attribute: str, hop: int) -> Resolution:
        if level == 0 and module is not None:
            if allowed(module, self.allow):
                if stdlib_available(module, attribute):
                    return Stdlib(module=module, attribute=attribute)
                return Missing(name=attribute, reason=f"{module} has no {attribute} in this Python")
            candidates = module_candidates(module)
        else:
            candidates = relative_candidates(path, level, module)
        for candidate in candidates:
            if self.files.has(candidate):
                return self.follow(candidate, attribute, hop + 1)
        source = module or "."
        return Missing(name=attribute, reason=f"{attribute} comes from {source}, which is not in the file mapping")

    def follow(self, path: str, name: str, hop: int) -> Resolution:
        if hop > MAX_HOPS:
            return Missing(name=name, reason=f"{name} lies more than {MAX_HOPS} imports away, in {path}")
        if self.files.parsed(path) is None:
            return Missing(name=name, reason=f"{path} does not parse")
        self.plan(path)
        found = self.resolve(path, name, hop)
        match found:
            case Local():
                return Elsewhere(path=path, name=name)
            case Builtin() | Stdlib() | Elsewhere() | Missing():
                return found

    def placeholder(self, path: str, reason: str) -> str:
        """A generated global holding a sentinel, for a class member that could not be kept."""
        self.generated += 1
        name = f"harness_absent_{self.generated}"
        self.plan(path).injections[name] = Missing(name=name, reason=reason)
        return name


def top_class(parsed: ParsedFile, name: str) -> ast.ClassDef | None:
    found = None
    for statement in parsed.tree.body:
        if isinstance(statement, ast.ClassDef) and statement.name == name:
            found = statement
    return found


def class_members(node: ast.ClassDef) -> dict[str, ast.stmt]:
    members: dict[str, ast.stmt] = {}
    for statement in node.body:
        for name in bound_names(statement):
            members[name] = statement
    return members


@dataclass(frozen=True)
class Member:
    statement: ast.stmt
    owner: ast.ClassDef


def member_index(parsed: ParsedFile, node: ast.ClassDef, seen: set[str]) -> dict[str, Member]:
    """Members of a class and of its bases defined in the same file, the class's own taking precedence."""
    seen.add(node.name)
    index: dict[str, Member] = {}
    for base in reversed(node.bases):
        if isinstance(base, ast.Name) and base.id not in seen:
            parent = top_class(parsed, base.id)
            if parent is not None:
                index.update(member_index(parsed, parent, seen))
    index.update({name: Member(statement=statement, owner=node) for name, statement in class_members(node).items()})
    return index


def member_closure(index: dict[str, Member], start: str) -> list[str]:
    """The target and every member it reaches through attributes of its first parameter, to a fixed point."""
    selected: list[str] = []
    queue = [start]
    while queue:
        name = queue.pop()
        if name in selected or name not in index:
            continue
        selected.append(name)
        queue.extend(sorted(self_attributes(index[name].statement)))
    return selected


def member_table(parsed: ParsedFile, member: Member) -> symtable.SymbolTable | None:
    owner_table = table_for(parsed.table, member.owner)
    if owner_table is None:
        return None
    return table_for(owner_table, member.statement)


def placeholder_assignment(name: str, global_name: str, at: ast.stmt) -> ast.stmt:
    assignment = ast.Assign(targets=[ast.Name(id=name, ctx=ast.Store())], value=ast.Name(id=global_name, ctx=ast.Load()))
    return ast.copy_location(assignment, at)


def plan_method(planner: Planner, parsed: ParsedFile, class_name: str, member_name: str) -> Stopped | None:
    node = top_class(parsed, class_name)
    if node is None:
        return Stopped(outcome="absent", detail=f"{parsed.path} defines no class {class_name}", used=planner.used())
    index = member_index(parsed, node, set())
    if member_name not in index:
        return Stopped(outcome="absent", detail=f"{class_name} has no member {member_name}", used=planner.used())
    body: list[ast.stmt] = []
    plan = planner.plan(parsed.path)
    for name in member_closure(index, member_name):
        member = index[name]
        reason = planner.check(parsed.path, member.statement, 0)
        if reason is not None and name == member_name:
            return Stopped(outcome="unharnessable", detail=f"{class_name}.{name}: {reason}", used=planner.used())
        if reason is not None:
            global_name = planner.placeholder(parsed.path, f"{class_name}.{name}: {reason}")
            body.append(placeholder_assignment(name, global_name, member.statement))
            continue
        if member.statement not in body:
            body.append(member.statement)
            plan.ranges.add(statement_range(member.statement))
            planner.resolve_calls(parsed.path, call_names(member_table(parsed, member), member.statement), 0)
    body.sort(key=lambda statement: (statement.lineno, statement.col_offset))
    plan.ranges.add(class_header_range(node))
    plan.synthetic = ast.copy_location(ast.ClassDef(name=node.name, bases=[], keywords=[], body=body, decorator_list=[], type_params=[]), node)
    return None


def plan_function(planner: Planner, parsed: ParsedFile, name: str) -> Stopped | None:
    statements = [binding.statement for binding in parsed.bindings.get(name, []) if not binding.nested]
    functions = [statement for statement in statements if isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef))]
    if not functions:
        return Stopped(outcome="absent", detail=f"{parsed.path} defines no function {name}", used=planner.used())
    found = planner.resolve(parsed.path, name, 0)
    if isinstance(found, Missing):
        return Stopped(outcome="unharnessable", detail=found.reason, used=planner.used())
    return None


def dependency_order(plans: dict[str, ModulePlan], first: str) -> tuple[ModulePlan, ...]:
    """Each module after the modules it takes names from. A cycle is cut where it closes, and the name taken across
    the cut becomes a sentinel when the child runs."""
    ordered: list[str] = []
    visiting: set[str] = set()

    def visit(path: str) -> None:
        if path in ordered or path in visiting:
            return
        visiting.add(path)
        for injection in plans[path].injections.values():
            if isinstance(injection, Elsewhere) and injection.path in plans:
                visit(injection.path)
        visiting.discard(path)
        ordered.append(path)

    visit(first)
    for path in sorted(plans):
        visit(path)
    return tuple(plans[path] for path in ordered)


def plan_target(files: FileSet, allow: tuple[str, ...], path: str, member: tuple[str, ...]) -> TargetPlan | Stopped:
    planner = Planner(files=files, allow=allow)
    if not files.has(path):
        return Stopped(outcome="absent", detail=f"{path} is not in the file mapping", used={})
    parsed = files.parsed(path)
    if parsed is None:
        return Stopped(outcome="unharnessable", detail=f"{path} does not parse", used={path: []})
    planner.plan(path)
    match member:
        case (class_name, method_name):
            stopped = plan_method(planner, parsed, class_name, method_name)
        case (function_name,):
            stopped = plan_function(planner, parsed, function_name)
        case _:
            return Stopped(outcome="harness_error", detail=f"the target member {'.'.join(member)} is not a function or a method", used={})
    if stopped is not None:
        return stopped
    return TargetPlan(path=path, member=member, modules=dependency_order(planner.plans, path), used=planner.used())


def module_view(module: types.ModuleType) -> types.SimpleNamespace:
    """A module's public values without the modules it imported, so a permitted module is no route to another."""
    public = {name: value for name, value in module.__dict__.items() if not name.startswith("_") and not isinstance(value, types.ModuleType)}
    return types.SimpleNamespace(**public)


def stdlib_value(injection: Stdlib) -> object:
    module = importlib.import_module(injection.module)
    if injection.attribute is None:
        return module_view(module)
    if injection.attribute in module.__dict__:
        value = module.__dict__[injection.attribute]
    else:
        value = importlib.import_module(f"{injection.module}.{injection.attribute}")
    if isinstance(value, types.ModuleType):
        return module_view(value)
    return value


def materialize(injection: Injection, namespaces: dict[str, dict[str, object]]) -> object:
    match injection:
        case Stdlib():
            return stdlib_value(injection)
        case Elsewhere(path=path, name=name):
            source = namespaces.get(path)
            if source is None or name not in source:
                return sentinel(name)
            return source[name]
        case Missing(name=name):
            return sentinel(name)


def load_modules(plan: TargetPlan) -> dict[str, dict[str, object]]:
    namespaces: dict[str, dict[str, object]] = {}
    for module in plan.modules:
        namespace: dict[str, object] = {"__builtins__": SAFE_BUILTINS, "__name__": f"harness.{module.path}"}
        for name, injection in module.injections.items():
            namespace[name] = materialize(injection, namespaces)
        exec(module.code(), namespace)
        namespaces[module.path] = namespace
    return namespaces


def from_json(value: object) -> object:
    """A JSON literal as an argument, with {"$ns": {...}} becoming an object with those attributes."""
    match value:
        case {"$ns": dict() as attributes} if len(value) == 1:
            return types.SimpleNamespace(**{key: from_json(item) for key, item in attributes.items()})
        case dict():
            return {key: from_json(item) for key, item in value.items()}
        case list():
            return [from_json(item) for item in value]
    return value


def ordering(value: object) -> str:
    return json.dumps(value, sort_keys=True)


def canonical(value: object, depth: int) -> object:
    """What `read` gave, as canonical JSON. Values JSON cannot hold are tagged with a `$` key."""
    if type(value) is Sentinel:
        touch(value)
    if depth > JSON_DEPTH:
        return {"$type": "too deep"}
    match value:
        case None | bool() | str():
            return value
        case int():
            return value
        case float():
            if math.isfinite(value):
                return value
            return {"$float": repr(value)}
        case list() | tuple():
            return [canonical(item, depth + 1) for item in value]
        case dict():
            return canonical_dict(value, depth)
        case set() | frozenset():
            return {"$set": sorted((canonical(item, depth + 1) for item in value), key=ordering)}
        case bytes():
            return {"$bytes": value.hex()}
        case types.SimpleNamespace():
            return {"$ns": canonical_dict(value.__dict__, depth)}
    return {"$type": type(value).__name__}


def canonical_dict(value: dict[object, object], depth: int) -> object:
    if all(isinstance(key, str) for key in value):
        return {str(key): canonical(item, depth + 1) for key, item in value.items()}
    pairs = [[canonical(key, depth + 1), canonical(item, depth + 1)] for key, item in value.items()]
    return {"$dict": sorted(pairs, key=ordering)}


def target_callable(plan: TargetPlan, namespaces: dict[str, dict[str, object]], self_attrs: dict[str, object]) -> Callable[..., object]:
    namespace = namespaces[plan.path]
    match plan.member:
        case (class_name, method_name):
            owner = namespace[class_name]
            assert isinstance(owner, type)
            instance = object.__new__(owner)
            instance.__dict__.update({name: from_json(value) for name, value in self_attrs.items()})
            descriptor = owner.__dict__[method_name]
            bound = descriptor.__get__(instance, owner)
            assert callable(bound)
            return bound
        case (function_name,):
            function = namespace[function_name]
            assert callable(function)
            return function
    raise AssertionError(f"unexpected member {plan.member}")


def traced_call(function: Callable[..., object], arguments: list[object], filename: str) -> tuple[object, BaseException | None, tuple[int, ...]]:
    executed: set[int] = set()

    def local(frame: types.FrameType, event: str, argument: object) -> object:
        if event == "line":
            executed.add(frame.f_lineno)
        return local

    def tracer(frame: types.FrameType, event: str, argument: object) -> object:
        if frame.f_code.co_filename == filename:
            return local
        return None

    result: object = None
    error: BaseException | None = None
    sys.settrace(tracer)
    try:
        result = function(*arguments)
    except BaseException as raised:
        error = raised
    finally:
        sys.settrace(None)
    return result, error, tuple(sorted(executed))


def evaluate_read(read: str, compiled: types.CodeType | None, result: object, arguments: list[object]) -> object:
    if compiled is None:
        return result
    return eval(compiled, {"__builtins__": SAFE_BUILTINS, "args": arguments})


def compile_read(read: str) -> types.CodeType | None | str:
    """The `read` expression compiled, None for "return", or the policy violation that refuses it."""
    if read == "return":
        return None
    try:
        tree = ast.parse(read, mode="eval")
    except SyntaxError:
        return "read is not an expression"
    problem = violation(tree)
    if problem is not None:
        return f"read: {problem}"
    return compile(tree, "<read>", "eval", dont_inherit=True)


def execute(plan: TargetPlan, probe: Probe, compiled: types.CodeType | None) -> dict[str, object]:
    """The work of the forked child: load the synthetic modules, call the target under the trace, apply `read`."""
    TOUCHED.clear()
    try:
        namespaces = load_modules(plan)
        function = target_callable(plan, namespaces, probe.self_attrs)
    except BaseException as error:
        return outcome_payload("unharnessable", None, None, (), f"the synthetic module failed to load: {type(error).__name__}")
    arguments = [from_json(argument) for argument in probe.args]
    result, error, lines = traced_call(function, arguments, synthetic_filename(plan.path))
    if TOUCHED:
        return outcome_payload("unharnessable", None, None, lines, f"touched {TOUCHED[0]}")
    if error is not None:
        return outcome_payload("raised", None, type(error).__name__, lines, None)
    try:
        value = canonical(evaluate_read(probe.read, compiled, result, arguments), 0)
    except BaseException as failure:
        if TOUCHED:
            return outcome_payload("unharnessable", None, None, lines, f"touched {TOUCHED[0]}")
        return outcome_payload("raised", None, type(failure).__name__, lines, "read failed")
    return outcome_payload("value", value, None, lines, None)


def outcome_payload(outcome: Outcome, value: object, exception: str | None, lines: tuple[int, ...], detail: str | None) -> dict[str, object]:
    return {"outcome": outcome, "value": value, "exception": exception, "lines": list(lines), "detail": detail}


def silence_output() -> None:
    quiet = os.open(os.devnull, os.O_WRONLY)
    os.dup2(quiet, 1)
    os.dup2(quiet, 2)
    sys.stdout = io.StringIO()
    sys.stderr = io.StringIO()


def child(work: Callable[[], dict[str, object]], writer: int) -> NoReturn:
    try:
        silence_output()
        payload = work()
        data = json.dumps(payload, allow_nan=False).encode()
    except BaseException as error:
        data = json.dumps(outcome_payload("harness_error", None, None, (), f"the child failed: {type(error).__name__}")).encode()
    view = memoryview(data)
    while view:
        written = os.write(writer, view)
        view = view[written:]
    os.close(writer)
    os._exit(0)


def collect(reader: int, seconds: float) -> tuple[bytes, bool]:
    """What the child wrote, and whether it finished before the deadline."""
    deadline = time.monotonic() + seconds
    chunks: list[bytes] = []
    size = 0
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return b"".join(chunks), False
        ready, _, _ = select.select([reader], [], [], remaining)
        if not ready:
            continue
        chunk = os.read(reader, 65536)
        if not chunk:
            return b"".join(chunks), True
        size += len(chunk)
        if size > OUTPUT_LIMIT:
            return b"", True
        chunks.append(chunk)


def isolated(work: Callable[[], dict[str, object]], seconds: float) -> dict[str, object]:
    """Runs one probe's work in a forked child, killed when it passes the time limit."""
    sys.stdout.flush()
    sys.stderr.flush()
    reader, writer = os.pipe()
    pid = os.fork()
    if pid == 0:
        os.close(reader)
        child(work, writer)
    os.close(writer)
    data, finished = collect(reader, seconds)
    os.close(reader)
    if not finished:
        os.kill(pid, signal.SIGKILL)
    os.waitpid(pid, 0)
    if not finished:
        return outcome_payload("timeout", None, None, (), f"the probe ran past {seconds:g} seconds")
    if not data:
        return outcome_payload("harness_error", None, None, (), "the child returned nothing")
    payload = json.loads(data)
    assert isinstance(payload, dict)
    return payload


def parse_probe(raw: object) -> Probe:
    if not isinstance(raw, dict):
        raise UsageError("each probe must be an object")
    target = str(raw["target"])
    path, separator, qualified = target.partition("::")
    if not separator or not qualified:
        raise UsageError(f"the target {target} has no ::member")
    attributes = raw.get("self_attrs") or {}
    args = raw.get("args") or []
    if not isinstance(attributes, dict) or not isinstance(args, list):
        raise UsageError(f"probe {raw.get('id')} has malformed args or self_attrs")
    for name in attributes:
        if not isinstance(name, str) or not name.isidentifier() or name.startswith("__"):
            raise UsageError(f"probe {raw.get('id')} sets the attribute {name!r}, which is refused")
    return Probe(
        id=str(raw["id"]),
        path=path,
        member=tuple(qualified.split(".")),
        args=tuple(args),
        self_attrs=dict(attributes),
        read=str(raw.get("read", "return")),
    )


def result_from(probe: Probe, payload: dict[str, object], used: Ranges) -> Result:
    outcome = payload["outcome"]
    assert outcome in ("value", "raised", "absent", "unharnessable", "harness_error", "timeout")
    lines = payload.get("lines") or []
    assert isinstance(lines, list)
    return Result(
        probe_id=probe.id,
        outcome=outcome,
        value=payload.get("value"),
        exception=optional_text(payload.get("exception")),
        lines=tuple(int(line) for line in lines),
        used=used,
        detail=optional_text(payload.get("detail")),
    )


def optional_text(value: object) -> str | None:
    if value is None:
        return None
    return str(value)


def observe_probe(probe: Probe, files: FileSet, allow: tuple[str, ...], seconds: float) -> Result:
    try:
        planned = plan_target(files, allow, probe.path, probe.member)
    except RecursionError:
        return Result(probe_id=probe.id, outcome="harness_error", value=None, exception=None, lines=(), used={}, detail="planning recursed too deep")
    if isinstance(planned, Stopped):
        return Result(probe_id=probe.id, outcome=planned.outcome, value=None, exception=None, lines=(), used=planned.used, detail=planned.detail)
    compiled = compile_read(probe.read)
    if isinstance(compiled, str):
        return Result(probe_id=probe.id, outcome="unharnessable", value=None, exception=None, lines=(), used=planned.used, detail=f"refused {compiled}")
    plan = planned
    payload = isolated(lambda: execute(plan, probe, compiled), seconds)
    return result_from(probe, payload, planned.used)


def observe_all(request: dict[str, object], mapping: dict[str, Path], seconds: float) -> list[Result]:
    allow = request.get("stdlib_allow") or []
    probes = request.get("probes") or []
    if not isinstance(allow, list) or not isinstance(probes, list):
        raise UsageError("stdlib_allow and probes must be lists")
    files = FileSet(mapping=mapping)
    return [observe_probe(parse_probe(raw), files, tuple(str(entry) for entry in allow), seconds) for raw in probes]


def parse_mapping(root: Path, pairs: list[str]) -> dict[str, Path]:
    resolved_root = root.resolve()
    mapping: dict[str, Path] = {}
    for pair in pairs:
        upstream, separator, local = pair.partition("=")
        if not separator or not upstream or not local:
            raise UsageError(f"{pair} is not UPSTREAM_PATH=LOCAL_FILE")
        upstream_path = PurePosixPath(upstream)
        if upstream_path.is_absolute() or ".." in upstream_path.parts:
            raise UsageError(f"{upstream} must be a relative upstream path")
        local_path = (resolved_root / local).resolve()
        if not local_path.is_relative_to(resolved_root) or not local_path.is_file():
            raise UsageError(f"{local} is not a file under {root}")
        mapping[str(upstream_path)] = local_path
    return mapping


def report(results: list[Result]) -> str:
    payload = {"harness_sha256": sha256_file(Path(__file__)), "results": [result.to_json() for result in results]}
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)


def main(argv: list[str]) -> int:
    if len(argv) < 3:
        print("usage: python -I evidence_harness.py PROBES_JSON ROOT UPSTREAM_PATH=LOCAL_FILE [...]", file=sys.stderr)
        return 2
    try:
        request = json.loads(Path(argv[1]).read_text())
        if not isinstance(request, dict):
            raise UsageError("PROBES_JSON must hold an object")
        results = observe_all(request, parse_mapping(Path(argv[2]), argv[3:]), PROBE_SECONDS)
    except (UsageError, OSError, json.JSONDecodeError, KeyError) as error:
        print(f"evidence_harness: {error}", file=sys.stderr)
        return 2
    print(report(results))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
