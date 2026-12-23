"""Which challenge suits a person, from the tags in their profile.

A profile gives each tag a strength. A tag the person saved counts `CHOSEN_STRENGTH`, whether or not their GitHub also
holds it, and a tag found only in their GitHub snapshot counts `FOUND_STRENGTH`. A challenge's score adds up the
strengths of the tags it carries, so one chosen tag outweighs one found tag and two found tags outweigh one chosen tag.

Matching reorders and never hides, so a challenge sharing no tag keeps its place after those that share one.

A finished journey leads to the unfinished one closest to it. A tag two journeys share counts for one divided by the
number of journeys carrying it, so a rare tag says more than a common one, and the language itself counts for nothing.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from math import fsum
from typing import Protocol, TypeVar


CHOSEN_STRENGTH = 1.5
FOUND_STRENGTH = 1.0

Profile = Mapping[str, float]


class TopicalJourney(Protocol):
    @property
    def topics(self) -> Sequence[str]: ...


class CatalogJourney(TopicalJourney, Protocol):
    @property
    def language(self) -> str: ...


JourneyT = TypeVar("JourneyT", bound=TopicalJourney)
CatalogT = TypeVar("CatalogT", bound=CatalogJourney)
StandingT = TypeVar("StandingT")


def profile_of(chosen: frozenset[str], found: frozenset[str]) -> Profile:
    return {**dict.fromkeys(found, FOUND_STRENGTH), **dict.fromkeys(chosen, CHOSEN_STRENGTH)}


def score(tags: Iterable[str], profile: Profile) -> float:
    return sum((profile.get(tag, 0.0) for tag in tags), 0.0)


def by_shared_topics(standing: list[tuple[JourneyT, StandingT]], profile: Profile) -> list[tuple[JourneyT, StandingT]]:
    """Journeys sharing more of the profile first, keeping Practice's order between equals."""
    return sorted(standing, key=lambda entry: -score(entry[0].topics, profile))


def closeness(finished: CatalogJourney, other: CatalogJourney, carriers: Mapping[str, int]) -> float:
    shared = (set(finished.topics) & set(other.topics)) - {finished.language.lower()}
    return fsum(1 / carriers[tag] for tag in shared)


def closest(
    finished: CatalogT, waiting: Sequence[CatalogT], catalog: Iterable[CatalogT], profile: Profile
) -> CatalogT | None:
    """The waiting journey to follow a finished one: the closest by topic, then by the learner's profile, then one in the
    same language, then the first listed. None once nothing waits."""
    carriers = Counter(tag for journey in catalog for tag in set(journey.topics))
    return min(
        waiting,
        key=lambda other: (-closeness(finished, other, carriers), -score(other.topics, profile), other.language != finished.language),
        default=None,
    )
