"""Topics: tags from a person's own repositories, weighted by how recent each repository is and how common each topic
is on GitHub.

A tag is GitHub's topic format, lowercase letters, digits and hyphens, at most 50 characters. Each repository pushed
in the last two years yields its tags and its primary language. Each one is lowercased, folded through the alias table
and dropped when it is a stop word. A direct dependency the snapshot recorded counts too, at half a point, when it
names one of GitHub's featured topics, and a repository gives a topic at most one point. The alias table is GitHub's
(`app/fixtures/topic_aliases.json`) with LiCode's own (`app/fixtures/topic_aliases_extra.yaml`) laid over it.

Every point is multiplied by its repository's recency, from 1.0 for a push today to 0.75 at the edge of the window.
A tag's points are then multiplied by its weight, which grows with the number of public repositories carrying it. A
tag counted below `FLOOR` is never suggested, and a tag not counted yet weighs `UNCOUNTED_WEIGHT`. The `CANDIDATE_CAP`
strongest counted tags form the main list, ordered by weighted points, then by the most recent push, then by name. The
rest of a person's tags follow under `more`. Tags that tracks use fill the main list when it has room, and they are
all a person without GitHub sees. Tracks name canonical tags too, so Home ranks them by overlap with what a person
saved.
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import cache
from pathlib import Path
from typing import Literal

import yaml


FIXTURES = Path(__file__).parent / "fixtures"
CANDIDATE_CAP = 30
SAVE_CAP = 100
PRESELECTED = 5
WINDOW = timedelta(days=730)
DEPENDENCY_WEIGHT = 0.5
FLOOR = 1_000
UNCOUNTED_WEIGHT = 0.5
OLDEST_RECENCY = 0.75
TAG = re.compile(r"^[a-z0-9][a-z0-9-]{0,49}$")
NOT_TAG = re.compile(r"[^a-z0-9]+")

TagRefusal = Literal["format", "stop_word"]
TopicGroup = Literal["repositories", "licode", "more", "added"]
CandidateSource = Literal["github", "licode"]
GROUP_ORDER: tuple[TopicGroup, ...] = ("repositories", "licode", "more", "added")


@dataclass(frozen=True)
class TagTable:
    names: Mapping[str, str]
    aliases: Mapping[str, str]
    languages: Mapping[str, str]
    stop_words: frozenset[str]
    stop_prefixes: tuple[str, ...]


@dataclass(frozen=True)
class RepositorySignals:
    language: str | None
    topics: frozenset[str]
    pushed_at: datetime | None
    dependencies: frozenset[str] = frozenset()


@dataclass(frozen=True)
class Refused:
    reason: TagRefusal


@dataclass(frozen=True)
class TagPoints:
    points: Mapping[str, float]
    latest: Mapping[str, datetime]


@dataclass(frozen=True)
class OfferedTopic:
    tag: str
    label: str
    group: TopicGroup


@dataclass(frozen=True)
class Candidates:
    topics: tuple[OfferedTopic, ...]
    preselected: tuple[str, ...]
    source: CandidateSource


def load_tag_table(github: Path, extra: Path) -> TagTable:
    """GitHub's names and aliases with LiCode's aliases laid over them, each LiCode alias pointing at a canonical tag."""
    published = json.loads(github.read_text())
    own = yaml.safe_load(extra.read_text())
    github_aliases: dict[str, str] = published["aliases"]
    aliases = dict(github_aliases)
    for alias, target in own["aliases"].items():
        aliases[alias] = github_aliases.get(target, target)
    return TagTable(
        names=published["names"],
        aliases=aliases,
        languages=own["languages"],
        stop_words=frozenset(own["stop_words"]),
        stop_prefixes=tuple(own["stop_prefixes"]),
    )


@cache
def tag_table() -> TagTable:
    return load_tag_table(FIXTURES / "topic_aliases.json", FIXTURES / "topic_aliases_extra.yaml")


def stopped(table: TagTable, tag: str) -> bool:
    return tag in table.stop_words or any(tag.startswith(prefix) for prefix in table.stop_prefixes)


def fold(table: TagTable, raw: str) -> str | Refused:
    """The canonical tag a raw tag stands for, or why it is no tag: outside the format, or saying nothing about code."""
    tag = raw.strip().lower()
    if not TAG.match(tag):
        return Refused(reason="format")
    tag = table.aliases.get(tag, tag)
    if stopped(table, tag):
        return Refused(reason="stop_word")
    return tag


def canonical(table: TagTable, raw: str) -> str | None:
    folded = fold(table, raw)
    if isinstance(folded, Refused):
        return None
    return folded


def language_tag(table: TagTable, language: str) -> str | None:
    named = table.languages.get(language)
    if named is not None:
        return canonical(table, named)
    return canonical(table, NOT_TAG.sub("-", language.lower()).strip("-"))


def is_canonical(table: TagTable, value: str) -> bool:
    return canonical(table, value) == value


def label(table: TagTable, tag: str) -> str:
    return table.names.get(tag, tag)


def pushed(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def strings(value: object) -> frozenset[str]:
    if not isinstance(value, list):
        return frozenset()
    return frozenset(item for item in value if isinstance(item, str))


def repository_signals(rows: Sequence[Mapping[str, object]]) -> tuple[RepositorySignals, ...]:
    """The language, tags and last push of each snapshot repository, as the GitHub sign-in stored them."""
    signals = []
    for row in rows:
        language = row.get("language")
        if not isinstance(language, str):
            language = None
        signals.append(
            RepositorySignals(
                language=language,
                topics=strings(row.get("topics")),
                pushed_at=pushed(row.get("pushed_at")),
                dependencies=strings(row.get("dependencies")),
            )
        )
    return tuple(signals)


def repository_tags(table: TagTable, repository: RepositorySignals) -> frozenset[str]:
    found = {canonical(table, raw) for raw in repository.topics}
    if repository.language is not None:
        found.add(language_tag(table, repository.language))
    return frozenset(tag for tag in found if tag is not None)


def dependency_topic(table: TagTable, name: str) -> str | None:
    """The featured topic a dependency names, trying shorter prefixes at each hyphen, or None for a utility package."""
    parts = name.split("-")
    for end in range(len(parts), 0, -1):
        tag = canonical(table, "-".join(parts[:end]))
        if tag is not None and tag in table.names:
            return tag
    return None


def repository_scores(table: TagTable, repository: RepositorySignals) -> dict[str, float]:
    """One point for each tag the repository carries, and half a point for each further topic its dependencies name."""
    own = repository_tags(table, repository)
    used = {dependency_topic(table, name) for name in repository.dependencies}
    scores = {tag: 1.0 for tag in own}
    scores.update({tag: DEPENDENCY_WEIGHT for tag in used if tag is not None and tag not in own})
    return scores


def weight(repositories: int) -> float:
    """From 0.5 at the floor to 1.0 at 100,000 repositories and above, on a log scale."""
    assert repositories >= FLOOR, "Only a tag at or above the floor carries a weight."
    return min(0.5 + (math.log10(repositories) - 3) / 4, 1.0)


def recency(pushed_at: datetime, now: datetime) -> float:
    """From 1.0 for a push today to `OLDEST_RECENCY` at the edge of the window. A push dated ahead of now counts in full."""
    age = min(max((now - pushed_at) / WINDOW, 0.0), 1.0)
    return 1.0 - (1.0 - OLDEST_RECENCY) * age


def tag_points(table: TagTable, repositories: Sequence[RepositorySignals], now: datetime) -> TagPoints:
    """Each tag's points from the repositories pushed within the window, aged by recency, with its latest push."""
    points: dict[str, float] = {}
    latest: dict[str, datetime] = {}
    for repository in repositories:
        if repository.pushed_at is None or now - repository.pushed_at > WINDOW:
            continue
        fresh = recency(repository.pushed_at, now)
        for tag, score in repository_scores(table, repository).items():
            points[tag] = points.get(tag, 0.0) + score * fresh
            latest[tag] = max(latest.get(tag, repository.pushed_at), repository.pushed_at)
    return TagPoints(points=points, latest=latest)


def strongest(scores: Mapping[str, float], latest: Mapping[str, datetime]) -> list[str]:
    return sorted(scores, key=lambda tag: (-scores[tag], -latest[tag].timestamp(), tag))


def counting_order(points: TagPoints) -> list[str]:
    """The order in which to count tags, strongest before any popularity, so the likeliest main topics count first."""
    return strongest(points.points, points.latest)


def weighted(points: TagPoints, counts: Mapping[str, int]) -> dict[str, float]:
    """Each suggestible tag's points times its weight. A tag below the floor drops out."""
    scores: dict[str, float] = {}
    for tag, value in points.points.items():
        count = counts.get(tag)
        if count is None:
            scores[tag] = value * UNCOUNTED_WEIGHT
        elif count >= FLOOR:
            scores[tag] = value * weight(count)
    return scores


def licode_tags(track_tags: Sequence[Sequence[str]]) -> list[str]:
    """The tags tracks use, those more tracks use first, then by name."""
    counts: dict[str, int] = {}
    for tags in track_tags:
        for tag in dict.fromkeys(tags):
            counts[tag] = counts.get(tag, 0) + 1
    return sorted(counts, key=lambda tag: (-counts[tag], tag))


def offered(table: TagTable, tag: str, group: TopicGroup) -> OfferedTopic:
    return OfferedTopic(tag=tag, label=label(table, tag), group=group)


def candidates(
    table: TagTable, points: TagPoints, track_tags: Sequence[Sequence[str]], counts: Mapping[str, int]
) -> Candidates:
    """The strongest counted tags up to the cap, the tags tracks use while the main list has room, then the rest."""
    scores = weighted(points, counts)
    ranked = strongest(scores, points.latest)
    main = [tag for tag in ranked if tag in counts][:CANDIDATE_CAP]
    rest = [tag for tag in ranked if tag not in main]
    room = CANDIDATE_CAP - len(main)
    licode = [tag for tag in licode_tags(track_tags) if tag not in scores][:room]
    listed = [offered(table, tag, "repositories") for tag in main]
    listed += [offered(table, tag, "licode") for tag in licode]
    listed += [offered(table, tag, "more") for tag in rest]
    source: CandidateSource = "licode"
    if ranked:
        source = "github"
    return Candidates(topics=tuple(listed), preselected=tuple(main[:PRESELECTED]), source=source)


def keep_chosen(table: TagTable, offer: Candidates, chosen: frozenset[str]) -> tuple[OfferedTopic, ...]:
    """Every candidate, with each saved tag the candidates no longer hold appended under its own group."""
    listed = {entry.tag for entry in offer.topics}
    kept = list(offer.topics) + [offered(table, tag, "added") for tag in sorted(chosen - listed)]
    return tuple(sorted(kept, key=lambda entry: GROUP_ORDER.index(entry.group)))
