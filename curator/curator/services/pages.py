"""One stocked piece written out as a page: what was changed, what people said, and what happened later. The Worth judge
and the owner read the same page (docs/curator.md, "The screen")."""

from __future__ import annotations

from collections.abc import Iterable
from difflib import unified_diff
from typing import assert_never

from curator.domain.conversation import ClosedPull, Comment, by_maintainer
from curator.domain.scan import Piece, PieceResult, ReviewedPiece, SpokenPiece, StatedFix, StockedPiece
from curator.services.evidence import Changed, Evidence, FileChange, visible

CONTEXT_LINES = 8
DIFF_CHARACTERS = 9000
TEST_CHARACTERS = 3000
WORDS_CHARACTERS = 2500
COMMENT_CHARACTERS = 1200
THREAD_CHARACTERS = 4000
COMMENTS = 12


def cut(text: str, limit: int) -> str:
    """The text's first whole lines within the limit, and how many were left out."""
    if len(text) <= limit:
        return text
    lines = text.splitlines()
    kept: list[str] = []
    used = 0
    for line in lines:
        used += len(line) + 1
        if used > limit:
            break
        kept.append(line)
    return "\n".join((*kept, f"[{len(lines) - len(kept)} more lines not shown]"))


def lines_of(text: str | None) -> list[str]:
    if text is None:
        return []
    return text.splitlines()


def diff(file: FileChange) -> str:
    found = unified_diff(lines_of(file.before), lines_of(file.after), file.path, file.path, lineterm="", n=CONTEXT_LINES)
    return "\n".join(list(found)[1:])


def diffs(files: Iterable[FileChange], limit: int) -> str:
    return cut("\n".join(text for text in map(diff, files) if text), limit)


def section(title: str, body: str) -> str:
    return f"## {title}\n\n{body or '(nothing)'}"


def words(title: str, body: str) -> str:
    return cut(f"{title}\n\n{visible(body)}".strip(), WORDS_CHARACTERS)


def role(comment: Comment, pull: ClosedPull) -> str:
    if comment.author == pull.author:
        return "author"
    if by_maintainer(comment, pull):
        return "maintainer"
    return "reader"


def chosen(comments: tuple[Comment, ...], pull: ClosedPull) -> tuple[Comment, ...]:
    """The comments a page has room for, in order: a maintainer's before anyone else's."""
    ranked = sorted(comments, key=lambda comment: role(comment, pull) != "maintainer")[:COMMENTS]
    return tuple(comment for comment in comments if comment in ranked)


def discussion(comments: tuple[Comment, ...], pull: ClosedPull, limit: int) -> str:
    return "\n\n".join(f"[{role(comment, pull)}] {cut(visible(comment.text), limit)}" for comment in chosen(comments, pull) if visible(comment.text))


def change(evidence: Evidence, name: str, number: int, changed: Changed) -> list[str]:
    """One pull request: its words, its code, its tests and what people wrote on it."""
    pull = evidence.pulls[number]
    parts = [
        section(f"{name}: what its author wrote", words(pull.title, pull.body)),
        section(f"{name}: the code", diffs(changed.package, DIFF_CHARACTERS)),
    ]
    tests = diffs(changed.tests, TEST_CHARACTERS)
    if tests:
        parts.append(section(f"{name}: its tests", tests))
    if changed.others:
        parts.append(section(f"{name}: other files it changed", "\n".join(changed.others)))
    said = discussion(evidence.comments(number), pull, COMMENT_CHARACTERS)
    if said:
        parts.append(section(f"{name}: what people wrote", said))
    return parts


def proof(result: PieceResult) -> str:
    match result:
        case "reverted":
            return "The second change takes the first back. Tests pass or fail with it."
        case "broke":
            return "Tests passed before the first change, failed after it, and pass again after the second."
        case "incomplete":
            return "Tests failed after the first change and pass after the second."
        case _:
            assert_never(result)


def corrected(piece: Piece | StatedFix, evidence: Evidence) -> list[str]:
    match piece:
        case Piece():
            known = f"{proof(piece.result)}\n" + "\n".join(row.test for row in piece.rows)
        case StatedFix():
            known = f"No test was run. The second change says what it fixes: {piece.evidence}\nIt points at the first change: {piece.link}"
        case _:
            assert_never(piece)
    issues = [section("The bug report", words("", issue.text)) for issue in evidence.issues(piece.later)]
    return [
        *change(evidence, "First change", piece.earlier, evidence.landed(piece.earlier_commit)),
        *issues,
        *change(evidence, "Second change", piece.later, evidence.landed(piece.later_commit)),
        section("How the two are connected", known),
    ]


def reviewed(piece: ReviewedPiece, evidence: Evidence) -> list[str]:
    pull = evidence.pulls[piece.pull]
    path = piece.function.split("::", 1)[0]
    proposed = evidence.as_reviewed(piece.reviewed_commit, piece.merge_commit, path)
    return [
        section("The change: what its author wrote", words(pull.title, pull.body)),
        section("The file as the reviewer saw it", diffs((proposed,), DIFF_CHARACTERS)),
        section("The review comment", discussion(evidence.thread(piece.pull, (piece.url,)), pull, THREAD_CHARACTERS)),
        section("What changed in that file before the merge", diffs((evidence.between(piece.reviewed_commit, piece.merge_commit, path),), DIFF_CHARACTERS)),
        section("Tests that failed when the comment was written and pass as merged", "\n".join(row.test for row in piece.rows)),
    ]


def spoken(piece: SpokenPiece, evidence: Evidence) -> list[str]:
    pull = evidence.pulls[piece.pull]
    match piece.piece:
        case "rejected":
            return [*change(evidence, "The change", piece.pull, evidence.proposed(piece.commit)), section("What happened", "It was closed without being merged.")]
        case "debate":
            path = piece.functions[0].split("::", 1)[0]
            merged = evidence.merge(piece.pull)
            return [
                section("The change: what its author wrote", words(pull.title, pull.body)),
                section("The file when the debate began", diffs((evidence.between(evidence.before(merged), piece.commit, path),), DIFF_CHARACTERS)),
                section("The debate, on one line of it", discussion(evidence.thread(piece.pull, piece.comments), pull, THREAD_CHARACTERS)),
                section("What changed in that file before the merge", diffs((evidence.between(piece.commit, merged, path),), DIFF_CHARACTERS)),
            ]
        case _:
            assert_never(piece.piece)


def sections(piece: StockedPiece, evidence: Evidence) -> list[str]:
    match piece:
        case Piece() | StatedFix():
            return corrected(piece, evidence)
        case ReviewedPiece():
            return reviewed(piece, evidence)
        case SpokenPiece():
            return spoken(piece, evidence)
        case _:
            assert_never(piece)


def page(piece: StockedPiece, evidence: Evidence) -> str:
    return "\n\n".join(sections(piece, evidence)) + "\n"
