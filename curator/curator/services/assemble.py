"""`assemble`: a seed becomes an episode by the deterministic steps of docs/curator.md section 8, with no model.

Step 1 reads the fix and what it closes or names. The family's record then names its evidence builders, which run in
order: for F1 and F2, `probes` proposes and observes probes at the fix's base and head (step 2), and `attribution`
walks the discriminating probes back to the commit that began the behaviour, reads its pull request, records
`introduces` and `corrects`, and finds the report (steps 3 to 5). Step 6 maps each merge to the first release that
holds it. The cut stage later fills `Episode.cuts`, and `derive_outcomes` gives each cut's record outcome (step 7)."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime

from curator.domain.attribution import Limits
from curator.domain.budget import BudgetExhausted, Meter
from curator.domain.contracts import (
    ArtifactVersion,
    Attribution,
    AvailabilityBasis,
    Cut,
    CutOutcome,
    Episode,
    EventBasis,
    EventKind,
    FamilySpec,
    HistoryEvent,
    IssueSnapshot,
    Observation,
    Probe,
    PullSnapshot,
    RecordOutcome,
    Relationship,
    RelationshipKind,
    RelationshipMethod,
    RelationshipState,
    Seed,
    Use,
    VersionKind,
    sha256_text,
    short_id,
    version_id,
)
from curator.domain.dependencies import Unresolved
from curator.domain.relations import correcting_changes
from curator.domain.outcome import Abstain
from curator.domain.policy import Policy
from curator.domain.profile import Profile
from curator.services.observe import MeteredSandbox, PackageFiles, attribute, classify, observe, propose_probes
from curator.services.ports import CommitInfo, GitObjects, Sandbox, SourceReader, Store, TagRef
from curator.services.tests_tier import SecondTier, SuiteTools, attribute_tests, propose_tests, second_tier


MENTION = re.compile(r"(?<![\w/])#(\d+)\b")
REVERT = re.compile(r'^Revert "')
READABLE = ("complete", "partial")
ATTRIBUTED = ("regressed", "introduced_with_target")
SECOND_TIER_REASONS = ("no_discriminating_probe", "unharnessable")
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

    def relate(self, source: str, target: str, kind: RelationshipKind, state: RelationshipState, method: RelationshipMethod, basis: tuple[str, ...]) -> None:
        found = Relationship(source=source, target=target, kind=kind, state=state, method=method, basis=basis)
        if found not in self.relationships:
            self.relationships.append(found)

    def event(self, kind: EventKind, at: datetime, basis: EventBasis, subject: str, number: int | None, release: str | None) -> None:
        identifier = short_id("ev", kind, subject, at.isoformat())
        if any(existing.id == identifier for existing in self.events):
            return
        self.events.append(HistoryEvent(id=identifier, kind=kind, at=at, at_basis=basis, subject=subject, number=number, release=release))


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
    data = json.dumps({"sha": info.sha, "parents": list(info.parents), "tree": info.tree, "message": info.message}, sort_keys=True).encode()
    url = f"https://github.com/{context.profile.repository}/commit/{info.sha}"
    return git_version(context, assembly, "commit", info.sha, data, url, info.committed_at, (pull.merged_at, (pull.version,)), context.policy.use["repository_code"])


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


def record_merge(context: Context, assembly: Assembly, pull: PullSnapshot, revisions: Revisions) -> None:
    assert pull.merged_at is not None
    keep_version(context, assembly, pull.version)
    assembly.event("merged", pull.merged_at, "api_event", pull.version, pull.number, None)
    assembly.merges.append((pull, revisions))


def build_probes(context: Context, assembly: Assembly) -> Abstain | None:
    """Step 2: probes from the fix's tests, observed at the fix's base and head. When the harness reaches no
    discriminating probe and the second tier runs, the fix's own tests are tried there."""
    stopped = harness_probes(context, assembly)
    if stopped is None or stopped.reason not in SECOND_TIER_REASONS or context.tier is None:
        return stopped
    return test_probes(context, assembly, context.tier)


def test_probes(context: Context, assembly: Assembly, tier: SecondTier) -> Abstain | None:
    revisions = assembly.fix_revisions
    probes = propose_tests(assembly.fix, revisions.base, revisions.head, context.git, context.profile, context.policy)
    if not probes:
        return stop("no_discriminating_probe", "tests", f"pull request {assembly.fix.number} adds or changes no test function")
    for revision in (revisions.base, revisions.head):
        lock = tier.lock_at(revision)
        if isinstance(lock, Unresolved):
            return stop("environment_unresolved", "tests", f"{revision[:8]}: {lock.detail}")
    observations = tier.observe(probes, (revisions.base, revisions.head))
    classified = classify(probes, observations, revisions.base, revisions.head)
    assembly.probes = probes
    assembly.observations = observations
    assembly.discriminating = classified.discriminating
    if classified.discriminating:
        return None
    return stop("no_discriminating_probe", "tests", f"none of {len(probes)} tests fails at {revisions.base[:8]} and passes at {revisions.head[:8]}")


def harness_probes(context: Context, assembly: Assembly) -> Abstain | None:
    revisions = assembly.fix_revisions
    probes = propose_probes(assembly.fix, revisions.base, revisions.head, context.git, context.profile, context.policy)
    if not probes:
        return stop("no_discriminating_probe", "probes", f"the tests of pull request {assembly.fix.number} call no changed function with literals")
    observations = observe(probes, (revisions.base, revisions.head), context.sandbox, context.files)
    classified = classify(probes, observations, revisions.base, revisions.head)
    assembly.probes = probes
    assembly.observations = observations
    assembly.discriminating = classified.discriminating
    if classified.discriminating:
        return None
    at_head = [item for item in observations if item.revision == revisions.head]
    if all(item.outcome in ("unharnessable", "absent") for item in at_head):
        return stop("unharnessable", "probes", f"the harness could not run any of {len(probes)} probes at {revisions.head}")
    return stop("no_discriminating_probe", "probes", f"none of {len(probes)} probes differs between {revisions.base} and {revisions.head}")


def observation_basis(assembly: Assembly) -> tuple[str, ...]:
    revisions = assembly.fix_revisions
    chosen = {probe.id for probe in assembly.discriminating}
    return tuple(item.id for item in assembly.observations if item.probe_id in chosen and item.revision in (revisions.base, revisions.head))


def build_attribution(context: Context, assembly: Assembly) -> Abstain | None:
    """Steps 3 and 4: attribute, read the introducing pull request with what it closes, and relate it to the
    behaviour."""
    found = attribution_of(context, assembly)
    assembly.attribution = found
    if found.result not in ATTRIBUTED:
        return stop(found.result, "attribution", f"the walk from {assembly.fix_revisions.base} gave {found.result}")
    if found.pull is None or found.commit is None:
        return stop("fix_without_introducer", "attribution", f"{found.commit} belongs to no pull request")
    introducing = read_pull(context, found.pull)
    if isinstance(introducing, Abstain):
        return introducing
    revisions = revisions_of(context, introducing)
    if isinstance(revisions, Abstain):
        return revisions
    record_merge(context, assembly, introducing, revisions)
    close_issues(context, assembly, introducing)
    relate_behaviour(context, assembly, introducing, found.commit)
    return None


def attribution_of(context: Context, assembly: Assembly) -> Attribution:
    start = assembly.fix_revisions.base
    budget = context.policy.budget
    if all(probe.tier == "tests" for probe in assembly.discriminating):
        assert context.tier is not None, "test probes were observed, so the second tier runs"
        limits = Limits(commits=budget.attribution_commits, months=budget.attribution_months, repeats=context.policy.tests_sandbox.repeats)
        return attribute_tests(assembly.discriminating, start, context.tier, context.sources, context.profile.repository, limits)
    limits = Limits(commits=budget.attribution_commits, months=budget.attribution_months, repeats=context.policy.sandbox.repeats)
    return attribute(assembly.discriminating, start, context.sandbox, context.files, context.git, context.sources, context.profile.repository, limits)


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


def relate_behaviour(context: Context, assembly: Assembly, introducing: PullSnapshot, commit: str) -> None:
    """Step 4: `introduces` from the introducing pull request and `corrects` from the fix, both to the commit where
    the behaviour began, corroborated by the observations."""
    info = context.git.commit(commit)
    assert info is not None, f"the attributed commit {commit} cannot be read"
    behaviour = commit_version(context, assembly, info, introducing)
    basis = observation_basis(assembly)
    fix = assembly.fix
    assembly.relate(introducing.version, behaviour, "contains", "explicit", "ancestry", (introducing.version,))
    assembly.relate(introducing.version, behaviour, "introduces", "corroborated", "behaviour", basis)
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


BUILDERS: dict[str, Builder] = {"probes": build_probes, "report": find_report, "attribution": build_attribution}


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


def notes_date(notes: str | None, tag: str) -> datetime | None:
    if notes is None:
        return None
    version = re.escape(tag.removeprefix("v"))
    found = re.search(rf"^\s*v?{version}\s*\((\d{{4}})-(\d{{2}})-(\d{{2}})\)", notes, re.MULTILINE)
    if found is None:
        return None
    return datetime(int(found.group(1)), int(found.group(2)), int(found.group(3)), tzinfo=UTC)


def map_releases(context: Context, assembly: Assembly) -> None:
    """Step 6: for each merge, the first tag by creation date that contains it, dated by the history file at the tag
    or else by the tag's commit."""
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
        if notes is not None:
            subject = git_version(context, assembly, "blob", f"{context.profile.history_file}@{tag.commit}", notes, f"https://github.com/{context.profile.repository}/blob/{tag.commit}/{context.profile.history_file}", created, (None, ()), context.policy.use["release_notes"])
            assembly.relate(subject, pull.version, "releases", "explicit", "tag_contains", (tag_version, merge_version))
            when = notes_date(notes.decode(errors="replace"), tag.name)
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


def assemble(seed: Seed, families: tuple[FamilySpec, ...], store: Store, sandbox: Sandbox, sources: SourceReader, git: GitObjects, profile: Profile, policy: Policy, meter: Meter, suite: SuiteTools | None) -> Assembled | Abstain:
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
        if corrected(episode, cut.subject, "reverts"):
            outcome = "merged_then_reverted"
        elif corrected(episode, cut.subject, "corrects"):
            outcome = "merged_then_fixed"
        found.append(CutOutcome(cut=cut.id, outcome=outcome))
    return tuple(found)
