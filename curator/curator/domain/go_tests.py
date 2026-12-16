"""The tests a change to a Go test file added or edited. A test is a function or a method named `Test…` that takes one
`*testing.T`. A method runs as a subtest of the function that hands its type to a runner, as grpc-go's `RunSubTests`
and testify's `suite.Run` do, and which function that is only the whole package says, so the test's node keeps the
method's own name."""

from __future__ import annotations

import re

from tree_sitter import Node

from curator.domain.go_syntax import first_line, functions, last_line, parse, text_of, tokens
from curator.domain.proposal import ChangedTest

TEST_NAME = re.compile(r"^Test(?![a-z])")
TEST_PARAMETER = "*testing.T"


def takes_only_a_test(node: Node) -> bool:
    parameters = node.child_by_field_name("parameters")
    if parameters is None or len(parameters.named_children) != 1:
        return False
    kind = parameters.named_children[0].child_by_field_name("type")
    return kind is not None and text_of(kind) == TEST_PARAMETER


def test_functions(source: str | None) -> dict[str, Node]:
    if source is None:
        return {}
    root = parse(source)
    if root is None:
        return {}
    return {name: node for name, node in functions(root).items() if TEST_NAME.match(name.rsplit(".", 1)[-1]) and takes_only_a_test(node)}


def changed_tests(path: str, before: str | None, after: str) -> tuple[ChangedTest, ...]:
    old = test_functions(before)
    added: list[ChangedTest] = []
    changed: list[ChangedTest] = []
    for name, node in test_functions(after).items():
        previous = old.get(name)
        found = ChangedTest(node=f"{path}::{name}", start=first_line(node), end=last_line(node), added=previous is None)
        if previous is None:
            added.append(found)
        elif tokens(previous) != tokens(node):
            changed.append(found)
    return (*added, *changed)
