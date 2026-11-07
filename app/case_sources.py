"""The verbatim check for every quote a case's Unwind shows.

The app cannot fetch a source when it starts, so each quote is checked against the source's text as the author saved
it in the case's `sources/` folder. Both sides lose markdown link syntax, read reStructuredText's double backticks
as markdown's single ones, and have their whitespace collapsed. A quote therefore matches its source across the
source's line breaks, wherever the source links some of its words, and whichever markup spells its code.
"""

from __future__ import annotations

import re
from typing import Literal


MAX_QUOTE = 320
MAX_SENTENCES = 2
MARKDOWN_LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)")
RST_CODE = re.compile(r"``([^`]+)``")
WHITESPACE = re.compile(r"\s+")
SENTENCE_END = re.compile(r"[.!?][\"')\]]*(?=\s|$)")

QuoteProblem = Literal["too_long", "too_many_sentences", "not_in_source"]


def plain(text: str) -> str:
    """Text as a reader sees it, with links reduced to their words, code in single backticks, and each run of
    whitespace as one space."""
    return WHITESPACE.sub(" ", RST_CODE.sub(r"`\1`", MARKDOWN_LINK.sub(r"\1", text))).strip()


def sentences(text: str) -> int:
    return len(SENTENCE_END.findall(text))


def quote_problem(quote: str, source: str) -> QuoteProblem | None:
    """Why a quote cannot be shown as its source's words, or None when it can."""
    if len(quote) > MAX_QUOTE:
        return "too_long"
    if sentences(quote) > MAX_SENTENCES:
        return "too_many_sentences"
    if plain(quote) not in plain(source):
        return "not_in_source"
    return None
