"""`assemble`: a seed becomes an episode by the deterministic steps of docs/curator.md section 8, with no model.

Step 1 reads the seed's pull request, and what it closes or names. For a change that was fixed or reverted that is the
fix, the consequence's pull request, and for a change that held it is the change's own. The family's record then names
its evidence builders, which run in order. `table` takes the rows of the function's table that flip again at the
consequence as probes, observes them at the fix's base and head, and reads the pull request that holds the cut commit
as the change that began the behaviour, with no walk (steps 2 to 4). `held_table` takes the rows that flipped at the
change, observes them at its own base and head and at the newest change to the function. `report` finds the report
(step 5). `review` reads the comment a change was revised after, and observes the merged version's tests at the commit
that comment was written on and at the head that merged. Step 6 maps
each merge to the first release that holds it. The cut stage later fills `Episode.cuts`, and `derive_outcomes` gives each cut's record outcome (step 7)."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import assert_never

from curator.domain.budget import BudgetExhausted, Meter
from curator.domain.contracts import (
    ArtifactVersion,
    Attribution,
    AvailabilityBasis,
    ChainLink,
    Cut,
    CutOutcome,
    Episode,
    EventBasis,
    EventKind,
    FamilySpec,
    HistoryEvent,
    IssueSnapshot,
    Objection,
    LinkTrajectory,
    Observation,
    Probe,
    PullSnapshot,
    RecordOutcome,
    Relationship,
    RelationshipKind,
    RelationshipMethod,
    RelationshipState,
    Seed,
    Trajectory,
    Use,
    VersionKind,
    sha256_text,
    short_id,
    version_id,
)
from curator.domain.consequence import Consequence, Finding, Held, Revised
from curator.domain.observed import executed
from curator.domain.readers import unit_at
from curator.domain.relations import correcting_changes, revised_in_review
from curator.domain.release_notes import release_date, release_section
from curator.domain.outcome import Abstain
from curator.domain.observed import repeated
from curator.domain.policy import Policy
from curator.domain.profile import Profile
from curator.services.observe import MeteredSandbox, PackageFiles, classify
from curator.services.ports import CommitInfo, GitObjects, Sandbox, SourceReader, Store, TagRef
from curator.services.remarks import pull_comments, same_review
from curator.services.table import harness_probe
from curator.services.tests_tier import SecondTier, SuiteTools, observe_probes, second_tier


MENTION = re.compile(r"(?<![\w/])#(\d+)\b")
REVERT = re.compile(r'^Revert "')
READABLE = ("complete", "partial")
CLOSING_SECONDS = 120


@dataclass(frozen=True)
class Revisions:
    merge: str
    head: str
    base: str


@dataclass(frozen=True)
class Context:
    seed: Seed
    families: tuple[FamilySpec, ...]
    store: Store
    sandbox: Sandbox
    sources: SourceReader
    git: GitObjects
    profile: Profile
    policy: Policy
    meter: Meter
    files: PackageFiles
    tier: SecondTier | None
    finding: Finding


@dataclass
class Assembly:
    """What the steps have found so far. Builders add to it and nothing else."""

    fix: PullSnapshot
    fix_revisions: Revisions
    fetched_at: datetime
    versions: dict[str, ArtifactVersion] = field(default_factory=dict)
    relationships: list[Relationship] = field(default_factory=list)
    events: list[HistoryEvent] = field(default_factory=list)
    closed: list[IssueSnapshot] = field(default_factory=list)
    probes: tuple[Probe, ...] = ()
    observations: tuple[Observation, ...] = ()
    discriminating: tuple[Probe, ...] = ()
    attribution: Attribution | None = None
    merges: list[tuple[PullSnapshot, Revisions]] = field(default_factory=list)
    chain: list[ChainLink] = field(default_factory=list)
    end: Trajectory | None = None
    newest: str | None = None
    objection: Objection | None = None

    def relate(self, source: str, target: str, kind: RelationshipKind, state: RelationshipState, method: RelationshipMethod, basis: tuple[str, ...]) -> None:
        found = Relationship(source=source, target=target, kind=kind, state=state, method=method, basis=basis)
        if found not in self.relationships:
            self.relationships.append(found)

    def event(self, kind: EventKind, at: datetime, basis: EventBasis, subject: str, number: int | None, release: str | None) -> str:
        identifier = short_id("ev", kind, subject, at.isoformat())
        if not any(existing.id == identifier for existing in self.events):
            self.events.append(HistoryEvent(id=identifier, kind=kind, at=at, at_basis=basis, subject=subject, number=number, release=release))
        return identifier


Builder = Callable[[Context, Assembly], Abstain | None]


def stop(reason: str, stage: str, detail: str) -> Abstain:
    return Abstain.model_validate({"reason": reason, "stage": stage, "detail": detail})


def keep_version(context: Context, assembly: Assembly, identifier: str | None) -> None:
    if identifier is None or identifier in assembly.versions:
        return
    found = context.sources.version(identifier)
    if found is not None:
        assembly.versions[identifier] = found


def git_version(context: Context, assembly: Assembly, kind: VersionKind, native_id: str, data: bytes, url: str, created_at: datetime | None, available: tuple[datetime | None, tuple[str, ...]], use: Use) -> str:
    """A git object as a stored version. Commits are available by the API event that names them, other git
    versions are shown only after a decision and carry no availability."""
    available_by, refs = available
    identifier = version_id("git", context.profile.repository, kind, native_id, sha256_text(data.decode(errors="replace")))
    if identifier in assembly.versions:
        return identifier
    basis: AvailabilityBasis = "unknown"
    if available_by is not None:
        basis = "git_object_at_event"
    text_sha256 = sha256_text(data.decode(errors="replace"))
    version = ArtifactVersion(
        id=identifier,
        provider="git",
        repository=context.profile.repository,
        kind=kind,
        native_id=native_id,
        version_key=text_sha256,
        url=url,
        author=None,
        agent="none",
        object_sha256=context.store.put_object(data),
        text_sha256=text_sha256,
        created_at=created_at,
        edited_at=None,
        fetched_at=assembly.fetched_at,
        available_by=available_by,
        availability_basis=basis,
        availability_refs=refs,
        complete=True,
        use=use,
        license=context.profile.license,
    )
    context.store.record_version(version)
    assembly.versions[identifier] = version
    return identifier


def commit_version(context: Context, assembly: Assembly, info: CommitInfo, pull: PullSnapshot) -> str:
    return dated_commit(context, assembly, info, (pull.merged_at, (pull.version,)))


def dated_commit(context: Context, assembly: Assembly, info: CommitInfo, available: tuple[datetime | None, tuple[str, ...]]) -> str:
    """A commit's version, available by the API event that names it."""
    data = json.dumps({"sha": info.sha, "parents": list(info.parents), "tree": info.tree, "message": info.message}, sort_keys=True).encode()
    url = f"https://github.com/{context.profile.repository}/commit/{info.sha}"
    return git_version(context, assembly, "commit", info.sha, data, url, info.committed_at, available, context.policy.use["repository_code"])


def read_pull(context: Context, number: int) -> PullSnapshot | Abstain:
    found = context.sources.pull(context.profile.repository, number)
    if found.status not in READABLE or found.pull is None:
        return stop("source_gap", "assemble", f"pull request {number} could not be read: {found.status}")
    return found.pull


def revisions_of(context: Context, pull: PullSnapshot) -> Revisions | Abstain:
    return pull_revisions(context.git, pull)


def pull_revisions(git: GitObjects, pull: PullSnapshot) -> Revisions | Abstain:
    """The head at merge, the merge's second parent or the pull head for a squash or rebase, and its merge base with
    the merge's first parent."""
    if pull.merge_commit is None or pull.merged_at is None:
        return stop("source_gap", "assemble", f"pull request {pull.number} was not merged")
    merge = git.commit(pull.merge_commit)
    if merge is None or not merge.parents:
        return stop("source_gap", "assemble", f"the merge {pull.merge_commit} of pull request {pull.number} is missing")
    if len(merge.parents) > 1:
        head = merge.parents[1]
    else:
        head = git.pull_head(pull.number) or pull.head
    base = git.merge_base(head, merge.parents[0])
    if base is None:
        return stop("source_gap", "assemble", f"pull request {pull.number} has no merge base")
    return Revisions(merge=merge.sha, head=head, base=base)


def readable_issue(context: Context, number: int) -> IssueSnapshot | None:
    found = context.sources.issue(context.profile.repository, number)
    if found.status not in READABLE or found.issue is None or found.issue.is_pull:
        return None
    return found.issue


def closing_comment(context: Context, issue: IssueSnapshot, number: int) -> str | None:
    """The comment posted with the issue's closing that names the pull request, which says it closes the issue."""
    closings = [entry.at for entry in issue.timeline if entry.event == "closed" and entry.at is not None]
    for comment in issue.comments:
        version = context.sources.version(comment)
        text = context.sources.text(comment) or ""
        if version is None or version.created_at is None or f"#{number}" not in text:
            continue
        if any(abs((version.created_at - closed).total_seconds()) <= CLOSING_SECONDS for closed in closings):
            return comment
    return None


def mentioned(context: Context, pull: PullSnapshot) -> set[int]:
    text = context.sources.text(pull.body_version or "") or ""
    return {int(number) for number in MENTION.findall(text)} - {pull.number}


def connected(pull: PullSnapshot, number: int) -> bool:
    return any(entry.event == "connected" and entry.source_number == number for entry in pull.timeline)


def close_issues(context: Context, assembly: Assembly, pull: PullSnapshot) -> list[IssueSnapshot]:
    """`closes` from closing keywords and `connected` events, and from a closing comment that names the pull request.
    `references` for every other issue the pull request's timeline or body names."""
    closed: list[IssueSnapshot] = []
    for number in sorted(set(pull.closes) | set(pull.references) | mentioned(context, pull)):
        issue = readable_issue(context, number)
        if issue is None:
            continue
        keep_version(context, assembly, issue.version)
        comment = closing_comment(context, issue, pull.number)
        if number in pull.closes:
            method: RelationshipMethod = "closing_keyword"
            if connected(pull, number):
                method = "timeline"
            assembly.relate(pull.version, issue.version, "closes", "explicit", method, (pull.version,))
            closed.append(issue)
        elif comment is not None:
            keep_version(context, assembly, comment)
            assembly.relate(pull.version, issue.version, "closes", "explicit", "timeline", (comment,))
            closed.append(issue)
        else:
            assembly.relate(pull.version, issue.version, "references", "explicit", "timeline", (pull.version,))
    return closed


def keep_thread(context: Context, assembly: Assembly, pull: PullSnapshot) -> None:
    """The pull request's reviews, review comments and comments written before its merge, from which code decides
    whether a decision offers a request or a narrower option. No brief shows them to the writer."""
    assert pull.merged_at is not None
    for identifier in (*pull.reviews, *pull.review_comments, *pull.issue_comments):
        found = context.sources.version(identifier)
        if found is not None and found.created_at is not None and found.created_at <= pull.merged_at:
            keep_version(context, assembly, identifier)


def record_merge(context: Context, assembly: Assembly, pull: PullSnapshot, revisions: Revisions) -> None:
    assert pull.merged_at is not None
    keep_version(context, assembly, pull.version)
    keep_thread(context, assembly, pull)
    assembly.event("merged", pull.merged_at, "api_event", pull.version, pull.number, None)
    assembly.merges.append((pull, revisions))


def flipping(finding: Finding) -> tuple[str, frozenset[str]]:
    """The revision whose file the probes target and the test rows they take: the consequence's file and the rows it
    flipped again for a fix or a revert, the change's file and every row it flipped for a change that held, and the
    merged file and the rows the revision corrected for a change revised in its review."""
    match finding.change:
        case Consequence():
            return finding.change.consequence, frozenset(finding.change.rows)
        case Held():
            return finding.change.cut, frozenset(finding.change.flipped_at_cut)
        case Revised():
            return finding.change.revision, frozenset(finding.change.rows)
        case other:
            assert_never(other)


def table_probes(context: Context) -> tuple[Probe, ...]:
    """Every harness row of the table as a probe on the file the consequence changed, or the change that held, so the
    rows that did not flip stand as controls, and the tests rows that flipped."""
    finding = context.finding
    revision, rows = flipping(finding)
    target = f"{finding.table.paths[revision]}::{finding.lineage.member}"
    probes: list[Probe] = []
    for row in finding.table.rows:
        if row.test is None:
            probes.append(harness_probe(target, row.args))
        elif row.key in rows:
            probes.append(row.test)
    return tuple(probes)


def table_attribution(context: Context, discriminating: tuple[Probe, ...], pull: int | None) -> Attribution:
    """The behaviour began at the cut commit, where the table saw it flip. A row absent before the cut means the
    change created the function."""
    finding = context.finding
    cut = finding.change.cut
    before = finding.table.parents[cut]
    created = any(finding.table.cell(row, before) == "absent" for row in finding.change.flipped_at_cut)
    result = "regressed"
    if created:
        result = "introduced_with_target"
    return Attribution(result=result, commit=cut, pull=pull, probes=tuple(probe.id for probe in discriminating), probed=len(finding.table.revisions), path=finding.table.revisions)


def owning_pull(sources: SourceReader, repository: str, sha: str) -> int | None:
    """The merged pull request that landed a commit: the one whose merge commit or head it is, else the one that holds
    it among its commits. A commit can also sit in an unrelated pull request, such as a merge of branches, so the lowest
    number alone is not trusted."""
    held: list[int] = []
    for number in sorted(sources.commit_pulls(repository, sha)):
        pull = sources.pull(repository, number).pull
        if pull is None or pull.merged_at is None:
            continue
        if sha in (pull.merge_commit, pull.head):
            return number
        if sha in pull.commits:
            held.append(number)
    return next(iter(held), None)


def introducing_number(context: Context) -> int | None:
    return owning_pull(context.sources, context.profile.repository, context.finding.change.cut)


def observed_rows(context: Context, assembly: Assembly) -> Abstain | None:
    """The table's rows as probes, observed at the seed's base and head, and the ones that differ there."""
    return observed_between(context, assembly, assembly.fix_revisions.base, assembly.fix_revisions.head)


def observed_between(context: Context, assembly: Assembly, before: str, after: str) -> Abstain | None:
    """The table's rows as probes, observed at two revisions, and the ones that differ between them."""
    probes = table_probes(context)
    observations = observe_probes(probes, (before, after), context.sandbox, context.files, context.tier)
    classified = classify(probes, observations, before, after)
    assembly.probes = probes
    assembly.observations = observations
    assembly.discriminating = classified.discriminating
    if not classified.discriminating:
        return stop("no_discriminating_probe", "table", f"none of {len(probes)} rows differs between {before[:8]} and {after[:8]}")
    return None


def introducing_pull(context: Context, assembly: Assembly) -> tuple[PullSnapshot, Revisions] | Abstain:
    """The attribution, and the pull request that holds the cut commit with its revisions."""
    number = introducing_number(context)
    assembly.attribution = table_attribution(context, assembly.discriminating, number)
    if number is None:
        return stop("fix_without_introducer", "table", f"{context.finding.change.cut} belongs to no pull request")
    introducing = read_pull(context, number)
    if isinstance(introducing, Abstain):
        return introducing
    introduced = revisions_of(context, introducing)
    if isinstance(introduced, Abstain):
        return introduced
    return introducing, introduced


def build_table(context: Context, assembly: Assembly) -> Abstain | None:
    """Steps 2 to 4 from the function's table: the probes, the attribution, and the change that began the behaviour."""
    consequence = context.finding.change
    assert isinstance(consequence, Consequence), "the table builder reads a change that was fixed or reverted"
    stopped = observed_rows(context, assembly)
    if stopped is not None:
        return stopped
    found = introducing_pull(context, assembly)
    if isinstance(found, Abstain):
        return found
    introducing, introduced = found
    record_merge(context, assembly, introducing, introduced)
    close_issues(context, assembly, introducing)
    relate_behaviour(context, assembly, introducing, consequence.cut)
    follow_chain(context, assembly, consequence)
    return None


def build_held_table(context: Context, assembly: Assembly) -> Abstain | None:
    """Steps 2 to 4 for a change that held. The seed is the change's own pull request, so its base and head are where
    the rows flip, and the end state is observed at the newest change to the function."""
    held = context.finding.change
    assert isinstance(held, Held), "the held table builder reads a change that held"
    stopped = observed_rows(context, assembly)
    if stopped is not None:
        return stopped
    found = introducing_pull(context, assembly)
    if isinstance(found, Abstain):
        return found
    introducing, _ = found
    assert introducing.number == assembly.fix.number, "a change that held seeds its own pull request"
    relate_introduced(context, assembly, introducing, held.cut)
    assembly.end = "held"
    assembly.newest = context.finding.table.revisions[-1]
    observe_newest(context, assembly)
    return None


def objection_of(context: Context, assembly: Assembly, revised: Revised) -> Objection | Abstain:
    """The review comment the change was revised after, with the versions of its review, told as an event of its own."""
    comments = pull_comments(context.sources, context.store, assembly.fix)
    held = next(((version, comment) for version, comment in comments if comment.id == revised.remark), None)
    if held is None:
        return stop("source_gap", "review", f"pull request {assembly.fix.number} has no review comment {revised.remark}")
    version, comment = held
    if comment.original_commit_id != revised.cut or comment.original_line is None or comment.side == "LEFT":
        return stop("source_gap", "review", f"review comment {revised.remark} points at no line of the change at {revised.cut[:8]}")
    reviews = tuple(found for identifier in assembly.fix.reviews if (found := context.sources.version(identifier)) is not None)
    event = assembly.event("reviewed", comment.created_at, "api_event", version.id, assembly.fix.number, None)
    return Objection(version=version.id, event=event, commit=revised.cut, path=comment.path, line=comment.original_line, withheld=same_review(comments, reviews, comment))


def pointed_lines(context: Context, objection: Objection) -> frozenset[int]:
    """The lines of the function a review comment points at, at the commit it was written on."""
    data = context.git.blob(objection.commit, objection.path)
    if data is None:
        return frozenset()
    unit = unit_at(objection.path, data.decode(errors="replace"), objection.line)
    if unit is None:
        return frozenset()
    return frozenset(unit.lines())


def running(assembly: Assembly, objection: Objection, lines: frozenset[int]) -> tuple[Probe, ...]:
    """The discriminating probes that ran the pointed function at the commit the reviewer saw."""
    observed = {found.probe_id: found for found in assembly.observations if found.revision == objection.commit}
    return tuple(probe for probe in assembly.discriminating if lines & executed(probe, observed[probe.id]).get(objection.path, frozenset()))


def build_review(context: Context, assembly: Assembly) -> Abstain | None:
    """The evidence of a change its review corrected: the reviewer's comment, and the merged version's tests observed
    at the commit it was written on and at the head that merged. Only the tests that ran the function the comment points
    at stand behind the journey."""
    revised = context.finding.change
    assert isinstance(revised, Revised), "the review builder reads a change revised in its review"
    objection = objection_of(context, assembly, revised)
    if isinstance(objection, Abstain):
        return objection
    keep_version(context, assembly, objection.version)
    stopped = observed_between(context, assembly, revised.cut, revised.revision)
    if stopped is not None:
        return stopped
    assembly.discriminating = running(assembly, objection, pointed_lines(context, objection))
    if not assembly.discriminating:
        return stop("no_discriminating_probe", "review", f"no test that the revision corrected runs line {objection.line}'s function in {objection.path}")
    assembly.attribution = table_attribution(context, assembly.discriminating, revised.pull)
    comment = assembly.versions[objection.version]
    info = context.git.commit(revised.cut)
    assert info is not None, f"the table was observed at {revised.cut}, which git cannot read"
    seen = dated_commit(context, assembly, info, (comment.created_at, (comment.id,)))
    assembly.relate(assembly.fix.version, seen, "contains", "explicit", "timeline", (comment.id,))
    assembly.objection = objection
    return None


def chain_event(context: Context, assembly: Assembly, sha: str, trajectory: LinkTrajectory) -> str | None:
    """The event that tells one later link: its pull request's merge, or for a revert its commit when no pull request
    landed it. A fix with no pull request cannot be told."""
    number = owning_pull(context.sources, context.profile.repository, sha)
    if number is not None:
        pull = read_pull(context, number)
        if isinstance(pull, Abstain) or pull.merged_at is None:
            return None
        keep_version(context, assembly, pull.version)
        kind: EventKind = "merged"
        if trajectory == "reverted":
            kind = "reverted"
        return assembly.event(kind, pull.merged_at, "api_event", pull.version, pull.number, None)
    if trajectory != "reverted":
        return None
    info = context.git.commit(sha)
    assert info is not None, f"the chain names {sha}, which git cannot read"
    data = json.dumps({"sha": info.sha, "parents": list(info.parents), "tree": info.tree, "message": info.message}, sort_keys=True).encode()
    url = f"https://github.com/{context.profile.repository}/commit/{info.sha}"
    subject = git_version(context, assembly, "commit", info.sha, data, url, info.committed_at, (None, ()), context.policy.use["repository_code"])
    return assembly.event("reverted", info.committed_at, "git_committer", subject, None, None)


def follow_chain(context: Context, assembly: Assembly, consequence: Consequence) -> None:
    """The handoffs after the consequence, each told by its own event, then how the chain ended. A link that cannot be
    told ends the chain there as `unknown`. A chain that held is observed at the newest change to the function, so
    its end rests on an observation."""
    later: list[tuple[str, LinkTrajectory]] = [(link.sha, link.trajectory) for link in consequence.chain[1:]]
    if consequence.ended_by is not None:
        later.append((consequence.ended_by, "changed_again"))
    for sha, trajectory in later:
        event = chain_event(context, assembly, sha, trajectory)
        if event is None:
            assembly.end = "unknown"
            return
        assembly.chain.append(ChainLink(event=event, trajectory=trajectory))
    assembly.end = consequence.end
    assembly.newest = context.finding.table.revisions[-1]
    if consequence.end == "held":
        observe_newest(context, assembly)


def observe_newest(context: Context, assembly: Assembly) -> None:
    """The discriminating probes observed at the newest change to the function, where its file then lay. A result too
    few runs agreed on is left out, so no ending rests on it."""
    assert assembly.newest is not None, "the newest change is set before it is observed"
    if not assembly.discriminating:
        return
    path = context.finding.table.paths[assembly.newest]
    probes = tuple(at_path(probe, path) for probe in assembly.discriminating)
    found = observe_probes(probes, (assembly.newest,), context.sandbox, context.files, context.tier)
    assembly.observations = (*assembly.observations, *repeated(found, context.policy.sandbox.repeats))


def at_path(probe: Probe, path: str) -> Probe:
    """A harness probe pointed at the function's file at another revision, keeping its id, since a file can move
    between the consequence and the newest change. A test probe runs its own node id wherever the file is."""
    match probe.tier:
        case "harness":
            member = probe.target.split("::", 1)[1]
            return probe.model_copy(update={"target": f"{path}::{member}"})
        case "tests":
            return probe
        case other:
            assert_never(other)


def observation_basis(assembly: Assembly) -> tuple[str, ...]:
    revisions = assembly.fix_revisions
    chosen = {probe.id for probe in assembly.discriminating}
    return tuple(item.id for item in assembly.observations if item.probe_id in chosen and item.revision in (revisions.base, revisions.head))


def names_pull(context: Context, fix: PullSnapshot, number: int) -> bool:
    if number in mentioned(context, fix):
        return True
    for sha in fix.commits:
        info = context.git.commit(sha)
        if info is not None and number in {int(found) for found in MENTION.findall(info.message)}:
            return True
    return False


def reverts(context: Context, fix: PullSnapshot, merge: str) -> bool:
    for sha in fix.commits:
        info = context.git.commit(sha)
        if info is not None and (REVERT.match(info.message) or f"This reverts commit {merge}" in info.message):
            return True
    return False


def relate_introduced(context: Context, assembly: Assembly, introducing: PullSnapshot, commit: str) -> str:
    """`contains` and `introduces` from the introducing pull request to the commit where the behaviour began,
    corroborated by the observations, and that commit's version."""
    info = context.git.commit(commit)
    assert info is not None, f"the attributed commit {commit} cannot be read"
    behaviour = commit_version(context, assembly, info, introducing)
    assembly.relate(introducing.version, behaviour, "contains", "explicit", "ancestry", (introducing.version,))
    assembly.relate(introducing.version, behaviour, "introduces", "corroborated", "behaviour", observation_basis(assembly))
    return behaviour


def relate_behaviour(context: Context, assembly: Assembly, introducing: PullSnapshot, commit: str) -> None:
    """Step 4: `introduces` from the introducing pull request and `corrects` from the fix, both to the commit where
    the behaviour began, corroborated by the observations."""
    behaviour = relate_introduced(context, assembly, introducing, commit)
    basis = observation_basis(assembly)
    fix = assembly.fix
    assembly.relate(fix.version, behaviour, "corrects", "corroborated", "behaviour", basis)
    merge = introducing.merge_commit or ""
    if reverts(context, fix, merge):
        assembly.relate(fix.version, behaviour, "reverts", "corroborated", "commit_message", (fix.version,))
    if names_pull(context, fix, introducing.number):
        method: RelationshipMethod = "commit_message"
        if any(entry.event == "cross-referenced" and entry.source_number == fix.number for entry in introducing.timeline):
            method = "timeline"
        assembly.relate(fix.version, introducing.version, "references", "explicit", method, (fix.version,))


def advisory_report(context: Context, fix: PullSnapshot) -> ArtifactVersion | None:
    found = context.sources.advisories(context.profile.repository)
    if found.status not in READABLE:
        return None
    marks = [f"/pull/{fix.number}", *(sha for sha in (fix.merge_commit, fix.head) if sha)]
    for identifier in found.versions:
        text = context.sources.text(identifier) or ""
        version = context.sources.version(identifier)
        if version is not None and any(mark in text for mark in marks):
            return version
    return None


def find_report(context: Context, assembly: Assembly) -> Abstain | None:
    """Step 5: an issue the fix closes, an advisory that names the fix, or the fix's own description."""
    fix = assembly.fix
    if assembly.closed:
        issue = min(assembly.closed, key=lambda item: item.created_at)
        assembly.event("reported", issue.created_at, "api_event", issue.version, issue.number, None)
        return None
    advisory = advisory_report(context, fix)
    if advisory is not None and advisory.created_at is not None:
        assembly.versions[advisory.id] = advisory
        assembly.event("reported", advisory.created_at, "advisory", advisory.id, None, None)
        return None
    if fix.body_version is not None and (context.sources.text(fix.body_version) or "").strip():
        keep_version(context, assembly, fix.body_version)
        assembly.event("reported", fix.created_at, "api_event", fix.body_version, fix.number, None)
        return None
    return stop("no_report", "report", f"pull request {fix.number} closes no issue, no advisory names it, and it has no description")


BUILDERS: dict[str, Builder] = {"table": build_table, "held_table": build_held_table, "report": find_report, "review": build_review}


@dataclass
class Releases:
    """The repository's tags with their commits' dates, read once per episode."""

    context: Context
    dated: list[tuple[datetime, TagRef]] | None = None

    def tags(self) -> list[tuple[datetime, TagRef]]:
        if self.dated is None:
            dated = []
            for tag in self.context.git.tags(self.context.profile.tag_pattern):
                info = self.context.git.commit(tag.commit)
                if info is not None:
                    dated.append((info.committed_at, tag))
            self.dated = sorted(dated, key=lambda pair: (pair[0], pair[1].name))
        return self.dated

    def first_containing(self, merge: CommitInfo) -> tuple[datetime, TagRef] | None:
        for created, tag in self.tags():
            if created >= merge.committed_at and self.context.git.is_ancestor(merge.sha, tag.commit):
                return created, tag
        return None


def map_releases(context: Context, assembly: Assembly) -> None:
    """Step 6: for each merge, the first tag by creation date that contains it, dated by its section of the history file
    or else by the tag's commit. A history file with no section for the tag says nothing of the release, which is then
    known only by its tag."""
    releases = Releases(context=context)
    for pull, revisions in assembly.merges:
        merge = context.git.commit(revisions.merge)
        assert merge is not None
        found = releases.first_containing(merge)
        if found is None:
            continue
        created, tag = found
        merge_version = commit_version(context, assembly, merge, pull)
        tag_version = git_version(context, assembly, "tag", tag.name, tag.commit.encode(), f"https://github.com/{context.profile.repository}/releases/tag/{tag.name}", created, (None, ()), context.policy.use["repository_code"])
        assembly.relate(tag_version, merge_version, "releases", "explicit", "tag_contains", (tag_version,))
        assembly.relate(tag_version, pull.version, "releases", "explicit", "tag_contains", (tag_version, merge_version))
        notes = context.git.blob(tag.commit, context.profile.history_file)
        when = None
        subject = tag_version
        if notes is not None and release_section(notes.decode(errors="replace"), tag.name) is not None:
            subject = git_version(context, assembly, "blob", f"{context.profile.history_file}@{tag.commit}", notes, f"https://github.com/{context.profile.repository}/blob/{tag.commit}/{context.profile.history_file}", created, (None, ()), context.policy.use["release_notes"])
            assembly.relate(subject, pull.version, "releases", "explicit", "tag_contains", (tag_version, merge_version))
            when = release_date(notes.decode(errors="replace"), tag.name)
        if when is not None:
            assembly.event("released", when, "tag_notes", subject, None, tag.name)
        else:
            assembly.event("released", created.astimezone(UTC), "git_committer", subject, None, tag.name)


def begin(context: Context) -> Assembly | Abstain:
    """Step 1: the fix, its revisions, what it closes and names, and its merge."""
    fix = read_pull(context, context.seed.pull)
    if isinstance(fix, Abstain):
        return fix
    revisions = revisions_of(context, fix)
    if isinstance(revisions, Abstain):
        return revisions
    fix_version = context.sources.version(fix.version)
    assert fix_version is not None, f"the sources returned pull request {fix.number} without its version"
    assembly = Assembly(fix=fix, fix_revisions=revisions, fetched_at=fix_version.fetched_at)
    keep_version(context, assembly, fix.body_version)
    assembly.closed = close_issues(context, assembly, fix)
    record_merge(context, assembly, fix, revisions)
    return assembly


def episode_from(context: Context, assembly: Assembly) -> Episode:
    versions = tuple(assembly.versions.values())
    return Episode(
        id=short_id("ep", context.profile.key, context.seed.id),
        profile=context.profile.key,
        seed=context.seed.id,
        versions=versions,
        relationships=tuple(assembly.relationships),
        events=tuple(sorted(assembly.events, key=lambda event: (event.at, event.kind))),
        probes=assembly.probes,
        observations=assembly.observations,
        discriminating=tuple(probe.id for probe in assembly.discriminating),
        attribution=assembly.attribution,
        cuts=(),
        outcomes=(),
        horizon=max(version.fetched_at for version in versions).date(),
        chain=tuple(assembly.chain),
        end=assembly.end,
        newest=assembly.newest,
        objection=assembly.objection,
    )


@dataclass(frozen=True)
class Assembled:
    """The episode, and the families an evidence builder stopped, each with its reason."""

    episode: Episode
    stopped: dict[str, Abstain]


def builder_order(families: tuple[FamilySpec, ...]) -> tuple[str, ...]:
    """Every evidence builder the families name, once, in the order they first name it."""
    return tuple(dict.fromkeys(name for family in families for name in family.evidence))


def run_steps(context: Context) -> Assembled | Abstain:
    """The builders in order. A builder's stop removes every family that names it, and the seed stops only when no
    family is left."""
    started = begin(context)
    if isinstance(started, Abstain):
        return started
    stopped: dict[str, Abstain] = {}
    for name in builder_order(context.families):
        naming = [family.key for family in context.families if name in family.evidence and family.key not in stopped]
        if not naming:
            continue
        builder = BUILDERS.get(name)
        assert builder is not None, f"a family names the evidence builder {name}, which does not exist"
        found = builder(context, started)
        if found is None:
            continue
        for key in naming:
            stopped[key] = found
        if len(stopped) == len(context.families):
            return found
    map_releases(context, started)
    return Assembled(episode=episode_from(context, started), stopped=stopped)


def assemble(seed: Seed, finding: Finding, families: tuple[FamilySpec, ...], store: Store, sandbox: Sandbox, sources: SourceReader, git: GitObjects, profile: Profile, policy: Policy, meter: Meter, suite: SuiteTools | None) -> Assembled | Abstain:
    """A seed as an episode with the families its evidence stopped, or the reason it stopped. A spent budget gives
    `budget_paused`."""
    context = Context(
        seed=seed,
        families=families,
        store=store,
        sandbox=MeteredSandbox(inner=sandbox, meter=meter),
        sources=sources,
        git=git,
        profile=profile,
        policy=policy,
        meter=meter,
        files=PackageFiles(git=git, roots=profile.package_roots),
        tier=second_tier(suite, git, profile, policy, meter),
        finding=finding,
    )
    try:
        return run_steps(context)
    except BudgetExhausted as spent:
        return stop("budget_paused", "assemble", str(spent))


def corrected(episode: Episode, subject: str, kind: RelationshipKind) -> bool:
    return bool(correcting_changes(episode, subject, kind))


def derive_outcomes(episode: Episode, cuts: tuple[Cut, ...]) -> tuple[CutOutcome, ...]:
    """Step 7: each cut's record outcome. A cut on a change that was not merged gets none from F1 or F2."""
    merged = {event.subject for event in episode.events if event.kind == "merged"}
    found = []
    for cut in cuts:
        if cut.subject not in merged:
            continue
        outcome: RecordOutcome = "merged"
        if revised_in_review(cut, cuts):
            outcome = "revised_before_merge"
        elif corrected(episode, cut.subject, "reverts"):
            outcome = "merged_then_reverted"
        elif corrected(episode, cut.subject, "corrects"):
            outcome = "merged_then_fixed"
        found.append(CutOutcome(cut=cut.id, outcome=outcome))
    return tuple(found)
