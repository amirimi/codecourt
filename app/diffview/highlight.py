from __future__ import annotations

from collections.abc import Sequence
from pathlib import PurePosixPath


PLAIN_LANGUAGE = "text"
LANGUAGE_BY_SUFFIX = {".go": "go", ".py": "python"}

TokenSpan = tuple[str, str]


def language_for_path(path: str) -> str:
    return LANGUAGE_BY_SUFFIX.get(PurePosixPath(path).suffix, PLAIN_LANGUAGE)


def highlight_lines(lines: Sequence[str], language: str) -> list[tuple[TokenSpan, ...]]:
    # Prism applies language tokens in the browser. Keeping one plain span here
    # lets the server add word-level change ranges without owning a second
    # syntax-highlighting implementation.
    return [_plain_spans(line) for line in lines]


def _plain_spans(line: str) -> tuple[TokenSpan, ...]:
    if not line:
        return ()
    return (("", line),)
