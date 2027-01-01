"""Packs a finished scan into a store of its own and proves it is enough (docs/curator.md, "The archive"). The scan is
replayed over a store that copies each answer it gives, and then once more from the copy alone."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import assert_never

from curator.adapters.store import FileStore, ObjectCorrupt, sha256_bytes
from curator.domain.archive import ArchivedChange, ArchivedFile
from curator.domain.scan import Piece, ReviewedPiece, Scan, SpokenPiece, StatedFix, StockedPiece
from curator.services.ports import GitObjects, ReplayMiss


@dataclass(frozen=True)
class Side:
    """A commit whose files an archive keeps. One that landed is compared with its first parent, and one that did not
    with the point where it left the default branch."""

    commit: str
    landed: bool


def piece_sides(piece: StockedPiece) -> tuple[Side, ...]:
    match piece:
        case Piece() | StatedFix():
            return Side(piece.earlier_commit, True), Side(piece.later_commit, True)
        case ReviewedPiece():
            return Side(piece.reviewed_commit, False), Side(piece.merge_commit, True)
        case SpokenPiece():
            return (Side(piece.commit, piece.piece == "debate"),)
        case _:
            assert_never(piece)


def unproven_sides(found: Scan) -> Iterator[Side]:
    """A fix no test could settle, and every earlier change it was linked to, so it can be tried elsewhere later."""
    unproven = {pull.number: pull for pull in found.pulls if pull.outcome == "unproven"}
    for pull in unproven.values():
        yield Side(pull.merge_commit, True)
    for link in found.links:
        if link.later in unproven and link.dropped is None:
            yield Side(link.commit, True)


def sides(found: Scan) -> tuple[Side, ...]:
    every = (*(side for piece in found.pieces for side in piece_sides(piece)), *unproven_sides(found))
    return tuple(dict.fromkeys(every))


def base_of(git: GitObjects, side: Side, head: str) -> str:
    if side.landed:
        info = git.commit(side.commit)
        assert info is not None and info.parents, f"{side.commit} landed on a branch that already had a commit"
        return info.parents[0]
    base = git.merge_base(side.commit, head)
    assert base is not None, f"{side.commit} shares no history with {head}"
    return base


def digest(data: bytes | None) -> str | None:
    if data is None:
        return None
    return sha256_bytes(data)


def change_at(git: GitObjects, side: Side, head: str) -> ArchivedChange:
    base = base_of(git, side, head)
    files = tuple(
        ArchivedFile(path=path, before=digest(git.blob(base, path)), after=digest(git.blob(side.commit, path)))
        for path in git.changed_paths(side.commit, base)
    )
    return ArchivedChange(commit=side.commit, base=base, files=files)


def changes(git: GitObjects, found: Scan) -> tuple[ArchivedChange, ...]:
    return tuple(change_at(git, side, found.head) for side in sides(found))


def rebuild_problems(archive: FileStore, found: Scan, kept: tuple[ArchivedChange, ...], rescan: Callable[[FileStore], Scan], git: Callable[[FileStore], GitObjects]) -> tuple[str, ...]:
    """What the archive alone cannot give back: the scan, or the files of a commit one of its pieces rests on."""
    problems: list[str] = []
    try:
        if rescan(archive) != found:
            problems.append("the scan rebuilt from the archive differs from the one it was made from")
    except (ReplayMiss, ObjectCorrupt, FileNotFoundError) as missing:
        problems.append(f"the scan: {missing}")
    for side, change in zip(sides(found), kept, strict=True):
        try:
            if change_at(git(archive), side, found.head) != change:
                problems.append(f"{side.commit}: its files differ")
        except (ReplayMiss, ObjectCorrupt, FileNotFoundError) as missing:
            problems.append(f"{side.commit}: {missing}")
    return tuple(problems)
