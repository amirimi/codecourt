"""The behavioural walk of docs/curator.md section 7, over callbacks so it stays pure.

From the fix's base, where a discriminating probe shows the behaviour the fix removed, the walk steps to the parent
that carries the same value, the first parent when both do, until every parent differs. Values are cached by commit,
and a parent whose relevant files did not change takes its child's value without a run. `absent` and
`unharnessable` are values like any other. A `harness_error`, a `timeout` or a run whose repeats disagreed is
unknown: the walk passes through it when no parent is known to carry the value, and more than five give `unstable`.

When every parent differs, the history is asked whether a parent's value changes only with its environment. A tier-2
history runs the parent's code in the commit's environment, and a value that then matches the commit's ends the walk
with `environment_confound`. The tier-1 harness has no environment, and its history never says so."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal, Protocol

from pydantic import JsonValue

from curator.domain.contracts import Attribution, Frozen, Observation


UNKNOWN_LIMIT = 5

WalkResult = Literal["regressed", "introduced_with_target", "predates_window", "unstable", "environment_confound"]


class Limits(Frozen):
    commits: int
    months: int
    repeats: int


class History(Protocol):
    def observe(self, commit: str) -> Observation: ...

    def parents(self, commit: str) -> tuple[str, ...]: ...

    def changed(self, commit: str, parent: str) -> tuple[str, ...]: ...

    def committed_at(self, commit: str) -> datetime: ...

    def confounded(self, commit: str, parent: str) -> bool: ...


@dataclass(frozen=True)
class WalkEnd:
    result: WalkResult
    commit: str | None
    probed: int
    path: tuple[str, ...]


def months_before(moment: datetime, months: int) -> datetime:
    index = moment.year * 12 + moment.month - 1 - months
    year, month = divmod(index, 12)
    day = min(moment.day, 28)
    return moment.replace(year=year, month=month + 1, day=day)


def value_key(observation: Observation) -> tuple[str, JsonValue, str | None]:
    return (observation.outcome, observation.value, observation.exception)


def unknown(observation: Observation, limits: Limits) -> bool:
    return observation.outcome in ("harness_error", "timeout") or observation.repeats < limits.repeats


@dataclass
class Walk:
    target_path: str
    always: frozenset[str]
    history: History
    limits: Limits
    cache: dict[str, Observation] = field(default_factory=dict)
    probed: int = 0
    unknowns: set[str] = field(default_factory=set)

    def relevant(self, commit: str) -> set[str]:
        return {self.target_path, *self.always, *self.cache[commit].used}

    def value(self, commit: str, child: str | None) -> Observation:
        if commit in self.cache:
            return self.cache[commit]
        if child is not None and not self.relevant(child) & set(self.history.changed(child, commit)):
            self.cache[commit] = self.cache[child]
            return self.cache[commit]
        self.cache[commit] = self.history.observe(commit)
        self.probed += 1
        return self.cache[commit]

    def end(self, result: WalkResult, commit: str | None, path: list[str]) -> WalkEnd:
        return WalkEnd(result=result, commit=commit, probed=self.probed, path=tuple(path))

    def began(self, commit: str, parents: tuple[str, ...], path: list[str]) -> WalkEnd:
        """Every parent differs, so this commit began the behaviour, unless a parent differs only by its environment. It
        created the target when no parent had it."""
        if any(self.history.confounded(commit, parent) for parent in parents):
            return self.end("environment_confound", commit, path)
        if all(self.value(parent, commit).outcome == "absent" for parent in parents):
            return self.end("introduced_with_target", commit, path)
        return self.end("regressed", commit, path)

    def run(self, start: str) -> WalkEnd:
        want = value_key(self.value(start, None))
        earliest = months_before(self.history.committed_at(start), self.limits.months)
        commit = start
        path = [start]
        for _ in range(self.limits.commits):
            parents = self.history.parents(commit)
            carrying, passing = self.split(commit, parents, want)
            if len(self.unknowns) > UNKNOWN_LIMIT:
                return self.end("unstable", None, path)
            following = carrying or passing
            if not following:
                return self.began(commit, parents, path)
            commit = following[0]
            path.append(commit)
            if self.history.committed_at(commit) < earliest:
                return self.end("predates_window", None, path)
        return self.end("predates_window", None, path)

    def split(self, commit: str, parents: tuple[str, ...], want: tuple[str, JsonValue, str | None]) -> tuple[list[str], list[str]]:
        carrying: list[str] = []
        passing: list[str] = []
        for parent in parents:
            observed = self.value(parent, commit)
            if unknown(observed, self.limits):
                self.unknowns.add(parent)
                passing.append(parent)
            elif value_key(observed) == want:
                carrying.append(parent)
        return carrying, passing


def walk(start: str, target_path: str, always: frozenset[str], history: History, limits: Limits) -> WalkEnd:
    return Walk(target_path=target_path, always=always, history=history, limits=limits).run(start)


def combine(ends: tuple[WalkEnd, ...], probes: tuple[str, ...], probed: int) -> Attribution:
    """One attribution from the walks of every discriminating probe: two walks ending at different commits are
    ambiguous, and any unstable or out-of-window walk decides the result."""
    assert ends, "attribution needs at least one walk"
    for result in ("unstable", "environment_confound", "predates_window"):
        stopped = [end for end in ends if end.result == result]
        if stopped:
            return Attribution(result=stopped[0].result, commit=None, pull=None, probes=probes, probed=probed, path=stopped[0].path)
    commits = {end.commit for end in ends}
    if len(commits) > 1:
        return Attribution(result="ambiguous", commit=None, pull=None, probes=probes, probed=probed, path=())
    first = ends[0]
    return Attribution(result=first.result, commit=first.commit, pull=None, probes=probes, probed=probed, path=first.path)
