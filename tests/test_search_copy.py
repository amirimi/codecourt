import re
from copy import deepcopy

import pytest
import yaml

from app.practice import FIXTURES, Journey, journeys
from app.search_copy import SOURCE, PageCopy, SearchCopyError, parse_copy, search_copy, tab_title


CASES = [case for journey in journeys() for case in journey.cases]
CVE = re.compile(r"CVE-\d{4}-\d+")
NUMBERED = re.compile(r"\b(?:PR|issue|pull request) (\d+)")
VERSION = re.compile(r"\b\d+\.\d+(?:\.\d+)?\b")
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
        assert copy.modified(case) >= copy.published


def test_only_homes_title_goes_without_the_site_at_the_end():
    assert tab_title("LiCode: practice") == "LiCode: practice"
    assert tab_title("Journeys") == "Journeys · LiCode"
