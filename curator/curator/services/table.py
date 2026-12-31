"""`curator table`: one function's behaviour table, observed on both sandbox tiers (rulebook 4, "The table").

The revisions are the function's changes since the profile's horizon, the latest first kept within the policy's cap,
after the revision before the first kept one. The inputs come from each tested change's own test diff. The harness
observes them at every revision and at each revision's parent. Where it observes none of a change's inputs, the second tier runs that change's own
test functions at every revision instead."""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date

from pydantic import JsonValue

from curator.domain.budget import BudgetExhausted
from curator.domain.consequence import Consequence, Held, NoConsequence, PairSpan, trajectories
from curator.domain.contracts import Observation, Probe, ProbeOverlay, short_id
from curator.domain.lineage import FunctionChange, Lineage
from curator.domain.policy import LineagePolicy
from curator.domain.profile import Profile
from curator.domain.proposal import added_lines
from curator.domain.readers import reader_for
from curator.domain.table import Row, Table, absent_before, cell_of, lacks_interface
from curator.services.lineage import decoded, is_test_path
from curator.services.observe import PackageFiles, observe, probe_id
from curator.services.ports import GitObjects, Sandbox
from curator.services.tests_tier import SecondTier, probe_for_test


class RepositoryBudgetSpent(RuntimeError):
    pass


@dataclass
class RepositoryBudget:
    """The sandbox time every table of one repository may spend together."""

    seconds: float
    spent: float = 0.0

    def charge(self, seconds: float) -> None:
        self.spent += seconds
        if self.spent > self.seconds:
            raise RepositoryBudgetSpent(f"the repository's tables spent {self.spent:.0f} of {self.seconds:.0f} sandbox seconds")


@dataclass(frozen=True)
class Columns:
    revisions: tuple[str, ...]
    parents: dict[str, str]
    paths: dict[str, str]
    changes: tuple[FunctionChange, ...]

    def observed(self) -> tuple[str, ...]:
        """Every revision a cell is read at: the columns and each column's parent."""
        return tuple(dict.fromkeys((*self.revisions, *self.parents.values())))


@dataclass(frozen=True)
class ReviewedCommits:
    """The commits of one pull request a review's table compares: the base of the commit a reviewer's comment was
    written on, that commit, the head that merged, and the head's own base."""

    base: str
    seen: str
    head: str
    head_base: str


def parent_path(git: GitObjects, parent: str, path: str, previous: str) -> str:
    """The function's file at a change's parent: the change's own path, or the earlier name when the change renamed it."""
    if git.blob(parent, path) is not None:
        return path
    return previous


def columns(git: GitObjects, lineage: Lineage, horizon: date, limit: int) -> Columns:
    kept = lineage.since(horizon)[-(limit - 1):]
    if not kept:
        return Columns(revisions=(), parents={}, paths={}, changes=())
    paths = {change.sha: change.path for change in kept}
    parents: dict[str, str] = {}
    previous = kept[0].path
    for change in kept:
        info = git.commit(change.sha)
        assert info is not None, f"the lineage names {change.sha}, which git cannot read"
        if info.parents:
            parent = info.parents[0]
            parents[change.sha] = parent
            paths.setdefault(parent, parent_path(git, parent, change.path, previous))
        previous = change.path
    shas = tuple(change.sha for change in kept)
    before = parents.get(kept[0].sha)
    if before is None:
        return Columns(revisions=shas, parents=parents, paths=paths, changes=kept)
    return Columns(revisions=(before, *shas), parents=parents, paths=paths, changes=kept)


def test_files(git: GitObjects, profile: Profile, sha: str) -> tuple[tuple[str, str | None, str], ...]:
    """Each test file a commit changed, as its path, its text before and its text after."""
    info = git.commit(sha)
    assert info is not None
    parent = next(iter(info.parents), None)
    if parent is None:
        return ()
    return edited_tests(git, profile, sha, parent)


def edited_tests(git: GitObjects, profile: Profile, sha: str, parent: str) -> tuple[tuple[str, str | None, str], ...]:
    """Each test file that differs between two commits, as its path, its text at the first and its text at the second."""
    found: list[tuple[str, str | None, str]] = []
    for path in git.changed_paths(sha, parent):
        after = decoded(git.blob(sha, path))
        if is_test_path(path, profile.source) and after is not None:
            found.append((path, decoded(git.blob(parent, path)), after))
    return tuple(found)


def edited_probes(profile: Profile, sha: str, edited: tuple[tuple[str, str | None, str], ...], limit: int) -> tuple[Probe, ...]:
    """The tests a commit added or changed, up to the limit, each run with all of that commit's test files laid over the
    revision."""
    overlay = ProbeOverlay(revision=sha, paths=tuple(sorted(path for path, _, _ in edited)))
    probes: list[Probe] = []
    for path, before, after in edited:
        data = after.encode()
        probes.extend(probe_for_test(test, profile.repository, sha, data, overlay) for test in reader_for(profile.language).changed_tests(path, before, after))
    return tuple(probes[:limit])


def change_inputs(git: GitObjects, profile: Profile, lineage: Lineage, change: FunctionChange, limit: int) -> tuple[tuple[JsonValue, ...], ...]:
    """The literal arguments a change's own new test lines pass to the function."""
    name = lineage.member.rsplit(".", 1)[-1]
    found: list[tuple[JsonValue, ...]] = []
    for _, before, after in test_files(git, profile, change.sha):
        for call in reader_for(profile.language).test_calls(after, name, added_lines(before, after), limit):
            if call.added and call.args not in found:
                found.append(call.args)
    return tuple(found)


def row_key(lineage: Lineage, args: tuple[JsonValue, ...]) -> str:
    return short_id("row", lineage.member, json.dumps(list(args), sort_keys=True))


def harness_probe(target: str, args: tuple[JsonValue, ...]) -> Probe:
    return Probe(
        id=probe_id(target, args, "return"),
        tier="harness",
        target=target,
        args=args,
        self_attrs={},
        read="return",
        asserted=None,
        origin="test_diff",
        origin_ref=None,
        overlay=None,
    )


@dataclass
class TableBuilder:
    git: GitObjects
    profile: Profile
    sandbox: Sandbox
    files: PackageFiles
    tier: SecondTier | None
    limits: LineagePolicy
    repeats: int
    budget: RepositoryBudget
    rows: list[Row] = field(default_factory=list)
    cells: dict[tuple[str, str], str | None] = field(default_factory=dict)
    lacking: set[tuple[str, str]] = field(default_factory=set)

    def timed(self, observed: tuple[Observation, ...], started: float) -> tuple[Observation, ...]:
        self.budget.charge(time.perf_counter() - started)
        return observed

    def harness_rows(self, lineage: Lineage, found: Columns) -> dict[str, tuple[Row, tuple[JsonValue, ...]]]:
        chosen: dict[str, tuple[Row, tuple[JsonValue, ...]]] = {}
        for change in found.changes:
            if not change.tested:
                continue
            for args in change_inputs(self.git, self.profile, lineage, change, self.limits.inputs):
                key = row_key(lineage, args)
                if key not in chosen and len(chosen) < self.limits.inputs:
                    label = ", ".join(json.dumps(value) for value in args)
                    chosen[key] = (Row(key=key, label=label, introduced_by=change.sha, tier="harness", args=args, test=None), args)
        return chosen

    def observe_harness(self, lineage: Lineage, found: Columns, chosen: dict[str, tuple[Row, tuple[JsonValue, ...]]]) -> None:
        for revision in found.observed():
            target = f"{found.paths[revision]}::{lineage.member}"
            probes = tuple(harness_probe(target, args) for _, args in chosen.values())
            if not probes:
                continue
            started = time.perf_counter()
            observed = {observation.probe_id: observation for observation in self.timed(observe(probes, (revision,), self.sandbox, self.files), started)}
            for (row, _), probe in zip(chosen.values(), probes, strict=True):
                self.cells[(row.key, revision)] = cell_of(observed[probe.id], self.repeats, self.profile.packages)

    def unobserved_changes(self, found: Columns, chosen: dict[str, tuple[Row, tuple[JsonValue, ...]]]) -> tuple[FunctionChange, ...]:
        missing: list[FunctionChange] = []
        for change in found.changes:
            if not change.tested:
                continue
            rows = [row for row, _ in chosen.values() if row.introduced_by == change.sha]
            if all(self.cells.get((row.key, revision)) is None for row in rows for revision in found.observed()):
                missing.append(change)
        return tuple(missing)

    def observe_tests(self, change: FunctionChange, found: Columns) -> None:
        self.observe_edited(change.sha, test_files(self.git, self.profile, change.sha), found)

    def observe_edited(self, sha: str, edited: tuple[tuple[str, str | None, str], ...], found: Columns) -> None:
        """The tests a commit edited, each run at every column with that commit's test files laid over it."""
        assert self.tier is not None
        probes = edited_probes(self.profile, sha, edited, self.limits.inputs)
        if not probes:
            return
        started = time.perf_counter()
        observed = self.timed(self.tier.observe(probes, found.observed()), started)
        for probe in probes:
            self.rows.append(Row(key=probe.id, label=probe.target, introduced_by=sha, tier="tests", args=(), test=probe))
        for observation in observed:
            cell = (observation.probe_id, observation.revision)
            self.cells[cell] = cell_of(observation, self.repeats, self.profile.packages)
            if self.cells[cell] is None and lacks_interface(observation, self.repeats):
                self.lacking.add(cell)

    def build(self, lineage: Lineage, horizon: date) -> Table:
        found = columns(self.git, lineage, horizon, self.limits.revisions)
        chosen = self.harness_rows(lineage, found)
        self.observe_harness(lineage, found, chosen)
        self.rows.extend(row for row, _ in chosen.values())
        if self.tier is not None:
            observed_while_budget_lasts(self.unobserved_changes(found, chosen), lambda change: self.observe_tests(change, found))
        tested = tuple(change.sha for change in found.changes if change.tested)
        cells = {**self.cells, **absent_before(found.revisions, found.parents, self.cells, frozenset(self.lacking))}
        return Table(lineage=lineage.key, revisions=found.revisions, parents=found.parents, paths=found.paths, tested=tested, rows=tuple(self.rows), cells=cells)


def review_table(builder: TableBuilder, path: str, member: str, commits: ReviewedCommits) -> Table:
    """One pull request's own tests, as merged, run at its base, at the commit a reviewer saw and at the head that
    merged. A row that flips at the second and passes at the third is behaviour the review corrected."""
    revisions = (commits.base, commits.seen, commits.head)
    parents = {commits.seen: commits.base, commits.head: commits.seen}
    found = Columns(revisions=revisions, parents=parents, paths=dict.fromkeys(revisions, path), changes=())
    builder.observe_edited(commits.head, edited_tests(builder.git, builder.profile, commits.head, commits.head_base), found)
    cells = {**builder.cells, **absent_before(revisions, parents, builder.cells, frozenset(builder.lacking))}
    return Table(lineage=f"{path}::{member}", revisions=revisions, parents=parents, paths=found.paths, tested=(commits.head,), rows=tuple(builder.rows), cells=cells)


def observed_while_budget_lasts(changes: tuple[FunctionChange, ...], observe: Callable[[FunctionChange], None]) -> tuple[FunctionChange, ...]:
    """Each change's own tests run in turn until their budget is spent. The change whose run spent it and every one
    after it stay unobserved, and are returned."""
    for index, change in enumerate(changes):
        try:
            observe(change)
        except BudgetExhausted:
            return changes[index:]
    return ()


def chain_text(found: Consequence) -> str:
    links = ", then ".join(f"{link.trajectory} by {link.sha[:8]}" for link in found.chain)
    return f"{links}, ends {found.end}"


def table_lines(table: Table, lineage: Lineage, limit: int, pair: PairSpan) -> list[str]:
    """The table as text: the revisions, each row's cells and flips, then each behaviour change's trajectory and, for
    a fix or a revert, its chain to today."""
    lines = [f"{table.lineage}: {len(table.rows)} rows over {len(table.revisions)} revisions"]
    lines.append("revisions: " + " ".join(revision[:8] for revision in table.revisions))
    for row in table.rows:
        cells = " | ".join(table.cell(row.key, revision) or "unobserved" for revision in table.revisions)
        flips = [revision[:8] for revision in table.revisions if row.key in table.flips_at(revision)]
        lines.append(f"{row.label}: {cells}  flips at {flips}")
    for found in trajectories(table, lineage, limit, pair):
        match found:
            case Consequence():
                lines.append(f"{found.cut[:8]}: {chain_text(found)}, {len(found.rows)} of {len(found.flipped_at_cut)} rows")
            case Held():
                lines.append(f"{found.cut[:8]}: held, {len(found.flipped_at_cut)} rows flipped")
            case NoConsequence():
                lines.append(f"{found.cut[:8]}: {found.trajectory}, {len(found.flipped_at_cut)} rows flipped")
    return lines
