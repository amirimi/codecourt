"""The rule behind a person's suggestions, on small examples and against the tags LiCode ships."""

from types import SimpleNamespace

import pytest

from app.practice import tracks
from app.seed import load_fixture
from app.suggestions import CHOSEN_STRENGTH, FOUND_STRENGTH, best_match, by_shared_topics, profile_of, score


ITEMS = [SimpleNamespace(**item) for item in load_fixture()["items"]]
DJANGO = "django-message-header-parser"
DJANGO_CACHE = "django-cache-sentinel-header"
KUBERNETES = "kubernetes-bounded-event-workers"
GRPC = "grpc-close-outside-pool-lock"
PROMETHEUS = "prometheus-fresh-label-map"
REQUESTS = "requests-credentials"
CANCEL = "cancel-cleanly"


def item(tags: list[str], featured: bool = False, difficulty_tier: int = 2, sort_order: int = 1) -> SimpleNamespace:
    return SimpleNamespace(tags=tags, featured=featured, difficulty_tier=difficulty_tier, sort_order=sort_order)


def nothing() -> dict[str, float]:
    return profile_of(frozenset(), frozenset())


def chosen(*tags: str) -> dict[str, float]:
    return profile_of(frozenset(tags), frozenset())


def test_a_chosen_tag_outweighs_one_found_tag_and_two_found_tags_outweigh_it():
    assert FOUND_STRENGTH < CHOSEN_STRENGTH < 2 * FOUND_STRENGTH


def test_a_tag_both_chosen_and_found_counts_as_chosen():
    profile = profile_of(frozenset({"go"}), frozenset({"go", "http"}))
    assert profile == {"go": CHOSEN_STRENGTH, "http": FOUND_STRENGTH}


def test_a_score_adds_the_strength_of_each_tag_the_challenge_carries():
    profile = profile_of(frozenset({"go"}), frozenset({"http"}))
    assert score(("go", "http", "rust"), profile) == CHOSEN_STRENGTH + FOUND_STRENGTH
    assert score(("rust",), profile) == 0


def test_no_shared_tag_means_no_match():
    assert best_match([item(["go"])], chosen("rust")) is None
    assert best_match([item(["go"])], nothing()) is None
    assert best_match([], chosen("go")) is None


def test_the_highest_score_wins_over_featured_and_easier_items():
    strong = item(["go", "http"], difficulty_tier=3, sort_order=9)
    weak = item(["go"], featured=True, difficulty_tier=1, sort_order=1)
    assert best_match([weak, strong], chosen("go", "http")) is strong


def test_a_tie_goes_to_the_featured_item_then_the_easiest_then_the_catalog():
    featured = item(["go"], featured=True, difficulty_tier=3, sort_order=9)
    easy = item(["go"], difficulty_tier=1, sort_order=8)
    earlier = item(["go"], difficulty_tier=2, sort_order=1)
    later = item(["go"], difficulty_tier=2, sort_order=2)
    assert best_match([later, earlier, easy, featured], chosen("go")) is featured
    assert best_match([later, earlier, easy], chosen("go")) is easy
    assert best_match([later, earlier], chosen("go")) is earlier


def test_tracks_sharing_more_come_first_and_equals_keep_their_order():
    first = (SimpleNamespace(topics=("python",)), "first")
    second = (SimpleNamespace(topics=("python",)), "second")
    third = (SimpleNamespace(topics=("python", "go")), "third")
    assert by_shared_topics([first, second, third], chosen("python", "go")) == [third, first, second]


@pytest.mark.parametrize(
    ("picked", "found", "change", "track"),
    [
        ((), (), None, REQUESTS),
        (("go",), (), PROMETHEUS, REQUESTS),
        (("python",), ("go",), DJANGO, REQUESTS),
        (("go",), ("python",), PROMETHEUS, REQUESTS),
        (("python",), ("go", "concurrency"), PROMETHEUS, CANCEL),
        ((), ("go", "kubernetes"), KUBERNETES, REQUESTS),
        (("go", "kubernetes"), (), KUBERNETES, REQUESTS),
        (("caching",), (), DJANGO_CACHE, REQUESTS),
        (("asyncio",), (), None, CANCEL),
        (("typescript", "react"), (), None, REQUESTS),
        (("llm", "microservice", "python"), ("go", "http"), DJANGO, REQUESTS),
    ],
)
def test_the_shipped_tags_suggest_what_the_spec_promises(picked, found, change, track):
    profile = profile_of(frozenset(picked), frozenset(found))
    match = best_match(ITEMS, profile)
    if change is None:
        assert match is None
    else:
        assert match is not None and match.slug == change
    standing = [(entry, None) for entry in tracks()]
    assert by_shared_topics(standing, profile)[0][0].key == track


def test_the_owners_changes_run_python_first_then_go_from_easiest():
    profile = profile_of(frozenset({"llm", "microservice", "python"}), frozenset({"go", "http"}))
    remaining = list(ITEMS)
    order = []
    while remaining:
        match = best_match(remaining, profile)
        assert match is not None
        order.append(match.slug)
        remaining.remove(match)
    assert order == [DJANGO, DJANGO_CACHE, PROMETHEUS, GRPC, KUBERNETES]
