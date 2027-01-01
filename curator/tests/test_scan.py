"""`curator scan`: which earlier change a fix corrects, by links from text, lines and the function's history, and by how
the fix's own tests run on either side of both."""

from dataclasses import dataclass, field
from datetime import date, timedelta

import pytest

from curator.adapters.package_data import profile_file
from curator.domain.contracts import Observation, Probe
from curator.domain.conversation import ClosedPull, Comment, LineComment
from curator.domain.corrections import MergedPull
from curator.domain.profile import load_profile
from curator.domain.scan import Scan
from curator.services.linking import Landed
from curator.services.proving import Prover, nearest
from curator.services.scan import scan
from tests.test_search import HORIZON, MERGED, BranchGit, Texts, merged
from tests.test_table_tiers import observed

PROFILE = load_profile(profile_file("psf-requests")).model_copy(update={"package_roots": ("pkg",), "test_roots": ("tests",), "default_branch": "main"})
OLD = "def strip(url):\n    return url\n"
BROKEN = "def strip(url):\n    return url.strip('/')\n"
OTHER = "def strip(url):\n    return url.strip('/')\n\n\ndef other():\n    return 1\n"
FIXED = "def strip(url):\n    return url.lstrip('/')\n\n\ndef other():\n    return 1\n"
TEST = ("", "def test_strip():\n    assert strip('/a/') == 'a/'\n")


@dataclass
class LinedGit(BranchGit):
    """A history that says who last wrote each line of the file at a commit, the commit itself when unsaid."""

    written: dict[str, tuple[str, ...]] = field(default_factory=dict)
    merge_bases: dict[tuple[str, str], str] = field(default_factory=dict)
    support: dict[str, tuple[str, ...]] = field(default_factory=dict)

    def paths(self, commit: str, prefix: str) -> tuple[str, ...]:
        return tuple(path for path in self.support.get(commit, ()) if path.startswith(prefix))

    def blob(self, commit: str, path: str) -> bytes | None:
        if path in self.support.get(commit, ()):
            return b""
        if any(path in held for held in self.support.values()):
            return None
        return super().blob(commit, path)

    def merge_base(self, left: str, right: str) -> str | None:
        return self.merge_bases.get((left, right))

    def blame(self, commit: str, path: str) -> tuple[str, ...]:
        return self.written.get(commit, (commit,) * len(self.texts[commit].splitlines()))


@dataclass
class Suite:
    """Answers a test by the revision it runs at, and keeps the order revisions were asked in."""

    outcomes: dict[str, str]
    asked: list[str] = field(default_factory=list)
    held: dict[str, str] = field(default_factory=dict)
    laid: dict[str, frozenset[str]] = field(default_factory=dict)

    def observe(self, probes: tuple[Probe, ...], revisions: tuple[str, ...]) -> tuple[Observation, ...]:
        self.asked.extend(revisions)
        return tuple(ran(probe, revision, self.outcomes[revision]) for revision in revisions for probe in probes)

    def observe_overlaid(self, probes: tuple[Probe, ...], revision: str, extra: dict[str, bytes], label: str) -> tuple[Observation, ...]:
        """The tests whose file could not be imported, run with each import held to the tests that need it."""
        self.laid[revision] = frozenset(extra)
        return tuple(ran(probe, revision, self.held.get(revision, self.outcomes[revision])) for probe in probes)


def ran(probe: Probe, revision: str, outcome: str) -> Observation:
    """One test's run, where `absent` is a build that fails because the revision lacks what the test calls, and
    `unloaded` a test file that imports a name the revision lacks."""
    if outcome == "unloaded":
        return observed(probe, revision, "errored").model_copy(update={"exception": "ImportError", "detail": "cannot import name 'new' from 'pkg.mod' (/work/tree/pkg/mod.py)"})
    if outcome == "absent":
        return observed(probe, revision, "errored").model_copy(update={"exception": "build"})
    return observed(probe, revision, outcome)


@dataclass
class Talk(Texts):
    """A repository's closed pull requests and what people wrote on them."""

    closed: tuple[ClosedPull, ...] = ()
    page: tuple[Comment, ...] = ()
    lines: tuple[LineComment, ...] = ()
    summaries: dict[int, tuple[Comment, ...]] = field(default_factory=dict)

    def closed_pulls(self) -> tuple[ClosedPull, ...]:
        return (*(closed(pull.number, pull.merge_commit, pull) for pull in self.pulls), *self.closed)

    def discussion(self, since: date) -> tuple[Comment, ...]:
        return self.page

    def line_comments(self, since: date) -> tuple[LineComment, ...]:
        return self.lines

    def reviews(self, number: int) -> tuple[Comment, ...]:
        return self.summaries.get(number, ())


def closed(number: int, head: str, pull: MergedPull | None, author: str = "ada") -> ClosedPull:
    return ClosedPull(number=number, title="Change", body="", author=author, bot=False, closed_at=MERGED + timedelta(days=50), head=head, base="base", merged=pull)


def said(identifier: int, pull: int, author: str, association: str = "NONE", bot: bool = False, days: int = 5) -> Comment:
    return Comment(id=identifier, pull=pull, author=author, bot=bot, association=association, written_at=MERGED + timedelta(days=days), url=f"https://example.org/{identifier}", text="Thanks")


def on_line(comment: Comment, commit: str, thread: int, line: int = 2) -> LineComment:
    return LineComment(comment=comment, thread=thread, commit=commit, path="pkg/mod.py", line=line)


def scanned(git: LinedGit, suite: Suite, pulls: tuple[MergedPull, ...]) -> Scan:
    return talked(git, suite, Talk(pulls=pulls))


def talked(git: LinedGit, suite: Suite, texts: Talk) -> Scan:
    def over(landed: Landed) -> Prover:
        return Prover(git=git, profile=PROFILE, landed=landed, tests=suite, repeats=2, inputs=24, tries=3, revisions=8)

    return scan(git, texts, PROFILE, HORIZON, over, lambda judged: None)


def lined(**written: tuple[str, ...]) -> LinedGit:
    texts = {"base": OLD, "ma": BROKEN, "mb": OTHER, "mc": FIXED}
    return LinedGit(texts=texts, tests={"mc": TEST}, order=("base", "ma", "mb", "mc"), written=written)


PULLS = (merged(1, "ma", 0), merged(2, "mb", 10), merged(3, "mc", 20, "Keep the trailing slash"))
BLAMED = {"mb": ("base", "ma", "mb", "mb", "mb", "mb")}


def test_the_pull_that_last_wrote_a_replaced_line_is_the_cause_when_the_test_broke_there():
    suite = Suite({"base": "passed", "ma": "failed", "mb": "failed", "mc": "passed"})
    found = scanned(lined(**BLAMED), suite, PULLS)
    assert [(piece.later, piece.earlier, piece.kind, piece.result, piece.functions) for piece in found.pieces] == [(3, 1, "lines", "broke", ("pkg/mod.py::strip",))]
    assert [(row.before, row.after, row.parent, row.fixed) for row in found.pieces[0].rows] == [("pass", "fail", "fail", "pass")]


def test_every_merged_pull_has_one_outcome():
    suite = Suite({"base": "passed", "ma": "failed", "mb": "failed", "mc": "passed"})
    found = scanned(lined(**BLAMED), suite, PULLS)
    assert [(pull.number, pull.outcome, pull.reason) for pull in found.pulls] == [(1, "first_edit", None), (2, "first_edit", None), (3, "piece", None)]


def test_a_change_the_test_failed_on_both_sides_of_is_incomplete():
    suite = Suite({"base": "failed", "ma": "failed", "mb": "failed", "mc": "passed"})
    found = scanned(lined(**BLAMED), suite, PULLS)
    assert [piece.result for piece in found.pieces] == ["incomplete"]


def test_a_test_that_passes_before_the_fix_proves_nothing_and_no_earlier_revision_runs():
    suite = Suite({"base": "passed", "ma": "passed", "mb": "passed", "mc": "passed"})
    found = scanned(lined(**BLAMED), suite, PULLS)
    assert (found.pulls[-1].outcome, found.pulls[-1].reason) == ("unproven", "passes_before_the_fix")
    assert suite.asked == ["mb", "mc"]


def test_a_line_older_than_every_scanned_pull_drops_its_link():
    found = scanned(lined(mb=("base", "base", "mb", "mb", "mb", "mb")), Suite({"base": "failed", "ma": "failed", "mb": "failed", "mc": "passed"}), PULLS)
    assert [(link.commit, link.dropped) for link in found.links if link.later == 3 and link.kind == "lines"] == [("base", "outside_pull_requests")]


def test_the_search_finds_the_change_no_link_names():
    texts = {f"m{index}": f"def strip(url):\n    return url.strip('/')[{index}:]\n" for index in range(8)}
    order = tuple(texts)
    git = LinedGit(texts=texts, tests={"m7": TEST}, order=order, written={"m6": ("m0", "m6")})
    outcomes = {sha: "passed" if index < 3 or index == 7 else "failed" for index, sha in enumerate(order)}
    pulls = tuple(merged(index, sha, index) for index, sha in enumerate(order) if index > 0)
    found = scanned(git, Suite(outcomes), pulls)
    assert [(piece.earlier, piece.kind, piece.result) for piece in found.pieces] == [(3, "search", "broke")]


def test_the_search_steps_past_a_revision_no_test_can_run_at():
    assert nearest(0, 6) == (3, 2, 4, 1, 5)
    assert nearest(0, 1) == ()


def test_a_scan_of_a_revert_uses_the_earlier_change_s_own_test():
    git = LinedGit(texts={"base": OLD, "ma": BROKEN, "mb": OLD}, tests={"ma": TEST}, order=("base", "ma", "mb"), written={})
    later = merged(2, "mb", 10, "Revert strip", "Reverts psf/requests#1")
    found = scanned(git, Suite({"base": "failed", "ma": "passed", "mb": "failed"}), (merged(1, "ma", 0), later))
    assert [(piece.later, piece.earlier, piece.kind, piece.result) for piece in found.pieces] == [(2, 1, "revert", "reverted")]


FAILING = {"base": "passed", "ma": "failed", "mb": "failed", "mc": "passed"}


def rejection(page: tuple[Comment, ...] = (), summaries: dict[int, tuple[Comment, ...]] | None = None, head: str = "ma") -> Scan:
    texts = Talk(pulls=(), closed=(closed(9, head, None),), page=page, summaries=summaries or {})
    git = lined(**BLAMED)
    git.merge_bases = {("ma", "base"): "base", ("base", "base"): "base"}
    return talked(git, Suite(FAILING), texts)


def test_a_pull_a_maintainer_answered_before_it_closed_is_kept_as_rejected():
    found = rejection(page=(said(70, 9, "grace", "MEMBER"),))
    assert [(line.number, line.outcome) for line in found.closed] == [(9, "rejected")]
    assert [(piece.piece, piece.pull, piece.functions, piece.comments) for piece in found.pieces] == [("rejected", 9, ("pkg/mod.py::strip",), ("https://example.org/70",))]


def test_a_maintainer_s_review_counts_as_an_answer():
    assert rejection(summaries={9: (said(71, 9, "grace", "OWNER"),)}).closed[0].outcome == "rejected"


@pytest.mark.parametrize(
    "comment",
    [said(70, 9, "ada", "MEMBER"), said(70, 9, "grace", "CONTRIBUTOR"), said(70, 9, "ci", "MEMBER", bot=True), said(70, 9, "grace", "MEMBER", days=60)],
)
def test_the_author_an_outsider_a_bot_or_a_late_comment_is_no_maintainer_s_answer(comment):
    assert rejection(page=(comment,)).closed[0].outcome == "no_maintainer_answered"


def test_a_rejected_pull_that_edits_no_function_makes_no_piece():
    found = rejection(page=(said(70, 9, "grace", "MEMBER"),), head="base")
    assert (found.closed[0].outcome, found.pieces) == ("edits_no_function", ())


def thread(*authors: str) -> tuple[LineComment, ...]:
    return tuple(on_line(said(80 + index, 3, author, bot=author == "ci"), "mb", 80) for index, author in enumerate(authors))


@pytest.mark.parametrize(("authors", "kept"), [(("ada", "grace", "ada", "grace"), True), (("ada", "ada", "ada", "ada"), False), (("ada", "grace", "ada", "ci"), False)])
def test_a_debate_is_four_comments_by_two_people_on_an_edited_function(authors, kept):
    found = talked(lined(**BLAMED), Suite(FAILING), Talk(pulls=PULLS, lines=thread(*authors)))
    assert ([piece.functions for piece in found.pieces if piece.piece == "debate"] == [("pkg/mod.py::strip",)]) is kept


def test_a_comment_on_a_commit_where_a_merged_test_fails_is_a_review_piece():
    found = talked(lined(**BLAMED), Suite(FAILING), Talk(pulls=PULLS, lines=(on_line(said(90, 3, "grace"), "mb", 90),)))
    assert [(piece.pull, piece.comment, piece.function, piece.reviewed_commit) for piece in found.pieces if piece.piece == "review"] == [(3, 90, "pkg/mod.py::strip", "mb")]


@pytest.mark.parametrize("remark", [on_line(said(90, 3, "ada"), "mb", 90), on_line(said(90, 3, "grace"), "mc", 90), on_line(said(90, 3, "grace"), "mb", 90, line=6)])
def test_the_author_s_own_comment_one_on_the_final_commit_or_on_another_function_is_no_review_piece(remark):
    found = talked(lined(**BLAMED), Suite(FAILING), Talk(pulls=PULLS, lines=(remark,)))
    assert [piece for piece in found.pieces if piece.piece == "review"] == []


LONG = "def strip(url):\n    return (\n        url.strip('/')\n    )\n" + "".join(f"\n\ndef added{index}():\n    return {index}\n" for index in range(20))


def after_a_large_edit(large: str, outcomes: dict[str, str]) -> Scan:
    """A small edit, then one of over sixty lines that last wrote the replaced line, then the fix."""
    git = LinedGit(texts={"base": OLD, "ma": BROKEN, "mb": large, "mc": large.replace(".strip(", ".lstrip(")}, tests={"mc": TEST}, order=("base", "ma", "mb", "mc"))
    return scanned(git, Suite(outcomes), PULLS)


def test_a_large_change_that_only_left_the_problem_there_gives_way_to_the_small_edit_that_brought_it():
    found = after_a_large_edit(LONG, {"base": "absent", "ma": "failed", "mb": "failed", "mc": "passed"})
    assert [(piece.earlier, piece.kind, piece.result) for piece in found.pieces if piece.later == 3] == [(1, "function", "incomplete")]


def test_a_large_change_that_broke_the_test_is_the_cause_and_makes_no_piece():
    found = after_a_large_edit(LONG.replace("'/'", "'//'"), {"base": "passed", "ma": "passed", "mb": "failed", "mc": "passed"})
    assert (found.pulls[-1].outcome, found.pieces) == ("cause_too_large", ())


def test_a_revert_no_test_shows_stands_on_the_pull_its_text_names():
    git = LinedGit(texts={"base": OLD, "ma": BROKEN, "mb": OLD}, tests={}, order=("base", "ma", "mb"))
    later = merged(2, "mb", 10, "Revert stripping", "This PR reverts the changes from #1.")
    found = scanned(git, Suite({}), (merged(1, "ma", 0), later))
    assert [(piece.piece, piece.later, piece.earlier, piece.link) for piece in found.pieces] == [("stated", 2, 1, "This PR reverts the changes from #1.")]
    assert (found.pulls[-1].outcome, found.pulls[-1].reason) == ("stated", None)


def test_a_change_that_only_names_an_earlier_pull_is_no_stated_fix():
    git = LinedGit(texts={"base": OLD, "ma": BROKEN, "mb": OLD}, tests={}, order=("base", "ma", "mb"))
    found = scanned(git, Suite({}), (merged(1, "ma", 0), merged(2, "mb", 10, "Stop stripping", "This broke in #1.")))
    assert found.pieces == ()


def test_the_change_that_wrote_the_replaced_lines_comes_before_one_the_text_only_names():
    fails = Suite({"base": "failed", "ma": "failed", "mb": "failed", "mc": "passed"})
    follow_up = merged(3, "mc", 20, "Keep the trailing slash", "This fixes a regression from #2.")
    found = scanned(lined(**BLAMED), fails, (*PULLS[:2], follow_up))
    assert [(link.earlier, link.kind, link.verdict) for link in found.links if link.later == 3] == [(2, "named", "incomplete"), (1, "lines", "incomplete")]
    assert [(piece.earlier, piece.kind) for piece in found.pieces if piece.later == 3] == [(1, "lines")]


def test_a_test_file_that_imports_a_later_name_still_judges_the_change():
    suite = Suite({"base": "unloaded", "ma": "unloaded", "mb": "failed", "mc": "passed"}, held={"base": "passed", "ma": "failed"})
    found = scanned(lined(**BLAMED), suite, PULLS)
    assert [(piece.earlier, piece.kind, piece.result) for piece in found.pieces if piece.later == 3] == [(1, "lines", "broke")]


def test_a_test_that_needs_the_later_name_says_nothing_of_the_change():
    suite = Suite({"base": "unloaded", "ma": "unloaded", "mb": "failed", "mc": "passed"})
    found = scanned(lined(**BLAMED), suite, PULLS)
    assert (found.pulls[-1].outcome, found.pieces) == ("not_the_cause", ())


def test_a_large_change_that_brought_the_behaviour_already_wrong_is_too_large():
    found = after_a_large_edit(LONG.replace("'/'", "'//'"), {"base": "absent", "ma": "absent", "mb": "failed", "mc": "passed"})
    assert (found.pulls[-1].outcome, found.pieces) == ("cause_too_large", ())


def test_a_change_the_fix_only_mentions_is_tried_when_both_change_one_function():
    fails = Suite({"base": "passed", "ma": "failed", "mb": "failed", "mc": "passed"})
    texts = {"base": OLD, "ma": BROKEN, "mb": BROKEN + "\n\ndef other(): ...\n", "mc": FIXED}
    git = LinedGit(texts=texts, tests={"mc": TEST}, order=("base", "ma", "mb", "mc"))
    found = scanned(git, fails, (*PULLS[:2], merged(3, "mc", 20, "Keep the trailing slash", "#1 only covered the leading one, unlike #2.")))
    assert [(link.earlier, link.kind, link.verdict) for link in found.links if link.later == 3][0] == (1, "mentioned", "broke")


def test_a_large_change_that_brought_the_behaviour_is_the_cause_before_a_later_small_edit():
    texts = {"base": OLD, "ma": LONG.replace("'/'", "'//'"), "mb": LONG.replace("'/'", "'///'"), "mc": LONG}
    git = LinedGit(texts=texts, tests={"mc": TEST}, order=("base", "ma", "mb", "mc"), written={"mb": ("ma",) * len(texts["mb"].splitlines())})
    found = scanned(git, Suite({"base": "absent", "ma": "failed", "mb": "failed", "mc": "passed"}), PULLS)
    assert (found.pulls[-1].outcome, [piece for piece in found.pieces if piece.later == 3]) == ("cause_too_large", [])


def test_a_test_folder_made_since_is_laid_whole_over_an_earlier_revision():
    suite = Suite({"base": "unloaded", "ma": "unloaded", "mb": "failed", "mc": "passed"}, held={"base": "passed", "ma": "failed"})
    git = lined(**BLAMED)
    git.support = {"base": ("tests/conftest.py",), "mc": ("tests/__init__.py", "tests/conftest.py", "tests/data.txt", "tests/sub/__init__.py")}
    scanned(git, suite, PULLS)
    assert suite.laid == {"base": {"tests/test_mod.py", "tests/__init__.py"}, "ma": {"tests/test_mod.py", "tests/__init__.py", "tests/conftest.py"}}
