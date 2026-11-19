"""Which changes that held become seeds (docs/curator.md section 4, "Trajectories").

A change that held seeds a challenge only when a later change to the function ran on it without touching its behaviour,
and its pull request carries a judgement a reader can test: a participant other than its author reviewed or commented
before the merge, or the change's tests rewrote an existing assertion. A repository's catalogue then holds no more held
challenges than fixed or reverted ones, so caution is never the winning strategy by construction and neither is
shipping."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from curator.domain.contracts import ArtifactVersion, FamilySpec, PullSnapshot
from curator.domain.lineage import FunctionChange

REMARK_KINDS = ("review", "review_comment", "issue_comment")


@dataclass(frozen=True)
class Remark:
    """One review or comment on the pull request, with its text."""

    version: ArtifactVersion
    text: str


def outlived(cut: str, revisions: tuple[str, ...]) -> bool:
    """Whether a later change to the function came after the cut. A change at the newest column held only because
    nothing has run on it since."""
    return revisions.index(cut) < len(revisions) - 1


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
    """A repository's curated challenges, counted by whether their family is seeded by changes that held."""

    corrected: int
    held: int

    def room_for_held(self) -> bool:
        return self.held < self.corrected


def tally(families: Iterable[FamilySpec]) -> Tally:
    counted = [("held" in family.seeds_from) for family in families]
    return Tally(corrected=counted.count(False), held=counted.count(True))
