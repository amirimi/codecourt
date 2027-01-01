"""The screen's rules that need no model (docs/curator.md, "The screen"). Each piece takes them in order, and the first
one it fails drops it."""

from __future__ import annotations

from collections.abc import Iterable
from typing import assert_never

from curator.domain.availability import mentioned_numbers
from curator.domain.conversation import Comment, by_maintainer
from curator.domain.readers import reader_at
from curator.domain.scan import Piece, ReviewedPiece, SpokenPiece, StatedFix, StockedPiece
from curator.domain.screening import CodeDrop, Screened, piece_key
from curator.services.evidence import Evidence, FileChange, visible

REASON_WORDS = 12


def same_code(files: tuple[FileChange, ...]) -> bool:
    """Whether the change leaves every file doing what it did. A file that appears, goes or cannot be read counts as
    changed."""
    for file in files:
        if file.before is None or file.after is None:
            return False
        reader = reader_at(file.path)
        before = reader.code(file.before)
        if before is None or before != reader.code(file.after):
            return False
    return True


def judged_changes(piece: StockedPiece, evidence: Evidence) -> tuple[tuple[FileChange, ...], ...]:
    """The changes a reader would be asked about, each of which has to do something."""
    match piece:
        case Piece() | StatedFix():
            return evidence.landed(piece.earlier_commit).package, evidence.landed(piece.later_commit).package
        case ReviewedPiece():
            return ((evidence.between(piece.reviewed_commit, piece.merge_commit, piece.function.split("::", 1)[0]),),)
        case SpokenPiece(piece="rejected"):
            return (evidence.proposed(piece.commit).package,)
        case SpokenPiece():
            return (evidence.landed(evidence.merge(piece.pull)).package,)
        case _:
            assert_never(piece)


def own_words(text: str) -> int:
    """How many words the writer added, without the lines they quote."""
    return sum(len(line.split()) for line in visible(text).splitlines() if not line.lstrip().startswith(">"))


def maintainers(piece: SpokenPiece, evidence: Evidence) -> tuple[Comment, ...]:
    pull = evidence.pulls[piece.pull]
    return tuple(comment for comment in evidence.comments(piece.pull) if by_maintainer(comment, pull))


def gives_a_reason(piece: SpokenPiece, evidence: Evidence) -> bool:
    return any(own_words(comment.text) >= REASON_WORDS for comment in maintainers(piece, evidence))


def rejected(pieces: Iterable[StockedPiece]) -> tuple[SpokenPiece, ...]:
    return tuple(piece for piece in pieces if isinstance(piece, SpokenPiece) and piece.piece == "rejected")


def named_issues(piece: SpokenPiece, evidence: Evidence) -> frozenset[int]:
    """The issues a pull request names, without the pull requests it names."""
    pull = evidence.pulls[piece.pull]
    named = mentioned_numbers(visible(f"{pull.title}\n{pull.body}"), (evidence.source.repository,))
    return frozenset(number for number in named if number not in evidence.pulls)


def duplicates(pieces: tuple[SpokenPiece, ...], evidence: Evidence) -> frozenset[str]:
    """The rejected pull requests that name an issue another one names too, when maintainers wrote more on the other."""
    ranked = sorted(pieces, key=lambda piece: (-len(maintainers(piece, evidence)), piece.pull))
    answered: set[int] = set()
    found: set[str] = set()
    for piece in ranked:
        issues = named_issues(piece, evidence)
        if issues & answered:
            found.add(piece_key(piece))
        else:
            answered |= issues
    return frozenset(found)


def first_drop(piece: StockedPiece, evidence: Evidence) -> CodeDrop | None:
    if any(same_code(files) for files in judged_changes(piece, evidence)):
        return "same_code"
    if isinstance(piece, SpokenPiece) and piece.piece == "rejected" and not gives_a_reason(piece, evidence):
        return "no_reason_given"
    return None


def screened(pieces: tuple[StockedPiece, ...], evidence: Evidence) -> tuple[Screened, ...]:
    drops = {piece_key(piece): first_drop(piece, evidence) for piece in pieces}
    repeats = duplicates(rejected(piece for piece in pieces if drops[piece_key(piece)] is None), evidence)
    found: list[Screened] = []
    for piece in pieces:
        key = piece_key(piece)
        dropped = drops[key]
        if key in repeats:
            dropped = "duplicate"
        found.append(Screened(key=key, kind=piece.piece, dropped=dropped))
    return tuple(found)
