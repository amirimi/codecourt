"""A delivery adds one search entry per new journey and case to CodeCourt's search copy, at the end of its section, and
leaves every existing line as it was."""

from __future__ import annotations

from datetime import date

import pytest
import yaml

from curator.domain.search_copy import SearchEntry, SearchLimits, overrun, with_entries

COPY = """pages:
  home:
    title: "CodeCourt"
    description: "Practice."
journeys:
  requests-credentials:
    title: "Where credentials go"
    description: "Review four changes."
cases:
  netrc-lookup:
    title: "Requests: netrc lookup"
    description: "Where netrc credentials go."
    published: 2026-10-09
"""

JOURNEY = SearchEntry(title="Sending a Requests path as written: a review", description="Review a change that sends a leading \"//\" as written.")
CASE = SearchEntry(title="Requests PR 7315: leading slashes sent unchanged", description="Requests stopped collapsing a leading double slash: decide whether to ship it.")
LIMITS = SearchLimits(title=60, description=155)


def test_entries_go_at_the_end_of_their_sections_and_every_existing_line_stays():
    written = with_entries(COPY, {"requests-credentials-3": JOURNEY}, {"requests-7315": CASE}, date(2026, 12, 10))
    document = yaml.safe_load(written)
    assert list(document["journeys"]) == ["requests-credentials", "requests-credentials-3"]
    assert document["journeys"]["requests-credentials-3"] == {"title": JOURNEY.title, "description": JOURNEY.description}
    assert document["cases"]["requests-7315"] == {"title": CASE.title, "description": CASE.description, "published": date(2026, 12, 10)}
    kept = [line for line in written.splitlines() if line in COPY.splitlines()]
    assert kept == COPY.splitlines()


def test_no_entries_leave_the_copy_byte_for_byte():
    assert with_entries(COPY, {}, {}, date(2026, 12, 10)) == COPY


def test_a_key_the_copy_already_holds_is_refused():
    with pytest.raises(AssertionError, match="already holds"):
        with_entries(COPY, {"requests-credentials": JOURNEY}, {}, date(2026, 12, 10))


@pytest.mark.parametrize(
    "entry, found",
    [
        (CASE, None),
        (SearchEntry(title="x" * 61, description="short"), "the title runs 61 characters, past 60"),
        (SearchEntry(title="short", description="y" * 156), "the description runs 156 characters, past 155"),
    ],
)
def test_overrun_names_the_field_past_the_contract_s_limit(entry, found):
    assert overrun(entry, LIMITS) == found


def test_a_unicode_line_break_in_a_drafted_value_reads_back_as_written():
    entry = SearchEntry(title="a\u0085b", description="c\u2028d")
    written = with_entries(COPY, {}, {"odd": entry}, date(2026, 12, 10))
    assert yaml.safe_load(written)["cases"]["odd"]["title"] == "a\u0085b"


def test_an_existing_value_holding_a_unicode_separator_is_kept_byte_for_byte():
    held = COPY.replace('"Practice."', '"Prac\u2028tice."')
    written = with_entries(held, {}, {"requests-7315": CASE}, date(2026, 12, 10))
    assert written.startswith(held.split("cases:")[0])
    assert yaml.safe_load(written)["pages"]["home"]["description"] == yaml.safe_load(held)["pages"]["home"]["description"]
