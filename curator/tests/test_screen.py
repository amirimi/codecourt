"""The screen's rules that need no model, and the page each piece is read as."""

import pytest

from curator.domain.conversation import Comment
from curator.domain.readers import reader_for
from curator.domain.scan import Piece, SpokenPiece
from curator.domain.scan import TestRow as Row
from curator.domain.screening import piece_key
from curator.services.evidence import Evidence
from curator.services.pages import cut, page
from curator.services.scan import by_pull
from curator.services.screen import own_words, screened
from tests.test_scan import PROFILE, LinedGit, Talk, closed, on_line, said
from tests.test_search import merged

OLD = "def strip(url):\n    return url\n"
NEW = "def strip(url):\n    return url.strip('/')\n"
HINTED = 'from typing import Any\n\n\ndef strip(url: Any) -> Any:\n    """Strip."""\n    return url\n'
REASON = "This would break every caller that relies on the trailing slash being there today."


def comment(identifier: int, pull: int, author: str, association: str, text: str) -> Comment:
    return Comment(**{**vars(said(identifier, pull, author, association)), "text": text})


def evidence(texts: dict[str, str], page_comments: tuple[Comment, ...] = (), bodies: dict[int, str] | None = None) -> Evidence:
    git = LinedGit(texts=texts, tests={}, order=tuple(texts), merge_bases={(head, "main"): "base" for head in texts})
    talk = Talk(pulls=())
    pulls = {number: closed(number, "head", None) for number in (9, 10)}
    pulls |= {number: closed(number, sha, merged(number, sha, 0, f"Change {number}")) for number, sha in ((1, "first"), (2, "second"))}
    for number, body in (bodies or {}).items():
        pulls[number] = type(pulls[number])(**{**vars(pulls[number]), "body": body})
    return Evidence(source=PROFILE.source, head="main", pulls=pulls, discussion=by_pull(page_comments, lambda item: item.pull), remarks={}, bugs=(), texts=talk, git=git)


def turned_down(number: int, commit: str = "first") -> SpokenPiece:
    return SpokenPiece(piece="rejected", pull=number, commit=commit, functions=("pkg/mod.py::strip",), comments=())


CORRECTION = Piece(later=2, earlier=1, kind="lines", result="broke", functions=("pkg/mod.py::strip",), later_commit="second", earlier_commit="first", rows=(Row(test="tests/test_mod.py::test_strip", before="pass", after="fail", parent="fail", fixed="pass"),))


@pytest.mark.parametrize(("before", "after"), [(OLD, HINTED), (OLD, "# About slashes\n" + OLD), (OLD, OLD.replace("return url", "return (url)"))])
def test_hints_comments_docstrings_and_layout_leave_python_as_it_was(before, after):
    reader = reader_for("python")
    assert reader.code(before) == reader.code(after)


def test_a_value_an_import_or_a_class_field_changes_python():
    reader = reader_for("python")
    assert reader.code("LIMIT: int = 3\n") == reader.code("LIMIT = 3\n")
    assert reader.code("LIMIT = 3\n") != reader.code("LIMIT = 4\n")
    assert reader.code("import os\n") != reader.code("import re\n")
    assert reader.code("class A:\n    limit: int\n") != reader.code("class A:\n    pass\n")
    assert reader.code("def broken(:\n") is None


def test_a_comment_leaves_go_as_it_was():
    reader = reader_for("go")
    assert reader.code("package a\n\n// Two.\nfunc B() int { return 2 }\n") == reader.code("package a\n\nfunc B() int {\n\treturn 2\n}\n")
    assert reader.code("package a\n\nfunc B() int { return 2 }\n") != reader.code("package a\n\nfunc B() int { return 3 }\n")


def test_a_change_that_leaves_the_code_as_it_was_is_dropped():
    found = screened((CORRECTION,), evidence({"base": OLD, "first": HINTED, "second": NEW}))
    assert [(line.key, line.dropped) for line in found] == [("2-corrects-1", "same_code")]


def test_a_real_change_waits_for_the_judge():
    found = screened((CORRECTION,), evidence({"base": OLD, "first": NEW, "second": OLD}))
    assert found[0].dropped is None


@pytest.mark.parametrize(
    ("association", "text", "dropped"),
    [("MEMBER", REASON, None), ("MEMBER", "Closing as stale.", "no_reason_given"), ("NONE", REASON, "no_reason_given"), ("MEMBER", f"> {REASON}\n\nNo thanks.", "no_reason_given")],
)
def test_a_rejected_pull_needs_a_maintainer_s_reason(association, text, dropped):
    found = screened((turned_down(9),), evidence({"base": OLD, "first": NEW}, (comment(1, 9, "grace", association, text),)))
    assert found[0].dropped == dropped


def test_of_two_rejected_pulls_on_one_issue_the_one_maintainers_wrote_more_on_stays():
    comments = (comment(1, 9, "grace", "MEMBER", REASON), comment(2, 10, "grace", "MEMBER", REASON), comment(3, 10, "alan", "MEMBER", REASON))
    found = screened((turned_down(9), turned_down(10)), evidence({"base": OLD, "first": NEW}, comments, {9: "Fixes #77", 10: "See #77"}))
    assert [line.dropped for line in found] == ["duplicate", None]


def test_a_page_shows_both_changes_their_code_and_how_the_tests_connect_them():
    text = page(CORRECTION, evidence({"base": OLD, "first": NEW, "second": OLD}, (comment(1, 1, "grace", "MEMBER", REASON),)))
    assert text.index("First change: the code") < text.index("+    return url.strip('/')") < text.index("Second change: the code") < text.index("-    return url.strip('/')")
    assert f"[maintainer] {REASON}" in text
    assert "Tests passed before the first change, failed after it, and pass again after the second.\ntests/test_mod.py::test_strip" in text


def test_a_debate_s_page_shows_its_thread_and_what_the_merge_changed():
    thread = tuple(on_line(comment(number, 2, author, "NONE", f"Point {number}"), "first", 1) for number, author in enumerate(("ada", "grace", "ada", "grace"), start=1))
    held = evidence({"base": OLD, "first": NEW, "second": NEW.replace("strip('/')", "rstrip('/')")})
    held = Evidence(**{**vars(held), "remarks": {2: thread}})
    piece = SpokenPiece(piece="debate", pull=2, commit="first", functions=("pkg/mod.py::strip",), comments=tuple(item.comment.url for item in thread))
    text = page(piece, held)
    assert "[author] Point 1\n\n[reader] Point 2\n\n[author] Point 3\n\n[reader] Point 4" in text
    assert "+    return url.rstrip('/')" in text[text.index("What changed in that file before the merge") :]
    assert piece_key(piece) == "2-debate-1"


def test_a_long_text_is_cut_at_a_line_and_says_so():
    assert cut("one\ntwo\nthree", 8) == "one\ntwo\n[1 more lines not shown]"
    assert cut("one", 8) == "one"


def test_quoted_lines_and_hidden_comments_are_not_the_writer_s_words():
    assert own_words("<!-- a template -->\n> quoted words here\nmy own words") == 3


def test_a_debated_reason_is_shown_further_than_a_passing_comment():
    long = "\n".join(["A reason that takes some explaining."] * 60)
    thread = tuple(on_line(comment(number, 2, author, "NONE", long), "first", 1) for number, author in enumerate(("ada", "grace", "ada", "grace"), start=1))
    held = evidence({"base": OLD, "first": NEW, "second": OLD}, (comment(9, 9, "grace", "MEMBER", long),))
    held = Evidence(**{**vars(held), "remarks": {2: thread}})
    debate = SpokenPiece(piece="debate", pull=2, commit="first", functions=("pkg/mod.py::strip",), comments=tuple(item.comment.url for item in thread))
    assert long in page(debate, held)
    assert "more lines not shown]" in page(turned_down(9), held)
