"""The case contract: everything a case author outside the app may rely on, at one format version.

The curator loads this file from a CodeCourt checkout by its path, so it imports nothing beyond the standard library. It
builds the app's environment from `REQUIREMENTS` at `PYTHON`, checks a fixture tree with `CHECK_MODULE`, runs each
case's evidence through `EVIDENCE_HARNESS`, and before a delivery runs `DELIVERY_TESTS` and renders the link-preview
cards. A delivery adds the search copy of each journey and case it brings to `SEARCH_COPY`, within its limits. The
loader in `app/practice.py` and the quote check in `app/case_sources.py` take their limits and counting rules from
here. A change that a case written at `CASE_FORMAT` would fail must raise `CASE_FORMAT`.
"""

from __future__ import annotations

import re


CASE_FORMAT = 1
PYTHON = "3.12"
REQUIREMENTS = "requirements.txt"
EVIDENCE_HARNESS = "app/evidence_harness.py"
CHECK_MODULE = "app.check_fixtures"
FIXTURES = "app/fixtures"
JOURNEY_STATS = "docs/journey-stats.sql"
SEARCH_COPY = "app/search_copy.yaml"
DELIVERED_PATHS = ("app/fixtures", "docs/journey-stats.sql", "frontend/public/og", SEARCH_COPY)
DELIVERY_TESTS = (
    "tests/test_check_fixtures.py",
    "tests/test_search_copy.py",
    "tests/test_journey_evidence.py",
    "tests/test_journey_stats.py::test_the_stats_file_keeps_every_journey_in_fixture_order",
    "tests/test_link_preview.py",
    "tests/test_practice.py",
)
DELIVERY_TEST_FILTER = "not served and not head_request"
CARDS_MODULE = "app.link_preview"
FRONTEND = "frontend"
CARDS_RENDERER = "scripts/render-og.mjs"

MAX_SITUATION = 120
MAX_CONTEXT = 400
MAX_CONTEXT_SENTENCES = 3
MAX_LESSON = 200
MAX_SENTENCES = 2
MAX_DIRECTION_LABEL = 40
MAX_DIRECTION_DETAIL = 90
MAX_ECHO = 200
MAX_TAB = 32
MAX_EVENT_TITLE = 60
MAX_EVENT_TEXT = 320
MAX_ASIDE = 240
MAX_QUOTE = 320
MAX_QUOTE_SENTENCES = 2
MAX_SEARCH_TITLE = 60
MAX_SEARCH_DESCRIPTION = 155

INLINE_CODE = re.compile(r"`[^`]*`")
PROSE_SENTENCE_END = re.compile(r"[.?!](?=\s+[A-Z`])")
QUOTE_SENTENCE_END = re.compile(r"[.!?][\"')\]]*(?=\s|$)")
MARKDOWN_LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)")
RST_CODE = re.compile(r"``([^`]+)``")
WHITESPACE = re.compile(r"\s+")


def sentence_count(text: str) -> int:
    """Sentences of prose end at a full stop, question mark or exclamation mark followed by a space and a capital or a
    backtick, outside inline code."""
    return len(PROSE_SENTENCE_END.findall(INLINE_CODE.sub("code", text.strip()))) + 1


def quote_sentences(text: str) -> int:
    """Sentences of a quote end at every full stop, question mark or exclamation mark before a space or the end, after
    any closing quotes or brackets."""
    return len(QUOTE_SENTENCE_END.findall(text))


def plain(text: str) -> str:
    """Text as a reader sees it, with links reduced to their words, code in single backticks, and each run of
    whitespace as one space."""
    return WHITESPACE.sub(" ", RST_CODE.sub(r"`\1`", MARKDOWN_LINK.sub(r"\1", text))).strip()
