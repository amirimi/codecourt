"""Topics: tags from a person's own repositories, ranked by how many of their recent repositories carry them.

A tag is GitHub's topic format, lowercase letters, digits and hyphens, at most 50 characters. Each repository pushed
in the last two years yields its tags and its primary language. Each one is lowercased, folded through the alias table
and dropped when it is a stop word. A direct dependency the snapshot recorded counts too, at half a point, when it
names one of GitHub's featured topics, and a repository gives a topic at most one point. The alias table is GitHub's (`app/fixtures/topic_aliases.json`) with LiCode's own
(`app/fixtures/topic_aliases_extra.yaml`) laid over it. A tag scores the number of repositories that carry it, and the
list is ordered by score, then by the most recent push, then by name. Tags that tracks use fill the list when the
repositories leave room, and they are all a person without GitHub sees. Tracks name canonical tags too, so Home ranks
them by overlap with what a person saved.
"""

from __future__ import annotations

import json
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
PRESELECTED = 5
WINDOW = timedelta(days=730)
DEPENDENCY_WEIGHT = 0.5
TAG = re.compile(r"^[a-z0-9][a-z0-9-]{0,49}$")
NOT_TAG = re.compile(r"[^a-z0-9]+")

TopicGroup = Literal["repositories", "licode", "saved"]
CandidateSource = Literal["github", "licode"]
GROUP_ORDER: tuple[TopicGroup, ...] = ("repositories", "licode", "saved")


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


def canonical(table: TagTable, raw: str) -> str | None:
    """The canonical tag a raw tag stands for, or None when it is not a tag or says nothing about the code."""
    tag = raw.strip().lower()
    if not TAG.match(tag):
        return None
    tag = table.aliases.get(tag, tag)
    if stopped(table, tag):
        return None
    return tag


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


def ranked_tags(table: TagTable, repositories: Sequence[RepositorySignals], now: datetime) -> list[str]:
    """Tags of the repositories pushed within the window, by score, then latest push, then name."""
    counts: dict[str, float] = {}
    latest: dict[str, datetime] = {}
    for repository in repositories:
        if repository.pushed_at is None or now - repository.pushed_at > WINDOW:
            continue
        for tag, score in repository_scores(table, repository).items():
            counts[tag] = counts.get(tag, 0.0) + score
            latest[tag] = max(latest.get(tag, repository.pushed_at), repository.pushed_at)
    return sorted(counts, key=lambda tag: (-counts[tag], -latest[tag].timestamp(), tag))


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
    table: TagTable, repositories: Sequence[RepositorySignals] | None, track_tags: Sequence[Sequence[str]], now: datetime
) -> Candidates:
    """At most `CANDIDATE_CAP` tags for one person: theirs first, then the tags tracks use that theirs lack."""
    mine = ranked_tags(table, repositories or (), now)
    listed = [offered(table, tag, "repositories") for tag in mine]
    listed += [offered(table, tag, "licode") for tag in licode_tags(track_tags) if tag not in mine]
    source: CandidateSource = "licode"
    if mine:
        source = "github"
    return Candidates(topics=tuple(listed[:CANDIDATE_CAP]), preselected=tuple(mine[:PRESELECTED]), source=source)


def keep_chosen(table: TagTable, offer: Candidates, chosen: frozenset[str]) -> tuple[OfferedTopic, ...]:
    """Every saved tag, with candidates filling the list to the cap. A saved tag the candidates no longer hold comes
    last, under its own group."""
    room = max(CANDIDATE_CAP - len(chosen), 0)
    listed = {entry.tag for entry in offer.topics}
    kept = []
    for entry in offer.topics:
        if entry.tag in chosen:
            kept.append(entry)
        elif room > 0:
            kept.append(entry)
            room -= 1
    kept += [offered(table, tag, "saved") for tag in sorted(chosen - listed)]
    return tuple(sorted(kept, key=lambda entry: GROUP_ORDER.index(entry.group)))
