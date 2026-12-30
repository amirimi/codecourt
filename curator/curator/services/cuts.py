"""The cut stage as a service: it reads the git facts a cut rule needs and gathers the versions the admitted view may
hold. The rules and the admission themselves are pure, in `domain/cut.py`.
The rule is looked up by the name the family record gives, so this module names no family."""

from __future__ import annotations


from curator.domain.contracts import ArtifactVersion, CodeRevisions, Cut, Episode, FamilySpec, HistoryEvent, PullSnapshot
from curator.domain.cut import CUT_RULES, CutChoice, CutFacts, SeenCommit, cut_record, reviewed_revision
from curator.domain.distil import CodeInputs, blob_key
from curator.domain.outcome import Abstain
from curator.domain.profile import Profile
from curator.domain.readers import reader_for
from curator.services.lineage import is_test_path
from curator.services.ports import GitObjects


def gather_code(git: GitObjects, code: CodeRevisions, extra: tuple[str, ...], profile: Profile, within: frozenset[str] | None) -> CodeInputs:
    """The source files the change touched between its base and `reviewed`, read at every revision a cut compares.
    `within` keeps only the named files, for two commits that other work landed between."""
    changed = tuple(path for path in git.changed_paths(code.reviewed, code.base) if reader_for(profile.language).is_source(path) and (within is None or path in within))
    revisions = sorted({code.base, code.teaching_base, code.reviewed, *extra})
    blobs: dict[str, str] = {}
    for path in changed:
        for revision in revisions:
            data = git.blob(revision, path)
            if data is not None:
                blobs[blob_key(path, revision)] = data.decode()
    return CodeInputs(blobs=blobs, changed=changed, tests=tuple(path for path in changed if is_test_path(path, profile.source)))


def merge_event(episode: Episode, pull: PullSnapshot) -> HistoryEvent | None:
    return next((event for event in episode.events if event.kind == "merged" and event.number == pull.number), None)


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
    """Every version the admitted view may hold, before availability is read: the pull request, its commits and its
    thread, the changed files at both revisions, and the issues it closes."""
    wanted = {pull.version}
    if pull.body_version is not None:
        wanted.add(pull.body_version)
    wanted |= set(pull.commit_versions)
    wanted |= {*pull.reviews, *pull.review_comments, *pull.issue_comments}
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


def seen_commit(episode: Episode, pull: PullSnapshot, git: GitObjects, mainline: str) -> SeenCommit | Abstain | None:
    """The commit the episode's review comment was written on, or None when the change was not revised in its review."""
    objection = episode.objection
    if objection is None:
        return None
    event = episode.event(objection.event)
    assert event is not None, "an objection names an event of the episode"
    base = git.merge_base(objection.commit, mainline)
    if base is None:
        return Abstain(reason="source_gap", stage="cut", detail=f"no merge base for the reviewed commit {objection.commit}")
    return SeenCommit(commit=objection.commit, base=base, title=pull.title_at(event.at), at=event.at, event=event.id, withheld=objection.withheld)


def cut_facts(episode: Episode, pull: PullSnapshot, prerequisite: Cut | None, git: GitObjects) -> CutFacts | Abstain:
    """What git and the API say of one merged pull request, or why it has no cut."""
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
    seen = seen_commit(episode, pull, git, merge.parents[0])
    if isinstance(seen, Abstain):
        return seen
    return CutFacts(
        subject=pull.version,
        subject_title=pull.title_at(merged.at),
        reviewed=reviewed,
        base=base,
        boundary=merged.at,
        boundary_event=merged.id,
        prerequisite=prerequisite,
        seen=seen,
    )


def chosen_cut(rule_name: str, facts: CutFacts) -> CutChoice:
    rule = CUT_RULES.get(rule_name)
    assert rule is not None, f"no cut rule is named {rule_name}"
    return rule(facts)


def own_files(pull: PullSnapshot, facts: CutFacts) -> frozenset[str] | None:
    """The files to read when the cut compares two commits of one pull request, whose branch may have taken in other
    work between them. Every other cut compares a change with its own merge base and needs no bound."""
    if facts.seen is None or facts.prerequisite is None:
        return None
    return frozenset(found.path for found in pull.files)


def recorded_cut(episode: Episode, family: FamilySpec, facts: CutFacts, choice: CutChoice, pull: PullSnapshot, inputs: CodeInputs) -> Cut:
    """The chosen cut with its admitted view."""
    merged = merge_event(episode, pull)
    assert merged is not None, "the cut's facts were read from the merge"
    return cut_record(family, facts, choice, candidates(episode, pull, choice.code, inputs, facts.prerequisite, merged))
