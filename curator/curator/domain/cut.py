"""Cuts: the point where a reader takes a position, the revisions it compares, and what the blind stage may read
(section 8, "The two cuts", and section 6, "Admitted view").

A cut rule chooses the subject's revisions from facts a service gathered from git, and the admitted view keeps every
candidate version whose `available_by` is at or before the boundary on a basis other than `unknown`. Cut rules are
looked up by the name a family record gives in `cut_rule` or `consequence_rule`. Every cut is compared with its own
base.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

from curator.domain.contracts import ArtifactVersion, CodeRevisions, Cut, FamilySpec, Frozen, short_id


class CutFacts(Frozen):
    """The git and API facts one merged change gives a cut rule."""

    subject: str
    subject_title: str
    reviewed: str
    base: str
    boundary: datetime
    boundary_event: str
    prerequisite: Cut | None


class CutChoice(Frozen):
    """What a cut rule decides: the revisions compared and the cut this one may assume."""

    code: CodeRevisions
    prerequisite: str | None


CutRule = Callable[[CutFacts], CutChoice]


def reviewed_revision(merge_parents: tuple[str, ...], pull_head: str | None) -> str | None:
    """The change's head at merge: the merge's second parent, or the pull request's head for a squash or rebase."""
    if len(merge_parents) == 2:
        return merge_parents[1]
    return pull_head


def introducing_change(facts: CutFacts) -> CutChoice:
    """The journey's cut: the pull request that began the behaviour, as merged, compared with its own base."""
    assert facts.prerequisite is None, "the introducing change's cut assumes no earlier cut"
    return CutChoice(code=CodeRevisions(reviewed=facts.reviewed, base=facts.base, teaching_base=facts.base), prerequisite=None)


def consequence(facts: CutFacts) -> CutChoice:
    """The consequence's cut: the later pull request, compared with its own base, assuming the journey's cut. It is
    recorded for the evidence gates and never composed."""
    prerequisite = facts.prerequisite
    assert prerequisite is not None, "the consequence's cut assumes the journey's cut"
    return CutChoice(code=CodeRevisions(reviewed=facts.reviewed, base=facts.base, teaching_base=facts.base), prerequisite=prerequisite.id)


CUT_RULES: dict[str, CutRule] = {
    "introducing_change": introducing_change,
    "consequence": consequence,
}


def exclusion(version: ArtifactVersion, boundary: datetime) -> str | None:
    """Why a version stays out of the admitted view, or None when it is admitted."""
    if version.availability_basis == "unknown":
        return "availability unknown"
    if version.available_by is None:
        return "no proven availability"
    if version.available_by > boundary:
        return f"available only from {version.available_by.isoformat()}"
    return None


def admitted_view(candidates: tuple[ArtifactVersion, ...], boundary: datetime) -> tuple[tuple[str, ...], tuple[tuple[str, str], ...]]:
    """The candidates available by the boundary, and every other candidate with the reason it is excluded."""
    admitted: list[str] = []
    excluded: list[tuple[str, str]] = []
    for version in sorted({version.id: version for version in candidates}.values(), key=lambda version: version.id):
        reason = exclusion(version, boundary)
        if reason is None:
            admitted.append(version.id)
        else:
            excluded.append((version.id, reason))
    return tuple(admitted), tuple(excluded)


def cut_record(family: FamilySpec, facts: CutFacts, choice: CutChoice, candidates: tuple[ArtifactVersion, ...]) -> Cut:
    admitted, excluded = admitted_view(candidates, facts.boundary)
    return Cut(
        id=short_id("cut", family.key, facts.subject, choice.code.reviewed),
        family=family.key,
        subject=facts.subject,
        subject_title=facts.subject_title,
        code=choice.code,
        boundary=facts.boundary,
        boundary_basis=facts.boundary_event,
        admitted=admitted,
        excluded=excluded,
        prerequisite=choice.prerequisite,
    )
