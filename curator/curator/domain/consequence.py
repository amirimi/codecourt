"""Every behaviour change's trajectory, and the chain it hands off to today (rulebook 4, "Trajectories").

A behaviour change C is a revision where a row flips. A row's behaviour began at C when it flips there. Each such row
is followed on its own through the later revisions to the first L that touches it: the row flips at L and its value at
L's parent still equals its value at C. L reverts C when L is a commit that reverts C, fixes it when the touched row
comes from L's own test diff, and changes it again otherwise. C takes the strongest trajectory any row reaches, and
its consequence is the L that gave it. A row no later change touches holds when it keeps its value from C at the
newest column, and is unknown when it is unobserved there.

In a pair's table, which holds two merge commits that a pull request or issue links as a correction, the later commit
fixes the earlier one whenever it touches a row that began there, whichever change's tests brought the row. The link
already says the later change corrects the earlier, so the row's origin need not say it again.

A fix or a revert is a change of its own, so its trajectory is read the same way, and the chain runs on until a link
holds, is changed again, is unknown, or the policy's limit stops it. A change that was fixed or reverted, or that
held to the newest column, can become a build's seed. Every other change stops before any model request with its
trajectory as the reason.

A review's table holds three commits of one pull request: its base, the commit a reviewer's remark was written on and
the head that merged. A row that flips at the second and passes at the third is what the revision corrected."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, assert_never

from curator.domain.contracts import Trajectory
from curator.domain.lineage import Lineage
from curator.domain.table import Table


Handoff = Literal["reverted", "fixed"]
STRENGTH: tuple[Trajectory, ...] = ("reverted", "fixed", "changed_again", "held", "unknown")


@dataclass(frozen=True)
class Link:
    sha: str
    trajectory: Handoff


@dataclass(frozen=True)
class Consequence:
    """A change that was fixed or reverted: the later change that did it, the rows it touched, and the chain from it
    to today with the chain's end. `ended_by` is the later change that altered the last link when the chain ends
    `changed_again`."""

    cut: str
    consequence: str
    kind: Handoff
    rows: tuple[str, ...]
    flipped_at_cut: tuple[str, ...]
    chain: tuple[Link, ...]
    end: Trajectory
    ended_by: str | None


@dataclass(frozen=True)
class Held:
    """A change whose every row kept its value from the change to the newest column, with no later change touching
    it."""

    cut: str
    flipped_at_cut: tuple[str, ...]
    kind: Literal["held"] = "held"


@dataclass(frozen=True)
class Revised:
    """A change as one reviewer saw it, whose pull request answered the reviewer's remark before it merged. `cut` is
    the commit the remark was written on, `revision` the head that merged, and the rows flip at both."""

    cut: str
    revision: str
    pull: int
    remark: int
    rows: tuple[str, ...]
    flipped_at_cut: tuple[str, ...]
    kind: Literal["revised"] = "revised"


@dataclass(frozen=True)
class NoConsequence:
    cut: str
    trajectory: Trajectory
    flipped_at_cut: tuple[str, ...]


@dataclass(frozen=True)
class Finding:
    """A behaviour change that was fixed, reverted, held or revised in its review, and the table and lineage it was read
    from, as a build takes it."""

    lineage: Lineage
    table: Table
    change: Consequence | Held | Revised


@dataclass(frozen=True)
class Touch:
    trajectory: Trajectory
    by: str | None
    row: str


def reverts(lineage: Lineage, later: str, cut: str) -> bool:
    change = next((found for found in lineage.changes if found.sha == later), None)
    return change is not None and change.reverts is not None and cut.startswith(change.reverts) and later != cut


PairSpan = tuple[str, str] | None


def followed(table: Table, lineage: Lineage, cut: str, row: str, pair: PairSpan) -> Touch:
    """Where one row whose behaviour began at `cut` goes next. `pair` names the earlier and later commit of a pair's
    table, or is None for a function's own table."""
    began = table.cell(row, cut)
    for later in table.revisions[table.revisions.index(cut) + 1:]:
        parent = table.parents.get(later)
        if parent is None or row not in table.flips_at(later) or table.cell(row, parent) != began:
            continue
        if reverts(lineage, later, cut):
            return Touch(trajectory="reverted", by=later, row=row)
        if table.row(row).introduced_by == later or pair == (cut, later):
            return Touch(trajectory="fixed", by=later, row=row)
        return Touch(trajectory="changed_again", by=later, row=row)
    if table.cell(row, table.revisions[-1]) == began:
        return Touch(trajectory="held", by=None, row=row)
    return Touch(trajectory="unknown", by=None, row=row)


def revert_of(table: Table, lineage: Lineage, cut: str) -> str | None:
    """The first later commit in the table that reverts `cut`, whether or not a row saw it."""
    return next((later for later in table.revisions[table.revisions.index(cut) + 1:] if reverts(lineage, later, cut)), None)


def touches_of(table: Table, lineage: Lineage, cut: str, pair: PairSpan) -> list[Touch]:
    found = [followed(table, lineage, cut, row, pair) for row in table.flips_at(cut)]
    revert = revert_of(table, lineage, cut)
    if revert is not None:
        found.append(Touch(trajectory="reverted", by=revert, row=""))
    return found


def ordered(table: Table, touches: list[Touch]) -> list[Touch]:
    """Touches with the later change in commit order, so the earliest wins among equals."""
    position = {revision: index for index, revision in enumerate(table.revisions)}
    return sorted(touches, key=lambda touch: (STRENGTH.index(touch.trajectory), position.get(touch.by or "", len(position))))


def trajectory_of(table: Table, lineage: Lineage, cut: str, pair: PairSpan) -> tuple[Trajectory, str | None, tuple[str, ...]]:
    """The change's trajectory, the later change that gave it, and the rows that later change touched."""
    touches = touches_of(table, lineage, cut, pair)
    if not touches:
        return "unknown", None, ()
    untouched = [touch for touch in touches if touch.by is None]
    touched = ordered(table, [touch for touch in touches if touch.by is not None])
    if touched:
        best = touched[0]
        rows = tuple(touch.row for touch in touched if touch.by == best.by and touch.trajectory == best.trajectory and touch.row)
        return best.trajectory, best.by, rows
    if any(touch.trajectory == "unknown" for touch in untouched):
        return "unknown", None, ()
    return "held", None, ()


def chain_from(table: Table, lineage: Lineage, first: str, kind: Handoff, limit: int, pair: PairSpan) -> tuple[tuple[Link, ...], Trajectory, str | None]:
    """The links from the first handoff to today, the chain's end, and the change that ended it when it ends
    `changed_again`."""
    links = [Link(sha=first, trajectory=kind)]
    current = first
    while True:
        trajectory, by, _ = trajectory_of(table, lineage, current, pair)
        match trajectory:
            case "reverted" | "fixed":
                assert by is not None, "a handoff names the later change that made it"
                if len(links) >= limit:
                    return tuple(links), "unknown", None
                links.append(Link(sha=by, trajectory=trajectory))
                current = by
            case "changed_again":
                return tuple(links), trajectory, by
            case "held" | "unknown":
                return tuple(links), trajectory, None
            case other:
                assert_never(other)


def classified(table: Table, lineage: Lineage, cut: str, limit: int, pair: PairSpan) -> Consequence | Held | NoConsequence:
    flipped = table.flips_at(cut)
    trajectory, by, rows = trajectory_of(table, lineage, cut, pair)
    match trajectory:
        case "reverted" | "fixed":
            assert by is not None, "a handoff names the later change that made it"
            chain, end, ended_by = chain_from(table, lineage, by, trajectory, limit, pair)
            return Consequence(cut=cut, consequence=by, kind=trajectory, rows=rows, flipped_at_cut=flipped, chain=chain, end=end, ended_by=ended_by)
        case "held":
            return Held(cut=cut, flipped_at_cut=flipped)
        case "changed_again" | "unknown":
            return NoConsequence(cut=cut, trajectory=trajectory, flipped_at_cut=flipped)
        case other:
            assert_never(other)


def revision_of(table: Table, pull: int, remark: int) -> Revised | None:
    """The revision a review's table shows: the rows that flip at the commit the reviewer saw and pass once the change
    was revised, or None when the table has no such row."""
    _, seen, head = table.revisions
    revised = set(table.flips_at(head))
    rows = tuple(row for row in table.flips_at(seen) if row in revised and table.cell(row, head) == "passed")
    if not rows:
        return None
    return Revised(cut=seen, revision=head, pull=pull, remark=remark, rows=rows, flipped_at_cut=rows)


def behaviour_changes(table: Table) -> tuple[str, ...]:
    return tuple(revision for revision in table.revisions if table.flips_at(revision))


def trajectories(table: Table, lineage: Lineage, limit: int, pair: PairSpan) -> tuple[Consequence | Held | NoConsequence, ...]:
    """Every behaviour change in the table, oldest first, with its trajectory, its consequence and chain when it was
    fixed or reverted. `pair` names a pair's two commits when the table is a pair's."""
    return tuple(classified(table, lineage, cut, limit, pair) for cut in behaviour_changes(table))
