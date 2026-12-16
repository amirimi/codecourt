"""Probes from a fix's own tests, found by AST with no model (docs/curator.md section 7).

A probe comes from an `assert` whose expression calls a function the fix changed with literal arguments, alone,
negated, or compared with a literal, and from each row of a `pytest.mark.parametrize` table that feeds such an
assert. Rows and asserts the fix added come first, then the file's older ones on the same targets."""

from __future__ import annotations

import ast
import difflib
import itertools
import json
from dataclasses import dataclass

from pydantic import JsonValue


COMPARISONS = (ast.Eq, ast.Is, ast.NotEq, ast.IsNot)


@dataclass(frozen=True)
class ProposedCall:
    target: str
    args: tuple[JsonValue, ...]
    asserted: JsonValue
    start: int
    end: int
    added: bool


@dataclass(frozen=True)
class LiteralValue:
    value: JsonValue


def member_nodes(tree: ast.Module) -> dict[str, ast.AST]:
    """Module functions and class methods by qualified name."""
    members: dict[str, ast.AST] = {}
    for statement in tree.body:
        match statement:
            case ast.FunctionDef(name=name) | ast.AsyncFunctionDef(name=name):
                members[name] = statement
            case ast.ClassDef(name=class_name, body=body):
                for member in body:
                    if isinstance(member, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        members[f"{class_name}.{member.name}"] = member
    return members


def parse(source: str | None) -> ast.Module | None:
    if source is None:
        return None
    try:
        return ast.parse(source)
    except SyntaxError:
        return None


def changed_members(before: str | None, after: str) -> tuple[str, ...]:
    """Functions and methods the change added or whose code differs, by qualified name."""
    after_tree = parse(after)
    if after_tree is None:
        return ()
    before_tree = parse(before)
    old: dict[str, ast.AST] = {}
    if before_tree is not None:
        old = member_nodes(before_tree)
    changed = []
    for name, node in member_nodes(after_tree).items():
        previous = old.get(name)
        if previous is None or ast.dump(previous) != ast.dump(node):
            changed.append(name)
    return tuple(changed)


def added_lines(before: str | None, after: str) -> frozenset[int]:
    """1-based lines of `after` that the change added."""
    old_lines: list[str] = []
    if before is not None:
        old_lines = before.splitlines()
    added: set[int] = set()
    matcher = difflib.SequenceMatcher(a=old_lines, b=after.splitlines(), autojunk=False)
    for tag, _, _, start, end in matcher.get_opcodes():
        if tag in ("replace", "insert"):
            added.update(range(start + 1, end + 1))
    return frozenset(added)


def literal(node: ast.expr, environment: dict[str, JsonValue]) -> LiteralValue | None:
    """A JSON value when the node is a literal, or a name bound by a parametrize row, else None."""
    match node:
        case ast.Constant(value=value) if value is None or isinstance(value, (bool, int, float, str)):
            return LiteralValue(value=value)
        case ast.Name(id=name) if name in environment:
            return LiteralValue(value=environment[name])
        case ast.UnaryOp(op=ast.USub(), operand=ast.Constant(value=int() | float() as number)) if not isinstance(number, bool):
            return LiteralValue(value=-number)
        case ast.Tuple(elts=elements) | ast.List(elts=elements):
            return literal_sequence(elements, environment)
        case ast.Dict(keys=keys, values=values):
            return literal_dict(keys, values, environment)
    return None


def literal_sequence(elements: list[ast.expr], environment: dict[str, JsonValue]) -> LiteralValue | None:
    items: list[JsonValue] = []
    for element in elements:
        found = literal(element, environment)
        if found is None:
            return None
        items.append(found.value)
    return LiteralValue(value=items)


def literal_dict(keys: list[ast.expr | None], values: list[ast.expr], environment: dict[str, JsonValue]) -> LiteralValue | None:
    result: dict[str, JsonValue] = {}
    for key, value in zip(keys, values, strict=True):
        if key is None:
            return None
        found_key = literal(key, environment)
        found_value = literal(value, environment)
        if found_key is None or found_value is None or not isinstance(found_key.value, str):
            return None
        result[found_key.value] = found_value.value
    return LiteralValue(value=result)


def called_name(call: ast.Call) -> str | None:
    match call.func:
        case ast.Name(id=name):
            return name
        case ast.Attribute(attr=name):
            return name
    return None


@dataclass(frozen=True)
class AssertedCall:
    call: ast.Call
    asserted: ast.expr | None
    truth: bool | None
    negated_comparison: bool


def asserted_call(test: ast.expr) -> AssertedCall | None:
    """The call an assert checks, with what it asserts: truth for a bare or negated call, a literal for a comparison."""
    match test:
        case ast.Call():
            return AssertedCall(call=test, asserted=None, truth=True, negated_comparison=False)
        case ast.UnaryOp(op=ast.Not(), operand=ast.Call() as call):
            return AssertedCall(call=call, asserted=None, truth=False, negated_comparison=False)
        case ast.Compare(left=ast.Call() as call, ops=[operator], comparators=[other]) if isinstance(operator, COMPARISONS):
            return AssertedCall(call=call, asserted=other, truth=None, negated_comparison=isinstance(operator, (ast.NotEq, ast.IsNot)))
        case ast.Compare(left=other, ops=[operator], comparators=[ast.Call() as call]) if isinstance(operator, COMPARISONS):
            return AssertedCall(call=call, asserted=other, truth=None, negated_comparison=isinstance(operator, (ast.NotEq, ast.IsNot)))
    return None


def asserted_value(found: AssertedCall, environment: dict[str, JsonValue]) -> LiteralValue | None:
    if found.truth is not None:
        return LiteralValue(value=found.truth)
    assert found.asserted is not None
    value = literal(found.asserted, environment)
    if value is None:
        return None
    if found.negated_comparison:
        return LiteralValue(value={"$not": value.value})
    return value


def call_arguments(call: ast.Call, environment: dict[str, JsonValue]) -> tuple[JsonValue, ...] | None:
    if call.keywords or any(isinstance(argument, ast.Starred) for argument in call.args):
        return None
    found = literal_sequence(call.args, environment)
    if found is None:
        return None
    assert isinstance(found.value, list)
    return tuple(found.value)


@dataclass(frozen=True)
class Row:
    environment: dict[str, JsonValue]
    start: int
    end: int


def is_parametrize(decorator: ast.expr) -> bool:
    return isinstance(decorator, ast.Call) and isinstance(decorator.func, ast.Attribute) and decorator.func.attr == "parametrize"


def parameter_names(node: ast.expr) -> tuple[str, ...] | None:
    match node:
        case ast.Constant(value=str() as names):
            return tuple(name.strip() for name in names.split(",") if name.strip())
        case ast.Tuple(elts=elements) | ast.List(elts=elements):
            names = [element.value for element in elements if isinstance(element, ast.Constant) and isinstance(element.value, str)]
            if len(names) == len(elements):
                return tuple(names)
    return None


def row_values(row: ast.expr, width: int) -> list[ast.expr] | None:
    match row:
        case ast.Call(func=ast.Attribute(attr="param"), args=arguments):
            values = arguments
        case ast.Tuple(elts=elements) | ast.List(elts=elements) if width > 1:
            values = elements
        case _:
            values = [row]
    if len(values) != width:
        return None
    return list(values)


def table_rows(decorator: ast.Call) -> list[Row]:
    if len(decorator.args) < 2:
        return []
    names = parameter_names(decorator.args[0])
    table = decorator.args[1]
    if names is None or not isinstance(table, (ast.Tuple, ast.List)):
        return []
    rows = []
    for row in table.elts:
        values = row_values(row, len(names))
        if values is None:
            continue
        environment: dict[str, JsonValue] = {}
        for name, value in zip(names, values, strict=True):
            found = literal(value, {})
            if found is not None:
                environment[name] = found.value
        end = row.end_lineno
        assert end is not None
        rows.append(Row(environment=environment, start=row.lineno, end=end))
    return rows


def function_rows(function: ast.FunctionDef | ast.AsyncFunctionDef) -> list[Row]:
    """Every combination of the function's parametrize rows, or none when it has no table."""
    tables = [table_rows(decorator) for decorator in function.decorator_list if is_parametrize(decorator) and isinstance(decorator, ast.Call)]
    tables = [table for table in tables if table]
    if not tables:
        return []
    combined = []
    for combination in itertools.product(*tables):
        environment: dict[str, JsonValue] = {}
        for row in combination:
            environment.update(row.environment)
        combined.append(Row(environment=environment, start=min(row.start for row in combination), end=max(row.end for row in combination)))
    return combined


def test_functions(tree: ast.Module) -> list[ast.FunctionDef | ast.AsyncFunctionDef]:
    functions: list[ast.FunctionDef | ast.AsyncFunctionDef] = []
    for statement in tree.body:
        match statement:
            case ast.FunctionDef() | ast.AsyncFunctionDef():
                functions.append(statement)
            case ast.ClassDef(body=body):
                functions.extend(member for member in body if isinstance(member, (ast.FunctionDef, ast.AsyncFunctionDef)))
    return functions


def call_from(found: AssertedCall, target: str, environment: dict[str, JsonValue], start: int, end: int, added: frozenset[int]) -> ProposedCall | None:
    arguments = call_arguments(found.call, environment)
    asserted = asserted_value(found, environment)
    if arguments is None or asserted is None:
        return None
    return ProposedCall(target=target, args=arguments, asserted=asserted.value, start=start, end=end, added=any(line in added for line in range(start, end + 1)))


def uses_parameters(call: ast.Call, environment: dict[str, JsonValue]) -> bool:
    return any(isinstance(node, ast.Name) and node.id in environment for argument in call.args for node in ast.walk(argument))


def function_calls(function: ast.FunctionDef | ast.AsyncFunctionDef, targets: dict[str, str], added: frozenset[int]) -> list[ProposedCall]:
    rows = function_rows(function)
    calls: list[ProposedCall] = []
    for node in ast.walk(function):
        if not isinstance(node, ast.Assert):
            continue
        found = asserted_call(node.test)
        if found is None:
            continue
        name = called_name(found.call)
        if name is None or name not in targets:
            continue
        feeding = [row for row in rows if uses_parameters(found.call, row.environment)]
        end = node.end_lineno
        assert end is not None
        if feeding:
            candidates = [call_from(found, targets[name], row.environment, row.start, row.end, added) for row in feeding]
        else:
            candidates = [call_from(found, targets[name], {}, node.lineno, end, added)]
        calls.extend(candidate for candidate in candidates if candidate is not None)
    return calls


def proposed_calls(test_source: str, targets: dict[str, str], added: frozenset[int], limit: int) -> tuple[ProposedCall, ...]:
    """Calls to changed functions in one test file: the fix's own first, then older ones on the same targets."""
    tree = parse(test_source)
    if tree is None:
        return ()
    calls: list[ProposedCall] = []
    for function in test_functions(tree):
        calls.extend(function_calls(function, targets, added))
    calls.sort(key=lambda call: (call.start, call.end))
    fresh = [call for call in calls if call.added]
    fresh_targets = {call.target for call in fresh}
    older = [call for call in calls if not call.added and (not fresh_targets or call.target in fresh_targets)]
    unique: list[ProposedCall] = []
    seen: set[str] = set()
    for call in [*fresh, *older]:
        key = json.dumps([call.target, list(call.args)], sort_keys=True)
        if key not in seen:
            seen.add(key)
            unique.append(call)
    return tuple(unique[:limit])


@dataclass(frozen=True)
class ChangedTest:
    """One test function a fix added or changed, by pytest node id, with the lines it spans from its decorators."""

    node: str
    start: int
    end: int
    added: bool


def collected_tests(tree: ast.Module) -> dict[str, ast.FunctionDef | ast.AsyncFunctionDef]:
    """pytest's default collection: module functions named `test*`, and `test*` methods of classes whose name starts
    with `test` in either case, because Kombu names its classes `test_*`. A class the project's pytest does not collect
    reads `absent` at every revision."""
    found: dict[str, ast.FunctionDef | ast.AsyncFunctionDef] = {}
    for statement in tree.body:
        match statement:
            case ast.FunctionDef(name=name) | ast.AsyncFunctionDef(name=name) if name.startswith("test"):
                found[name] = statement
            case ast.ClassDef(name=class_name, body=body) if class_name.lower().startswith("test"):
                for member in body:
                    if isinstance(member, (ast.FunctionDef, ast.AsyncFunctionDef)) and member.name.startswith("test"):
                        found[f"{class_name}::{member.name}"] = member
    return found


def span(function: ast.FunctionDef | ast.AsyncFunctionDef) -> tuple[int, int]:
    start = min([function.lineno, *(decorator.lineno for decorator in function.decorator_list)])
    end = function.end_lineno
    assert end is not None
    return start, end


def changed_tests(path: str, before: str | None, after: str) -> tuple[ChangedTest, ...]:
    """The tests one file's change added, in file order, then those whose code it changed."""
    after_tree = parse(after)
    if after_tree is None:
        return ()
    old: dict[str, ast.FunctionDef | ast.AsyncFunctionDef] = {}
    before_tree = parse(before)
    if before_tree is not None:
        old = collected_tests(before_tree)
    added: list[ChangedTest] = []
    changed: list[ChangedTest] = []
    for name, function in sorted(collected_tests(after_tree).items(), key=lambda item: item[1].lineno):
        start, end = span(function)
        previous = old.get(name)
        if previous is None:
            added.append(ChangedTest(node=f"{path}::{name}", start=start, end=end, added=True))
        elif ast.dump(previous) != ast.dump(function):
            changed.append(ChangedTest(node=f"{path}::{name}", start=start, end=end, added=False))
    return (*added, *changed)
