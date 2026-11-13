"""Placeholders and sentence counting for the prose a writer returns (section 9, "Placeholders").

The writer never types a number, a date or a reference. It writes `{pr:N}`, `{issue:N}`, `{release:TAG}`,
`{date:EID}`, `{interval:E1,E2}` and `{advisory:A1}`, and code renders each from a typed field of the episode in the
style the existing cases use. A placeholder that names anything outside the episode refuses the whole template.
Sentences are counted exactly as `app/practice.py` counts them, so a slot that passes here passes the loader.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Literal, assert_never

from curator.domain.contracts import Episode, Frozen


PLACEHOLDER = re.compile(r"\{([a-z]+):([^{}]*)\}")
INLINE_CODE = re.compile(r"`[^`]*`")
SENTENCE_END = re.compile(r"[.?!](?=\s+[A-Z`])")
SENTENCE_START = re.compile(r"(?:^|[.?!]\s+)$")
MONTHS = (
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
)
UNITS = (
    "zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
    "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen",
)
TENS = ("", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety")

PlaceholderKind = Literal["pr", "issue", "release", "date", "interval", "advisory"]


class PlaceholderContext(Frozen):
    """The typed fields a template may name: the episode's pull requests, issues, releases, labelled events and
    labelled advisories, and the project name releases are rendered with."""

    project: str
    pulls: frozenset[int]
    issues: frozenset[int]
    releases: frozenset[str]
    events: dict[str, datetime]
    advisories: dict[str, str]


class Refused(Frozen):
    problems: tuple[str, ...]


def sentence_count(text: str) -> int:
    """Sentences end at a full stop, question mark or exclamation mark followed by a space and a capital or a backtick,
    outside inline code. The same rule as `app/practice.py`."""
    return len(SENTENCE_END.findall(INLINE_CODE.sub("code", text.strip()))) + 1


def event_labels(episode: Episode) -> dict[str, str]:
    """Each event's label, E1 for the earliest, as templates name them, mapped to its event id."""
    ordered = sorted(episode.events, key=lambda event: (event.at, event.id))
    return {f"E{index}": event.id for index, event in enumerate(ordered, start=1)}


def labelled_events(episode: Episode) -> dict[str, datetime]:
    moments = {event.id: event.at for event in episode.events}
    return {label: moments[event_id] for label, event_id in event_labels(episode).items()}


def number_words(value: int) -> str:
    assert value >= 0, f"a count of days cannot be negative: {value}"
    if value < len(UNITS):
        return UNITS[value]
    if value < 100:
        tens, unit = divmod(value, 10)
        if unit == 0:
            return TENS[tens]
        return f"{TENS[tens]}-{UNITS[unit]}"
    return str(value)


def interval_words(start: datetime, end: datetime) -> str | None:
    days = (end.date() - start.date()).days
    if days < 0:
        return None
    if days == 0:
        return "the same day"
    if days == 1:
        return "one day later"
    return f"{number_words(days)} days later"


def date_words(moment: datetime) -> str:
    return f"{moment.day} {MONTHS[moment.month - 1]} {moment.year}"


def placeholder_kind(name: str) -> PlaceholderKind | None:
    match name:
        case "pr":
            return "pr"
        case "issue":
            return "issue"
        case "release":
            return "release"
        case "date":
            return "date"
        case "interval":
            return "interval"
        case "advisory":
            return "advisory"
        case _:
            return None


def numbered(value: str, known: frozenset[int], noun: str) -> str | None:
    if not value.isdigit() or int(value) not in known:
        return None
    return f"{noun} {int(value)}"


def release_words(tag: str, context: PlaceholderContext) -> str | None:
    if tag not in context.releases:
        return None
    return f"{context.project} {tag.removeprefix('v')}"


def labelled_date(label: str, context: PlaceholderContext) -> str | None:
    moment = context.events.get(label)
    if moment is None:
        return None
    return date_words(moment)


def labelled_interval(value: str, context: PlaceholderContext) -> str | None:
    parts = value.split(",")
    if len(parts) != 2:
        return None
    start = context.events.get(parts[0].strip())
    end = context.events.get(parts[1].strip())
    if start is None or end is None:
        return None
    return interval_words(start, end)


def fill(kind: PlaceholderKind, value: str, context: PlaceholderContext) -> str | None:
    match kind:
        case "pr":
            return numbered(value, context.pulls, "pull request")
        case "issue":
            return numbered(value, context.issues, "issue")
        case "release":
            return release_words(value, context)
        case "date":
            return labelled_date(value, context)
        case "interval":
            return labelled_interval(value, context)
        case "advisory":
            return context.advisories.get(value)
        case _:
            assert_never(kind)


def at_sentence_start(prefix: str) -> bool:
    return SENTENCE_START.search(prefix) is not None


def capitalised(text: str) -> str:
    return text[:1].upper() + text[1:]


def render(template: str, context: PlaceholderContext) -> str | Refused:
    """The template with every placeholder filled, or the problems that refuse it."""
    problems: list[str] = []
    pieces: list[str] = []
    cursor = 0
    for found in PLACEHOLDER.finditer(template):
        pieces.append(template[cursor:found.start()])
        cursor = found.end()
        kind = placeholder_kind(found.group(1))
        filled = None
        if kind is not None:
            filled = fill(kind, found.group(2), context)
        if filled is None:
            problems.append(f"{found.group(0)} names nothing in this episode")
            continue
        if at_sentence_start("".join(pieces)):
            filled = capitalised(filled)
        pieces.append(filled)
    pieces.append(template[cursor:])
    rendered = "".join(pieces)
    if not problems and ("{" in rendered or "}" in rendered):
        problems.append(f"{template!r} holds a brace that is no placeholder")
    if problems:
        return Refused(problems=tuple(problems))
    return rendered
