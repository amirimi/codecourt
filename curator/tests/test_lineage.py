"""A function's lineage and its ranking, read from git alone (rulebook 4)."""

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

from curator.domain.lineage import FunctionChange, Lineage, function_change, function_trees, interest, ranked, suite_edit
from curator.adapters.package_data import profile_file
from curator.domain.profile import load_profile
from curator.services.lineage import lineages
from curator.services.ports import CommitInfo, FileCommit, TagRef


HORIZON = date(2019, 1, 1)
START = datetime(2020, 1, 1, tzinfo=UTC)


def change(sha: str, days: int, tested: bool, assertion: bool = False, reverts: str | None = None, subject: str = "Change") -> FunctionChange:
    return FunctionChange(
        sha=sha,
        path="pkg/mod.py",
        kind="changed",
        committed_at=START + timedelta(days=days),
        subject=subject,
        tested=tested,
        assertion_changed=assertion,
        reverts=reverts,
        is_revert=reverts is not None,
    )


def lineage(member: str, *changes: FunctionChange) -> Lineage:
    return Lineage(path="pkg/mod.py", member=member, changes=changes)


def test_a_docstring_or_formatting_edit_is_not_a_change_and_a_body_edit_is():
    plain = function_trees("def f(x):\n    return x + 1\n")
    documented = function_trees('def f(x):\n    """Add one."""\n    return x  +  1\n')
    changed = function_trees("def f(x):\n    return x + 2\n")
    assert plain == documented
    assert plain != changed


def test_methods_are_named_by_their_class_and_a_broken_file_names_nothing():
    assert set(function_trees("class A:\n    def run(self):\n        pass\n\ndef top():\n    pass\n")) == {"A.run", "top"}
    assert function_trees("def broken(:\n") == {}


def test_a_change_is_tested_when_its_commit_edits_a_test_line_naming_the_function():
    edit = suite_edit((("def test_old():\n    assert strip(1) is True\n", "def test_old():\n    assert strip(1) is False\n"),))
    found = function_change("abc", "pkg/mod.py", "changed", START, "Fix strip\n\nbody", "Mixin.strip", edit)
    assert found.tested
    assert found.assertion_changed
    assert found.subject == "Fix strip"
    untouched = function_change("abc", "pkg/mod.py", "changed", START, "Refactor", "Mixin.other", edit)
    assert not untouched.tested


def test_a_revert_is_read_from_its_message():
    found = function_change("def", "pkg/mod.py", "changed", START, 'Revert "Add trusted domains"\n\nThis reverts commit 1234567890abcdef.', "f", suite_edit(()))
    assert found.is_revert
    assert found.reverts == "1234567890abcdef"


def test_ranking_puts_a_revert_first_then_a_changed_assertion_then_a_quick_follow_up_then_the_count():
    reverted = lineage("reverted", change("a1", 0, True), change("a2", 900, False, reverts="a1"))
    asserted = lineage("asserted", change("b1", 0, True, assertion=True))
    quick = lineage("quick", change("c1", 0, True), change("c2", 100, True))
    many = lineage("many", change("d1", 0, True), change("d2", 500, True), change("d3", 1000, True))
    untested = lineage("untested", change("e1", 0, False))
    order = [found.member for found in ranked((many, untested, quick, asserted, reverted), HORIZON, {})]
    assert order == ["reverted", "asserted", "quick", "many"]


def test_ranking_puts_the_most_small_corrected_pairs_first_and_the_interest_keys_break_ties():
    reverted = lineage("reverted", change("a1", 0, True), change("a2", 900, False, reverts="a1"))
    paired = lineage("paired", change("b1", 0, True), change("b2", 30, True))
    plain = lineage("plain", change("c1", 0, True))
    pairs = {paired.key: 2, reverted.key: 1}
    assert [found.member for found in ranked((plain, reverted, paired), HORIZON, pairs)] == ["paired", "reverted", "plain"]


def test_only_changes_since_the_horizon_count():
    old = lineage("old", FunctionChange(sha="x", path="pkg/mod.py", kind="changed", committed_at=datetime(2015, 1, 1, tzinfo=UTC), subject="Old", tested=True, assertion_changed=True, reverts=None, is_revert=False))
    assert interest(old, HORIZON).tested == 0
    assert ranked((old,), HORIZON, {}) == ()


@dataclass
class HistoryGit:
    """A repository whose one file has a given text at each commit, and whose test file changes beside it."""

    texts: dict[str, str]
    tests: dict[str, tuple[str, str]]
    order: tuple[str, ...]

    def commit(self, sha: str) -> CommitInfo | None:
        index = self.order.index(sha)
        parents: tuple[str, ...] = ()
        if index > 0:
            parents = (self.order[index - 1],)
        return CommitInfo(sha=sha, parents=parents, tree="0" * 40, message=f"Commit {sha}", committed_at=START + timedelta(days=index * 30))

    def blob(self, commit: str, path: str) -> bytes | None:
        if path == "tests/test_mod.py":
            pair = self.tests.get(commit)
            if pair is None:
                return None
            return pair[1].encode()
        return self.texts[commit].encode()

    def changed_paths(self, commit: str, parent: str) -> tuple[str, ...]:
        if commit in self.tests:
            return ("pkg/mod.py", "tests/test_mod.py")
        return ("pkg/mod.py",)

    def merge_base(self, left: str, right: str) -> str | None:
        return None

    def is_ancestor(self, ancestor: str, descendant: str) -> bool:
        return False

    def pull_head(self, number: int) -> str | None:
        return None

    def tags(self, pattern: str) -> tuple[TagRef, ...]:
        return ()

    def commits_between(self, base: str, head: str) -> tuple[str, ...]:
        return ()

    def paths(self, commit: str, prefix: str) -> tuple[str, ...]:
        return ("pkg/mod.py",)

    def head(self, branch: str) -> str:
        return self.order[-1]

    def file_log(self, head: str, path: str) -> tuple[FileCommit, ...]:
        return tuple(FileCommit(sha=sha, path=path) for sha in self.order)


def test_a_lineage_records_creation_then_each_tree_change_with_its_tests():
    git = HistoryGit(
        texts={
            "c1": "def keep(x):\n    return x\n",
            "c2": "def keep(x):\n    return x\n\ndef strip(url):\n    return True\n",
            "c3": "def keep(x):\n    return x\n\ndef strip(url):\n    # a comment\n    return True\n",
            "c4": "def keep(x):\n    return x\n\ndef strip(url):\n    return url.startswith('https')\n",
        },
        tests={"c4": ("", "def test_strip():\n    assert strip('https://a') is True\n")},
        order=("c1", "c2", "c3", "c4"),
    )
    profile = load_profile(profile_file("psf-requests")).model_copy(update={"package_roots": ("pkg",), "test_roots": ("tests",)})
    found = {item.member: item for item in lineages(git, profile.source, "c4", ())}
    assert [(item.sha, item.kind, item.tested) for item in found["strip"].changes] == [("c2", "created", False), ("c4", "changed", True)]
    assert [item.sha for item in found["keep"].changes] == ["c1"]


def test_ranking_the_same_lineages_in_any_order_gives_the_same_list():
    first = lineage("b", change("b1", 0, True))
    second = lineage("a", change("a1", 0, True))
    assert ranked((first, second), HORIZON, {}) == ranked((second, first), HORIZON, {})
    assert [found.member for found in ranked((first, second), HORIZON, {})] == ["a", "b"]
