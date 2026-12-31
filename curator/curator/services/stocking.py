"""The pieces a scan keeps from what people wrote (docs/curator.md, "The scan"): a pull request a maintainer turned
down, a review thread that debated an edited function, and a review comment on behaviour that changed before the merge.
No model reads them here, so each rule lets in some that say nothing."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Protocol

from curator.domain.conversation import ClosedPull, Comment, LineComment, by_maintainer, debated, threads
from curator.domain.corrections import MergedPull
from curator.domain.profile import Source
from curator.domain.proof import decides
from curator.domain.readers import reader_for
from curator.domain.scan import RejectedOutcome, ReviewedPiece, SpokenPiece, TestResult
from curator.services.lineage import decoded
from curator.services.linking import Landed
from curator.services.ports import GitObjects
from curator.services.proving import Prover
from curator.services.search import PullTexts, changed_members, package_path


class Conversations(PullTexts, Protocol):
    def closed_pulls(self) -> tuple[ClosedPull, ...]: ...

    def discussion(self, since: date) -> tuple[Comment, ...]:
        """Every comment on a pull request's or an issue's page."""

    def line_comments(self, since: date) -> tuple[LineComment, ...]: ...

    def reviews(self, number: int) -> tuple[Comment, ...]:
        """What each review of a pull request says as a whole."""


def functions_between(git: GitObjects, source: Source, base: str, head: str) -> tuple[str, ...]:
    """Every package function the head creates or changes from the base."""
    found: list[str] = []
    for path in git.changed_paths(head, base):
        if package_path(path, source):
            found.extend(f"{path}::{member}" for member in changed_members(git, reader_for(source.language), head, base, path))
    return tuple(sorted(found))


@dataclass
class Rejections:
    git: GitObjects
    source: Source
    texts: Conversations
    comments: dict[int, tuple[Comment, ...]]

    def answered(self, pull: ClosedPull) -> bool:
        """Whether a maintainer answered. The reviews cost a request each, so they are read only when no comment did."""
        if any(by_maintainer(comment, pull) for comment in self.comments.get(pull.number, ())):
            return True
        return any(by_maintainer(comment, pull) for comment in self.texts.reviews(pull.number))

    def base_of(self, pull: ClosedPull) -> str | None:
        if self.git.commit(pull.head) is None or self.git.commit(pull.base) is None:
            return None
        return self.git.merge_base(pull.head, pull.base)

    def settled(self, pull: ClosedPull) -> tuple[RejectedOutcome, tuple[str, ...]]:
        """What became of a pull request that closed without merging, with the functions it edits when it is kept."""
        if pull.bot:
            return "opened_by_a_bot", ()
        if not self.answered(pull):
            return "no_maintainer_answered", ()
        base = self.base_of(pull)
        if base is None:
            return "commits_missing", ()
        functions = functions_between(self.git, self.source, base, pull.head)
        if not functions:
            return "edits_no_function", ()
        return "rejected", functions


@dataclass
class Reviews:
    """The review comments of merged pull requests, each placed on the function it was written on."""

    git: GitObjects
    source: Source
    landed: Landed
    prover: Prover

    def function_of(self, comment: LineComment) -> str | None:
        """The function a comment's line sits in at the commit it was written on."""
        if comment.line is None or self.git.commit(comment.commit) is None:
            return None
        reader = reader_for(self.source.language)
        text = decoded(self.git.blob(comment.commit, comment.path))
        if text is None or not reader.parses(text):
            return None
        names = reader.function_trees(text)
        for unit in reader.units(text):
            if unit.name in names and unit.start <= comment.line <= unit.end:
                return f"{comment.path}::{unit.name}"
        return None

    def edited_function(self, pull: MergedPull, comment: LineComment) -> str | None:
        """The function a comment is on, when the merge edited it."""
        edited = self.landed.edits.of(pull.merge_commit)
        if comment.path not in {edit.change.path for edit in edited.values()}:
            return None
        found = self.function_of(comment)
        if found in edited:
            return found
        return None

    def debate(self, pull: MergedPull, thread: tuple[LineComment, ...]) -> SpokenPiece | None:
        if not debated(thread):
            return None
        function = self.edited_function(pull, thread[0])
        if function is None:
            return None
        return SpokenPiece(piece="debate", pull=pull.number, commit=thread[0].commit, functions=(function,), comments=tuple(item.comment.url for item in thread))

    def reviewed(self, pull: MergedPull, author: str, comment: LineComment) -> ReviewedPiece | None:
        """A comment someone else wrote on a commit where a test the pull request merged with fails."""
        if comment.comment.author == author or comment.commit == pull.head:
            return None
        if not self.prover.probes_of(pull.merge_commit):
            return None
        function = self.edited_function(pull, comment)
        if function is None:
            return None
        seen = self.prover.states(pull.merge_commit, comment.commit)
        kept = self.prover.states(pull.merge_commit, pull.merge_commit)
        shown = tuple(TestResult(test=test, reviewed=seen[test], merged=kept[test]) for test in seen if decides(seen[test], kept[test]))
        if not shown:
            return None
        return ReviewedPiece(pull=pull.number, comment=comment.comment.id, url=comment.comment.url, function=function, reviewed_commit=comment.commit, merge_commit=pull.merge_commit, rows=shown)

    def pieces(self, closed: ClosedPull, comments: tuple[LineComment, ...]) -> tuple[ReviewedPiece | SpokenPiece, ...]:
        """The pieces one merged pull request's review gives. Only the comment that opens a thread is tested."""
        assert closed.merged is not None, "only a merged pull request's review is read"
        found: list[ReviewedPiece | SpokenPiece] = []
        for thread in threads(comments):
            for piece in (self.reviewed(closed.merged, closed.author, thread[0]), self.debate(closed.merged, thread)):
                if piece is not None:
                    found.append(piece)
        return tuple(found)
