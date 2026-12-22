"""A topic a person types: its canonical tag, or why it is refused, and the known tag a typo most likely meant.

Typed text is trimmed, lowercased and folded through the alias table, exactly as a repository tag is. Text outside
GitHub's topic format, or a stop word, is refused. A tag CodeCourt knows is taken as it is. CodeCourt knows GitHub's featured
topics, the targets of its alias table and every tag it has counted. Any other tag gets the known tag fewest edits
away, at most `SUGGESTION_EDITS`, as a suggestion, the first by name on a tie. The person decides between the two.
Nothing here asks GitHub.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.topics import Refused, TagTable, fold


SUGGESTION_EDITS = 2


@dataclass(frozen=True)
class Resolved:
    tag: str
    suggestion: str | None


def known_tags(table: TagTable, counted: frozenset[str]) -> frozenset[str]:
    return frozenset(table.names) | frozenset(table.aliases.values()) | counted


def edit_distance(first: str, second: str, limit: int) -> int | None:
    """The Levenshtein distance between two strings, or None once it must exceed `limit`."""
    if abs(len(first) - len(second)) > limit:
        return None
    previous = list(range(len(second) + 1))
    for row, letter in enumerate(first, start=1):
        current = [row]
        for column, other in enumerate(second, start=1):
            substitution = previous[column - 1] + int(letter != other)
            current.append(min(previous[column] + 1, current[column - 1] + 1, substitution))
        if min(current) > limit:
            return None
        previous = current
    if previous[-1] > limit:
        return None
    return previous[-1]


def nearest(known: frozenset[str], tag: str) -> str | None:
    best: tuple[int, str] | None = None
    for candidate in known:
        distance = edit_distance(tag, candidate, SUGGESTION_EDITS)
        if distance is not None and (best is None or (distance, candidate) < best):
            best = (distance, candidate)
    if best is None:
        return None
    return best[1]


def resolve(table: TagTable, known: frozenset[str], text: str) -> Resolved | Refused:
    tag = fold(table, text)
    if isinstance(tag, Refused):
        return tag
    if tag in known:
        return Resolved(tag=tag, suggestion=None)
    return Resolved(tag=tag, suggestion=nearest(known, tag))
