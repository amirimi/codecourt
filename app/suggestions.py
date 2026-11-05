"""Which challenge suits a person, from the tags in their profile.

A profile gives each tag a strength. A tag the person saved counts `CHOSEN_STRENGTH`, whether or not their GitHub also
holds it, and a tag found only in their GitHub snapshot counts `FOUND_STRENGTH`. A challenge's score adds up the
strengths of the tags it carries, so one chosen tag outweighs one found tag and two found tags outweigh one chosen tag.

Matching reorders and never hides. `best_match` answers None when nothing shares a tag, and the caller keeps its own
order.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import Protocol, TypeVar


CHOSEN_STRENGTH = 1.5
FOUND_STRENGTH = 1.0

Profile = Mapping[str, float]


class RankedItem(Protocol):
    @property
    def tags(self) -> Sequence[str]: ...

    @property
    def featured(self) -> bool: ...

    @property
    def difficulty_tier(self) -> int: ...

    @property
    def sort_order(self) -> int: ...


class TopicalTrack(Protocol):
    @property
    def topics(self) -> Sequence[str]: ...


ItemT = TypeVar("ItemT", bound=RankedItem)
TrackT = TypeVar("TrackT", bound=TopicalTrack)
StandingT = TypeVar("StandingT")


def profile_of(chosen: frozenset[str], found: frozenset[str]) -> Profile:
    return {**dict.fromkeys(found, FOUND_STRENGTH), **dict.fromkeys(chosen, CHOSEN_STRENGTH)}


def score(tags: Iterable[str], profile: Profile) -> float:
    return sum((profile.get(tag, 0.0) for tag in tags), 0.0)


def best_match(items: Sequence[ItemT], profile: Profile) -> ItemT | None:
    """The item scoring highest, then the featured one, the easiest and the earliest, or None when no item shares a tag."""
    matching = [item for item in items if score(item.tags, profile) > 0]
    if not matching:
        return None
    return min(
        matching,
        key=lambda item: (-score(item.tags, profile), not item.featured, item.difficulty_tier, item.sort_order),
    )


def by_shared_topics(standing: list[tuple[TrackT, StandingT]], profile: Profile) -> list[tuple[TrackT, StandingT]]:
    """Tracks sharing more of the profile first, keeping Practice's order between equals."""
    return sorted(standing, key=lambda entry: -score(entry[0].topics, profile))
