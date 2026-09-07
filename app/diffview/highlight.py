from __future__ import annotations

from collections.abc import Iterable, Sequence
from pathlib import PurePosixPath

from pygments import lex
from pygments.lexers import get_lexer_by_name
from pygments.token import STANDARD_TYPES, _TokenType


PLAIN_LANGUAGE = "text"
LANGUAGE_BY_SUFFIX = {".go": "go", ".py": "python"}

TokenSpan = tuple[str, str]


def language_for_path(path: str) -> str:
    return LANGUAGE_BY_SUFFIX.get(PurePosixPath(path).suffix, PLAIN_LANGUAGE)


def css_class_for(token_type: _TokenType) -> str:
    while token_type not in STANDARD_TYPES:
        token_type = token_type.parent
    return STANDARD_TYPES[token_type]


def highlight_lines(lines: Sequence[str], language: str) -> list[tuple[TokenSpan, ...]]:
    if language == PLAIN_LANGUAGE:
        return [_plain_spans(line) for line in lines]
    if not lines:
        return []
    lexer = get_lexer_by_name(language, stripnl=False, ensurenl=False)
    return _spans_per_line(lex("\n".join(lines), lexer), len(lines))


def _plain_spans(line: str) -> tuple[TokenSpan, ...]:
    if not line:
        return ()
    return (("", line),)


def _spans_per_line(
    tokens: Iterable[tuple[_TokenType, str]], expected_lines: int
) -> list[tuple[TokenSpan, ...]]:
    rows: list[list[TokenSpan]] = [[]]
    for token_type, value in tokens:
        css_class = css_class_for(token_type)
        for index, part in enumerate(value.split("\n")):
            if index:
                rows.append([])
            if part:
                rows[-1].append((css_class, part))
    assert len(rows) == expected_lines, "the lexer returned a different number of lines"
    return [tuple(row) for row in rows]
