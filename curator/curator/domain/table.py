"""One function's behaviour table (rulebook 4, "The table").

Rows are the inputs each tested change's own tests pass to the function, or the change's own test functions where no
literal input reaches the harness. Columns are the revisions that changed the function, after the one before the
first of them. Each column's first parent is observed too, because commits that leave the function alone can still
change what a row returns between two columns. A cell holds what was observed, or nothing when no tier observed it. A
row flips at a revision when it holds an observed value there and at that revision's parent, and the two differ."""

from __future__ import annotations

import json
from dataclasses import dataclass

from pydantic import JsonValue

from curator.domain.contracts import Observation, Probe


HARNESS_STAND_IN_ERROR = "AttributeError"


@dataclass(frozen=True)
class Row:
    """One input or test, named by the change whose own tests introduced it. A harness row holds the arguments, and a
    tests row the test probe itself."""

    key: str
    label: str
    introduced_by: str
    tier: str
    args: tuple[JsonValue, ...]
    test: Probe | None


@dataclass(frozen=True)
class Table:
    lineage: str
    revisions: tuple[str, ...]
    parents: dict[str, str]
    paths: dict[str, str]
    rows: tuple[Row, ...]
    cells: dict[tuple[str, str], str | None]

    def row(self, key: str) -> Row:
        return next(row for row in self.rows if row.key == key)

    def cell(self, row: str, revision: str) -> str | None:
        return self.cells.get((row, revision))

    def flips_at(self, revision: str) -> tuple[str, ...]:
        """The rows whose observed value at this revision differs from their observed value at its parent."""
        previous = self.parents.get(revision)
        if previous is None:
            return ()
        flipped: list[str] = []
        for row in self.rows:
            now = self.cell(row.key, revision)
            before = self.cell(row.key, previous)
            if now is not None and before is not None and now != before:
                flipped.append(row.key)
        return tuple(flipped)


def is_method(target: str) -> bool:
    return "." in target.split("::", 1)[-1]


def cell_of(probe: Probe, observation: Observation, repeats: int) -> str | None:
    """What a table cell holds for one observation. A method's instance skips `__init__` in the harness, so an
    `AttributeError` there says nothing about the code and is left unobserved, as is any cell run fewer times than
    the policy's repeats."""
    if observation.repeats < repeats:
        return None
    match observation.outcome:
        case "value":
            return json.dumps(observation.value, sort_keys=True)
        case "absent" | "passed" | "failed":
            return observation.outcome
        case "raised":
            if probe.tier == "harness" and is_method(probe.target) and observation.exception == HARNESS_STAND_IN_ERROR:
                return None
            return f"raises {observation.exception}"
        case "unharnessable" | "harness_error" | "timeout" | "errored":
            return None


def flipped_cells(table: Table) -> int:
    return sum(len(table.flips_at(revision)) for revision in table.revisions)
