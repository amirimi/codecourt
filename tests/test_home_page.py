import json
from uuid import uuid4

import pytest
from unidiff import PatchSet

from app.patches import EXCERPT_LINES, SPECIMEN_LEAD_LINES, excerpt, parse_patch
from app.practice import Case, find_case, journeys
from tests.support.browser import Browser


CASES = [case for journey in journeys() for case in journey.cases]
INTRODUCTION_KEYS = {
    "question",
    "heading",
    "situation",
    "area",
    "background",
    "language",
    "file_count",
    "changed_lines",
    "project",
    "version_context",
    "original_title",
}


def secrets_of(case: Case) -> list[str]:
    """What a case page withholds until a call is kept."""
    return [case.lesson, *(direction.echo for direction in case.directions), *(event.text for event in case.unwind)]


@pytest.mark.parametrize("case", CASES, ids=lambda case: case.key)
def test_the_specimen_opens_just_before_the_first_edit_of_the_first_hunk(case):
    specimen = excerpt(case.files)

    parsed = PatchSet.from_string(specimen["patch"])
    hunk = parsed[0][0]
    shown = [str(line) for line in hunk]
    whole = parse_patch(case.files[:1])[0][0]
    original = [line for line in whole if line.line_type in ("+", "-", " ")]
    first_edit = next(index for index, line in enumerate(original) if line.is_added or line.is_removed)
    start = max(first_edit - SPECIMEN_LEAD_LINES, 0)
    assert specimen["path"] == case.files[0]["path"]
    assert len(parsed) == 1 and len(parsed[0]) == 1
    assert 0 < len(shown) <= EXCERPT_LINES
    assert shown == [str(line) for line in original[start : start + len(shown)]]
    assert hunk.source_start == original[start].source_line_no or original[start].is_added
    assert hunk.target_start == original[start].target_line_no or original[start].is_removed
    assert specimen["additions"] + specimen["deletions"] > 0
    assert specimen["additions"] == parsed[0].added
    assert specimen["deletions"] == parsed[0].removed


def test_home_opens_with_the_featured_journeys_next_case_its_code_and_nothing_about_its_outcome():
    visitor = Browser()
    try:
        home = visitor.get("/api/home").json()
        specimen = home["specimen"]
        upcoming = home["journey"]["progress"]["next"]
        assert specimen["key"] == upcoming["key"]
        assert specimen["url"] == upcoming["url"]
        case = find_case(specimen["key"])
        assert case is not None
        assert specimen["path"] == case.files[0]["path"]
        assert specimen["additions"] + specimen["deletions"] > 0
        assert set(specimen["introduction"]) == INTRODUCTION_KEYS
        assert specimen["introduction"]["heading"] == case.title

        served = json.dumps(specimen)
        for secret in secrets_of(case):
            assert secret not in served
    finally:
        visitor.discard()


def test_home_names_no_practice_item():
    visitor = Browser()
    try:
        home = visitor.get("/api/home").json()
        assert {"practice", "last_carry"}.isdisjoint(home)
        assert visitor.get("/api/items/django-message-header-parser").status_code == 404
    finally:
        visitor.discard()


def test_one_kept_call_ends_the_first_visit_whichever_journey_leads_home():
    learner = Browser()
    learner.sign_in(f"returning-{uuid4().hex[:12]}", keep=False)
    try:
        assert learner.get("/api/home").json()["call_count"] == 0
        learner.call("django-message-header-parser")
        assert learner.get("/api/home").json()["call_count"] == 1
    finally:
        learner.discard()
