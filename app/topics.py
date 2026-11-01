"""Topics: the curated vocabulary a learner picks from, and the candidates LiCode offers from a GitHub snapshot.

`app/fixtures/topics.yaml` lists every topic with its label, the GitHub languages and repository topics that suggest
it, and the topics it is close to. Closeness runs both ways, so a topic is close to every topic it lists and to every
topic that lists it. Tracks name their topics, and loading refuses a name the vocabulary lacks.

Candidates fill three tiers up to the cap. Matched topics come first, ranked by how many repositories hit their
signals. Topics close to a match come next, ranked by the sum of their matched neighbours' scores, and closeness
reaches one step only. When nothing matches, the account gets a random batch seeded by its id, so the same account
always sees the same batch. Relevant topics are never padded with random ones.
"""

from __future__ import annotations

import random
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Literal

import yaml


FIXTURES = Path(__file__).parent / "fixtures"
CANDIDATE_CAP = 20
PRESELECTED = 5
KEY = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")

TopicGroup = Literal["matched", "close", "other"]
CandidateSource = Literal["github", "random"]
GROUP_ORDER: tuple[TopicGroup, ...] = ("matched", "close", "other")


class TopicError(RuntimeError):
    pass


@dataclass(frozen=True)
class Topic:
    key: str
    label: str
    languages: frozenset[str]
    repository_topics: frozenset[str]
    related: frozenset[str]


@dataclass(frozen=True)
class Vocabulary:
    topics: tuple[Topic, ...]
    closeness: Mapping[str, frozenset[str]]

    def has(self, key: str) -> bool:
        return key in self.closeness

    def topic(self, key: str) -> Topic:
        found = next((topic for topic in self.topics if topic.key == key), None)
        assert found is not None, f"{key} is a topic in the vocabulary."
        return found

    def neighbours(self, key: str) -> frozenset[str]:
        assert self.has(key), f"{key} is a topic in the vocabulary."
        return self.closeness[key]

    def position(self, key: str) -> int:
        return next(index for index, topic in enumerate(self.topics) if topic.key == key)


@dataclass(frozen=True)
class RepositorySignals:
    language: str | None
    topics: frozenset[str]


@dataclass(frozen=True)
class OfferedTopic:
    topic: Topic
    group: TopicGroup


@dataclass(frozen=True)
class Candidates:
    topics: tuple[OfferedTopic, ...]
    preselected: tuple[str, ...]
    source: CandidateSource


def strings(value: object) -> frozenset[str]:
    if not isinstance(value, list):
        return frozenset()
    return frozenset(item for item in value if isinstance(item, str))


def load_topic(entry: dict) -> Topic:
    key = entry["key"]
    if not isinstance(key, str) or not KEY.match(key):
        raise TopicError(f"{key!r} is not a kebab-case key.")
    label = entry["label"]
    if not isinstance(label, str) or not label.strip():
        raise TopicError(f"{key} has no label.")
    related = strings(entry["related"])
    if key in related:
        raise TopicError(f"{key} lists itself as a close topic.")
    signals = entry["signals"]
    return Topic(
        key=key,
        label=label,
        languages=strings(signals["languages"]),
        repository_topics=strings(signals["topics"]),
        related=related,
    )


def closeness_of(topics: tuple[Topic, ...]) -> dict[str, frozenset[str]]:
    known = {topic.key for topic in topics}
    close: dict[str, set[str]] = {topic.key: set() for topic in topics}
    for topic in topics:
        for other in sorted(topic.related):
            if other not in known:
                raise TopicError(f"{topic.key} is close to {other}, which the vocabulary lacks.")
            close[topic.key].add(other)
            close[other].add(topic.key)
    return {key: frozenset(neighbours) for key, neighbours in close.items()}


def load_vocabulary(path: Path) -> Vocabulary:
    """Every topic in file order, refusing repeated or malformed keys, unknown close topics and a short vocabulary."""
    topics = tuple(load_topic(entry) for entry in yaml.safe_load(path.read_text())["topics"])
    seen: set[str] = set()
    for topic in topics:
        if topic.key in seen:
            raise TopicError(f"{topic.key} is listed twice.")
        seen.add(topic.key)
    if len(topics) < CANDIDATE_CAP:
        raise TopicError(f"The vocabulary needs at least {CANDIDATE_CAP} topics for a random batch, not {len(topics)}.")
    return Vocabulary(topics=topics, closeness=closeness_of(topics))


@cache
def vocabulary() -> Vocabulary:
    return load_vocabulary(FIXTURES / "topics.yaml")


def repository_signals(rows: Sequence[Mapping[str, object]]) -> tuple[RepositorySignals, ...]:
    """The language and topics of each snapshot repository, as the GitHub sign-in stored them."""
    signals = []
    for row in rows:
        language = row.get("language")
        if not isinstance(language, str):
            language = None
        signals.append(RepositorySignals(language=language, topics=strings(row.get("topics"))))
    return tuple(signals)


def hits(topic: Topic, repository: RepositorySignals) -> bool:
    if repository.language is not None and repository.language in topic.languages:
        return True
    return not topic.repository_topics.isdisjoint(repository.topics)


def match_scores(vocabulary: Vocabulary, repositories: Sequence[RepositorySignals]) -> dict[str, int]:
    scores = {}
    for topic in vocabulary.topics:
        score = sum(1 for repository in repositories if hits(topic, repository))
        if score > 0:
            scores[topic.key] = score
    return scores


def ranked(vocabulary: Vocabulary, scores: Mapping[str, int]) -> list[str]:
    return sorted(scores, key=lambda key: (-scores[key], vocabulary.position(key)))


def close_scores(vocabulary: Vocabulary, matched: Mapping[str, int]) -> dict[str, int]:
    scores = {}
    for topic in vocabulary.topics:
        if topic.key in matched:
            continue
        score = sum(matched.get(neighbour, 0) for neighbour in vocabulary.neighbours(topic.key))
        if score > 0:
            scores[topic.key] = score
    return scores


def random_batch(vocabulary: Vocabulary, seed: str) -> tuple[OfferedTopic, ...]:
    chosen = random.Random(seed).sample(vocabulary.topics, CANDIDATE_CAP)
    return tuple(OfferedTopic(topic=topic, group="other") for topic in chosen)


def candidates(vocabulary: Vocabulary, repositories: Sequence[RepositorySignals] | None, seed: str) -> Candidates:
    """At most `CANDIDATE_CAP` topics for one account: its matches, then topics close to them, else a random batch."""
    matched = match_scores(vocabulary, repositories or ())
    if not matched:
        return Candidates(topics=random_batch(vocabulary, seed), preselected=(), source="random")
    first = ranked(vocabulary, matched)
    second = ranked(vocabulary, close_scores(vocabulary, matched))
    offered = [OfferedTopic(topic=vocabulary.topic(key), group="matched") for key in first]
    offered += [OfferedTopic(topic=vocabulary.topic(key), group="close") for key in second]
    return Candidates(topics=tuple(offered[:CANDIDATE_CAP]), preselected=tuple(first[:PRESELECTED]), source="github")


def keep_chosen(vocabulary: Vocabulary, offered: Candidates, chosen: frozenset[str]) -> tuple[OfferedTopic, ...]:
    """Every chosen topic, with candidates filling the list up to the cap, grouped as the candidates group them."""
    assert all(vocabulary.has(key) for key in chosen), "Every chosen topic is in the vocabulary."
    room = max(CANDIDATE_CAP - len(chosen), 0)
    listed = {entry.topic.key for entry in offered.topics}
    kept = []
    for entry in offered.topics:
        if entry.topic.key in chosen:
            kept.append(entry)
        elif room > 0:
            kept.append(entry)
            room -= 1
    extra = sorted(chosen - listed, key=vocabulary.position)
    kept += [OfferedTopic(topic=vocabulary.topic(key), group="other") for key in extra]
    return tuple(sorted(kept, key=lambda entry: GROUP_ORDER.index(entry.group)))
