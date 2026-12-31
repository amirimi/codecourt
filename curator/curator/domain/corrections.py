"""Correction links between two merged pull requests, read from their text (`curator search`).

A later pull request corrects an earlier one when it reverts it, when its own text names it beside a correction word,
or when an issue it names blames it the same way. Git then decides which links become pairs: both changes small, the
same function, and a test edited by either change."""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Literal

from curator.domain.lineage import FunctionChange, Lineage, SuiteEdit, reverted_commit

SMALL_CHANGE = 60
EVIDENCE_CHARACTERS = 200

LinkKind = Literal["revert", "named", "issue", "mentioned", "lines", "function", "search"]
LINK_ORDER: tuple[LinkKind, ...] = ("revert", "named", "issue", "mentioned", "lines", "function", "search")

CORRECTION_WORD = re.compile(r"\b(regress\w*|revert\w*|broke|broken|breaking|introduced|caused by)\b", re.IGNORECASE)
NUMBER = re.compile(r"(?<![\w/#])(?:(?P<repository>[\w.-]+/[\w.-]+))?#(?P<number>\d+)\b")
URL = re.compile(r"github\.com/(?P<repository>[\w.-]+/[\w.-]+)/(?:pull|issues)/(?P<number>\d+)")
SHA = re.compile(r"\b[0-9a-f]{7,40}\b")
BACKPORT = re.compile(r"\bbackport\b", re.IGNORECASE)
TRAILING_NUMBERS = re.compile(r"(?:\s*\(#\d+\))+\s*$")
GITHUB_REVERT = re.compile(r"^Reverts (?P<repository>[\w.-]+/[\w.-]+)#(?P<number>\d+)", re.MULTILINE)


@dataclass(frozen=True)
class MergedPull:
    number: int
    title: str
    body: str
    labels: tuple[str, ...]
    merged_at: datetime
    merge_commit: str
    head: str

    def text(self, message: str) -> str:
        """The pull request's title and body with its merge commit's message, which a squash merge fills."""
        return "\n".join((self.title, self.body, message))


@dataclass(frozen=True)
class IssueText:
    """An issue's title and body with its labels. GitHub answers for a pull request's number too."""

    text: str
    labels: tuple[str, ...]
    is_pull: bool


@dataclass(frozen=True)
class PullIndex:
    pulls: tuple[MergedPull, ...]

    def has(self, number: int) -> bool:
        return any(pull.number == number for pull in self.pulls)

    def by_sha(self, sha: str) -> int | None:
        return next((pull.number for pull in self.pulls if pull.merge_commit.startswith(sha) or pull.head.startswith(sha)), None)


def bare_title(title: str) -> str:
    return TRAILING_NUMBERS.sub("", title).strip()


def copied_from(later: MergedPull, index: PullIndex) -> tuple[int, ...]:
    """The pull requests merged before the later one that it copies to another branch. A backport's title names the
    original first, and any later number can be the change the original corrects. Another copy repeats the original's
    title and adds its number. A title that opens with a revert undoes the change it names."""
    if later.title.startswith("Revert"):
        return ()
    named = [int(found.group("number")) for found in NUMBER.finditer(later.title)]
    backport = BACKPORT.search(later.title) is not None
    if backport:
        named = named[:1]
    title = bare_title(later.title)
    earlier = (pull for pull in index.pulls if pull.number in named and pull.merged_at < later.merged_at)
    return tuple(pull.number for pull in earlier if backport or bare_title(pull.title) == title)


@dataclass(frozen=True)
class Cited:
    numbers: frozenset[int]
    shas: frozenset[str]

    def pulls(self, index: PullIndex) -> tuple[int, ...]:
        """The merged pull requests the references name, by number or by sha, in ascending order."""
        found = {number for number in self.numbers if index.has(number)}
        for sha in self.shas:
            number = index.by_sha(sha)
            if number is not None:
                found.add(number)
        return tuple(sorted(found))


@dataclass(frozen=True)
class Link:
    kind: LinkKind
    earlier: int
    later: int
    evidence: str
    issue: int | None


def same_repository(named: str | None, repository: str) -> bool:
    return named is None or named.lower() == repository.lower()


def cited(text: str, repository: str) -> Cited:
    """The pull requests or issues of this repository a text names, and the commit shas it names."""
    numbers = {int(found.group("number")) for found in NUMBER.finditer(text) if same_repository(found.group("repository"), repository)}
    numbers.update(int(found.group("number")) for found in URL.finditer(text) if same_repository(found.group("repository"), repository))
    return Cited(numbers=frozenset(numbers), shas=frozenset(SHA.findall(text)))


def evidence(line: str) -> str:
    return line.strip()[:EVIDENCE_CHARACTERS]


def correction_lines(text: str) -> tuple[str, ...]:
    return tuple(line for line in text.splitlines() if CORRECTION_WORD.search(line))


def blamed(text: str, index: PullIndex, repository: str, excluded: frozenset[int]) -> tuple[tuple[int, str], ...]:
    """Each merged pull request a line of the text names beside a correction word, with that line, first line first."""
    found: dict[int, str] = {}
    for line in correction_lines(text):
        for number in cited(line, repository).pulls(index):
            if number not in excluded and number not in found:
                found[number] = evidence(line)
    return tuple(found.items())


def revert_links(later: MergedPull, message: str, index: PullIndex, repository: str) -> tuple[Link, ...]:
    """The pull request the later one reverts, named by git's revert message or by the body GitHub writes for one."""
    found: dict[int, str] = {}
    sha = reverted_commit(message)
    if sha is not None:
        number = index.by_sha(sha)
        if number is not None:
            found[number] = evidence(next(line for line in message.splitlines() if sha in line))
    for match in GITHUB_REVERT.finditer(later.body):
        number = int(match.group("number"))
        if same_repository(match.group("repository"), repository) and index.has(number):
            found.setdefault(number, evidence(match.group(0)))
    return tuple(Link(kind="revert", earlier=number, later=later.number, evidence=line, issue=None) for number, line in found.items() if number != later.number)


def named_links(later: MergedPull, message: str, index: PullIndex, repository: str) -> tuple[Link, ...]:
    return tuple(Link(kind="named", earlier=number, later=later.number, evidence=line, issue=None) for number, line in blamed(later.text(message), index, repository, frozenset({later.number})))


def mentions(later: MergedPull, message: str, index: PullIndex, repository: str) -> tuple[Link, ...]:
    """Every merged pull request the later one names, with the first line that does, whatever the line says of it."""
    found: dict[int, str] = {}
    for line in later.text(message).splitlines():
        for number in cited(line, repository).pulls(index):
            if number != later.number:
                found.setdefault(number, evidence(line))
    return tuple(Link(kind="mentioned", earlier=number, later=later.number, evidence=line, issue=None) for number, line in found.items())


def mentioned_issues(later: MergedPull, message: str, index: PullIndex, repository: str) -> tuple[int, ...]:
    """The numbers the later pull request names that are neither itself nor a merged pull request: issues, mostly."""
    numbers = cited(later.text(message), repository).numbers
    return tuple(sorted(number for number in numbers if number != later.number and not index.has(number)))


def issue_links(later: MergedPull, issue: int, text: str, index: PullIndex, repository: str) -> tuple[Link, ...]:
    return tuple(Link(kind="issue", earlier=number, later=later.number, evidence=line, issue=issue) for number, line in blamed(text, index, repository, frozenset({later.number, issue})))


@dataclass(frozen=True)
class Pair:
    """A function both pull requests of a link changed, with each merge commit's change and its changed lines."""

    link: Link
    path: str
    member: str
    earlier: FunctionChange
    later: FunctionChange
    earlier_lines: int
    later_lines: int

    @property
    def key(self) -> str:
        return pair_key(self.path, self.member, self.earlier.sha, self.later.sha)

    def lineage(self) -> Lineage:
        return Lineage(path=self.path, member=self.member, changes=(self.earlier, self.later))


def paired_changes(earlier: FunctionChange, earlier_suite: SuiteEdit, later: FunctionChange, later_suite: SuiteEdit) -> tuple[FunctionChange, FunctionChange]:
    """The pair's two changes, marked with whose tests observe them. A fix that edits a test naming the function keeps
    both marks as git read them. Otherwise each change is tested when it edits any test, since a test can reach the
    function without naming it, and the tests that run decide whether one did."""
    if later.tested:
        return earlier, later
    return replace(earlier, tested=earlier_suite.any()), replace(later, tested=later_suite.any())


def pair_key(path: str, member: str, earlier: str, later: str) -> str:
    return f"{path}::{member}@{earlier}..{later}"


REVIEW_KEY = re.compile(r"^(?P<path>[^:]+)::(?P<member>[^@]+)@pr(?P<pull>\d+)#r(?P<remark>\d+)$")


@dataclass(frozen=True)
class ReviewKey:
    """The function, the pull request and the review comment a revised change's build names."""

    path: str
    member: str
    pull: int
    remark: int


def review_key(key: str) -> ReviewKey | None:
    """The review a function key names, as in `app/core.py::Pool.get@pr12#r345`, or None when it names none."""
    found = REVIEW_KEY.match(key)
    if found is None:
        return None
    return ReviewKey(path=found.group("path"), member=found.group("member"), pull=int(found.group("pull")), remark=int(found.group("remark")))


def parsed_key(key: str) -> tuple[str, str, tuple[str, str] | None]:
    """A function's path and member, with the pair's two commits when the key names a pair."""
    path, _, rest = key.partition("::")
    member, marker, span = rest.partition("@")
    if not marker:
        return path, member, None
    earlier, _, later = span.partition("..")
    return path, member, (earlier, later)
