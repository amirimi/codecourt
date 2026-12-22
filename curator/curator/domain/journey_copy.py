"""What a new journey says about itself, and the check its words pass before a delivery may carry them.

A journey's words come from its own cases. A profile only groups cases, so nothing it says about a repository reaches a
page. The check reads the cases as a visitor meets them before a call, and compares the words with that text, with
what the cases hold back, and with the journeys already published. `problems` names what must change before delivery.
`questions` names what only a person can judge, and goes to the pull request for the owner."""

from __future__ import annotations

import difflib
import re
from collections.abc import Iterable
from dataclasses import dataclass

from curator.domain.contracts import Frozen
from curator.domain.profile import TrackProfile
from curator.domain.search_copy import SearchEntry, SearchLimits, overrun

STEM = 5
SHARED_RUN = 6
NEAR = 0.75
WORD = re.compile(r"[a-z0-9]+")
ENDING = re.compile(r"(?<=[a-z0-9]{4})(?:ing|ed|es|s)$")
NUMBER = re.compile(r"\d+")
NUMERAL = re.compile(r"\s(?:[IVX]+|\d+)$")
PLACEHOLDER = re.compile(r"\b(?:todo|tbd|lorem|ipsum|placeholder|untitled|journey title)\b|\{\{|<[a-z_ ]+>|\.\.\.", re.IGNORECASE)
OUTCOME = re.compile(r"\b(?:revert(?:s|ed)?|fixed|broke|broken|vulnerab\w*|leak(?:s|ed)?|merged|rejected|superseded|cve)\b", re.IGNORECASE)
COUNT = re.compile(r"\b(one|two|three|four|five|six|seven|eight|\d+)\b(?:\s+[\w./-]+){0,3}?\s+(?:changes?|cases?|exercises?|pull requests?)\b", re.IGNORECASE)
COUNTS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8}
COMMON = frozenset(
    "a an and are as at be before by change changes code decide does each ends for from gets goes happens how in into is it "
    "its keeps makes of on one or project reaches request requests review reviewing say sends that the their then this to two what when where whether which who with".split()
)


class JourneyDraft(Frozen):
    title: str
    destination: str
    introduction: str
    search_title: str
    search_description: str

    @property
    def search(self) -> SearchEntry:
        return SearchEntry(title=self.search_title, description=self.search_description)

    def lines(self) -> tuple[str, ...]:
        return (self.title, self.destination, self.introduction, self.search_title, self.search_description)


@dataclass(frozen=True)
class Member:
    """One case of a new journey: what a visitor reads before a call, and what the case holds back until after it."""

    key: str
    project: str
    title: str
    topic: str
    public: str
    hidden: str


@dataclass(frozen=True)
class PublishedJourney:
    title: str
    destination: str
    introduction: str


def words(text: str) -> list[str]:
    return WORD.findall(text.lower())


def stem(word: str) -> str:
    """The start of a word without its ending, so `reading` and `read` count as one."""
    return ENDING.sub("", word)[:STEM]


def stems(text: str) -> frozenset[str]:
    return frozenset(stem(word) for word in words(text))


def topics_for(track: TrackProfile, members: tuple[Member, ...]) -> tuple[str, ...]:
    """The repository's topics, and each theme one of whose words appears in what the cases show."""
    shown = frozenset(word for member in members for word in words(member.public))
    themes = [theme for theme, evidence in track.themes.items() if any(frozenset(words(term)) <= shown for term in evidence)]
    return (*track.topics, *themes)


def runs(text: str) -> frozenset[tuple[str, ...]]:
    found = words(text)
    return frozenset(tuple(found[start : start + SHARED_RUN]) for start in range(len(found) - SHARED_RUN + 1))


def unsupported(title: str, public: str) -> list[str]:
    shown = stems(public)
    return [word for word in words(title) if word not in COMMON and stem(word) not in shown]


def names_another_subject(title: str, public: str) -> bool:
    """Whether at least half of a title's own words appear nowhere in the cases. A single loose word may be a plain
    verb, so it is put to the owner instead."""
    missing = unsupported(title, public)
    own = [word for word in words(title) if word not in COMMON]
    return bool(missing) and 2 * len(missing) >= len(own)


def outcome_words(draft: JourneyDraft, public: str) -> list[str]:
    shown = frozenset(word.lower() for word in OUTCOME.findall(public))
    return [word for line in draft.lines() for word in OUTCOME.findall(line) if word.lower() not in shown]


def wrong_counts(draft: JourneyDraft, members: int) -> list[str]:
    found = [match.group(1).lower() for line in draft.lines() for match in COUNT.finditer(line)]
    return [said for said in found if COUNTS.get(said, -1) != members and said != str(members)]


def near(text: str, others: Iterable[str]) -> str | None:
    return next((other for other in others if difflib.SequenceMatcher(None, text.lower(), other.lower()).ratio() >= NEAR), None)


def problems(draft: JourneyDraft, members: tuple[Member, ...], published: tuple[PublishedJourney, ...], limits: SearchLimits) -> tuple[str, ...]:
    """Each exact rule the words break, in the order a writer would fix them."""
    public = "\n".join(member.public for member in members)
    hidden = "\n".join(member.hidden for member in members)
    said = "\n".join(draft.lines())
    found: list[str] = []
    over = overrun(draft.search, limits)
    if over is not None:
        found.append(over)
    if any(not line.strip() for line in draft.lines()) or PLACEHOLDER.search(said):
        found.append("the copy holds an empty or placeholder line")
    if NUMERAL.search(draft.title):
        found.append(f"the title {draft.title!r} ends in a number, which tells a reader nothing")
    if draft.title.lower() in {member.title.lower() for member in members}:
        found.append("the title repeats a pull request's title")
    if draft.title.lower() in {journey.title.lower() for journey in published}:
        found.append(f"the title {draft.title!r} belongs to a published journey")
    if names_another_subject(draft.title, public):
        found.append(f"the title names {', '.join(unsupported(draft.title, public))}, which no case in the journey shows")
    told = outcome_words(draft, public)
    if told:
        found.append(f"the copy says {', '.join(dict.fromkeys(told))}, which tells what happened after the change")
    if (runs(said) & runs(hidden)) - runs(public):
        found.append("the copy repeats a sentence the page holds back until after the call")
    counts = wrong_counts(draft, len(members))
    if counts:
        found.append(f"the copy counts {', '.join(dict.fromkeys(counts))}, and the journey holds {len(members)}")
    invented = sorted(set(NUMBER.findall(said)) - set(NUMBER.findall(public)) - {str(len(members))})
    if invented:
        found.append(f"the copy holds the number {invented[0]}, which the cases do not")
    for text, others in ((draft.destination, [journey.destination for journey in published]), (draft.introduction, [journey.introduction for journey in published])):
        repeated = near(text, others)
        if repeated is not None:
            found.append(f"{text!r} repeats a published journey's {repeated!r}")
    return tuple(found)


def questions(draft: JourneyDraft, members: tuple[Member, ...]) -> tuple[str, ...]:
    """What the owner should judge on the page: cases that seem to share no subject, and a title or destination that uses
    words the cases do not."""
    found = []
    ignored = frozenset(stem(word) for word in COMMON)
    subjects = [(member, stems(member.topic) - ignored) for member in members]
    for index, (member, subject) in enumerate(subjects):
        for other, others in subjects[index + 1 :]:
            if not subject & others:
                found.append(f"`{member.key}` is about {member.topic} and `{other.key}` about {other.topic}. Do they belong in one journey?")
    public = "\n".join(member.public for member in members)
    for name, text in (("title", draft.title), ("destination", draft.destination)):
        loose = list(dict.fromkeys(unsupported(text, public)))
        if loose:
            found.append(f"The {name} uses {', '.join(loose)}, which the cases do not. Is it accurate?")
    return tuple(found)
