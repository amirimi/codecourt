"""What the search and lineage ask of a source file, answered for each language a profile may name."""

from __future__ import annotations

from typing import Protocol, assert_never

from curator.domain.go_reader import GoReader
from curator.domain.profile import Language
from curator.domain.python_reader import PythonReader


class SourceReader(Protocol):
    def is_source(self, path: str) -> bool: ...

    def is_test_file(self, path: str) -> bool: ...

    def function_trees(self, source: str) -> dict[str, str]: ...


def reader_for(language: Language) -> SourceReader:
    match language:
        case "python":
            return PythonReader()
        case "go":
            return GoReader()
        case other:
            assert_never(other)
