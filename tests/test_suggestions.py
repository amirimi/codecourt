"""The rule behind a person's suggestions, on small examples and against the tags CodeCourt ships."""

from types import SimpleNamespace

import pytest

from app.practice import journeys
from app.suggestions import CHOSEN_STRENGTH, FOUND_STRENGTH, by_shared_topics, profile_of, score


DJANGO_CACHE = "django-cache-sentinel-header"
KUBERNETES = "kubernetes-bounded-event-workers"
REQUESTS = "requests-credentials"
CANCEL = "cancel-cleanly"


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


def test_journeys_sharing_more_come_first_and_equals_keep_their_order():
    first = (SimpleNamespace(topics=("python",)), "first")
    second = (SimpleNamespace(topics=("python",)), "second")
    third = (SimpleNamespace(topics=("python", "go")), "third")
    assert by_shared_topics([first, second, third], chosen("python", "go")) == [third, first, second]


@pytest.mark.parametrize(
    ("picked", "found", "journey"),
    [
        ((), (), REQUESTS),
        (("go",), (), KUBERNETES),
        (("python",), ("go",), REQUESTS),
        (("go",), ("python",), KUBERNETES),
        (("python",), ("go", "concurrency"), CANCEL),
        ((), ("go", "kubernetes"), KUBERNETES),
        (("go", "kubernetes"), (), KUBERNETES),
        (("caching",), (), DJANGO_CACHE),
        (("asyncio",), (), CANCEL),
        (("typescript", "react"), (), REQUESTS),
        (("llm", "microservice", "python"), ("go", "http"), REQUESTS),
    ],
)
def test_the_shipped_tags_lead_with_the_journey_the_spec_promises(picked, found, journey):
    profile = profile_of(frozenset(picked), frozenset(found))
    standing = [(entry, None) for entry in journeys()]
    assert by_shared_topics(standing, profile)[0][0].key == journey
