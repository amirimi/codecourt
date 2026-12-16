"""The reader of each language a profile may name, by the language or by a file's path."""

from __future__ import annotations

from pathlib import PurePosixPath
from typing import assert_never

from curator.domain.go_reader import GoReader
from curator.domain.profile import Language
from curator.domain.python_reader import PythonReader
from curator.domain.source_shape import SourceReader

LANGUAGES: dict[str, Language] = {".py": "python", ".go": "go"}


def reader_for(language: Language) -> SourceReader:
    match language:
        case "python":
            return PythonReader()
        case "go":
            return GoReader()
        case other:
            assert_never(other)


def language_at(path: str) -> Language | None:
    """The language a file is written in, or None when the curator reads no such file."""
    return LANGUAGES.get(PurePosixPath(path).suffix)


def reader_at(path: str) -> SourceReader:
    language = language_at(path)
    assert language is not None, f"{path} is written in no language the curator reads"
    return reader_for(language)
