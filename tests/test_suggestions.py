"""The rule behind a person's suggestions, on small examples and against the tags CodeCourt ships."""

from types import SimpleNamespace

import pytest

from app.practice import journeys
from app.suggestions import CHOSEN_STRENGTH, FOUND_STRENGTH, by_shared_topics, closest, profile_of, score


CACHE = "what-a-cache-shares"
GO_CONCURRENCY = "what-goroutines-share"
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
        (("go",), (), GO_CONCURRENCY),
        (("python",), ("go",), REQUESTS),
        (("go",), ("python",), GO_CONCURRENCY),
        (("python",), ("go", "concurrency"), CANCEL),
        ((), ("go", "kubernetes"), GO_CONCURRENCY),
        (("go", "kubernetes"), (), GO_CONCURRENCY),
        (("caching",), (), CACHE),
        (("pydantic",), (), "forms-a-caller-can-pass"),
        (("asyncio",), (), CANCEL),
        (("typescript", "react"), (), REQUESTS),
        (("llm", "microservice", "python"), ("go", "http"), REQUESTS),
    ],
)
def test_the_shipped_tags_lead_with_the_journey_the_spec_promises(picked, found, journey):
    profile = profile_of(frozenset(picked), frozenset(found))
    standing = [(entry, None) for entry in journeys()]
    assert by_shared_topics(standing, profile)[0][0].key == journey


def after(finished: str, *also: str, profile: dict[str, float] | None = None) -> str:
    held = {journey.key: journey for journey in journeys()}
    waiting = [journey for key, journey in held.items() if key not in (finished, *also)]
    following = closest(held[finished], waiting, journeys(), profile or {})
    assert following is not None
    return following.key


@pytest.mark.parametrize(
    ("finished", "following"),
    [
        (CANCEL, "what-a-reader-accepts"),
        (GO_CONCURRENCY, "grpc-go-connections"),
        ("grpc-go-connections", GO_CONCURRENCY),
        ("prometheus-metrics", GO_CONCURRENCY),
        ("django-message-header-parser", CACHE),
        (CACHE, "django-message-header-parser"),
        ("uvicorn-server", "uvicorn-server-2"),
    ],
)
def test_a_finished_journey_leads_to_the_one_sharing_its_rarest_topics(finished, following):
    assert after(finished) == following
    assert after(finished, following) != following


def small(language: str, *topics: str) -> SimpleNamespace:
    return SimpleNamespace(language=language, topics=(language.lower(), *topics))


def test_the_profile_then_the_language_then_the_order_decide_between_journeys_equally_close():
    done, go, python, later, liked = small("Python"), small("Go"), small("Python"), small("Python"), small("Go", "grpc")
    catalog = [done, go, python, later, liked]
    assert closest(done, catalog[1:], catalog, chosen("grpc")) is liked
    assert closest(done, catalog[1:], catalog, {}) is python
    assert closest(done, [go, liked], catalog, {}) is go
    assert closest(done, [], catalog, {}) is None
