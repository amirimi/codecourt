"""Round one of finding fixes: which bug a merged pull request corrects by its own words and labels, and the earlier
change a fix no test proves is paired with."""

import pytest

from curator.domain.bugs import mapped
from curator.domain.corrections import IssueText
from curator.domain.scan import Scan, StatedFix
from tests.test_scan import BLAMED, FAILING, LONG, LinedGit, Suite, Talk, lined, talked
from tests.test_scan import BROKEN, FIXED, OLD, TEST
from tests.test_search import merged

REPOSITORY = "psf/requests"
UNTESTED = Suite({})


def issue(*labels: str) -> IssueText:
    return IssueText(text="Slash lost\nIt goes.", labels=labels, is_pull=False)


@pytest.mark.parametrize(
    ("title", "body", "labels", "by"),
    [
        ("Keep the slash", "Fixes #7", (), "closes"),
        ("Keep the slash", "Resolves https://github.com/psf/requests/issues/7", (), "closes"),
        ("Keep the slash", "", ("Regression",), "label"),
        ("fix(url): keep the slash", "", (), "title"),
        ("[Bugfix] Keep the slash", "", (), "title"),
        ("Reverted the strip", "", (), "title"),
    ],
)
def test_a_pull_request_s_own_words_or_labels_map_it_to_a_bug(title, body, labels, by):
    found = mapped(merged(9, "m9", 0, title, body, labels), "", {7: issue()}, REPOSITORY)
    assert found is not None
    assert found.by == by


@pytest.mark.parametrize(
    ("title", "body"),
    [("Prefix the slash", ""), ("Add a slash", "See #7"), ("Add a slash", "Fixes other/project#7"), ("Add a slash", "<!-- Fixes #7 -->")],
)
def test_other_words_map_to_no_bug(title, body):
    assert mapped(merged(9, "m9", 0, title, body), "", {7: issue()}, REPOSITORY) is None


@pytest.mark.parametrize("label", ["Feature Request", "enhancement"])
def test_an_issue_labelled_as_a_feature_removes_the_pull_request(label):
    assert mapped(merged(9, "m9", 0, "Fix the slash", "Fixes #7"), "", {7: issue(label)}, REPOSITORY) is None


def test_a_closed_pull_request_is_no_issue():
    named = IssueText(text="Another try", labels=(), is_pull=True)
    assert mapped(merged(9, "m9", 0, "Keep the slash", "Closes #7"), "", {7: named}, REPOSITORY) is None


def test_an_issue_named_on_the_line_after_the_closing_word_is_closed():
    found = mapped(merged(9, "m9", 0, "Keep the slash", "Fixes:\n#7 for good"), "", {7: issue()}, REPOSITORY)
    assert found is not None
    assert (found.issues, found.evidence) == ((7,), "#7 for good")


def untested(title: str, body: str = "", git: LinedGit | None = None, suite: Suite | None = None, first: str = "Change") -> Scan:
    history = git
    if history is None:
        history = lined(**BLAMED)
        history.tests = {}
    pulls = (merged(1, "ma", 0, first, body), merged(2, "mb", 10), merged(3, "mc", 20, title, body))
    return talked(history, suite or UNTESTED, Talk(pulls=pulls, issues={7: "Slash lost\nIt goes."}))


def stated(found: Scan) -> list[StatedFix]:
    return [piece for piece in found.pieces if isinstance(piece, StatedFix)]


def test_a_fix_no_test_proves_is_paired_with_the_last_writer_of_its_replaced_lines():
    found = untested("Fix the trailing slash")
    assert [(piece.later, piece.earlier, piece.kind, piece.by, piece.functions) for piece in stated(found)] == [(3, 1, "lines", "title", ("pkg/mod.py::strip",))]
    assert (found.pulls[-1].outcome, found.pulls[-1].reason) == ("stated", None)


def test_a_change_mapped_to_no_bug_stays_unproven():
    found = untested("Keep the trailing slash")
    assert (stated(found), found.bugs, found.pulls[-1].outcome) == ([], (), "unproven")


def test_an_earlier_fix_of_the_same_issue_is_the_earlier_change():
    found = untested("Keep the slash", "Fixes #7", first="Strip the slash")
    assert [(piece.earlier, piece.kind, piece.issues) for piece in stated(found)] == [(1, "attempt", (7,))]
    assert [(bug.issue, [(fix.pull, fix.earlier) for fix in bug.fixes]) for bug in found.bugs] == [(7, [(1, None), (3, 1)])]


def test_a_test_that_passes_right_after_the_earlier_change_clears_it():
    found = untested("Fix the trailing slash", git=lined(**BLAMED), suite=Suite({"base": "passed", "ma": "passed", "mb": "failed", "mc": "passed"}))
    assert [piece.earlier for piece in stated(found)] == []


def test_a_revision_that_lacks_what_the_test_needs_does_not_clear_the_earlier_change():
    found = untested("Fix the trailing slash", git=lined(**BLAMED), suite=Suite({"base": "unloaded", "ma": "unloaded", "mb": "failed", "mc": "passed"}))
    assert [piece.earlier for piece in stated(found)] == [1]


def test_a_large_earlier_change_makes_no_stated_fix():
    git = LinedGit(texts={"base": OLD, "ma": BROKEN, "mb": LONG, "mc": LONG.replace(".strip(", ".lstrip(")}, tests={}, order=("base", "ma", "mb", "mc"))
    found = untested("Fix the trailing slash", git=git)
    assert stated(found) == []
    assert [(bug.issue, [(fix.pull, fix.earlier) for fix in bug.fixes]) for bug in found.bugs] == [(None, [(3, None)])]


def test_a_cause_the_text_names_need_not_share_a_function():
    texts = {"base": FIXED, "ma": FIXED.replace("return 1", "return 2"), "mb": FIXED.replace("return 1", "return 2").replace(".lstrip", ".strip")}
    git = LinedGit(texts=texts, tests={}, order=("base", "ma", "mb"))
    found = talked(git, UNTESTED, Talk(pulls=(merged(1, "ma", 0), merged(2, "mb", 10, "Fix regression from #1"))))
    assert [(piece.earlier, piece.kind, piece.functions, piece.earlier_functions) for piece in stated(found)] == [(1, "named", ("pkg/mod.py::strip",), ("pkg/mod.py::other",))]


def test_an_issue_that_blames_a_pull_request_of_other_functions_names_no_cause():
    texts = {"base": FIXED, "ma": FIXED.replace("return 1", "return 2"), "mb": FIXED.replace("return 1", "return 2").replace(".lstrip", ".strip")}
    git = LinedGit(texts=texts, tests={}, order=("base", "ma", "mb"))
    issues = {7: "Audit\nThe count broke in #1.\nThe slash is lost."}
    found = talked(git, UNTESTED, Talk(pulls=(merged(1, "ma", 0), merged(2, "mb", 10, "Fix the slash", "See #7")), issues=issues))
    assert stated(found) == []


def test_code_older_than_the_window_that_wrote_most_of_the_lines_leaves_the_fix_unpaired():
    two = "def strip(url):\n    url = url.strip('/')\n    left = url\n    return left\n"
    git = LinedGit(
        texts={"base": two, "ma": two.replace("left = url", "left = url + ''"), "mb": two.replace("url.strip('/')", "url.lstrip('/')").replace("    left = url\n    return left", "    return url")},
        tests={},
        order=("base", "ma", "mb"),
        written={"ma": ("base", "base", "ma", "base")},
    )
    found = talked(git, UNTESTED, Talk(pulls=(merged(1, "ma", 0), merged(2, "mb", 10, "Fix the slash"))))
    assert stated(found) == []


def test_a_fix_its_tests_prove_stays_a_correction_and_joins_its_bug():
    pulls = (merged(1, "ma", 0), merged(2, "mb", 10), merged(3, "mc", 20, "Fix the trailing slash"))
    git = lined(**BLAMED)
    assert git.tests == {"mc": TEST}
    found = talked(git, Suite(FAILING), Talk(pulls=pulls))
    assert [piece.piece for piece in found.pieces] == ["correction"]
    assert [(fix.pull, fix.earlier, fix.proven) for bug in found.bugs for fix in bug.fixes] == [(3, 1, True)]
