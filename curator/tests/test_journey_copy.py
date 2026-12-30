"""A new journey speaks only of the cases it holds. The Requests change to decoding a byte-order mark, which once
published under a title about credentials, is the case the check was written for."""

from __future__ import annotations

from pathlib import Path

import pytest

from curator.adapters.package_data import profile_files
from curator.domain.journey_copy import JourneyDraft, Member, PublishedJourney, names_another_subject, problems, questions, topics_for
from curator.domain.profile import Profile, load_profile
from curator.domain.search_copy import SearchLimits
from curator.services.write import members, published_journeys, published_tracks, track_cases

LIMITS = SearchLimits(title=60, description=155)
BOM = "requests-4976-fix-for-response-with-utf-8-bom"
SLASHES = "requests-7315-preserve-leading-slashes-in-request-path-url"
DECODING = JourneyDraft(
    title="Decoding a Requests response",
    destination="Trace how Requests turns response bytes into text when the body starts with a UTF-8 byte-order mark.",
    introduction="The text of a response depends on the encoding Requests picks for its bytes. This change treats a declared UTF-8 body as one that may open with a mark.",
    search_title="Decoding a Requests response: a UTF-8 BOM",
    search_description="Review one Requests change to how response bytes become text, and say what a caller reads.",
)


def held(codecourt_main, profile: Profile, *keys: str) -> tuple[Member, ...]:
    return members(codecourt_main.fixtures(), profile, keys)


def found(draft: JourneyDraft, cases: tuple[Member, ...], published: tuple[PublishedJourney, ...] = ()) -> str:
    return " | ".join(problems(draft, cases, published, LIMITS))


def changed(**fields: str) -> JourneyDraft:
    return DECODING.model_copy(update=fields)


def test_the_byte_order_mark_change_cannot_publish_as_credentials(codecourt_main, requests_profile):
    cases = held(codecourt_main, requests_profile, BOM)
    assert found(DECODING, cases) == ""
    refused = found(changed(title="Where credentials go"), cases)
    assert "credentials" in refused and "which no case in the journey shows" in refused
    topics = topics_for(requests_profile.tracks[0], cases)
    assert "unicode" in topics
    assert {"authentication", "tls"}.isdisjoint(topics)


def test_two_subjects_from_one_repository_support_different_words(codecourt_main, requests_profile):
    slashes = held(codecourt_main, requests_profile, SLASHES)
    assert "which no case in the journey shows" in found(DECODING, slashes)
    assert "unicode" not in topics_for(requests_profile.tracks[0], slashes)


@pytest.mark.parametrize(
    "draft, problem",
    [
        (changed(title="Decoding a Requests response II"), "ends in a number"),
        (changed(title="Fix for response with UTF-8 BOM"), "repeats a pull request's title"),
        (changed(introduction="TODO"), "placeholder"),
        (changed(destination=" "), "placeholder"),
        (changed(search_title="x" * 61), "past 60"),
        (changed(search_description="Review four Requests changes to how bytes become text."), "counts four"),
        (changed(introduction="Requests decodes text. The change was later reverted."), "tells what happened"),
        (changed(introduction="The BOM text test then failed at version 2991 of Requests."), "2991"),
    ],
)
def test_each_exact_rule_is_named(codecourt_main, requests_profile, draft, problem):
    assert problem in found(draft, held(codecourt_main, requests_profile, BOM))


def test_a_sentence_held_back_until_after_the_call_is_refused():
    case = Member(key="a", project="o/r", title="T", topic="text", public="decoding text", hidden="Check the returned text because a decoder default can keep it.")
    draft = changed(title="Decoding text", introduction="Check the returned text because a decoder default can keep it.")
    assert "holds back until after the call" in found(draft, (case,))


def test_words_close_to_a_published_journey_s_are_refused(codecourt_main, requests_profile):
    earlier = PublishedJourney(title=DECODING.title, destination=DECODING.destination.replace("Trace", "Say"), introduction="Another change.")
    published = published_journeys(codecourt_main.fixtures(), published_tracks(codecourt_main.fixtures()))
    cases = held(codecourt_main, requests_profile, BOM)
    assert found(DECODING, cases, published) == ""
    refused = found(DECODING, cases, (*published, earlier))
    assert "belongs to a published journey" in refused and "repeats a published journey's" in refused


def test_every_published_journey_s_title_and_topics_hold_against_its_own_cases(codecourt_main):
    """The titles repaired by hand pass the rule new ones must, so the rule asks nothing a person would not write. A
    journey the owner grouped by concern sits under no profile's key and names a review question, so it is left out."""
    profiles = {profile.key: profile for profile in map(load_profile, profile_files())}
    fixtures = codecourt_main.fixtures()
    checked = 0
    for key in sorted(published_tracks(fixtures)):
        owner = next((p for p in profiles.values() if any(key == t.key or key.startswith(f"{t.key}-") for t in p.tracks)), None)
        cases = tuple(track_cases(fixtures, key) or ())
        if owner is None or not all((fixtures / "cases" / case / "evidence" / "bundle.json").is_file() for case in cases):
            continue
        journey = published_journeys(fixtures, frozenset({key}))[0]
        public = "\n".join(member.public for member in members(fixtures, owner, cases))
        assert not names_another_subject(journey.title, public), key
        checked += 1
    assert checked >= 5


def test_cases_with_no_shared_subject_are_put_to_the_owner(codecourt_main, requests_profile):
    asked = questions(DECODING, held(codecourt_main, requests_profile, BOM, SLASHES))
    assert any("Do they belong in one journey?" in question for question in asked)
    assert not any("one journey" in question for question in questions(DECODING, held(codecourt_main, requests_profile, BOM)))


def test_no_profile_speaks_for_a_journey():
    for file in profile_files():
        assert isinstance(file, Path)
        assert not any(f"{field}:" in file.read_text() for field in ("destination", "introduction"))
