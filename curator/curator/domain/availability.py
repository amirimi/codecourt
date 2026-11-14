"""Section 6's rules for when a version was available, and the issue links a pull request's text records.

Pure functions over values the collector already holds. A commit is available by the earliest API event that names
it or a descendant of it. A body or comment is available at its creation when it was never edited, at each
recovered edit's time when its history is known, and at no proven moment otherwise."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from datetime import UTC, datetime

from curator.domain.contracts import ArtifactVersion, AvailabilityBasis, Frozen


REFERENCE = r"(?:(?P<repo>[\w.-]+/[\w.-]+)?#(?P<number>\d+)|https://github\.com/(?P<url_repo>[\w.-]+/[\w.-]+)/(?:issues|pull)/(?P<url_number>\d+))"
MENTION = re.compile(rf"(?<![\w/#]){REFERENCE}", re.IGNORECASE)
CLOSING = re.compile(rf"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\b:?\s+{REFERENCE}", re.IGNORECASE)


def normalise_text(text: str) -> str:
    """Line endings as LF, the form every stored text and every offset uses."""
    return text.replace("\r\n", "\n").replace("\r", "\n")


def utc_stamp(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def edit_key(moment: datetime) -> str:
    return f"edit:{utc_stamp(moment)}"


def same_repository(named: str | None, repositories: tuple[str, ...]) -> bool:
    if named is None:
        return True
    return named.lower() in {repository.lower() for repository in repositories}


def referenced_number(found: re.Match[str], repositories: tuple[str, ...]) -> int | None:
    if found.group("number") is not None:
        if same_repository(found.group("repo"), repositories):
            return int(found.group("number"))
        return None
    if same_repository(found.group("url_repo"), repositories):
        return int(found.group("url_number"))
    return None


def numbers(matches: Iterable[re.Match[str]], repositories: tuple[str, ...]) -> tuple[int, ...]:
    found: list[int] = []
    for match in matches:
        number = referenced_number(match, repositories)
        if number is not None and number not in found:
            found.append(number)
    return tuple(found)


def mentioned_numbers(text: str, repositories: tuple[str, ...]) -> tuple[int, ...]:
    """Every issue or pull request of the repository, under any of its names, that the text names."""
    return numbers(MENTION.finditer(text), repositories)


def closing_numbers(text: str, repositories: tuple[str, ...]) -> tuple[int, ...]:
    """The issues the text closes with one of GitHub's closing keywords."""
    return numbers(CLOSING.finditer(text), repositories)


class CommitEvent(Frozen):
    """An API event that names a commit at a moment: a review, a review comment, a push, or the merge."""

    commit: str
    at: datetime
    ref: str


class CommitMoment(Frozen):
    at: datetime
    refs: tuple[str, ...]


def ancestors(start: str, parents: Mapping[str, tuple[str, ...]]) -> tuple[str, ...]:
    """The commit and every ancestor reachable through the parents the collector knows."""
    seen: list[str] = []
    pending = [start]
    while pending:
        current = pending.pop()
        if current in seen:
            continue
        seen.append(current)
        pending.extend(parents.get(current, ()))
    return tuple(seen)


def commit_availability(parents: Mapping[str, tuple[str, ...]], events: Sequence[CommitEvent]) -> dict[str, CommitMoment]:
    """The earliest event naming each commit or one of its known descendants. Author and committer dates are never
    read."""
    moments: dict[str, CommitMoment] = {}
    for event in sorted(events, key=lambda named: (named.at, named.ref)):
        for commit in ancestors(event.commit, parents):
            known = moments.get(commit)
            if known is None:
                moments[commit] = CommitMoment(at=event.at, refs=(event.ref,))
            elif known.at == event.at and event.ref not in known.refs:
                moments[commit] = CommitMoment(at=known.at, refs=(*known.refs, event.ref))
    return moments


class RecoveredEdit(Frozen):
    """One entry of `userContentEdits`: the full text as of that edit, or None when the edit was deleted."""

    edited_at: datetime
    text: str | None


class EditState(Frozen):
    last_edited_at: datetime | None
    includes_created_edit: bool
    edits: tuple[RecoveredEdit, ...]
    total: int


class TextVersion(Frozen):
    """One version of a body or comment and when it is proven to have existed."""

    version_key: str
    text: str
    edited_at: datetime | None
    available_by: datetime | None
    basis: AvailabilityBasis
    current: bool


def text_versions(current: str, text_key: str, created_at: datetime, state: EditState | None) -> tuple[TextVersion, ...]:
    """The versions of one text. `text_key` is the version key of the current text, the SHA-256 of its normalised
    form. Without edit state the current text is `unknown`."""
    text = normalise_text(current)
    if state is None:
        return (TextVersion(version_key=text_key, text=text, edited_at=None, available_by=None, basis="unknown", current=True),)
    if state.last_edited_at is None:
        return (TextVersion(version_key=text_key, text=text, edited_at=None, available_by=created_at, basis="never_edited", current=True),)
    return edited_versions(text, text_key, state.last_edited_at, state.edits)


def edited_versions(text: str, text_key: str, last_edited_at: datetime, edits: tuple[RecoveredEdit, ...]) -> tuple[TextVersion, ...]:
    recovered = sorted((edit for edit in edits if edit.text is not None), key=lambda edit: edit.edited_at)
    newest = None
    if recovered:
        newest = recovered[-1]
    versions: list[TextVersion] = []
    for edit in recovered:
        assert edit.text is not None
        versions.append(
            TextVersion(
                version_key=edit_key(edit.edited_at),
                text=normalise_text(edit.text),
                edited_at=edit.edited_at,
                available_by=edit.edited_at,
                basis="edit_history",
                current=edit is newest and normalise_text(edit.text) == text,
            )
        )
    if not any(version.current for version in versions):
        versions.append(TextVersion(version_key=text_key, text=text, edited_at=last_edited_at, available_by=None, basis="unknown", current=True))
    return tuple(versions)


def admitted(version: ArtifactVersion, boundary: datetime) -> bool:
    """Whether a version may be shown before a decision whose boundary is `boundary`."""
    if version.availability_basis == "unknown" or version.available_by is None:
        return False
    return version.available_by <= boundary


def version_as_of(versions: Iterable[ArtifactVersion], moment: datetime) -> ArtifactVersion | None:
    """Of the versions of one artifact, the latest proven to exist at the moment."""
    candidates = [version for version in versions if admitted(version, moment)]
    if not candidates:
        return None
    return max(candidates, key=lambda version: (version.available_by, version.version_key))
