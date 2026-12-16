"""Go syntax trees from tree-sitter's Go grammar, and the few questions every reader of them asks: a node's text, its
tokens without comments, its lines, and the name a declared function goes by."""

from __future__ import annotations

from collections.abc import Iterator
from functools import cache, lru_cache

import tree_sitter_go
from tree_sitter import Language, Node, Parser

DECLARATIONS = frozenset({"function_declaration", "method_declaration"})
NOT_SOURCE = frozenset({"vendor", "testdata"})
KEPT_TREES = 64


@cache
def parser() -> Parser:
    return Parser(Language(tree_sitter_go.language()))


@lru_cache(maxsize=KEPT_TREES)
def parse(source: str) -> Node | None:
    """The root of a source's tree, or None when the source holds a syntax error."""
    root = parser().parse(source.encode("utf-8")).root_node
    if root.has_error:
        return None
    return root


def text_of(node: Node) -> str:
    assert node.text is not None, "a node of a freshly parsed tree holds its text"
    return node.text.decode("utf-8", errors="replace")


def tokens(node: Node) -> list[str]:
    if node.type == "comment":
        return []
    if node.child_count == 0:
        return [text_of(node)]
    found: list[str] = []
    for child in node.children:
        found.extend(tokens(child))
    return found


def descendants(node: Node) -> Iterator[Node]:
    for child in node.children:
        yield child
        yield from descendants(child)


def first_line(node: Node) -> int:
    return node.start_point.row + 1


def last_line(node: Node) -> int:
    """The node's last line. A node that ends at the start of a line ends on the line before it."""
    if node.end_point.column == 0 and node.end_point.row > node.start_point.row:
        return node.end_point.row
    return node.end_point.row + 1


def first_type_name(node: Node) -> str | None:
    if node.type == "type_identifier":
        return text_of(node)
    for child in node.named_children:
        found = first_type_name(child)
        if found is not None:
            return found
    return None


def member_name(node: Node) -> str | None:
    """A function's own name, or `Receiver.Method` with the pointer star and the type parameters dropped."""
    name = node.child_by_field_name("name")
    if name is None:
        return None
    receiver = node.child_by_field_name("receiver")
    if receiver is None:
        return text_of(name)
    owner = first_type_name(receiver)
    if owner is None:
        return None
    return f"{owner}.{text_of(name)}"


def functions(root: Node) -> dict[str, Node]:
    found: dict[str, Node] = {}
    for node in root.named_children:
        if node.type in DECLARATIONS:
            name = member_name(node)
            if name is not None:
                found[name] = node
    return found
