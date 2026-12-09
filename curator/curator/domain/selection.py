"""Which changes that held become seeds (docs/curator.md section 4, "Trajectories").

A change that held seeds a challenge only when it outlived something: a later change to the function ran on it without
touching its behaviour, or it is the newest change and 90 days have passed since it was committed. Its pull request
must also carry a judgement a reader can test: a participant other than its author reviewed or commented before the
merge, or the change's tests rewrote an existing assertion. The whole catalogue, every repository counted, then holds
fewer held challenges than corrected ones, so caution is never the winning strategy by construction and neither is
shipping."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta

from curator.domain.contracts import ArtifactVersion, PullSnapshot, RecordOutcome
from curator.domain.lineage import FunctionChange

REMARK_KINDS = ("review", "review_comment", "issue_comment")
OUTLIVED_AFTER = timedelta(days=90)
HELD_OUTCOMES: frozenset[RecordOutcome] = frozenset({"merged"})
CORRECTED_OUTCOMES: frozenset[RecordOutcome] = frozenset({"merged_then_fixed", "merged_then_reverted", "closed_by_maintainer"})


@dataclass(frozen=True)
class Remark:
    """One review or comment on the pull request, with its text."""

    version: ArtifactVersion
    text: str


def outlived(cut: str, revisions: tuple[str, ...], committed_at: datetime, clock: datetime) -> bool:
    """Whether a later change to the function came after the cut, or the cut is the newest change and has stood for
    `OUTLIVED_AFTER` by the run's clock."""
    if revisions.index(cut) < len(revisions) - 1:
        return True
    return clock - committed_at >= OUTLIVED_AFTER


def participant_remark(pull: PullSnapshot, remark: Remark) -> bool:
    """A remark with words in it, written before the merge by someone other than the author and no bot."""
    version = remark.version
    if version.kind not in REMARK_KINDS or not remark.text.strip():
        return False
    if version.author is None or version.author == pull.author or version.agent == "platform_agent":
        return False
    return pull.merged_at is not None and version.created_at is not None and version.created_at <= pull.merged_at


def judgement(pull: PullSnapshot, remarks: tuple[Remark, ...], change: FunctionChange | None) -> str | None:
    """Why a held change's pull request carries a judgement worth testing, or None when it carries none."""
    if change is not None and change.assertion_changed:
        return "its tests rewrite an existing assertion"
    found = next((remark for remark in remarks if participant_remark(pull, remark)), None)
    if found is None:
        return None
    return f"a participant's {found.version.kind.replace('_', ' ')} before the merge"


@dataclass(frozen=True)
class Tally:
    """The catalogue's cases, counted by whether their record ends in a correction or in a merge that held."""

    corrected: int
    held: int

    def room_for_held(self) -> bool:
        return self.held < self.corrected


def tally(outcomes: Iterable[RecordOutcome]) -> Tally:
    counted = tuple(outcomes)
    return Tally(
        corrected=sum(1 for outcome in counted if outcome in CORRECTED_OUTCOMES),
        held=sum(1 for outcome in counted if outcome in HELD_OUTCOMES),
    )
