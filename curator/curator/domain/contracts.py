"""The records every stage reads and writes, as section 5 of docs/curator.md defines them.

Every model is frozen, carries `schema_version: 1` and refuses fields it does not declare. A value that is not known
is None with a reason beside it, never a default. Work moves through three records: the `Episode` says what happened,
the `JourneyPlan` says what a reader goes through, and a `CaseDraft` is what one adapter renders for one application.
The generic records name no screen, no pull request and no number of options. Those constraints belong to a family's
record and skeleton, and to the adapter that shows the plan.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, JsonValue


SCHEMA_VERSION = 1


class Frozen(BaseModel):
    """Every curator value: immutable, versioned, and refusing any field it does not declare."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: Literal[1] = SCHEMA_VERSION


def short_id(prefix: str, *parts: str) -> str:
    """A stable identifier: the prefix and the first 16 hex characters of the SHA-256 of the parts."""
    hashed = hashlib.sha256("\0".join(parts).encode()).hexdigest()
    return f"{prefix}_{hashed[:16]}"


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


Provider = Literal["git", "github", "archive", "web"]
VersionKind = Literal[
    "commit",
    "blob",
    "tag",
    "pull",
    "issue",
    "issue_comment",
    "review",
    "review_comment",
    "timeline_event",
    "advisory",
    "document",
]
Agent = Literal["none", "platform_agent", "self_reported", "unknown"]
AvailabilityBasis = Literal["git_object_at_event", "never_edited", "edit_history", "archive_event", "quoted_by", "unknown"]
Use = Literal["excerpt", "quote", "metadata_only"]


class ArtifactVersion(Frozen):
    """One exact version of one source artifact, with the earliest moment it is proven to have existed."""

    id: str
    provider: Provider
    repository: str | None
    kind: VersionKind
    native_id: str
    version_key: str
    url: str
    author: str | None
    agent: Agent
    object_sha256: str
    text_sha256: str | None
    created_at: datetime | None
    edited_at: datetime | None
    fetched_at: datetime
    available_by: datetime | None
    availability_basis: AvailabilityBasis
    availability_refs: tuple[str, ...]
    complete: bool
    use: Use
    license: str | None


def version_id(provider: str, repository: str | None, kind: str, native_id: str, version_key: str) -> str:
    return short_id("av", provider, repository or "", kind, native_id, version_key)


class EvidenceRef(Frozen):
    """A span of a stored version: character offsets into normalised text, or 1-based inclusive lines of a blob."""

    version_id: str
    start: int
    end: int
    sha256: str


RelationshipKind = Literal["references", "closes", "contains", "reviews", "introduces", "corrects", "reverts", "releases"]
RelationshipState = Literal["explicit", "corroborated", "proposed", "rejected"]
RelationshipMethod = Literal["timeline", "closing_keyword", "commit_message", "ancestry", "behaviour", "tag_contains"]


class Relationship(Frozen):
    source: str
    target: str
    kind: RelationshipKind
    state: RelationshipState
    method: RelationshipMethod
    basis: tuple[str, ...]


ProbeOrigin = Literal["test_diff", "report", "generated"]
ProbeTier = Literal["harness", "tests"]


class ProbeOverlay(Frozen):
    """The test files a fix changed, read at its head and laid over every revision a tier-2 probe runs at. A path
    the fix deleted is deleted from the revision."""

    revision: str
    paths: tuple[str, ...]


class Probe(Frozen):
    """One question put to the code. Its answer is whatever the sandbox observes, never what a test or the model says.

    A `harness` probe is one input to one function, run by the evidence harness. A `tests` probe is one test function
    of the fix, its pytest node id as `target`, run by the project's own test runner with `overlay` laid over the
    revision. It has no arguments, reads `outcome`, and asserts nothing."""

    id: str
    tier: ProbeTier
    target: str
    args: tuple[JsonValue, ...]
    self_attrs: dict[str, JsonValue]
    read: str
    asserted: JsonValue | None
    origin: ProbeOrigin
    origin_ref: EvidenceRef | None
    overlay: ProbeOverlay | None


ObservationOutcome = Literal["value", "raised", "absent", "unharnessable", "harness_error", "timeout", "passed", "failed", "errored"]


class Observation(Frozen):
    """What one probe gave at one revision.

    For a `harness` probe, `lines` are the target file's lines that ran and `used` the ranges of each file the
    synthetic module was built from. For a `tests` probe, `lines` is empty and `used` holds the lines the test ran in
    each file of the revision, the overlay excluded. Either way `used` is the upstream code the answer depended on.
    `exception` names the type a `raised`, `failed` or `errored` outcome carried, `detail` the first line of its
    message, and `environment` the tier-2 environment the test ran in."""

    id: str
    probe_id: str
    revision: str
    outcome: ObservationOutcome
    value: JsonValue | None
    exception: str | None
    detail: str | None
    lines: tuple[int, ...]
    used: dict[str, tuple[tuple[int, int], ...]]
    harness_sha256: str
    image: str
    environment: str | None
    repeats: int


ClaimKind = Literal["recorded_fact", "observation", "structural", "attributed_position", "absence", "interpretation"]
CLAIM_KINDS: tuple[ClaimKind, ...] = (
    "recorded_fact",
    "observation",
    "structural",
    "attributed_position",
    "absence",
    "interpretation",
)


class StructuralQuery(Frozen):
    """A search over pinned blobs, with the result it gave when the claim was built."""

    pattern: str
    paths: tuple[str, ...]
    revision: str
    found: bool


class Claim(Frozen):
    id: str
    kind: ClaimKind
    text: str
    refs: tuple[EvidenceRef, ...]
    observations: tuple[str, ...]
    event: str | None
    query: StructuralQuery | None
    available_by: datetime | None


EventKind = Literal["opened", "reviewed", "objected", "revised", "merged", "released", "reported", "disclosed", "reverted", "closed"]
EventBasis = Literal["api_event", "git_committer", "tag_notes", "advisory"]


class HistoryEvent(Frozen):
    id: str
    kind: EventKind
    at: datetime
    at_basis: EventBasis
    subject: str
    number: int | None
    release: str | None


class CodeRevisions(Frozen):
    """The revisions a cut compares when it shows code."""

    reviewed: str
    base: str
    teaching_base: str


class Cut(Frozen):
    """One point where a reader may take a position, and the moment after which nothing may be shown before it."""

    id: str
    family: str
    subject: str
    subject_title: str | None
    code: CodeRevisions | None
    boundary: datetime
    boundary_basis: str
    admitted: tuple[str, ...]
    excluded: tuple[tuple[str, str], ...]
    prerequisite: str | None


AttributionResult = Literal["regressed", "introduced_with_target", "predates_window", "ambiguous", "unstable", "environment_confound"]


class Attribution(Frozen):
    result: AttributionResult
    commit: str | None
    pull: int | None
    probes: tuple[str, ...]
    probed: int
    path: tuple[str, ...]


RecordOutcome = Literal["merged", "merged_then_fixed", "merged_then_reverted", "revised_before_merge", "closed_by_maintainer", "superseded", "abandoned"]


class CutOutcome(Frozen):
    cut: str
    outcome: RecordOutcome


Trajectory = Literal["reverted", "fixed", "changed_again", "held", "unknown"]
LinkTrajectory = Literal["reverted", "fixed", "changed_again"]
Seeding = Literal["reverted", "fixed", "held", "revised"]


class ChainLink(Frozen):
    """One later handoff after the consequence, as the event that tells it: a fix or a revert of the link before, or the
    change that altered the last link again without a fix."""

    event: str
    trajectory: LinkTrajectory


class Objection(Frozen):
    """A review comment that the pull request answered with a change before it merged: the comment's version, the event
    of its writing, the commit it was written on, and the file and line it points at there. `withheld` names every
    version of the same review, so none of it is read before the decision."""

    version: str
    event: str
    commit: str
    path: str
    line: int
    withheld: tuple[str, ...]


class Episode(Frozen):
    """What happened around one seed. Versions are carried whole so pure gates can read their availability. `chain`
    holds the handoffs after the consequence and `end` how the chain ended, observed at `newest`, the newest change to
    the function the table read. `objection` is set for a change that was revised in its review."""

    id: str
    profile: str
    seed: str
    versions: tuple[ArtifactVersion, ...]
    relationships: tuple[Relationship, ...]
    events: tuple[HistoryEvent, ...]
    probes: tuple[Probe, ...]
    observations: tuple[Observation, ...]
    discriminating: tuple[str, ...]
    attribution: Attribution | None
    cuts: tuple[Cut, ...]
    outcomes: tuple[CutOutcome, ...]
    horizon: date
    chain: tuple[ChainLink, ...] = ()
    end: Trajectory | None = None
    newest: str | None = None
    narrower: str | None = None
    objection: Objection | None = None

    def version(self, version_id: str) -> ArtifactVersion | None:
        return next((version for version in self.versions if version.id == version_id), None)

    def cut(self, cut_id: str) -> Cut | None:
        return next((cut for cut in self.cuts if cut.id == cut_id), None)

    def event(self, event_id: str) -> HistoryEvent | None:
        return next((event for event in self.events if event.id == event_id), None)


class ExcerptSide(Frozen):
    """One side of an excerpt: the upstream ranges it keeps and the runs inside a kept member that a marker line each
    stands for."""

    revision: str
    blob_version: str
    kept: tuple[tuple[int, int], ...]
    markers: tuple[tuple[int, int], ...] = ()
    sha256: str


ExcerptKind = Literal["change", "view"]
ViewRole = Literal["caller", "tests", "library"]


class Excerpt(Frozen):
    """Code cut from upstream blobs by elision alone. A change has two sides, a view one."""

    id: str
    kind: ExcerptKind
    path: str
    name: str
    view: ViewRole | None
    before: ExcerptSide | None
    after: ExcerptSide
    members: tuple[str, ...]
    left_out: tuple[str, ...]
    marked: tuple[str, ...] = ()


class Sentence(Frozen):
    template: str
    rendered: str
    claims: tuple[str, ...]


ExhibitKind = Literal["code", "view", "quote", "event", "observation"]
Disclosure = Literal["entry", "on_request", "after_decision"]


class Exhibit(Frozen):
    id: str
    kind: ExhibitKind
    ref: str
    disclose: Disclosure
    available_by: datetime | None


Grounding = Literal["proposed_change", "existing_code", "participant", "counterfactual"]


class Option(Frozen):
    """One committed position. A narrower option names the change's hunks it keeps, numbered as the frame saw them,
    and a request quotes the participant's words it rests on."""

    role: str
    label: str
    detail: str
    cites: tuple[EvidenceRef, ...]
    grounding: Grounding
    response: tuple[Sentence, ...]
    hunks: tuple[int, ...] = ()
    request: str = ""


class Decision(Frozen):
    id: str
    cut: str
    question: str | None
    options: tuple[Option, ...]


Phase = Literal["entry", "explore", "decide", "reveal", "after"]


class Beat(Frozen):
    id: str
    phase: Phase
    exhibits: tuple[str, ...]
    prose: dict[str, tuple[Sentence, ...]]
    event: str | None
    cites: tuple[EvidenceRef, ...]
    decision: str | None


class JourneyPlan(Frozen):
    id: str
    family: str
    episode: str
    cuts: tuple[str, ...]
    exhibits: tuple[Exhibit, ...]
    quotes: tuple[EvidenceRef, ...]
    beats: tuple[Beat, ...]
    decisions: tuple[Decision, ...]
    central_claim: str
    payoff: tuple[Sentence, ...]
    target: str
    templated: tuple[str, ...] = ()

    def exhibit(self, exhibit_id: str) -> Exhibit | None:
        return next((exhibit for exhibit in self.exhibits if exhibit.id == exhibit_id), None)


class OptionRole(Frozen):
    """One position a decision may offer. A required role is on every decision. An optional one appears only when the
    material holds what it rests on."""

    key: str
    response_claims: frozenset[ClaimKind]
    required: bool


class FamilySpec(Frozen):
    """One family of journeys: what happened to the changes that seed it, what its central claim may rest on, and the
    named functions that build it. `outcome_words` are the words gate T4 refuses before a decision.
    `consequence_rule` names the cut rule of the later change that is recorded beside the journey's cut for the
    evidence gates and never composed, and a family whose changes no later change touched has none. `lesson` tells the
    reveal and its review what the payoff draws from, when the family's payoff differs from the default rule.
    `framing` tells the writer of the opening, and `telling` the writer of the rest, what this family's decision needs
    said beyond the shared prompts."""

    key: str
    title: str
    seeds_from: frozenset[Seeding]
    central_claim_kinds: frozenset[ClaimKind]
    evidence: tuple[str, ...]
    cut_rule: str
    consequence_rule: str | None
    skeleton: str
    option_roles: tuple[OptionRole, ...]
    gates: tuple[str, ...]
    outcome_words: tuple[str, ...]
    lesson: str | None = None
    framing: str | None = None
    telling: str | None = None

    def role(self, key: str) -> OptionRole | None:
        return next((role for role in self.option_roles if role.key == key), None)


class Evidence(Frozen):
    """Everything a plan's references resolve against: the episode, the code it shows, the observations of the probes
    against that code alone, the claims it may bind, and the text of every stored object those name, by SHA-256."""

    episode: Episode
    excerpts: tuple[Excerpt, ...]
    excerpt_observations: tuple[Observation, ...]
    claims: tuple[Claim, ...]
    texts: dict[str, str]

    def excerpt(self, excerpt_id: str) -> Excerpt | None:
        return next((excerpt for excerpt in self.excerpts if excerpt.id == excerpt_id), None)

    def claim(self, claim_id: str) -> Claim | None:
        return next((claim for claim in self.claims if claim.id == claim_id), None)


class GateResult(Frozen):
    id: str
    passed: bool
    detail: str


Verdict = Literal["yes", "no", "unsure"]


class Finding(Frozen):
    rule: str
    verdict: Verdict
    cites: tuple[str, ...]
    note: str


ModelProvider = Literal["anthropic", "google-vertex", "amazon-bedrock", "other"]
Subscription = Literal["claude-code"]
ModelRoute = Literal["openrouter"] | Subscription


class Usage(Frozen):
    """What requests cost. `input_tokens` counts every input token, those read from and written to the prompt cache
    included, and `cache_read_tokens` and `cache_write_tokens` count those apart. `provider` names who served a single
    reply, and stays unset on a sum of requests and on a reply recorded before providers were."""

    requests: int
    bytes: int
    input_tokens: int
    output_tokens: int
    seconds: float
    sandbox_seconds: float
    cost_usd: float
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    provider: ModelProvider | None = None


ZERO_USAGE = Usage(requests=0, bytes=0, input_tokens=0, output_tokens=0, seconds=0.0, sandbox_seconds=0.0, cost_usd=0.0)


class QualitySignals(Frozen):
    """Section 11's signals. Recorded for ordering and later comparison with readings, and never a gate."""

    accepted_by_project: bool | None
    approved_by_other: bool | None
    own_tests_agree: bool | None
    input_untested: bool | None
    independent_report: bool | None
    days_to_report: int | None
    review_comments: int | None
    reviewers: int | None
    lines_at_entry: int
    lines_on_request: int
    changed_lines: int
    options_from_participants: int
    options_counterfactual: int
    mechanism_shown: float | None
    templated_slots: tuple[str, ...]
    missing: dict[str, str]


EditorialFlagKind = Literal["question_unclear", "answer_given_away", "options_overlap", "no_stake", "payoff_restates", "incoherent_order"]


class EditorialFlag(Frozen):
    flag: EditorialFlagKind
    text: str


class QualityRecord(Frozen):
    case: str
    revision: int
    reader: str
    coherent: bool
    interesting: bool
    substantive: bool
    worth_exploring: bool
    sentences: tuple[str, str, str, str]
    on: date

    @property
    def worth_presenting(self) -> bool:
        return self.coherent and self.substantive and (self.interesting or self.worth_exploring)


class Bundle(Frozen):
    rulebook: int
    family: str
    case: str
    function: str
    revision: int
    plan: JourneyPlan
    adapter: str
    cuts: tuple[Cut, ...]
    versions: tuple[ArtifactVersion, ...]
    excerpts: tuple[Excerpt, ...]
    relationships: tuple[Relationship, ...]
    events: tuple[HistoryEvent, ...]
    probes: tuple[Probe, ...]
    observations: tuple[Observation, ...]
    attribution: Attribution | None
    claims: tuple[Claim, ...]
    gates: tuple[GateResult, ...]
    review: tuple[Finding, ...]
    quality: QualitySignals
    flags: tuple[EditorialFlag, ...]
    usage: Usage
    model: str
    horizon: date


SeedState = Literal["new", "building", "passed", "abstained", "paused"]


class Seed(Frozen):
    """One behaviour change from a function's table. `pull` is the consequence's pull request when a later change fixed
    or reverted it, else the change's own, the change a reader meets is the pull request that holds `cut`, and
    `function` is the lineage key. A change that held has no `consequence`."""

    id: str
    profile: str
    pull: int
    title: str
    merged_at: datetime
    priority: float
    state: SeedState
    reason: str | None
    function: str
    cut: str
    consequence: str | None


class RunManifest(Frozen):
    run_id: str
    profile: str
    started_at: datetime
    policy_sha256: str
    seeds: tuple[str, ...]
    finished_at: datetime | None


class RecordedResponse(Frozen):
    """One HTTP exchange as received. Replay answers the same method and URL from these alone."""

    method: Literal["GET", "POST"]
    url: str
    request_sha256: str | None
    status: int
    etag: str | None
    link: str | None
    retry_after: str | None
    rate_reset: str | None
    object_sha256: str
    fetched_at: datetime


class GitAnswer(Frozen):
    """One answer the git adapter gave. Replay answers the same operation and arguments from these alone."""

    operation: str
    arguments: tuple[str, ...]
    answer: JsonValue
    object_sha256: str | None


class DraftFile(Frozen):
    path: str
    text: str


class CaseDraft(Frozen):
    """Files one adapter rendered for one plan, at paths relative to the case folder."""

    adapter: str
    key: str
    family: str
    files: tuple[DraftFile, ...]


UnrenderedReason = Literal["no_decision", "several_decisions", "options_do_not_map", "over_capacity", "event_kind_unsupported"]


class Unrendered(Frozen):
    plan: str
    reason: UnrenderedReason
    detail: str


class Capacity(Frozen):
    """The most one application format can show."""

    decisions: tuple[int, ...]
    options_per_decision: tuple[int, ...]
    roles: tuple[str, ...]
    required_roles: tuple[str, ...]
    files: int
    views: int
    changed_lines: int
    excerpt_lines: int
    view_lines: int
    events: frozenset[EventKind]


class SlotLimit(Frozen):
    characters: int
    sentences: int


class SlotLimits(Frozen):
    """What the target's loader accepts in each slot, and the rules it counts and compares prose by, which the target
    publishes and the curator never copies."""

    slots: dict[str, SlotLimit]
    prose_sentences: Callable[[str], int]
    quote_sentences: Callable[[str], int]
    plain: Callable[[str], str]

    def limit(self, slot: str) -> SlotLimit | None:
        return self.slots.get(slot)


class InputManifest(Frozen):
    """What one model stage was given: version ids, excerpt ids and the rulebook's hash. T2 compares it with the cut's
    admitted view."""

    stage: str
    cut: str | None
    versions: tuple[str, ...]
    excerpts: tuple[str, ...]
    rulebook_sha256: str


class Composition(Frozen):
    """A plan as `compose` returns it, with both reviews' findings and the manifest of every model stage. `narrowed`
    holds what a narrower option's partial version returned, under the revision `narrower`."""

    plan: JourneyPlan
    findings: tuple[Finding, ...]
    manifests: tuple[InputManifest, ...]
    usage: Usage
    attempts: int
    narrower: str | None = None
    narrowed: tuple[Observation, ...] = ()


class CatalogueEntry(Frozen):
    """One published case, as K1 compares a new one with it."""

    case: str
    repository: str
    subject_url: str | None
    reviewed: str | None
    changed_lines: frozenset[str]


SourceKind = Literal["pull", "issue", "advisories", "commit_pulls", "document"]
SourceStatus = Literal["complete", "partial", "not_found", "forbidden", "unsupported", "retry_at"]


class SourceRequest(Frozen):
    repository: str
    kind: SourceKind
    number: int | None
    ref: str | None


class TitleChange(Frozen):
    at: datetime
    before: str
    after: str


class TimelineEntry(Frozen):
    """One timeline event, reduced to the fields any stage reads."""

    version: str
    event: str
    at: datetime | None
    commit: str | None
    source_number: int | None
    source_is_pull: bool | None
    rename: TitleChange | None


class PullFile(Frozen):
    path: str
    status: str
    additions: int
    deletions: int
    previous_path: str | None


class PullSnapshot(Frozen):
    """A pull request and its six collections, every item a stored version."""

    repository: str
    number: int
    version: str
    title: str
    body_version: str | None
    author: str | None
    created_at: datetime
    merged_at: datetime | None
    merge_commit: str | None
    base_ref: str
    head: str
    commits: tuple[str, ...]
    commit_versions: tuple[str, ...]
    files: tuple[PullFile, ...]
    reviews: tuple[str, ...]
    review_comments: tuple[str, ...]
    issue_comments: tuple[str, ...]
    timeline: tuple[TimelineEntry, ...]
    closes: tuple[int, ...]
    references: tuple[int, ...]
    complete: dict[str, bool]

    def title_at(self, moment: datetime) -> str:
        """The title as of a moment: the last rename at or before it, else the first rename's old title, else now."""
        renames = sorted((entry.rename for entry in self.timeline if entry.rename is not None), key=lambda rename: rename.at)
        before = [rename for rename in renames if rename.at <= moment]
        if before:
            return before[-1].after
        if renames:
            return renames[0].before
        return self.title


class IssueSnapshot(Frozen):
    repository: str
    number: int
    version: str
    title: str
    body_version: str | None
    author: str | None
    created_at: datetime
    closed_at: datetime | None
    labels: tuple[str, ...]
    is_pull: bool
    comments: tuple[str, ...]
    timeline: tuple[TimelineEntry, ...]
    complete: dict[str, bool]


class SourceResult(Frozen):
    status: SourceStatus
    retry_at: datetime | None
    versions: tuple[str, ...]
    pull: PullSnapshot | None
    issue: IssueSnapshot | None
    gaps: tuple[str, ...]
