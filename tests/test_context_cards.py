"""A practice case's context is code from the reviewed commit, never a written summary."""

import copy

import pytest

from app.seed import load_fixture, validate_context_cards, with_excerpts
from tests.support.browser import Browser


FIXTURE = load_fixture()
ITEMS = FIXTURE["items"]


def item_named(slug: str) -> dict:
    return copy.deepcopy(next(item for item in ITEMS if item["slug"] == slug))


def written(slug: str) -> dict:
    """The item as items.yaml holds it, before its excerpts are read."""
    item = item_named(slug)
    for card in item["context_cards"]:
        del card["source"]
    return item


def test_a_card_written_as_prose_is_refused():
    item = written("prometheus-fresh-label-map")
    item["context_cards"][0]["content"] = "Every request calls labels."
    with pytest.raises(RuntimeError, match="not a code excerpt"):
        with_excerpts(item)


def test_a_card_whose_excerpt_is_missing_is_refused():
    item = written("prometheus-fresh-label-map")
    item["context_cards"][0]["file"] = "missing.go"
    with pytest.raises(RuntimeError, match="does not exist"):
        with_excerpts(item)


@pytest.mark.parametrize("count", [0, 4])
def test_an_item_shows_one_to_three_code_views(count):
    item = item_named("kubernetes-bounded-event-workers")
    template = item["context_cards"][0]
    item["context_cards"] = [{**template, "key": f"view-{index}"} for index in range(count)]
    with pytest.raises(RuntimeError, match="one to 3"):
        validate_context_cards(item)


def test_a_card_must_link_to_exactly_the_lines_it_shows():
    item = item_named("prometheus-fresh-label-map")
    item["context_cards"][0]["from_line"] += 1
    with pytest.raises(RuntimeError, match="exactly the lines"):
        validate_context_cards(item)


@pytest.mark.parametrize("item", ITEMS, ids=[item["slug"] for item in ITEMS])
def test_every_context_tab_serves_code_with_its_lines(item):
    visitor = Browser()
    try:
        for card in item["context_cards"]:
            served = visitor.get(f"/api/items/{item['slug']}/context/{card['key']}").json()
            assert set(served) == {"key", "label", "path", "language", "from_line", "lines_url", "source"}
            assert served["source"] == card["source"]
            assert served["lines_url"].startswith("https://github.com/")
    finally:
        visitor.discard()
