"""What a scan records of a repository: every merged pull request with its outcome, every link it tried with what the
tests said, and every piece a later build can use (docs/curator.md, "The scan")."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from curator.domain.bugs import MappedBy
from curator.domain.contracts import Frozen
from curator.domain.corrections import LinkKind
from curator.domain.proof import Obstacle, State, Unshown, Verdict

StatedKind = Literal["attempt"] | LinkKind
PieceResult = Literal["reverted", "broke", "incomplete"]
Outcome = Literal[
    "edits_no_function",
    "no_small_edit",
    "first_edit",
    "copied_fix",
    "piece",
    "stated",
    "cause_too_large",
    "cause_shares_no_function",
    "not_the_cause",
    "unproven",
]
OUTCOME_ORDER: tuple[Outcome, ...] = (
    "piece",
    "stated",
    "cause_too_large",
    "cause_shares_no_function",
    "not_the_cause",
    "unproven",
    "copied_fix",
    "first_edit",
    "no_small_edit",
    "edits_no_function",
)
Reason = Unshown | Obstacle
RejectedOutcome = Literal["rejected", "opened_by_a_bot", "no_maintainer_answered", "commits_missing", "edits_no_function"]
Dropped = Literal["before_window", "outside_pull_requests"]


class ScannedPull(Frozen):
    number: int
    title: str
    merged_at: datetime
    merge_commit: str
    functions: tuple[str, ...]
    outcome: Outcome
    reason: Reason | None


class ScannedLink(Frozen):
    """One earlier change a fix was linked to. `verdict` is None when the link was never tried, because a stronger one
    had already settled the fix or the limit on tries was reached."""

    later: int
    earlier: int | None
    commit: str
    kind: LinkKind
    evidence: str
    dropped: Dropped | None
    verdict: Verdict | None


class TestRow(Frozen):
    test: str
    before: State
    after: State
    parent: State
    fixed: State


class Piece(Frozen):
    """A fix, the earlier change it corrects, the functions both edited, and how each deciding test ran around them."""

    piece: Literal["correction"] = "correction"
    later: int
    earlier: int
    kind: LinkKind
    result: PieceResult
    functions: tuple[str, ...]
    later_commit: str
    earlier_commit: str
    rows: tuple[TestRow, ...]


class StatedFix(Frozen):
    """A fix no test proves, mapped to a bug by its own words or labels, with the earlier change it corrects.
    `evidence` is what maps it and `link` is what names the earlier change."""

    piece: Literal["stated"] = "stated"
    later: int
    earlier: int
    kind: StatedKind
    by: MappedBy
    issues: tuple[int, ...]
    evidence: str
    link: str
    functions: tuple[str, ...]
    earlier_functions: tuple[str, ...]
    later_commit: str
    earlier_commit: str


class MappedFix(Frozen):
    """One pull request that fixes a bug, with the earlier change it is paired with when there is one to show."""

    pull: int
    by: MappedBy
    evidence: str
    earlier: int | None
    proven: bool


class Bug(Frozen):
    """A bug and every pull request that fixes it, in the order they merged. `issue` is None when the only fix names
    no issue."""

    issue: int | None
    fixes: tuple[MappedFix, ...]


class TestResult(Frozen):
    test: str
    reviewed: State
    merged: State


class ReviewedPiece(Frozen):
    """A review comment on a function, with the tests that fail at the commit it was written on and pass as merged."""

    piece: Literal["review"] = "review"
    pull: int
    comment: int
    url: str
    function: str
    reviewed_commit: str
    merge_commit: str
    rows: tuple[TestResult, ...]


class SpokenPiece(Frozen):
    """A pull request whose evidence is what people wrote: one a maintainer turned down, or a debate in its review."""

    piece: Literal["rejected", "debate"]
    pull: int
    commit: str
    functions: tuple[str, ...]
    comments: tuple[str, ...]


class ClosedLine(Frozen):
    """A pull request that closed without merging, and what became of it here."""

    number: int
    title: str
    closed_at: datetime
    head: str
    functions: tuple[str, ...]
    outcome: RejectedOutcome


StockedPiece = Piece | StatedFix | ReviewedPiece | SpokenPiece


class Scan(Frozen):
    repository: str
    since: date
    head: str
    pulls: tuple[ScannedPull, ...]
    closed: tuple[ClosedLine, ...]
    links: tuple[ScannedLink, ...]
    pieces: tuple[StockedPiece, ...]
    bugs: tuple[Bug, ...]
