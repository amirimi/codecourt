"""One function's behaviour table (rulebook 4, "The table").

Rows are the inputs each tested change's own tests pass to the function, or the change's own test functions where no
literal input reaches the harness. Columns are the revisions that changed the function, after the one before the
first of them. Each column's first parent is observed too, because commits that leave the function alone can still
change what a row returns between two columns. A cell holds what was observed, or nothing when no tier observed it. A
row flips at a revision when it holds an observed value there and at that revision's parent, and the two differ. A
table with no flip records the first reason it gave none, so a run that seeds nothing says why."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Literal

from pydantic import JsonValue

from curator.domain.contracts import Observation, Probe
from curator.domain.observed import signature_error

Barren = Literal["no_tested_change", "no_test_inputs", "unobserved", "no_flip"]
BARREN_REASONS: dict[Barren, str] = {
    "no_tested_change": "no change since the window edits a test that names the function",
    "no_test_inputs": "no tested change passes literal arguments to the function or changes a test function",
    "unobserved": "neither tier observed any row at any revision",
    "no_flip": "no row changed its value at any change to the function",
}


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
    """`tested` holds the columns whose change edited a test naming the function, which alone give rows."""

    lineage: str
    revisions: tuple[str, ...]
    parents: dict[str, str]
    paths: dict[str, str]
    tested: tuple[str, ...]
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



def barren(table: Table) -> Barren | None:
    """Why the table holds no behaviour change, in the order the table is built, or None when a row flips."""
    if not table.tested:
        return "no_tested_change"
    if not table.rows:
        return "no_test_inputs"
    if all(value is None for value in table.cells.values()):
        return "unobserved"
    if not any(table.flips_at(revision) for revision in table.revisions):
        return "no_flip"
    return None

OWN_TREE = "/work/tree/"
BUILD_FAILURE = "build"
IMPORT_ERRORS = frozenset({"ImportError", "ModuleNotFoundError"})
MISSING_MODULE = re.compile(r"No module named '(?P<root>[^'.]+)")


def own_import_failure(observation: Observation, packages: frozenset[str]) -> bool:
    """A test that cannot import a name from the revision's own tree or a module of the project's own packages, as a
    change's test file laid over an older revision cannot import what the change added. The import failure is that
    revision's behaviour."""
    if observation.exception not in IMPORT_ERRORS or observation.detail is None:
        return False
    if OWN_TREE in observation.detail:
        return True
    missing = MISSING_MODULE.search(observation.detail)
    return missing is not None and missing.group("root") in packages


def cell_of(observation: Observation, repeats: int, packages: frozenset[str]) -> str | None:
    """What a table cell holds for one observation. An error a changed signature would give says nothing about the
    code, as the build reads it, so it is left unobserved. A method's instance skips `__init__` in the harness and
    raises `AttributeError` there for that reason. A test that cannot import a name from the revision's own tree, or a
    module of the project's own `packages`, is a failure, and one the environment cannot satisfy is unobserved. A Go
    test file that does not compile at the revision is a failure in the same way. A failing test names its exception
    and its message, so a change from one failure to another shows. A repeat counts only when it gave the same message,
    and a cell with fewer repeats than the policy asks is unobserved too."""
    if observation.repeats < repeats:
        return None
    if observation.outcome == "errored" and observation.exception == BUILD_FAILURE:
        return f"failed {BUILD_FAILURE}"
    if observation.outcome in ("failed", "errored") and own_import_failure(observation, packages):
        return f"failed {observation.exception}"
    match observation.outcome:
        case "value":
            return json.dumps(observation.value, sort_keys=True)
        case "absent" | "passed":
            return observation.outcome
        case "failed" | "raised":
            if signature_error(observation):
                return None
            if observation.outcome == "failed":
                return failure_text(observation)
            return f"raises {observation.exception}"
        case "unharnessable" | "harness_error" | "timeout" | "errored":
            return None


def failure_text(observation: Observation) -> str:
    named = " ".join(part for part in ("failed", observation.exception) if part)
    if observation.detail:
        return f"{named}: {observation.detail}"
    return named


def lacks_interface(observation: Observation, repeats: int) -> bool:
    """Whether every run of a test failed because the revision has no name or argument the test uses."""
    return observation.outcome == "failed" and observation.repeats >= repeats and signature_error(observation)


def absent_before(revisions: tuple[str, ...], parents: dict[str, str], cells: dict[tuple[str, str], str | None], lacking: frozenset[tuple[str, str]]) -> dict[tuple[str, str], str]:
    """The cells that read `absent`: a test that lacks its interface at a change's parent, was observed at no earlier
    column, and is observed at the change. The change brought what the test calls, so its behaviour began there, as it
    does for a harness row whose function the change created. A test observed earlier only lost its interface, as a
    rename makes it, and stays unobserved."""
    found: dict[tuple[str, str], str] = {}
    for revision, parent in parents.items():
        earlier = revisions[:revisions.index(revision)]
        for row, at in lacking:
            seen = any(cells.get((row, column)) is not None for column in earlier)
            if at == parent and not seen and cells.get((row, revision)) is not None:
                found[(row, parent)] = "absent"
    return found


def flipped_cells(table: Table) -> int:
    return sum(len(table.flips_at(revision)) for revision in table.revisions)
