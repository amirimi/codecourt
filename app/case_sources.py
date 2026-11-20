"""The verbatim check for every quote a case's Unwind shows.

The app cannot fetch a source when it starts, so each quote is checked against the source's text as the author saved
it in the case's `sources/` folder. Both sides lose markdown link syntax, read reStructuredText's double backticks
as markdown's single ones, and have their whitespace collapsed. A quote therefore matches its source across the
source's line breaks, wherever the source links some of its words, and whichever markup spells its code.
"""

from __future__ import annotations

from typing import Literal

from app.case_contract import MAX_QUOTE, MAX_QUOTE_SENTENCES, plain, quote_sentences


QuoteProblem = Literal["too_long", "too_many_sentences", "not_in_source"]


def quote_problem(quote: str, source: str) -> QuoteProblem | None:
    """Why a quote cannot be shown as its source's words, or None when it can."""
    if len(quote) > MAX_QUOTE:
        return "too_long"
    if quote_sentences(quote) > MAX_QUOTE_SENTENCES:
        return "too_many_sentences"
    if plain(quote) not in plain(source):
        return "not_in_source"
    return None
