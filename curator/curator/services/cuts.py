"""The cut stage as a service: it reads the git facts a cut rule needs, measures C3 for a cut with a prerequisite, and
gathers the versions the admitted view may hold. The rules and the admission themselves are pure, in `domain/cut.py`.
The rule is looked up by the name the family record gives, so this module names no family."""

from __future__ import annotations

import json

from curator.domain.contracts import ArtifactVersion, Capacity, CodeRevisions, Cut, Episode, FamilySpec, HistoryEvent, Observation, PullSnapshot
from curator.domain.cut import CUT_RULES, CutChoice, CutFacts, TeachingBaseCheck, cut_record, reviewed_revision
from curator.domain.distil import CodeInputs, Excerpts, blob_key, distil
from curator.domain.elision import member_texts
from curator.domain.outcome import Abstain
from curator.domain.profile import Profile
from curator.services.ports import GitObjects


def is_test(profile: Profile, path: str) -> bool:
    return any(path.startswith(f"{root}/") for root in profile.test_roots)


def gather_code(git: GitObjects, code: CodeRevisions, extra: tuple[str, ...], profile: Profile) -> CodeInputs:
    """The Python files the change touched between its base and `reviewed`, read at every revision a cut compares."""
    changed = tuple(path for path in git.changed_paths(code.reviewed, code.base) if path.endswith(".py"))
    revisions = sorted({code.base, code.teaching_base, code.reviewed, *extra})
    blobs: dict[str, str] = {}
    for path in changed:
        for revision in revisions:
            data = git.blob(revision, path)
            if data is not None:
                blobs[blob_key(path, revision)] = data.decode()
    return CodeInputs(blobs=blobs, changed=changed, tests=tuple(path for path in changed if is_test(profile, path)))


def merge_event(episode: Episode, pull: PullSnapshot) -> HistoryEvent | None:
    return next((event for event in episode.events if event.kind == "merged" and event.number == pull.number), None)


def observed(observation: Observation) -> str:
    return f"{observation.outcome}:{json.dumps(observation.value, sort_keys=True)}:{observation.exception}"


def probe_values(episode: Episode, revision: str) -> dict[str, str]:
    return {observation.probe_id: observed(observation) for observation in episode.observations if observation.revision == revision}


def shown_members(git: GitObjects, excerpts: Excerpts, revision: str) -> dict[str, str]:
    texts: dict[str, str] = {}
    for excerpt in excerpts.changes():
        data = git.blob(revision, excerpt.path)
        if data is None:
            continue
        for name, text in member_texts(data.decode(), excerpt.members).items():
            texts[f"{excerpt.path}::{name}"] = text
    return texts


def teaching_check(episode: Episode, family: FamilySpec, facts: CutFacts, candidate: str, git: GitObjects, capacity: Capacity, profile: Profile) -> TeachingBaseCheck | Abstain:
    """C3's evidence: the members the cut shows when it is taught from its own base, read at that base and at the
    candidate, and every probe's result at both."""
    code = CodeRevisions(reviewed=facts.reviewed, base=facts.base, teaching_base=facts.base)
    provisional = cut_record(family, facts, CutChoice(code=code, prerequisite=None), ())
    excerpts = distil(episode, provisional, capacity, gather_code(git, code, (), profile), None)
    if isinstance(excerpts, Abstain):
        return excerpts
    return TeachingBaseCheck(
        candidate=candidate,
        members_at_base=shown_members(git, excerpts, facts.base),
        members_at_candidate=shown_members(git, excerpts, candidate),
        values_at_base=probe_values(episode, facts.base),
        values_at_candidate=probe_values(episode, candidate),
    )


def related_to_prerequisite(episode: Episode, prerequisite: Cut, pull: PullSnapshot) -> set[str]:
    """The versions the prerequisite journey's events stand on: its subject, the releases that hold it, and what this
    change closes or references."""
    related = {prerequisite.subject}
    for relationship in episode.relationships:
        if relationship.kind == "releases" and relationship.target == prerequisite.subject:
            related.add(relationship.source)
        if relationship.kind in ("closes", "references") and relationship.source == pull.version:
            related.add(relationship.target)
    return related


def prerequisite_versions(episode: Episode, prerequisite: Cut, pull: PullSnapshot, boundary_at: HistoryEvent) -> set[str]:
    related = related_to_prerequisite(episode, prerequisite, pull)
    return {
        event.subject for event in episode.events
        if event.subject in related and prerequisite.boundary <= event.at < boundary_at.at
    }


def candidates(episode: Episode, pull: PullSnapshot, code: CodeRevisions, inputs: CodeInputs, prerequisite: Cut | None, merged: HistoryEvent) -> tuple[ArtifactVersion, ...]:
    """Every version the admitted view may hold, before availability is read."""
    wanted = {pull.version}
    if pull.body_version is not None:
        wanted.add(pull.body_version)
    wanted |= set(pull.commit_versions)
    natives = {blob_key(path, code.reviewed) for path in inputs.changed}
    natives |= {blob_key(path, code.teaching_base) for path in inputs.changed if path not in inputs.tests}
    issues = {str(number) for number in pull.closes}
    if prerequisite is not None:
        wanted |= prerequisite_versions(episode, prerequisite, pull, merged)
    return tuple(
        version for version in episode.versions
        if version.id in wanted
        or (version.kind == "blob" and version.native_id in natives)
        or (version.kind == "issue" and version.native_id in issues)
    )


def cut(episode: Episode, family: FamilySpec, pull: PullSnapshot, prerequisite: Cut | None, git: GitObjects, capacity: Capacity, profile: Profile) -> Cut | Abstain:
    """The family's cut on one merged pull request."""
    rule = CUT_RULES.get(family.cut_rule)
    assert rule is not None, f"no cut rule is named {family.cut_rule}"
    merged = merge_event(episode, pull)
    if merged is None or pull.merge_commit is None:
        return Abstain(reason="source_gap", stage="cut", detail=f"pull request {pull.number} has no merge event")
    merge = git.commit(pull.merge_commit)
    if merge is None or not merge.parents:
        return Abstain(reason="source_gap", stage="cut", detail=f"the merge {pull.merge_commit} is not readable")
    reviewed = reviewed_revision(merge.parents, pull.head)
    base = None
    if reviewed is not None:
        base = git.merge_base(reviewed, merge.parents[0])
    if reviewed is None or base is None:
        return Abstain(reason="source_gap", stage="cut", detail=f"no reviewed revision or merge base for {pull.merge_commit}")
    facts = CutFacts(
        subject=pull.version,
        subject_title=pull.title_at(merged.at),
        reviewed=reviewed,
        base=base,
        boundary=merged.at,
        boundary_event=merged.id,
        prerequisite=prerequisite,
        teaching=None,
    )
    if prerequisite is not None and prerequisite.code is not None and prerequisite.code.reviewed != base:
        check = teaching_check(episode, family, facts, prerequisite.code.reviewed, git, capacity, profile)
        if isinstance(check, Abstain):
            return check
        facts = facts.model_copy(update={"teaching": check})
    choice = rule(facts)
    inputs = gather_code(git, choice.code, (), profile)
    return cut_record(family, facts, choice, candidates(episode, pull, choice.code, inputs, prerequisite, merged))
