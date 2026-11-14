"""Cuts: the point where a reader takes a position, the revisions it compares, and what the blind stage may read
(section 8, "The two cuts", and section 6, "Admitted view").

A cut rule chooses the subject's revisions from facts a service gathered from git, and the admitted view keeps every
candidate version whose `available_by` is at or before the boundary on a basis other than `unknown`. Cut rules are
looked up by the name a family record gives in `cut_rule`. Whether `teaching_base` may move to the prerequisite's
reviewed revision is decided by C3 here, from member texts and probe values the service measured at both revisions.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

from curator.domain.contracts import ArtifactVersion, CodeRevisions, Cut, FamilySpec, Frozen, short_id


class TeachingBaseCheck(Frozen):
    """What C3 compares: every shown member's text, and every probe's observed result, at the cut's base and at the
    revision the teaching base would move to."""

    candidate: str
    members_at_base: dict[str, str]
    members_at_candidate: dict[str, str]
    values_at_base: dict[str, str]
    values_at_candidate: dict[str, str]


class CutFacts(Frozen):
    """The git and API facts one merged change gives a cut rule."""

    subject: str
    subject_title: str
    reviewed: str
    base: str
    boundary: datetime
    boundary_event: str
    prerequisite: Cut | None
    teaching: TeachingBaseCheck | None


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


def c3_holds(check: TeachingBaseCheck) -> bool:
    """Every shown member is byte-identical at both revisions, and every probe gives the same result at both."""
    if not check.members_at_base or set(check.members_at_base) != set(check.members_at_candidate):
        return False
    if any(check.members_at_candidate[name] != text for name, text in check.members_at_base.items()):
        return False
    if set(check.values_at_base) != set(check.values_at_candidate):
        return False
    return all(check.values_at_candidate[probe] == value for probe, value in check.values_at_base.items())


def introducing_change(facts: CutFacts) -> CutChoice:
    """The cut of family F1: the introducing pull request as merged, compared with its own base."""
    assert facts.prerequisite is None, "the introducing change's cut assumes no earlier cut"
    return CutChoice(code=CodeRevisions(reviewed=facts.reviewed, base=facts.base, teaching_base=facts.base), prerequisite=None)


def correcting_change(facts: CutFacts) -> CutChoice:
    """The cut of family F2: the fix, shown against the previous journey's reviewed revision when C3 holds, else its own base."""
    prerequisite = facts.prerequisite
    assert prerequisite is not None and prerequisite.code is not None, "the correction's cut needs the introducing cut"
    teaching_base = facts.base
    check = facts.teaching
    if check is not None and check.candidate == prerequisite.code.reviewed and c3_holds(check):
        teaching_base = check.candidate
    return CutChoice(
        code=CodeRevisions(reviewed=facts.reviewed, base=facts.base, teaching_base=teaching_base),
        prerequisite=prerequisite.id,
    )


def correction_alone(facts: CutFacts) -> CutChoice:
    """The cut of family F3: the fix as proposed, compared with its own base, after no earlier journey."""
    assert facts.prerequisite is None, "a correction shown alone assumes no earlier cut"
    return CutChoice(code=CodeRevisions(reviewed=facts.reviewed, base=facts.base, teaching_base=facts.base), prerequisite=None)


CUT_RULES: dict[str, CutRule] = {
    "introducing_change": introducing_change,
    "correcting_change": correcting_change,
    "correction_alone": correction_alone,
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
