"""Reading Go with tree-sitter's Go grammar: a file's functions by name and its methods as `Receiver.Method`, each as
its tokens with comments dropped, so a change to a comment or the layout leaves the function as it was. A file with a
syntax error has no functions, as a Python module that does not parse has none. Vendored code and test data are not
the project's source."""

from __future__ import annotations

from dataclasses import dataclass
from functools import cache

import tree_sitter_go
from tree_sitter import Language, Node, Parser

SUFFIX = ".go"
TEST_SUFFIX = "_test.go"
NOT_SOURCE = frozenset({"vendor", "testdata"})
DECLARATIONS = frozenset({"function_declaration", "method_declaration"})


@cache
def parser() -> Parser:
    return Parser(Language(tree_sitter_go.language()))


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


def first_type_name(node: Node) -> str | None:
    if node.type == "type_identifier":
        return text_of(node)
    for child in node.named_children:
        found = first_type_name(child)
        if found is not None:
            return found
    return None


def member_name(node: Node) -> str | None:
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


def function_trees(source: str) -> dict[str, str]:
    """Each function and method of a file by name, as its tokens without comments."""
    root = parser().parse(source.encode("utf-8")).root_node
    if root.has_error:
        return {}
    found: dict[str, str] = {}
    for node in root.named_children:
        if node.type in DECLARATIONS:
            name = member_name(node)
            if name is not None:
                found[name] = " ".join(tokens(node))
    return found


@dataclass(frozen=True)
class GoReader:
    def is_source(self, path: str) -> bool:
        return path.endswith(SUFFIX) and NOT_SOURCE.isdisjoint(path.split("/")[:-1])

    def is_test_file(self, path: str) -> bool:
        return path.endswith(TEST_SUFFIX)

    def function_trees(self, source: str) -> dict[str, str]:
        return function_trees(source)
