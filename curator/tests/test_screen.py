"""`curator screen`: a repository's small corrected pairs, counted from git alone to rank repositories worth adding."""

from dataclasses import dataclass
from datetime import date, timedelta

from curator.domain.profile import Source
from curator.domain.screen import Pair, small_pairs
from curator.commands.screen import screen_lines
from curator.services.lineage import FileChanges, lineages
from curator.services.screen import Screen, screen
from tests.test_lineage import START, HistoryGit, change, lineage

HORIZON = date(2019, 1, 1)
SOURCE = Source(repository="example/pkg", default_branch="main", package_roots=("pkg",), test_roots=("tests",))


def sizes(*pairs: tuple[str, int]) -> dict[str, int]:
    return dict(pairs)


def test_a_tested_change_fixed_by_a_tested_change_within_a_year_is_a_pair():
    found = small_pairs(lineage("f", change("a", 0, True), change("b", 200, True)), sizes(("a", 10), ("b", 20)), HORIZON)
    assert found == (Pair(function="pkg/mod.py::f", first="a", later="b", kind="fixed", first_lines=10, later_lines=20),)


def test_a_follow_up_after_a_year_or_an_untested_one_is_no_pair():
    assert small_pairs(lineage("f", change("a", 0, True), change("b", 366, True)), sizes(("a", 10), ("b", 10)), HORIZON) == ()
    assert small_pairs(lineage("f", change("a", 0, True), change("b", 30, False)), sizes(("a", 10), ("b", 10)), HORIZON) == ()


def test_a_revert_counts_whether_or_not_it_is_tested():
    found = small_pairs(lineage("f", change("a1234567", 0, False), change("b", 30, False, reverts="a1234567")), sizes(("a1234567", 5), ("b", 5)), HORIZON)
    assert [(pair.first, pair.kind) for pair in found] == [("a1234567", "reverted")]


def test_either_commit_past_sixty_changed_lines_makes_no_pair():
    assert small_pairs(lineage("f", change("a", 0, True), change("b", 30, True)), sizes(("a", 61), ("b", 10)), HORIZON) == ()
    assert small_pairs(lineage("f", change("a", 0, True), change("b", 30, True)), sizes(("a", 10), ("b", 61)), HORIZON) == ()


def test_a_change_before_the_horizon_starts_no_pair():
    late = START.date() + timedelta(days=1)
    assert small_pairs(lineage("f", change("a", 0, True), change("b", 30, True)), sizes(("a", 1), ("b", 1)), late) == ()


def test_each_change_pairs_once_with_its_first_follow_up():
    found = small_pairs(lineage("f", change("a", 0, True), change("b", 30, True), change("c", 60, True)), sizes(("a", 1), ("b", 1), ("c", 1)), HORIZON)
    assert [(pair.first, pair.later) for pair in found] == [("a", "b"), ("b", "c")]


def test_the_screen_measures_each_commit_s_change_to_the_function_s_file():
    git = HistoryGit(
        texts={
            "c1": "def strip(url):\n    return url\n",
            "c2": "def strip(url):\n    return url.strip()\n",
            "c3": "def strip(url):\n    return url.strip('/')\n",
        },
        tests={"c2": ("", "def test_strip():\n    assert strip(' a') == 'a'\n"), "c3": ("", "def test_strip():\n    assert strip('/a') == 'a'\n")},
        order=("c1", "c2", "c3"),
    )
    found = screen(git, SOURCE, HORIZON)
    assert found.functions == 1
    assert [(pair.first, pair.later, pair.first_lines, pair.later_lines) for pair in found.pairs] == [("c2", "c3", 2, 2)]


def test_the_report_heads_with_the_count_then_lists_each_pair():
    pair = Pair(function="pkg/mod.py::f", first="a" * 40, later="b" * 40, kind="fixed", first_lines=3, later_lines=4)
    assert screen_lines(SOURCE, Screen(functions=9, pairs=(pair,))) == [
        "example/pkg\t1 small corrected pairs over 9 functions",
        f"pkg/mod.py::f\t{'a' * 8}\t{'b' * 8}\tfixed\t3 and 4 lines",
    ]


@dataclass
class CountingGit(HistoryGit):
    reads: int = 0

    def blob(self, commit: str, path: str) -> bytes | None:
        self.reads += 1
        return super().blob(commit, path)


def test_functions_sharing_a_commit_measure_its_file_once():
    texts = {
        "c1": "def a(x):\n    return x\n\ndef b(x):\n    return x\n",
        "c2": "def a(x):\n    return x + 1\n\ndef b(x):\n    return x + 1\n",
    }
    git = CountingGit(texts=texts, tests={}, order=("c1", "c2"))
    found = lineages(git, SOURCE, "c2", ())
    git.reads = 0
    changes = FileChanges(git=git)
    for lineage in found:
        changes.sizes(lineage)
    assert git.reads == 3
