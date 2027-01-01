"""What people wrote on a pull request, and the rules that keep one no test can prove (docs/curator.md, "The scan"): one
a maintainer answered before it closed without merging, and a review thread long enough to hold a debate."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from curator.domain.corrections import MergedPull

MAINTAINERS = frozenset({"OWNER", "MEMBER", "COLLABORATOR"})
DEBATE_COMMENTS = 4
DEBATE_PEOPLE = 2


@dataclass(frozen=True)
class Comment:
    id: int
    pull: int
    author: str
    bot: bool
    association: str
    written_at: datetime
    url: str
    text: str


@dataclass(frozen=True)
class LineComment:
    """A comment on one line of the commit its writer read. `thread` is the comment that opened its thread."""

    comment: Comment
    thread: int
    commit: str
    path: str
    line: int | None


@dataclass(frozen=True)
class ClosedPull:
    """A pull request that closed, with the merge it made when it made one."""

    number: int
    title: str
    body: str
    author: str
    bot: bool
    closed_at: datetime
    head: str
    base: str
    merged: MergedPull | None


def by_maintainer(comment: Comment, pull: ClosedPull) -> bool:
    """Whether a maintainer other than the author wrote the comment by the time the pull request closed."""
    return comment.association in MAINTAINERS and not comment.bot and comment.author != pull.author and comment.written_at <= pull.closed_at


def threads(comments: tuple[LineComment, ...]) -> tuple[tuple[LineComment, ...], ...]:
    """The comments people wrote, by thread, each thread oldest first."""
    found: dict[int, list[LineComment]] = {}
    for comment in sorted(comments, key=lambda item: (item.comment.written_at, item.comment.id)):
        if not comment.comment.bot:
            found.setdefault(comment.thread, []).append(comment)
    return tuple(tuple(thread) for thread in found.values())


def debated(thread: tuple[LineComment, ...]) -> bool:
    return len(thread) >= DEBATE_COMMENTS and len({comment.comment.author for comment in thread}) >= DEBATE_PEOPLE
