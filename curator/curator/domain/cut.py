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


class SeenCommit(Frozen):
    """The change as one reviewer saw it: the commit their comment was written on, its merge base, the title and the
    moment of the comment, and every version of that review, which no reader may meet before deciding."""

    commit: str
    base: str
    title: str
    at: datetime
    event: str
    withheld: tuple[str, ...]


class CutFacts(Frozen):
    """The git and API facts one merged change gives a cut rule. `seen` is set for a change revised in its review."""

    subject: str
    subject_title: str
    reviewed: str
    base: str
    boundary: datetime
    boundary_event: str
    prerequisite: Cut | None
    seen: SeenCommit | None = None


class CutChoice(Frozen):
    """What a cut rule decides: the revisions compared, the cut this one may assume, the title and the boundary, and
    the versions kept from the reader although they were written by then."""

    code: CodeRevisions
    prerequisite: str | None
    title: str
    boundary: datetime
    boundary_event: str
    withheld: tuple[str, ...] = ()


CutRule = Callable[[CutFacts], CutChoice]


def reviewed_revision(merge_parents: tuple[str, ...], pull_head: str | None) -> str | None:
    """The change's head at merge: the merge's second parent, or the pull request's head for a squash or rebase."""
    if len(merge_parents) == 2:
        return merge_parents[1]
    return pull_head


def introducing_change(facts: CutFacts) -> CutChoice:
    """The journey's cut: the pull request that began the behaviour, as merged, compared with its own base."""
    assert facts.prerequisite is None, "the introducing change's cut assumes no earlier cut"
    code = CodeRevisions(reviewed=facts.reviewed, base=facts.base, teaching_base=facts.base)
    return CutChoice(code=code, prerequisite=None, title=facts.subject_title, boundary=facts.boundary, boundary_event=facts.boundary_event)


def consequence(facts: CutFacts) -> CutChoice:
    """The consequence's cut: the later pull request, compared with its own base, assuming the journey's cut. It is
    recorded for the evidence gates and never composed."""
    prerequisite = facts.prerequisite
    assert prerequisite is not None, "the consequence's cut assumes the journey's cut"
    code = CodeRevisions(reviewed=facts.reviewed, base=facts.base, teaching_base=facts.base)
    return CutChoice(code=code, prerequisite=prerequisite.id, title=facts.subject_title, boundary=facts.boundary, boundary_event=facts.boundary_event)


def reviewed_commit(facts: CutFacts) -> CutChoice:
    """The journey's cut on a change its review corrected: the commit the reviewer's comment was written on, compared
    with its merge base, at the moment of the comment."""
    seen = facts.seen
    assert seen is not None and facts.prerequisite is None, "a reviewed commit is cut from the comment written on it"
    code = CodeRevisions(reviewed=seen.commit, base=seen.base, teaching_base=seen.base)
    return CutChoice(code=code, prerequisite=None, title=seen.title, boundary=seen.at, boundary_event=seen.event, withheld=seen.withheld)


def revision(facts: CutFacts) -> CutChoice:
    """The same pull request as it merged, compared with the commit the reviewer saw. It is recorded for the evidence
    gates and never composed."""
    seen, prerequisite = facts.seen, facts.prerequisite
    assert seen is not None and prerequisite is not None, "a revision's cut assumes the reviewed commit's"
    code = CodeRevisions(reviewed=facts.reviewed, base=seen.commit, teaching_base=seen.commit)
    return CutChoice(code=code, prerequisite=prerequisite.id, title=facts.subject_title, boundary=facts.boundary, boundary_event=facts.boundary_event)


CUT_RULES: dict[str, CutRule] = {
    "introducing_change": introducing_change,
    "consequence": consequence,
    "reviewed_commit": reviewed_commit,
    "revision": revision,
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


def admitted_view(candidates: tuple[ArtifactVersion, ...], boundary: datetime, withheld: tuple[str, ...]) -> tuple[tuple[str, ...], tuple[tuple[str, str], ...]]:
    """The candidates available by the boundary, and every other candidate with the reason it is excluded. A withheld
    version belongs to the review the decision turns on."""
    admitted: list[str] = []
    excluded: list[tuple[str, str]] = []
    for version in sorted({version.id: version for version in candidates}.values(), key=lambda version: version.id):
        reason = exclusion(version, boundary)
        if version.id in withheld:
            reason = "part of the review the decision turns on"
        if reason is None:
            admitted.append(version.id)
        else:
            excluded.append((version.id, reason))
    return tuple(admitted), tuple(excluded)


def cut_record(family: FamilySpec, facts: CutFacts, choice: CutChoice, candidates: tuple[ArtifactVersion, ...]) -> Cut:
    admitted, excluded = admitted_view(candidates, choice.boundary, choice.withheld)
    return Cut(
        id=short_id("cut", family.key, facts.subject, choice.code.reviewed),
        family=family.key,
        subject=facts.subject,
        subject_title=choice.title,
        code=choice.code,
        boundary=choice.boundary,
        boundary_basis=choice.boundary_event,
        admitted=admitted,
        excluded=excluded,
        prerequisite=choice.prerequisite,
    )
