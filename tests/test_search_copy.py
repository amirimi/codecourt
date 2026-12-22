import re
from copy import deepcopy
from datetime import date
from difflib import SequenceMatcher

import pytest
import yaml

from app.practice import FIXTURES, Journey, journeys
from app.search_copy import SOURCE, CaseCopy, PageCopy, SearchCopyError, parse_copy, search_copy, tab_title


CASES = [case for journey in journeys() for case in journey.cases]
CVE = re.compile(r"CVE-\d{4}-\d+")
NUMBERED = re.compile(r"\b(?:PR|issue|pull request) (\d+)")
VERSION = re.compile(r"\b\d+\.\d+(?:\.\d+)?\b")
NUMERAL = re.compile(r"\s[IVX]+$")
OUTCOME = re.compile(r"CVE-|revert|fixed|broke|vulnerab|leak|merged|rejected", re.IGNORECASE)


def document() -> dict:
    return yaml.safe_load(SOURCE.read_text())


def held() -> tuple[Journey, ...]:
    return tuple(journeys())


def case_record(key: str) -> str:
    directory = FIXTURES / "cases" / key
    return "\n".join(
        path.read_text() for path in (directory / "case.yaml", *sorted((directory / "sources").glob("*")))
    )


def facts(text: str) -> set[str]:
    return {*CVE.findall(text), *NUMBERED.findall(text), *VERSION.findall(text)}


@pytest.mark.parametrize("case", CASES, ids=lambda case: case.key)
def test_every_number_in_a_cases_copy_is_in_its_record(case):
    copy = search_copy().cases[case.key].page
    record = case_record(case.key)
    for fact in facts(f"{copy.title} {copy.description}"):
        assert re.search(rf"(?<![\d.]){re.escape(fact)}(?!\d)", record), f"{fact} is not in the record of {case.key}."


@pytest.mark.parametrize("case", CASES, ids=lambda case: case.key)
def test_no_case_title_names_an_outcome(case):
    title = search_copy().cases[case.key].page.title
    assert OUTCOME.search(title) is None
    assert all(direction.echo not in title for direction in case.directions)
    assert all(event.title not in title for event in case.unwind)


def test_a_case_whose_source_is_withheld_does_not_name_it_in_its_title():
    for case in CASES:
        if case.repository.startswith("example/"):
            assert NUMBERED.search(search_copy().cases[case.key].page.title) is None


@pytest.mark.parametrize("kind", ["pages", "journeys", "cases"])
def test_copy_must_cover_every_page(kind):
    written = document()
    written[kind].pop(next(iter(written[kind])))
    with pytest.raises(SearchCopyError, match="No search copy"):
        parse_copy(written, held())


def test_copy_for_a_page_that_does_not_exist_is_refused():
    written = document()
    written["cases"]["no-such-case"] = {"title": "t", "description": "d", "published": "2026-01-01"}
    with pytest.raises(SearchCopyError, match="does not exist"):
        parse_copy(written, held())


@pytest.mark.parametrize("field", ["title", "description"])
def test_two_pages_cannot_share_copy(field):
    written = deepcopy(document())
    written["pages"]["about"][field] = written["pages"]["home"][field]
    with pytest.raises(SearchCopyError, match="share"):
        parse_copy(written, held())


def test_long_copy_is_refused():
    with pytest.raises(SearchCopyError, match="title"):
        PageCopy(title="x" * 61, description="d")
    with pytest.raises(SearchCopyError, match="description"):
        PageCopy(title="t", description="x" * 156)


def test_a_case_was_modified_no_earlier_than_it_was_published():
    for case in CASES:
        copy = search_copy().cases[case.key]
        assert copy.modified >= copy.published


def test_a_tab_names_the_site_exactly_once():
    assert tab_title("CodeCourt · Practice") == "CodeCourt · Practice"
    assert tab_title("About CodeCourt") == "About CodeCourt"
    assert tab_title("Journeys") == "Journeys · CodeCourt"
    assert all(tab_title(page.title).count("CodeCourt") == 1 for page in search_copy().every_page())


def test_a_reviewed_edit_moves_a_case_and_a_new_history_check_does_not():
    page = PageCopy(title="t", description="d")
    assert CaseCopy(page=page, published=date(2026, 1, 2), revised=None).modified == date(2026, 1, 2)
    assert CaseCopy(page=page, published=date(2026, 1, 2), revised=date(2026, 3, 4)).modified == date(2026, 3, 4)
    with pytest.raises(SearchCopyError, match="revised before"):
        CaseCopy(page=page, published=date(2026, 1, 2), revised=date(2026, 1, 1))


def test_no_two_journeys_introduce_themselves_alike():
    """A learner should tell journeys apart by their words. The bound sits above every pair today."""
    for texts in ([journey.destination for journey in journeys()], [journey.introduction for journey in journeys()]):
        for index, text in enumerate(texts):
            for other in texts[index + 1 :]:
                assert SequenceMatcher(None, text, other).ratio() < 0.75, f"{text!r} repeats {other!r}"


def test_no_journey_is_titled_by_a_number():
    assert [journey.title for journey in journeys() if NUMERAL.search(journey.title)] == []
