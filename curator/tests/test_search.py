"""`curator search`: pairs of merged pull requests where the later one corrects the earlier, kept when git shows both
are small and the later one is tested."""

import argparse
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta

import pytest

from curator.commands.building import function_lineage
from curator.adapters.package_data import profile_file
from curator.commands.search import search_lines, searched_source
from curator.commands.wiring import CommandStopped
from curator.domain.corrections import IssueText, Link, MergedPull, pair_key
from curator.domain.profile import Source, load_profile
from curator.services.lineage import FileChanges, lineages
from curator.services.search import Searched, pair_lineage, search
from tests.test_lineage import HistoryGit

HORIZON = date(2019, 1, 1)
SOURCE = Source(repository="example/pkg", default_branch="main", package_roots=("pkg",), test_roots=("tests",), language="python")
MERGED = datetime(2024, 1, 1, tzinfo=UTC)
BASE = "def strip(url):\n    return url\n"
BROKEN = "def strip(url):\n    return url.strip('/')\n"
FIXED = "def strip(url):\n    return url.lstrip('/')\n"
FIX_TEST = ("", "def test_strip():\n    assert strip('/a/') == 'a/'\n")


@dataclass
class BranchGit(HistoryGit):
    """A history whose commits all sit on the default branch, except those named off it."""

    off_branch: frozenset[str] = frozenset()

    def is_ancestor(self, ancestor: str, descendant: str) -> bool:
        return ancestor in self.order and ancestor not in self.off_branch


@dataclass
class Texts:
    pulls: tuple[MergedPull, ...]
    issues: dict[int, str] = field(default_factory=dict)
    read: list[int] = field(default_factory=list)

    def merged_pulls(self) -> tuple[MergedPull, ...]:
        return self.pulls

    labels: dict[int, tuple[str, ...]] = field(default_factory=dict)

    def issue(self, number: int) -> IssueText | None:
        self.read.append(number)
        text = self.issues.get(number)
        if text is None:
            return None
        return IssueText(text=text, labels=self.labels.get(number, ()), is_pull=False)


def merged(number: int, sha: str, days: int, title: str = "Change", body: str = "", labels: tuple[str, ...] = ()) -> MergedPull:
    return MergedPull(number=number, title=title, body=body, labels=labels, merged_at=MERGED + timedelta(days=days), merge_commit=sha, head=sha)


def history(broken: str = BROKEN, tests: dict[str, tuple[str, str]] | None = None, off_branch: frozenset[str] = frozenset()) -> BranchGit:
    found = tests
    if found is None:
        found = {"mb": FIX_TEST}
    return BranchGit(texts={"base": BASE, "ma": broken, "mb": FIXED}, tests=found, order=("base", "ma", "mb"), off_branch=off_branch)


EARLIER = merged(12, "ma", 0, "Strip slashes")
LATER = merged(40, "mb", 30, "Keep the trailing slash", "This fixes a regression from #12.")


def test_a_named_correction_of_a_small_change_by_a_small_tested_fix_is_a_pair():
    found = search(history(), Texts(pulls=(EARLIER, LATER)), SOURCE, HORIZON)
    assert [(pair.link.kind, pair.key, pair.earlier_lines, pair.later_lines) for pair in found.pairs] == [("named", pair_key("pkg/mod.py", "strip", "ma", "mb"), 2, 2)]
    assert (found.pulls, found.on_branch, found.fixes) == (2, 2, 1)


UNNAMED_TEST = ("", "def test_a_request_keeps_its_path():\n    assert get('/a/') == 'a/'\n")


@pytest.mark.parametrize("tests", [{"mb": UNNAMED_TEST}, {"ma": UNNAMED_TEST}, {"ma": FIX_TEST}])
def test_a_text_link_makes_a_pair_when_either_change_edits_any_test(tests):
    git = history(tests=tests)
    found = search(git, Texts(pulls=(EARLIER, LATER)), SOURCE, HORIZON)
    assert [(pair.link.earlier, pair.link.later) for pair in found.pairs] == [(12, 40)]
    assert found.losses == ()
    lineage = pair_lineage(git, SOURCE, "pkg/mod.py", "strip", ("ma", "mb"))
    assert lineage is not None
    assert {change.sha for change in lineage.changes if change.tested} == set(tests)
    assert found.pairs[0].lineage() == lineage


def test_a_fix_whose_test_names_the_function_leaves_the_earlier_change_as_it_was():
    git = history(tests={"ma": UNNAMED_TEST, "mb": FIX_TEST})
    lineage = pair_lineage(git, SOURCE, "pkg/mod.py", "strip", ("ma", "mb"))
    assert lineage is not None
    assert [(change.sha, change.tested) for change in lineage.changes] == [("ma", False), ("mb", True)]


def test_an_untested_fix_is_no_candidate_and_its_issues_are_never_read():
    texts = Texts(pulls=(EARLIER, merged(40, "mb", 30, "Keep the slash", "Fixes #99")))
    found = search(history(tests={}), texts, SOURCE, HORIZON)
    assert found.pairs == ()
    assert found.fixes == 0
    assert texts.read == []


def test_an_earlier_change_past_sixty_changed_lines_makes_no_pair():
    large = "def strip(url):\n" + "".join(f"    url = url  # {index}\n" for index in range(70)) + "    return url.strip('/')\n"
    found = search(history(broken=large), Texts(pulls=(EARLIER, LATER)), SOURCE, HORIZON)
    assert found.pairs == ()


def test_an_earlier_change_before_the_horizon_makes_no_pair():
    found = search(history(), Texts(pulls=(EARLIER, LATER)), SOURCE, date(2024, 1, 2))
    assert found.pairs == ()


def test_a_pull_merged_off_the_default_branch_makes_no_pair():
    found = search(history(off_branch=frozenset({"ma"})), Texts(pulls=(EARLIER, LATER)), SOURCE, HORIZON)
    assert found.on_branch == 1
    assert found.pairs == ()


def test_an_issue_the_fix_names_links_it_to_the_pull_the_issue_blames():
    later = merged(40, "mb", 30, "Keep the trailing slash", "Fixes issue #6711.")
    texts = Texts(pulls=(EARLIER, later), issues={6711: "Stripping broke URLs\nThe change in #12 introduced it."})
    found = search(history(), texts, SOURCE, HORIZON)
    assert [(pair.link.kind, pair.link.issue) for pair in found.pairs] == [("issue", 6711)]
    assert texts.read == [6711]
    assert found.issues == 1


def test_the_pair_s_lineage_holds_the_two_merge_commits_with_the_fix_tested():
    found = pair_lineage(history(), SOURCE, "pkg/mod.py", "strip", ("ma", "mb"))
    assert found is not None
    assert [(change.sha, change.tested) for change in found.changes] == [("ma", False), ("mb", True)]


def test_a_pair_whose_function_is_gone_at_either_commit_has_no_lineage():
    assert pair_lineage(history(), SOURCE, "pkg/mod.py", "missing", ("ma", "mb")) is None


def test_a_pair_key_names_the_pair_s_lineage_and_a_function_key_the_whole_history():
    paired, pair = function_lineage(history(), SOURCE, pair_key("pkg/mod.py", "strip", "ma", "mb"))
    assert pair == ("ma", "mb")
    assert [change.sha for change in paired.changes] == ["ma", "mb"]
    whole, pair = function_lineage(history(), SOURCE, "pkg/mod.py::strip")
    assert pair is None
    assert [change.sha for change in whole.changes] == ["base", "ma", "mb"]


def test_a_pair_key_whose_commits_leave_the_function_alone_stops_the_command():
    with pytest.raises(CommandStopped):
        function_lineage(history(), SOURCE, pair_key("pkg/mod.py", "strip", "base", "mb"))


def test_the_report_lists_links_then_pairs_then_the_counts():
    found = search(history(), Texts(pulls=(EARLIER, LATER)), SOURCE, HORIZON)
    link = Link(kind="named", earlier=12, later=40, evidence="This fixes a regression from #12.", issue=None)
    assert found.links == (link,)
    assert search_lines(SOURCE, found) == [
        "example/pkg\tlink\tnamed\t#12\t#40\t-\tThis fixes a regression from #12.",
        f"example/pkg\tpair\tnamed\t#12\t#40\t{pair_key('pkg/mod.py', 'strip', 'ma', 'mb')}\t2 and 2 lines",
        "example/pkg\t1 mentions of an earlier pull request, 1 paired, 0 dropped",
        "example/pkg\t2 merged pull requests, 2 on main since 2019-01-01, 1 candidate fixes, 0 issues read, 1 links, 1 pairs",
    ]


def test_an_empty_search_reports_only_its_counts():
    assert search_lines(SOURCE, Searched(horizon=HORIZON, pulls=0, on_branch=0, fixes=0, issues=0, links=(), pairs=(), losses=())) == [
        "example/pkg\t0 mentions of an earlier pull request, 0 paired, 0 dropped",
        "example/pkg\t0 merged pull requests, 0 on main since 2019-01-01, 0 candidate fixes, 0 issues read, 0 links, 0 pairs",
    ]


LARGE = "def strip(url):\n" + "".join(f"    url = url  # {index}\n" for index in range(70)) + "    return url.strip('/')\n"
ELSEWHERE = BASE + "\ndef join(a, b):\n    return a + b\n"


@pytest.mark.parametrize(
    ("git", "later_days", "reason"),
    [
        (history(), 0, "not_earlier"),
        (BranchGit(texts={"base": BASE, "ma": BROKEN, "mb": BROKEN}, tests={}, order=("base", "ma", "mb")), 30, "fix_edits_no_function"),
        (BranchGit(texts={"base": BASE, "ma": BASE, "mb": FIXED}, tests={}, order=("base", "ma", "mb")), 30, "earlier_edits_no_function"),
        (BranchGit(texts={"base": BASE, "ma": ELSEWHERE, "mb": ELSEWHERE.replace("return url", "return url.lstrip('/')")}, tests={}, order=("base", "ma", "mb")), 30, "no_shared_function"),
        (history(broken=LARGE), 30, "over_sixty_lines"),
        (history(tests={}), 30, "no_edited_test"),
    ],
)
def test_a_mention_that_makes_no_pair_is_dropped_for_the_first_rule_it_fails(git, later_days, reason):
    later = merged(40, "mb", later_days, "Keep the trailing slash", "This fixes a regression from #12.")
    found = search(git, Texts(pulls=(EARLIER, later)), SOURCE, HORIZON)
    assert found.pairs == ()
    assert [(loss.reason, loss.link.earlier, loss.link.later) for loss in found.losses] == [(reason, 12, 40)]


def test_a_copied_fix_makes_no_pair_while_the_fix_it_copies_does():
    git = BranchGit(texts={"base": BASE, "ma": BROKEN, "mb": FIXED, "mc": BROKEN, "md": FIXED}, tests={"mb": FIX_TEST, "md": FIX_TEST}, order=("base", "ma", "mb", "mc", "md"))
    copy = merged(41, "md", 31, "[PR #40/mb backport][1.2] Keep the trailing slash", "This fixes a regression from #12.")
    found = search(git, Texts(pulls=(EARLIER, LATER, copy)), SOURCE, HORIZON)
    assert {(pair.link.earlier, pair.link.later) for pair in found.pairs} == {(12, 40)}
    assert [(loss.link.earlier, loss.link.later, loss.reason) for loss in found.losses] == [(12, 41, "copied_fix")]


def test_a_copy_of_the_earlier_change_itself_makes_no_pair():
    copy = merged(40, "mb", 30, "Backport #12 to 1.2", "Fixes the regression as #12 did.")
    found = search(history(), Texts(pulls=(EARLIER, copy)), SOURCE, HORIZON)
    assert found.pairs == ()
    assert [loss.reason for loss in found.losses] == ["copied_fix"]


def test_a_copy_that_holds_the_only_link_to_the_change_it_corrects_makes_the_pair():
    git = BranchGit(texts={"base": BASE, "ma": BROKEN, "mb": FIXED, "mc": BROKEN, "md": FIXED}, tests={"mb": FIX_TEST, "md": FIX_TEST}, order=("base", "ma", "mb", "mc", "md"))
    original = merged(40, "mb", 30, "Keep the trailing slash")
    copy = merged(41, "md", 31, "[PR #40/mb backport][1.2] Keep the trailing slash", "This fixes a regression from #12.")
    found = search(git, Texts(pulls=(EARLIER, original, copy)), SOURCE, HORIZON)
    assert {(pair.link.earlier, pair.link.later) for pair in found.pairs} == {(12, 41)}


def test_a_pair_named_twice_is_one_dropped_mention_that_keeps_its_most_direct_link():
    later = merged(40, "mb", 30, "Revert the strip from #12", "Reverts example/pkg#12")
    found = search(history(tests={}), Texts(pulls=(EARLIER, later)), SOURCE, HORIZON)
    assert [(loss.link.kind, loss.reason) for loss in found.losses] == [("revert", "no_edited_test")]


def test_the_report_says_how_many_mentions_each_rule_dropped():
    found = search(history(tests={}), Texts(pulls=(EARLIER, LATER)), SOURCE, HORIZON)
    assert search_lines(SOURCE, found)[:3] == [
        "example/pkg\tdropped\tno_edited_test\t#12\t#40\tThis fixes a regression from #12.",
        "example/pkg\t1 mentions of an earlier pull request, 0 paired, 1 dropped",
        "example/pkg\t1 dropped because neither edits a test",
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


def flags(repository: str | None = None, branch: str | None = None, roots: tuple[str, ...] = (), since: date | None = None) -> argparse.Namespace:
    return argparse.Namespace(repository=repository, branch=branch, package_root=list(roots), test_root=["tests"], language="python", since=since)


def test_a_profile_is_searched_over_its_own_window():
    profile = load_profile(profile_file("psf-requests"))
    assert searched_source(flags(), profile) == (profile.source, profile.window.since)


def test_a_repository_with_no_profile_is_searched_by_its_flags():
    found = searched_source(flags("pallets/flask", "main", ("src/flask", "flask"), HORIZON), None)
    assert found == (Source(repository="pallets/flask", default_branch="main", package_roots=("src/flask", "flask"), test_roots=("tests",), language="python"), HORIZON)


def test_a_search_names_a_profile_or_a_complete_repository_but_not_both():
    with pytest.raises(CommandStopped):
        searched_source(flags("pallets/flask", "main", ("flask",), HORIZON), load_profile(profile_file("psf-requests")))
    with pytest.raises(CommandStopped):
        searched_source(flags("pallets/flask", None, ("flask",), HORIZON), None)
