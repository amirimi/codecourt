"""Which bug a merged pull request corrects, by its own words and labels (docs/curator.md, "The scan"). No model reads it."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

from curator.domain.availability import closing_numbers, mentioned_numbers
from curator.domain.corrections import IssueText, MergedPull, evidence

MappedBy = Literal["closes", "label", "title"]

HIDDEN = re.compile(r"<!--.*?-->", re.DOTALL)
FIX_TITLE = re.compile(r"^\W*(?:(?:bug[ -]?)?fix(?:es|ed)?|revert(?:s|ed)?)\b", re.IGNORECASE)
BUG_LABEL = re.compile(r"\b(?:bug|regression)", re.IGNORECASE)
FEATURE_LABEL = re.compile(r"\b(?:feature|enhancement)", re.IGNORECASE)


@dataclass(frozen=True)
class Mapped:
    """Why a pull request counts as a bug fix, and the issues it closes."""

    issues: tuple[int, ...]
    by: MappedBy
    evidence: str


def shown_text(pull: MergedPull, message: str) -> str:
    """What a reader sees of the pull request, without the hidden comments a template leaves in the body."""
    return HIDDEN.sub("", pull.text(message))


def closed_by(pull: MergedPull, message: str, repository: str) -> tuple[int, ...]:
    """The numbers the pull request closes in words, itself left out."""
    return tuple(number for number in closing_numbers(shown_text(pull, message), (repository,)) if number != pull.number)


def closing_line(text: str, number: int, repository: str) -> str:
    """The line that closes the issue, or the one that names it when the closing word ends the line before."""
    lines = text.splitlines()
    closing = [line for line in lines if number in closing_numbers(line, (repository,))]
    naming = [line for line in lines if number in mentioned_numbers(line, (repository,))]
    return evidence((*closing, *naming)[0])


def mapped(pull: MergedPull, message: str, issues: Mapping[int, IssueText | None], repository: str) -> Mapped | None:
    """The bug a pull request corrects, or None. `issues` answers for every number it closes, None when GitHub has no
    such issue. A feature's issue removes the pull request whatever else it says."""
    closed = tuple(number for number in closed_by(pull, message, repository) if not is_pull(issues[number]))
    if any(FEATURE_LABEL.search(label) for number in closed for label in labels_of(issues[number])):
        return None
    if closed:
        return Mapped(issues=closed, by="closes", evidence=closing_line(shown_text(pull, message), closed[0], repository))
    label = next((label for label in pull.labels if BUG_LABEL.search(label)), None)
    if label is not None:
        return Mapped(issues=(), by="label", evidence=label)
    if FIX_TITLE.search(pull.title):
        return Mapped(issues=(), by="title", evidence=evidence(pull.title))
    return None


def is_pull(issue: IssueText | None) -> bool:
    return issue is not None and issue.is_pull


def labels_of(issue: IssueText | None) -> tuple[str, ...]:
    if issue is None:
        return ()
    return issue.labels
