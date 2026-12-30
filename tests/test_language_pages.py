from dataclasses import replace

import httpx
import pytest

from app.addresses import LanguagePage, indexable_pages
from app.case_payloads import language_payload
from app.language_pages import LANGUAGE_KEYS, LanguagePageError, grouped, journeys_in, language_pages, page_for, parse_languages
from app.practice import journeys
from app.search_pages import indexable_head, search_page
from tests.support.browser import BASE_URL
from tests.support.tags import plain, read


ORIGIN = "https://codecourt.example.test"


def cases_of(held) -> list[str]:
    return [f"/cases/{case.key}" for journey in held for case in journey.cases]


@pytest.mark.parametrize("key", LANGUAGE_KEYS)
def test_a_language_page_lists_each_case_in_its_language_once_under_a_theme(key):
    listed = [case["url"] for group in language_payload(key)["groups"] for journey in group["journeys"] for case in journey["cases"]]
    assert sorted(listed) == sorted(cases_of(journeys_in(language_pages()[key])))


def test_every_language_has_a_page():
    assert all(page_for(journey.language) is not None for journey in journeys())
    assert page_for("COBOL") is None


@pytest.mark.parametrize("key", LANGUAGE_KEYS)
def test_a_new_journey_joins_its_theme_or_the_closing_group(key):
    page = language_pages()[key]
    held = journeys_in(page)
    themed = replace(held[0], key="themed", topics=(next(iter(page.themes[-1].topics)),))
    unthemed = replace(held[0], key="unthemed", topics=("no-such-topic",))
    groups = {group.heading: [journey.key for journey in group.journeys] for group in grouped(page, (*held, themed, unthemed))}
    assert groups[page.themes[-1].heading][-1] == "themed"
    assert groups[page.others][-1] == "unthemed"


def test_a_theme_without_a_journey_is_left_out():
    assert grouped(language_pages()["go-code-review"], ()) == ()


@pytest.mark.parametrize("key", LANGUAGE_KEYS)
def test_the_server_and_the_app_say_the_same_words(key):
    payload = language_payload(key)
    document = read(search_page(f"/{key}").visible)
    shown = [payload["heading"]]
    for section in payload["sections"]:
        shown += [section["heading"] or "", *(segment["text"] for block in section["blocks"] for segment in block["segments"])]
    for group in payload["groups"]:
        shown += [group["heading"], group["text"] or ""]
        for journey in group["journeys"]:
            shown += [journey["title"], journey["destination"], *(case["title"] for case in journey["cases"])]
    for text in shown:
        assert plain(text) in document.visible_text


@pytest.mark.parametrize("key", LANGUAGE_KEYS)
def test_a_language_page_describes_a_collection_and_its_place(key):
    page = indexable_pages()[f"/{key}"]
    assert isinstance(page, LanguagePage)
    collection, trail = read(f"<html><head>{indexable_head(page, ORIGIN)}</head></html>").json_ld
    assert (collection["@type"], collection["url"]) == ("CollectionPage", f"{ORIGIN}/{key}")
    assert [item["item"] for item in trail["itemListElement"]] == [f"{ORIGIN}/journeys", f"{ORIGIN}/{key}"]


def test_a_missing_or_unknown_language_page_is_refused():
    with pytest.raises(LanguagePageError, match="does not match"):
        parse_languages({})


def test_the_api_serves_a_language_page_and_refuses_another():
    assert httpx.get(f"{BASE_URL}/api/languages/go-code-review", timeout=10).json() == language_payload("go-code-review")
    assert httpx.get(f"{BASE_URL}/api/languages/cobol-code-review", timeout=10).status_code == 422
