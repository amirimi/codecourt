"""What the screen records of each stocked piece: whether it earned its place, and why not when it did not
(docs/curator.md, "The screen")."""

from __future__ import annotations

import re
from typing import Literal, assert_never

from curator.domain.contracts import Frozen
from curator.domain.scan import Piece, ReviewedPiece, SpokenPiece, StatedFix, StockedPiece

PieceKind = Literal["correction", "stated", "review", "rejected", "debate"]
CodeDrop = Literal["same_code", "no_reason_given", "duplicate"]
CODE_DROPS: tuple[CodeDrop, ...] = ("same_code", "no_reason_given", "duplicate")
TRAILING_NUMBER = re.compile(r"(\d+)$")


class Screened(Frozen):
    """One piece after the screen. `dropped` is None while the piece waits for the Worth judge."""

    key: str
    kind: PieceKind
    dropped: CodeDrop | None


def last_number(url: str) -> str:
    found = TRAILING_NUMBER.search(url)
    assert found is not None, f"GitHub ends a comment's address with its number, not {url}"
    return found.group(1)


def piece_key(piece: StockedPiece) -> str:
    """A name for the piece that stays the same when its repository is scanned again."""
    match piece:
        case Piece() | StatedFix():
            return f"{piece.later}-corrects-{piece.earlier}"
        case ReviewedPiece():
            return f"{piece.pull}-review-{piece.comment}"
        case SpokenPiece(piece="rejected"):
            return f"{piece.pull}-rejected"
        case SpokenPiece():
            return f"{piece.pull}-debate-{last_number(piece.comments[0])}"
        case _:
            assert_never(piece)
