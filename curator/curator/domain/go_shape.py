"""The shape of Go source. A file's units are its declarations, each without the comment above it. Inside a function,
every pair of braces or parentheses is a block whose header holds both its opening and its closing line, so an excerpt
that shows a line shows balanced brackets around it. A `case` is a block whose header is its label."""

from __future__ import annotations

from tree_sitter import Node

from curator.domain.go_syntax import DECLARATIONS, descendants, first_line, functions, last_line, member_name, parse, text_of
from curator.domain.source_shape import Block, FunctionShape, Member, Ranges, Unit, merged, numbered, owning_unit, span

PAIRS = (("{", "}"), ("(", ")"))
CASES = frozenset({"expression_case", "type_case", "communication_case", "default_case"})
BODY_OWNERS = frozenset({"for_statement", "func_literal", "composite_literal"})
SPECS = frozenset({"const_spec", "var_spec", "type_spec", "type_alias"})
NAMES = frozenset({"identifier", "field_identifier", "type_identifier", "package_identifier"})


def declared_names(node: Node) -> list[str]:
    """The names a const, var or type declaration introduces, in order."""
    found: list[str] = []
    for child in node.named_children:
        if child.type in SPECS:
            found.extend(text_of(name) for name in child.children_by_field_name("name") if name.type in NAMES)
        elif child.type == "var_spec_list":
            found.extend(declared_names(child))
    return found


def label(node: Node) -> str:
    if node.type in DECLARATIONS:
        return member_name(node) or node.type
    if node.type == "package_clause":
        return "package"
    if node.type == "import_declaration":
        return "import"
    names = declared_names(node)
    if len(names) == 1:
        return names[0]
    if names:
        return f"{text_of(node.children[0])} ({names[0]}, ...)"
    return node.type


def declarations(root: Node) -> list[Node]:
    return [node for node in root.named_children if node.type != "comment"]


def units(source: str) -> tuple[Unit, ...]:
    root = parse(source)
    if root is None:
        raise SyntaxError("the Go source does not parse")
    nodes = declarations(root)
    names = numbered([label(node) for node in nodes])
    return tuple(Unit(name=name, kind="statement", owner=None, start=first_line(node), end=last_line(node)) for name, node in zip(names, nodes, strict=True))


def members(source: str) -> tuple[Member, ...] | None:
    if parse(source) is None:
        return None
    lines = source.splitlines(keepends=True)
    return tuple(Member(key=unit.name, start=unit.start, end=unit.end, source="".join(lines[unit.start - 1:unit.end])) for unit in units(source))


def whole_statements(source: str, ranges: Ranges) -> Ranges | None:
    if parse(source) is None:
        return None
    wanted = {line for start, end in ranges for line in range(start, end + 1)}
    return merged([(unit.start, unit.end) for unit in units(source) if wanted.intersection(unit.lines())])


def elision_problem(source: str, kept: frozenset[int]) -> str | None:
    if parse(source) is None:
        return "the upstream blob does not parse"
    for unit in units(source):
        inside = kept.intersection(unit.lines())
        if inside and len(inside) != len(unit.lines()):
            return f"the declaration at line {unit.start} is cut inside, keeping {len(inside)} of its {len(unit.lines())} lines"
    return None


def called(node: Node) -> str | None:
    """The name a call goes by: a function's own, or the last part of a selector."""
    function = node.child_by_field_name("function")
    if function is None:
        return None
    if function.type == "selector_expression":
        function = function.child_by_field_name("field")
    if function is None or function.type not in NAMES:
        return None
    return text_of(function)


def identifiers(source: str, calls_only: bool) -> dict[str, set[str]]:
    found = units(source)
    named: dict[str, set[str]] = {unit.name: set() for unit in found}
    root = parse(source)
    assert root is not None, "a source with units parses"
    for node in descendants(root):
        name = None
        if calls_only and node.type == "call_expression":
            name = called(node)
        elif not calls_only and node.type in NAMES:
            name = text_of(node)
        owner = owning_unit(found, first_line(node))
        if name is not None and owner is not None:
            named[owner].add(name)
    return named


def opening_owner(node: Node) -> Node:
    """The statement whose header a bracketed node's opening line ends: the loop, branch, function or literal it is the
    body of, or the node itself."""
    parent = node.parent
    if parent is None:
        return node
    if parent.type in BODY_OWNERS:
        return parent
    if parent.type == "if_statement" and parent.child_by_field_name("consequence") == node:
        return parent
    return node


def bracketed(node: Node) -> Block | None:
    """The block a node's own braces make, or its parentheses when it has none."""
    for opening, closing in PAIRS:
        opened = next((child for child in node.children if child.type == opening), None)
        closed = next((child for child in reversed(node.children) if child.type == closing), None)
        if opened is None or closed is None:
            continue
        if last_line(closed) == first_line(opened):
            return None
        start = first_line(opening_owner(node))
        return Block(header=span(start, first_line(opened)) | {last_line(closed)}, enclosed=span(start, last_line(closed)))
    return None


def case_block(node: Node) -> Block:
    colon = next(child for child in node.children if child.type == ":")
    return Block(header=span(first_line(node), first_line(colon)), enclosed=span(first_line(node), last_line(node)))


def blocks(body: Node) -> tuple[Block, ...]:
    found: list[Block] = []
    for node in descendants(body):
        if node.type in CASES:
            found.append(case_block(node))
            continue
        block = bracketed(node)
        if block is not None:
            found.append(block)
    return tuple(found)


def function_shape(source: str, unit: Unit) -> FunctionShape | None:
    root = parse(source)
    assert root is not None, "a source with units parses"
    node = next((candidate for candidate in functions(root).values() if first_line(candidate) == unit.start), None)
    if node is None:
        return None
    body = node.child_by_field_name("body")
    if body is None:
        return None
    return FunctionShape(signature=span(first_line(node), first_line(body)) | {last_line(node)}, blocks=blocks(body))
