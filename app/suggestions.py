"""Which challenge suits a person, from the tags in their profile.

A profile gives each tag a strength. A tag the person saved counts `CHOSEN_STRENGTH`, whether or not their GitHub also
holds it, and a tag found only in their GitHub snapshot counts `FOUND_STRENGTH`. A challenge's score adds up the
strengths of the tags it carries, so one chosen tag outweighs one found tag and two found tags outweigh one chosen tag.

Matching reorders and never hides, so a challenge sharing no tag keeps its place after those that share one.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import Protocol, TypeVar


CHOSEN_STRENGTH = 1.5
FOUND_STRENGTH = 1.0

Profile = Mapping[str, float]


class TopicalJourney(Protocol):
    @property
    def topics(self) -> Sequence[str]: ...


JourneyT = TypeVar("JourneyT", bound=TopicalJourney)
StandingT = TypeVar("StandingT")


def profile_of(chosen: frozenset[str], found: frozenset[str]) -> Profile:
    return {**dict.fromkeys(found, FOUND_STRENGTH), **dict.fromkeys(chosen, CHOSEN_STRENGTH)}


def score(tags: Iterable[str], profile: Profile) -> float:
    return sum((profile.get(tag, 0.0) for tag in tags), 0.0)


def by_shared_topics(standing: list[tuple[JourneyT, StandingT]], profile: Profile) -> list[tuple[JourneyT, StandingT]]:
    """Journeys sharing more of the profile first, keeping Practice's order between equals."""
    return sorted(standing, key=lambda entry: -score(entry[0].topics, profile))
