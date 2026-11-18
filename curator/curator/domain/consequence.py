"""Which behaviour changes have a consequence (rulebook 4, "Consequence").

A revision is a behaviour change when at least one row flips there. Its consequence is the first later revision where
one of those rows flips again, or a later commit that reverts it. A behaviour change with neither stops with
`no_consequence` before any model request."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from curator.domain.lineage import Lineage
from curator.domain.table import Table


ConsequenceKind = Literal["flipped", "reverted"]


@dataclass(frozen=True)
class Consequence:
    cut: str
    consequence: str
    kind: ConsequenceKind
    rows: tuple[str, ...]
    flipped_at_cut: tuple[str, ...]


@dataclass(frozen=True)
class Finding:
    """A behaviour change with its consequence, and the table and lineage it was read from, as a build takes it."""

    lineage: Lineage
    table: Table
    consequence: Consequence


@dataclass(frozen=True)
class NoConsequence:
    cut: str
    flipped_at_cut: tuple[str, ...]


def reverting(lineage: Lineage, cut: str) -> str | None:
    """The first later commit in the lineage that names `cut` as the commit it reverts."""
    for change in lineage.changes:
        if change.reverts is not None and cut.startswith(change.reverts) and change.sha != cut:
            return change.sha
    return None


def consequence_of(table: Table, lineage: Lineage, cut: str) -> Consequence | NoConsequence:
    flipped = table.flips_at(cut)
    later = table.revisions[table.revisions.index(cut) + 1:]
    for revision in later:
        again = tuple(row for row in table.flips_at(revision) if row in flipped)
        if again:
            return Consequence(cut=cut, consequence=revision, kind="flipped", rows=again, flipped_at_cut=flipped)
    reverted_by = reverting(lineage, cut)
    if reverted_by is not None:
        return Consequence(cut=cut, consequence=reverted_by, kind="reverted", rows=(), flipped_at_cut=flipped)
    return NoConsequence(cut=cut, flipped_at_cut=flipped)


def behaviour_changes(table: Table) -> tuple[str, ...]:
    return tuple(revision for revision in table.revisions if table.flips_at(revision))


def consequences(table: Table, lineage: Lineage) -> tuple[Consequence | NoConsequence, ...]:
    """Every behaviour change in the table, oldest first, with its consequence or the lack of one."""
    return tuple(consequence_of(table, lineage, cut) for cut in behaviour_changes(table))
