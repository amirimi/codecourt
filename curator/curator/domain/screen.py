"""A repository's small corrected pairs, read from git alone (`curator screen`).

A pair is a change to a function followed by the next change that corrects it: a tested change within a year, or a
revert of it. Both commits change at most 60 lines of the function's file, the diff limit of a LiCode challenge. Only
a test table shows that a pair is a real correction, so the count ranks repositories and proves nothing about one."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

from curator.domain.lineage import FunctionChange, Lineage

FOLLOW_UP = timedelta(days=365)
SMALL_CHANGE = 60

PairKind = Literal["fixed", "reverted"]


@dataclass(frozen=True)
class Pair:
    function: str
    first: str
    later: str
    kind: PairKind
    first_lines: int
    later_lines: int


def reverted_by(first: FunctionChange, later: FunctionChange) -> bool:
    return later.reverts is not None and first.sha.startswith(later.reverts)


def pair_kind(first: FunctionChange, later: FunctionChange) -> PairKind | None:
    if reverted_by(first, later):
        return "reverted"
    if first.tested and later.tested and later.committed_at - first.committed_at <= FOLLOW_UP:
        return "fixed"
    return None


def small_pairs(lineage: Lineage, sizes: dict[str, int], horizon: date) -> tuple[Pair, ...]:
    """Each change since the horizon paired with the next change of the function, when that change corrects it and
    both stay small. `sizes` gives each commit's changed lines in the function's file."""
    found: list[Pair] = []
    for first, later in zip(lineage.changes, lineage.changes[1:]):
        if first.committed_at.date() < horizon:
            continue
        kind = pair_kind(first, later)
        if kind is None:
            continue
        if sizes[first.sha] > SMALL_CHANGE or sizes[later.sha] > SMALL_CHANGE:
            continue
        found.append(Pair(function=lineage.key, first=first.sha, later=later.sha, kind=kind, first_lines=sizes[first.sha], later_lines=sizes[later.sha]))
    return tuple(found)
