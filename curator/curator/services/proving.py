"""The scan's proof that an earlier pull request caused what a fix corrects (docs/curator.md, "The scan"): the fix's
own tests run on either side of both changes, and a search through the function's history when no link is the cause."""

from __future__ import annotations

import posixpath
from dataclasses import dataclass, field
from typing import Protocol

from curator.domain.contracts import Observation, Probe
from curator.domain.corrections import Link, MergedPull
from curator.domain.observed import target_path
from curator.domain.profile import Profile
from curator.domain.proof import Cells, Obstacle, State, Unshown, Verdict, decides, decides_revert, fix_unshown, obstacle, proved, state_of, verdict
from curator.domain.readers import reader_for
from curator.domain.scan import TestRow
from curator.domain.table import IMPORT_ERRORS
from curator.domain.test_imports import held_imports, own_attributes
from curator.services.linking import Landed, function_history
from curator.services.ports import GitObjects
from curator.services.table import edited_probes, test_files


class Tests(Protocol):
    def observe(self, probes: tuple[Probe, ...], revisions: tuple[str, ...]) -> tuple[Observation, ...]: ...

    def observe_overlaid(self, probes: tuple[Probe, ...], revision: str, extra: dict[str, bytes], label: str) -> tuple[Observation, ...]: ...


@dataclass(frozen=True)
class Trial:
    """What the tests said of one earlier pull request. `cleared` is whether every deciding test passed right
    after it."""

    link: Link
    verdict: Verdict
    rows: tuple[TestRow, ...]
    cleared: bool = False


@dataclass(frozen=True)
class Proof:
    """Every earlier pull request tried, why the fix's own tests do not show the fix when they do not, and what kept
    tests from running at a revision the answer needed."""

    trials: tuple[Trial, ...]
    unshown: Unshown | None
    obstacle: Obstacle | None = None

    def having(self, wanted: Verdict) -> tuple[Trial, ...]:
        return tuple(trial for trial in self.trials if trial.verdict == wanted)


@dataclass
class Prover:
    git: GitObjects
    profile: Profile
    landed: Landed
    tests: Tests
    repeats: int
    inputs: int
    tries: int
    revisions: int
    probes: dict[str, tuple[Probe, ...]] = field(default_factory=dict)
    ran: dict[tuple[str, str], dict[str, State]] = field(default_factory=dict)
    obstacles: dict[str, Obstacle] = field(default_factory=dict)

    def probes_of(self, sha: str) -> tuple[Probe, ...]:
        if sha not in self.probes:
            self.probes[sha] = edited_probes(self.profile, sha, test_files(self.git, self.profile, sha), self.inputs)
        return self.probes[sha]

    def python_files(self, sha: str) -> dict[str, str]:
        if self.profile.language != "python":
            return {}
        return {path: after for path, _, after in test_files(self.git, self.profile, sha)}

    def own_attributes(self, sha: str) -> frozenset[str]:
        return frozenset(name for text in self.python_files(sha).values() for name in own_attributes(text))

    def support_files(self, sha: str, paths: set[str], revision: str) -> dict[str, bytes]:
        """The other Python files beside a fix's test files that an earlier revision lacks, such as the package file of
        a test folder made since."""
        reader = reader_for(self.profile.language)
        found: dict[str, bytes] = {}
        for folder in sorted({posixpath.dirname(path) for path in paths}):
            for path in self.git.paths(sha, f"{folder}/"):
                if posixpath.dirname(path) != folder or not reader.is_source(path) or reader.is_test_file(path):
                    continue
                data = self.git.blob(sha, path)
                if data is not None and self.git.blob(revision, path) is None:
                    found[path] = data
        return found

    def observed(self, sha: str, probes: tuple[Probe, ...], revision: str) -> tuple[Observation, ...]:
        """The tests at a revision. One whose file could not be imported there runs again with each import held to the
        tests that need it."""
        seen = self.tests.observe(probes, (revision,))
        files = self.python_files(sha)
        stopped = {item.probe_id for item in seen if item.outcome == "errored" and item.exception in IMPORT_ERRORS}
        again = tuple(probe for probe in probes if probe.id in stopped and target_path(probe) in files)
        if not again:
            return seen
        paths = {target_path(probe) for probe in again}
        extra = self.support_files(sha, paths, revision) | {path: held_imports(files[path]).encode() for path in paths}
        repeated = {item.probe_id: item for item in self.tests.observe_overlaid(again, revision, extra, revision)}
        return tuple(repeated.get(item.probe_id, item) for item in seen)

    def states(self, sha: str, revision: str) -> dict[str, State]:
        """How each test the commit `sha` edited runs at a revision, by the test's name."""
        if (sha, revision) not in self.ran:
            probes = self.probes_of(sha)
            found: dict[str, State] = {}
            if probes:
                names = {probe.id: probe.target for probe in probes}
                own = self.own_attributes(sha)
                for seen in self.observed(sha, probes, revision):
                    found[names[seen.probe_id]] = state_of(seen, self.repeats, self.profile.packages, own)
                    if found[names[seen.probe_id]] == "unknown":
                        self.obstacles.setdefault(sha, obstacle(seen))
            self.ran[(sha, revision)] = found
        return self.ran[(sha, revision)]

    def row(self, sha: str, test: str, earlier: MergedPull, later: MergedPull) -> TestRow:
        return TestRow(
            test=test,
            before=self.states(sha, self.landed.parent(earlier))[test],
            after=self.states(sha, earlier.merge_commit)[test],
            parent=self.states(sha, self.landed.parent(later))[test],
            fixed=self.states(sha, later.merge_commit)[test],
        )

    def reverted(self, link: Link, earlier: MergedPull, later: MergedPull) -> Trial | None:
        rows = (self.row(earlier.merge_commit, probe.target, earlier, later) for probe in self.probes_of(earlier.merge_commit))
        shown = tuple(row for row in rows if decides_revert(Cells(before=row.before, after=row.after, parent=row.parent, fixed=row.fixed)))
        if not shown:
            return None
        return Trial(link=link, verdict="reverted", rows=shown)

    def deciding(self, later: MergedPull) -> tuple[tuple[str, ...], Unshown | None]:
        """The fix's tests that fail before it and pass after it, or why there are none."""
        parent = self.states(later.merge_commit, self.landed.parent(later))
        fixed = self.states(later.merge_commit, later.merge_commit)
        unshown = fix_unshown(tuple((parent[test], fixed[test]) for test in parent))
        return tuple(test for test in parent if decides(parent[test], fixed[test])), unshown

    def tried(self, link: Link, earlier: MergedPull, later: MergedPull, tests: tuple[str, ...]) -> Trial:
        """One link judged by the fix's deciding tests. The revision before the earlier change runs only when a test
        fails after it."""
        after = self.states(later.merge_commit, earlier.merge_commit)
        if all(after[test] in ("pass", "absent") for test in tests):
            return Trial(link=link, verdict="not_the_cause", rows=(), cleared=all(after[test] == "pass" for test in tests))
        rows = tuple(self.row(later.merge_commit, test, earlier, later) for test in tests)
        return Trial(link=link, verdict=proved(tuple(verdict(row.before, row.after) for row in rows)), rows=rows)

    def passes(self, later: MergedPull, revision: str, tests: tuple[str, ...]) -> bool | None:
        """Whether any deciding test passes at a revision, or None when none can say."""
        states = [self.states(later.merge_commit, revision)[test] for test in tests]
        if "pass" in states:
            return True
        if "fail" in states:
            return False
        return None

    def searched(self, later: MergedPull, tests: tuple[str, ...]) -> MergedPull | None:
        """The pull request in the function's history where a deciding test goes from passing to failing, found by
        halving. A revision no test can run at gives way to its nearest neighbour, within the limit on revisions."""
        history = function_history(self.landed, later)
        if not history:
            return None
        points = (self.landed.parent(history[0]), *(pull.merge_commit for pull in history))
        read: dict[int, bool | None] = {}

        def at(index: int) -> bool | None:
            if index not in read:
                read[index] = self.passes(later, points[index], tests)
            return read[index]

        low, high = 0, len(points) - 1
        if at(low) is None:
            low = 1
        if at(low) is not True or at(high) is not False:
            return None
        while high - low > 1:
            middle = next((index for index in nearest(low, high) if len(read) < self.revisions and at(index) is not None), None)
            if middle is None:
                return None
            if at(middle):
                low = middle
            else:
                high = middle
        return history[high - 1]

    def prove(self, later: MergedPull, links: tuple[Link, ...]) -> Proof:
        by_number = {pull.number: pull for pull in self.landed.pulls}
        for link in links:
            if link.kind == "revert":
                trial = self.reverted(link, by_number[link.earlier], later)
                if trial is not None:
                    return Proof(trials=(trial,), unshown=None)
        tests, unshown = self.deciding(later)
        if unshown is not None:
            return Proof(trials=(), unshown=unshown, obstacle=self.obstacles.get(later.merge_commit))
        trials: list[Trial] = []
        for link in links[: self.tries]:
            trials.append(self.tried(link, by_number[link.earlier], later, tests))
            if trials[-1].verdict == "broke":
                return Proof(trials=tuple(trials), unshown=None)
        found = self.searched(later, tests)
        if found is not None and all(trial.link.earlier != found.number for trial in trials):
            link = Link(kind="search", earlier=found.number, later=later.number, evidence="its tests go from passing to failing there", issue=None)
            trials.append(self.tried(link, found, later, tests))
        return Proof(trials=tuple(trials), unshown=None, obstacle=self.obstacles.get(later.merge_commit))


def nearest(low: int, high: int) -> tuple[int, ...]:
    """The points strictly between two, the middle one first and the rest by their distance from it."""
    middle = (low + high) // 2
    return tuple(sorted(range(low + 1, high), key=lambda index: (abs(index - middle), index)))
