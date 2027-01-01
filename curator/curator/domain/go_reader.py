"""Reading Go with tree-sitter's Go grammar: a file's functions by name and its methods as `Receiver.Method`, each as
its tokens with comments dropped, so a change to a comment or the layout leaves the function as it was. A file with a
syntax error has no functions, as a Python module that does not parse has none. Vendored code and test data are not
the project's source. Its shape comes from `go_shape` and its tests from `go_tests`."""

from __future__ import annotations

from dataclasses import dataclass

from curator.domain import go_shape, go_tests
from curator.domain.go_syntax import NOT_SOURCE, functions, parse, tokens
from curator.domain.proposal import ChangedTest, ProposedCall
from curator.domain.source_shape import FunctionShape, Member, Ranges, Unit, blanks_above

SUFFIX = ".go"
TEST_SUFFIX = "_test.go"


@dataclass(frozen=True)
class GoReader:
    @property
    def comment(self) -> str:
        return "//"

    def is_source(self, path: str) -> bool:
        return path.endswith(SUFFIX) and NOT_SOURCE.isdisjoint(path.split("/")[:-1])

    def is_test_file(self, path: str) -> bool:
        return path.endswith(TEST_SUFFIX)

    def function_trees(self, source: str) -> dict[str, str]:
        root = parse(source)
        if root is None:
            return {}
        return {name: " ".join(tokens(node)) for name, node in functions(root).items()}

    def code(self, source: str) -> str | None:
        root = parse(source)
        if root is None:
            return None
        return " ".join(tokens(root))

    def parses(self, source: str) -> bool:
        return parse(source) is not None

    def units(self, source: str) -> tuple[Unit, ...]:
        return go_shape.units(source)

    def members(self, source: str) -> tuple[Member, ...] | None:
        return go_shape.members(source)

    def function_shape(self, source: str, unit: Unit) -> FunctionShape | None:
        return go_shape.function_shape(source, unit)

    def whole_statements(self, source: str, ranges: Ranges) -> Ranges | None:
        return go_shape.whole_statements(source, ranges)

    def spacing(self, lines: list[str], start: int, floor: int) -> Ranges:
        """The blank lines above the declaration's own comment, which is no part of the unit."""
        line = start
        while line - 1 > floor and lines[line - 2].startswith("//"):
            line -= 1
        return blanks_above(lines, line, floor)

    def elision_problem(self, source: str, kept: frozenset[int]) -> str | None:
        return go_shape.elision_problem(source, kept)

    def identifiers(self, source: str, calls_only: bool) -> dict[str, set[str]]:
        return go_shape.identifiers(source, calls_only)

    def test_calls(self, test_source: str, name: str, added: frozenset[int], limit: int) -> tuple[ProposedCall, ...]:
        """None, because the harness runs no Go. Every Go row comes from a test the change added or edited."""
        return ()

    def changed_tests(self, path: str, before: str | None, after: str) -> tuple[ChangedTest, ...]:
        return go_tests.changed_tests(path, before, after)
