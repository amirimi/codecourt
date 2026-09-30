import json

import pytest
from unidiff import PatchSet

from app.patches import EXCERPT_LINES, excerpt, parse_patch
from app.seed import load_fixture
from tests.support.browser import Browser


FIXTURE = load_fixture()


@pytest.mark.parametrize("item", FIXTURE["items"], ids=lambda item: item["slug"])
def test_the_specimen_is_a_valid_opening_of_the_first_hunk(item):
    specimen = excerpt(item["files"])

    parsed = PatchSet.from_string(specimen["patch"])
    shown = [str(line) for line in parsed[0][0]]
    original = [str(line) for line in parse_patch(item["files"][:1])[0][0]]
    assert specimen["path"] == item["files"][0]["path"]
    assert len(parsed) == 1 and len(parsed[0]) == 1
    assert 0 < len(shown) <= EXCERPT_LINES
    assert shown == original[: len(shown)]
    assert specimen["additions"] == parsed[0].added
    assert specimen["deletions"] == parsed[0].removed


def test_home_introduces_the_corpus_and_shows_the_next_change_without_its_outcome_or_motif():
    visitor = Browser()
    try:
        home = visitor.get("/api/home").json()
        corpus = home["corpus"]
        assert corpus["item_count"] == len(FIXTURE["items"])
        assert corpus["repositories"] == list(dict.fromkeys(item["repository"] for item in FIXTURE["items"]))
        assert corpus["clean_count"] == sum(item["classification"] == "clean" for item in FIXTURE["items"])

        specimen = home["specimen"]
        waiting = home["practice"]["waiting"]
        item = next(entry for entry in FIXTURE["items"] if entry["slug"] == waiting["slug"])
        assert specimen["slug"] == waiting["slug"]
        assert specimen["repository"] == item["repository"]
        assert specimen["path"] == item["files"][0]["path"]

        served = json.dumps({"corpus": corpus, "specimen": specimen, "practice": home["practice"]})
        motif = next(entry for entry in FIXTURE["motifs"] if entry["key"] == item["motif_key"])
        assert '"classification"' not in served
        for secret in (item["outcome"], item["explanation"], motif["name"]):
            assert secret not in served
    finally:
        visitor.discard()
