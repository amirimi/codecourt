"""The behavioural walk over hand-built histories. The reference result runs in test_assemble.py."""

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from curator.domain.attribution import Limits, WalkEnd, combine, walk
from curator.domain.contracts import Observation


LIMITS = Limits(commits=300, months=36, repeats=2)
TARGET = "pkg/mod.py"
START = datetime(2020, 6, 1, tzinfo=UTC)


def observed(commit: str, outcome: str, value: object, repeats: int) -> Observation:
    return Observation(id=f"ob_{commit}", probe_id="p", revision=commit, outcome=outcome, value=value, exception=None, detail=None, lines=(), used={TARGET: ((1, 2),), "pkg/util.py": ()}, harness_sha256="h", image="i", environment=None, repeats=repeats)


@dataclass
class FakeHistory:
    """Commits by name: parents, the paths each changed against each parent, and the value a run would give."""

    graph: dict[str, tuple[str, ...]]
    values: dict[str, tuple[str, object]]
    changes: dict[tuple[str, str], tuple[str, ...]] = field(default_factory=dict)
    runs: list[str] = field(default_factory=list)
    repeats: dict[str, int] = field(default_factory=dict)
    confounds: set[tuple[str, str]] = field(default_factory=set)

    def observe(self, commit: str) -> Observation:
        self.runs.append(commit)
        outcome, value = self.values[commit]
        return observed(commit, outcome, value, self.repeats.get(commit, 2))

    def parents(self, commit: str) -> tuple[str, ...]:
        return self.graph[commit]

    def changed(self, commit: str, parent: str) -> tuple[str, ...]:
        return self.changes.get((commit, parent), (TARGET,))

    def committed_at(self, commit: str) -> datetime:
        return START - timedelta(days=100 - int(commit.removeprefix("c")))

    def confounded(self, commit: str, parent: str) -> bool:
        return (commit, parent) in self.confounds


def test_a_commit_that_creates_the_target_already_stripping_is_introduced_with_target():
    history = FakeHistory(graph={"c3": ("c2",), "c2": ("c1",), "c1": ("c0",), "c0": ()}, values={"c3": ("value", True), "c2": ("value", True), "c1": ("value", True), "c0": ("absent", None)})
    end = walk("c3", TARGET, frozenset(), history, LIMITS)
    assert (end.result, end.commit, end.path) == ("introduced_with_target", "c1", ("c3", "c2", "c1"))


def test_a_commit_whose_parent_kept_is_regressed():
    history = FakeHistory(graph={"c2": ("c1",), "c1": ("c0",), "c0": ()}, values={"c2": ("value", True), "c1": ("value", True), "c0": ("value", False)})
    assert walk("c2", TARGET, frozenset(), history, LIMITS).commit == "c1"
    assert walk("c2", TARGET, frozenset(), history, LIMITS).result == "regressed"


def test_a_commit_that_changed_no_relevant_file_takes_its_childs_value_without_a_run():
    history = FakeHistory(
        graph={"c3": ("c2",), "c2": ("c1",), "c1": ("c0",), "c0": ()},
        values={"c3": ("value", True), "c1": ("value", True), "c0": ("value", False)},
        changes={("c3", "c2"): ("README.md",), ("c2", "c1"): ("pkg/util.py",)},
    )
    end = walk("c3", TARGET, frozenset(), history, LIMITS)
    assert end.commit == "c1" and history.runs == ["c3", "c1", "c0"] and end.probed == 3


def test_a_merge_whose_second_parent_carries_the_behaviour_is_followed():
    history = FakeHistory(
        graph={"c4": ("c3",), "c3": ("c2", "c9"), "c2": ("c0",), "c9": ("c0",), "c0": ()},
        values={"c4": ("value", True), "c3": ("value", True), "c2": ("value", False), "c9": ("value", True), "c0": ("value", False)},
    )
    end = walk("c4", TARGET, frozenset(), history, LIMITS)
    assert (end.result, end.commit, end.path) == ("regressed", "c9", ("c4", "c3", "c9"))


def test_both_sides_carrying_follows_the_first_parent():
    history = FakeHistory(
        graph={"c3": ("c2", "c9"), "c2": ("c0",), "c9": ("c0",), "c0": ()},
        values={"c3": ("value", True), "c2": ("value", True), "c9": ("value", True), "c0": ("value", False)},
    )
    assert walk("c3", TARGET, frozenset(), history, LIMITS).commit == "c2"


def test_a_walk_past_the_limit_gives_predates_window():
    graph = {f"c{index}": (f"c{index - 1}",) for index in range(1, 6)}
    graph["c0"] = ()
    history = FakeHistory(graph=graph, values={commit: ("value", True) for commit in graph})
    assert walk("c5", TARGET, frozenset(), history, Limits(commits=3, months=36, repeats=2)).result == "predates_window"


def test_more_than_five_unknown_outcomes_give_unstable():
    graph = {f"c{index}": (f"c{index - 1}",) for index in range(1, 9)}
    graph["c0"] = ()
    values = {commit: ("harness_error", None) for commit in graph}
    values["c8"] = ("value", True)
    assert walk("c8", TARGET, frozenset(), FakeHistory(graph=graph, values=values), LIMITS).result == "unstable"


def test_repeats_that_disagree_make_a_value_unknown():
    history = FakeHistory(graph={"c2": ("c1",), "c1": ("c0",), "c0": ()}, values={"c2": ("value", True), "c1": ("value", False), "c0": ("value", False)}, repeats={"c1": 1})
    assert walk("c2", TARGET, frozenset(), history, LIMITS).commit == "c1"


def test_two_probes_that_end_at_different_commits_give_ambiguous():
    first = WalkEnd(result="regressed", commit="c1", probed=2, path=("c2", "c1"))
    second = WalkEnd(result="regressed", commit="c2", probed=1, path=("c2",))
    assert combine((first, second), ("p1", "p2"), 3).result == "ambiguous"
    agreed = combine((first, first), ("p1", "p2"), 3)
    assert (agreed.result, agreed.commit, agreed.probed) == ("regressed", "c1", 3)


def test_a_parent_that_differs_only_by_its_environment_ends_the_walk_as_a_confound():
    history = FakeHistory(graph={"c3": ("c2",), "c2": ("c1",), "c1": ()}, values={"c3": ("failed", None), "c2": ("failed", None), "c1": ("passed", None)}, confounds={("c2", "c1")})
    end = walk("c3", TARGET, frozenset(), history, LIMITS)
    assert (end.result, end.commit) == ("environment_confound", "c2")


def test_a_change_to_an_always_relevant_file_is_probed():
    history = FakeHistory(graph={"c3": ("c2",), "c2": ("c1",), "c1": ()}, values={"c3": ("failed", None), "c2": ("failed", None), "c1": ("passed", None)}, changes={("c3", "c2"): ("setup.py",), ("c2", "c1"): ("docs/x.md",)})
    walk("c3", TARGET, frozenset({"setup.py"}), history, LIMITS)
    assert history.runs == ["c3", "c2"]
    unaware = FakeHistory(graph=history.graph, values=history.values, changes=history.changes)
    walk("c3", TARGET, frozenset(), unaware, LIMITS)
    assert unaware.runs == ["c3"]
