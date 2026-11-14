"""The gates of section 10 that code decides, and T5 and P8, which read the reviews' findings.

Each gate is a function of one `GateContext` returning a `GateResult` whose id is the gate's own, so a failure is the
abstention reason of the same name. `GATES` maps every id to its function. Universal gates read the composition, the
evidence and the adapter's capacity and limits. The evidence gates E1 to E9 run only for a family whose record names
them, and they find the introducing and the correcting cut from the plan's cut and its prerequisite, never from a
family's name. L0 is the adapter's capacity, and `capacity_problem` gives the reason a plan comes back unrendered.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterable
from datetime import datetime
from pathlib import PurePosixPath
from typing import assert_never

from curator.domain import code_shape
from curator.domain.contracts import (
    ZERO_USAGE,
    ArtifactVersion,
    Beat,
    Capacity,
    CatalogueEntry,
    Claim,
    Composition,
    Cut,
    Evidence,
    EvidenceRef,
    Excerpt,
    ExcerptSide,
    FamilySpec,
    Frozen,
    GateResult,
    JourneyPlan,
    Observation,
    Probe,
    Sentence,
    SlotLimits,
    StructuralQuery,
    UnrenderedReason,
)
from curator.domain.evidence_text import (
    MAX_SAVED_SOURCE,
    blob_version,
    excerpt_sides,
    excerpt_text,
    kept_text,
    plain,
    quote_text,
    ref_resolves,
    saved_source,
    sha256_of,
    side_blob,
    span_text,
    version_intact,
    version_text,
)
from curator.domain.plan_reading import (
    AFTER_PHASES,
    DISCLOSED_BEFORE,
    Shown,
    after_sentences,
    all_refs,
    all_sentences,
    before_views,
    bound_claims,
    code_exhibits,
    decide_index,
    exhibit_versions,
    observation,
    plan_cut,
    quote_for,
    served_texts,
    shown_before_any_decision,
    shown_code,
    shown_excerpts,
    view_exhibits,
)
from curator.domain.distil import changed_lines_by_side, compared_revisions
from curator.domain.elision import changed_names, holds_marker, units
from curator.domain.hunks import marker_problem
from curator.domain.observed import DECIDING, deciding, executed, executed_texts, ran_differently, target_path
from curator.domain.outcome import UNIVERSAL_GATES
from curator.domain.policy import Policy
from curator.domain.prose import event_labels
from curator.domain.prose_check import (
    backticked,
    follows_template,
    forbidden_words,
    identifier_tokens,
    is_identifier_like,
    literal_parts,
    numbers,
    placeholders,
    prose_sentences,
    quote_sentences,
    states_absence,
    tokens,
    whole_word,
    without_code,
    word_pairs,
)

BLIND_STAGES = ("frame", "review_blind")
BLIND_RULES = ("B1", "B2", "B3", "B4")
JOURNEY_RULES = ("U1", "U2", "U3", "U4")
LATER_TEXT_KINDS = frozenset({"commit", "pull", "issue", "issue_comment", "review", "review_comment", "advisory", "document"})
BODY_PREFIX = 500
ATTRIBUTED = frozenset({"regressed", "introduced_with_target"})
MIN_REPEATS = 2
SHOWN_PROBLEMS = 5


class GateContext(Frozen):
    composition: Composition
    evidence: Evidence
    family: FamilySpec
    policy: Policy
    capacity: Capacity
    limits: SlotLimits
    catalogue: tuple[CatalogueEntry, ...]
    passed_cuts: frozenset[str]

    @property
    def plan(self) -> JourneyPlan:
        return self.composition.plan


Gate = Callable[[GateContext], GateResult]


def verdict(gate_id: str, problems: Iterable[str]) -> GateResult:
    found = list(dict.fromkeys(problems))
    if not found:
        return GateResult(id=gate_id, passed=True, detail="holds")
    detail = "; ".join(found[:SHOWN_PROBLEMS])
    if len(found) > SHOWN_PROBLEMS:
        detail = f"{detail}; and {len(found) - SHOWN_PROBLEMS} more"
    return GateResult(id=gate_id, passed=False, detail=detail)


def outcome_key(found: Observation) -> tuple[str, str, str | None]:
    return (found.outcome, json.dumps(found.value, sort_keys=True), found.exception)


def upstream_observation(evidence: Evidence, probe_id: str, revision: str) -> Observation | None:
    return next(
        (found for found in evidence.episode.observations if found.probe_id == probe_id and found.revision == revision),
        None,
    )


def pull_number(version: ArtifactVersion | None) -> int | None:
    if version is None or not version.native_id.isdigit():
        return None
    return int(version.native_id)


def moment(version: ArtifactVersion) -> datetime | None:
    if version.created_at is not None:
        return version.created_at
    return version.available_by


def problems_for_claim(context: GateContext, claim: Claim) -> list[str]:
    evidence, plan = context.evidence, context.plan
    match claim.kind:
        case "observation":
            if not claim.observations:
                return [f"{claim.id} binds no observation"]
            problems = []
            for observation_id in claim.observations:
                found = observation(evidence, observation_id)
                if found is None:
                    problems.append(f"{claim.id} names the unknown observation {observation_id}")
                elif found.repeats < MIN_REPEATS or found.outcome not in DECIDING:
                    problems.append(f"{observation_id} did not give a value twice")
            return problems
        case "structural" | "absence":
            return query_problems(evidence, claim)
        case "recorded_fact":
            if claim.event is None or evidence.episode.event(claim.event) is None:
                return [f"{claim.id} names no event of the episode"]
            return []
        case "attributed_position":
            if not claim.refs:
                return [f"{claim.id} cites no span"]
            problems = []
            for ref in claim.refs:
                if not ref_resolves(evidence, ref):
                    problems.append(f"{claim.id} cites a span that does not resolve")
                elif not quoted(plan, ref):
                    problems.append(f"{claim.id} cites a span the plan does not quote")
            return problems
        case "interpretation":
            return [f"{claim.id} is an interpretation, which never warrants a central claim"]
        case _:
            assert_never(claim.kind)


def quoted(plan: JourneyPlan, ref: EvidenceRef) -> bool:
    shown = {exhibit.ref for exhibit in plan.exhibits if exhibit.kind == "quote"}
    return any(
        quote.version_id == ref.version_id and quote.start <= ref.start and ref.end <= quote.end and quote.sha256 in shown
        for quote in plan.quotes
    )


def query_found(evidence: Evidence, query: StructuralQuery) -> bool | None:
    try:
        pattern = re.compile(query.pattern, re.MULTILINE)
    except re.error:
        return None
    found = False
    for path in query.paths:
        version = blob_version(evidence.episode, path, query.revision)
        if version is None:
            return None
        text = version_text(evidence, version)
        if text is None or not version_intact(evidence, version):
            return None
        found = found or pattern.search(text) is not None
    return found


def query_problems(evidence: Evidence, claim: Claim) -> list[str]:
    if claim.query is None:
        return [f"{claim.id} carries no query"]
    found = query_found(evidence, claim.query)
    if found is None:
        return [f"{claim.id} queries blobs the evidence does not hold"]
    if found != claim.query.found:
        return [f"{claim.id} no longer gives its recorded result"]
    if claim.kind == "absence" and found:
        return [f"{claim.id} is an absence whose pattern is found"]
    if claim.kind == "structural" and not found:
        return [f"{claim.id} is structural and its pattern is not found"]
    return []


def gate_w1(context: GateContext) -> GateResult:
    claim = context.evidence.claim(context.plan.central_claim)
    if claim is None:
        return verdict("W1", [f"the central claim {context.plan.central_claim} is not in the evidence"])
    if claim.kind not in context.family.central_claim_kinds:
        return verdict("W1", [f"a {claim.kind} central claim is not one {context.family.key} allows"])
    return verdict("W1", [])


def gate_w2(context: GateContext) -> GateResult:
    claim = context.evidence.claim(context.plan.central_claim)
    if claim is None:
        return verdict("W2", ["the central claim does not resolve"])
    return verdict("W2", problems_for_claim(context, claim))


def shown_lines(context: GateContext) -> set[tuple[str, int]]:
    return {
        (side.blob_version, line)
        for excerpt in shown_excerpts(context.plan, context.evidence)
        for side in excerpt_sides(excerpt)
        for start, end in side.kept
        for line in range(start, end + 1)
    }


def cites_shown(context: GateContext) -> list[str]:
    shown = shown_lines(context)
    plan = context.plan
    cites = [ref for beat in plan.beats for ref in beat.cites]
    cites.extend(ref for decision in plan.decisions for option in decision.options for ref in option.cites)
    return [
        f"a citation of lines {ref.start}-{ref.end} points outside the shown code"
        for ref in cites
        if any((ref.version_id, line) not in shown for line in range(ref.start, ref.end + 1))
    ]


def excerpt_problems(context: GateContext) -> list[str]:
    problems = []
    for exhibit in context.plan.exhibits:
        if exhibit.kind in ("code", "view") and context.evidence.excerpt(exhibit.ref) is None:
            problems.append(f"{exhibit.id} shows the unknown excerpt {exhibit.ref}")
        if exhibit.kind == "quote" and quote_for(context.plan, exhibit) is None:
            problems.append(f"{exhibit.id} shows a quote the plan does not hold")
    for excerpt in shown_excerpts(context.plan, context.evidence):
        for side in excerpt_sides(excerpt):
            version = context.evidence.episode.version(side.blob_version)
            if version is None or not version_intact(context.evidence, version):
                problems.append(f"{excerpt.path} at {side.revision[:8]} has no intact stored blob")
                continue
            text = excerpt_text(context.evidence, side)
            if text is None or sha256_of(text) != side.sha256:
                problems.append(f"{excerpt.path} at {side.revision[:8]} does not hash to its recorded excerpt")
    return problems


def gate_s1(context: GateContext) -> GateResult:
    problems = [
        f"a span of {ref.version_id} does not resolve to stored bytes with its hash"
        for ref in all_refs(context.plan, context.evidence)
        if not ref_resolves(context.evidence, ref)
    ]
    problems.extend(excerpt_problems(context))
    problems.extend(cites_shown(context))
    return verdict("S1", problems)


def used_versions(context: GateContext) -> list[ArtifactVersion | None]:
    plan, evidence = context.plan, context.evidence
    found: list[ArtifactVersion | None] = [version for exhibit in plan.exhibits for version in exhibit_versions(plan, evidence, exhibit)]
    found.extend(evidence.episode.version(ref.version_id) for ref in all_refs(plan, evidence))
    for beat in plan.beats:
        if beat.event is not None:
            event = evidence.episode.event(beat.event)
            if event is not None:
                found.append(evidence.episode.version(event.subject))
    return found


def gate_s2(context: GateContext) -> GateResult:
    problems = []
    for version in used_versions(context):
        if version is None:
            problems.append("the plan reads a version the episode does not hold")
        elif not version.complete:
            problems.append(f"{version.kind} {version.native_id} was not read to its end")
    return verdict("S2", problems)


def gate_s3(context: GateContext) -> GateResult:
    plan, evidence, policy = context.plan, context.evidence, context.policy
    problems = []
    for exhibit in plan.exhibits:
        versions = exhibit_versions(plan, evidence, exhibit)
        for version in versions:
            if version is None:
                continue
            if exhibit.kind in ("code", "view"):
                if version.use != "excerpt":
                    problems.append(f"{version.native_id} may not be excerpted")
                if version.license not in policy.osi_licenses:
                    problems.append(f"{version.native_id} is under {version.license}, which is not an OSI licence")
            if exhibit.kind == "quote" and version.use != "quote":
                problems.append(f"{version.kind} {version.native_id} may not be quoted")
    return verdict("S3", problems)


def side_pairs(context: GateContext) -> list[tuple[Excerpt, str, str | None, str | None]]:
    """Every shown excerpt side as its excerpt, revision, text and upstream blob."""
    pairs = []
    for excerpt in shown_excerpts(context.plan, context.evidence):
        for side in excerpt_sides(excerpt):
            pairs.append((excerpt, side.revision, excerpt_text(context.evidence, side), side_blob(context.evidence, side)))
    return pairs


def gate_c1(context: GateContext) -> GateResult:
    problems = []
    for excerpt, revision, text, blob in side_pairs(context):
        if text is None or blob is None:
            problems.append(f"{excerpt.path} at {revision[:8]} has no text to compare")
            continue
        missing = code_shape.in_order_with_markers(text, blob)
        if missing is not None:
            problems.append(f"line {missing} of {excerpt.path} at {revision[:8]} is not in the upstream blob in order")
    return verdict("C1", problems)


def side_elision_problem(blob: str, side: ExcerptSide, tests: bool) -> str | None:
    """Why one side is not whole statements and members, with the marked runs a tests journey allows, or None."""
    if not side.markers:
        return code_shape.elision_problem(blob, side.kept)
    if list(side.kept) != sorted(side.kept):
        return "the kept ranges are out of order"
    problem = code_shape.elision_problem(blob, code_shape.merged([*side.kept, *side.markers]))
    if problem is not None:
        return problem
    if not tests:
        return "a journey whose evidence is harness probes holds a marker"
    return marker_problem(blob, side.kept, side.markers)


def gate_c2(context: GateContext) -> GateResult:
    problems = []
    tests = tests_journey(context)
    for excerpt in shown_excerpts(context.plan, context.evidence):
        for side in excerpt_sides(excerpt):
            blob = side_blob(context.evidence, side)
            text = excerpt_text(context.evidence, side)
            where = f"{excerpt.path} at {side.revision[:8]}"
            if blob is None or text is None:
                problems.append(f"{where} has no text to compare")
                continue
            if not excerpt.path.endswith(".py"):
                continue
            problem = side_elision_problem(blob, side, tests)
            if problem is not None:
                problems.append(f"{where}: {problem}")
            elif kept_text(blob, side.kept, side.markers) != text:
                problems.append(f"{where} is not exactly its kept upstream lines")
    return verdict("C2", problems)


def gate_c7(context: GateContext) -> GateResult:
    """Every member that holds a marker is named, so the provenance note names it."""
    problems = []
    for excerpt in shown_excerpts(context.plan, context.evidence):
        for side in excerpt_sides(excerpt):
            blob = side_blob(context.evidence, side)
            if blob is None or not side.markers:
                continue
            holding = {unit.name for unit in units(blob) if unit.kind in ("statement", "member") and any(unit.start <= start <= unit.end for start, _ in side.markers)}
            problems.extend(f"{name} in {excerpt.path} holds a marker and is not named" for name in sorted(holding - set(excerpt.marked)))
    return verdict("C7", problems)


def cut_excerpts(context: GateContext, cut: Cut) -> tuple[Excerpt, ...]:
    if cut.code is None:
        return ()
    reviewed = cut.code.reviewed
    return tuple(excerpt for excerpt in code_exhibits(context.plan, context.evidence) if excerpt.after.revision == reviewed)


def plan_cuts(context: GateContext) -> tuple[Cut, ...]:
    ids = [*context.plan.cuts, *(decision.cut for decision in context.plan.decisions)]
    return tuple(cut for cut_id in dict.fromkeys(ids) if (cut := context.evidence.episode.cut(cut_id)) is not None)


def teaching_base_problems(context: GateContext, cut: Cut) -> list[str]:
    code = cut.code
    assert code is not None and code.teaching_base != code.base, "only a cut whose teaching base moved is compared"
    evidence = context.evidence
    problems = []
    excerpts = cut_excerpts(context, cut)
    for excerpt in excerpts:
        if excerpt.before is None:
            continue
        if excerpt.before.revision != code.teaching_base:
            problems.append(f"{excerpt.path} is cut from {excerpt.before.revision[:8]}, not the teaching base")
            continue
        base = blob_version(evidence.episode, excerpt.path, code.base)
        base_text = None
        if base is not None:
            base_text = version_text(evidence, base)
        shown = excerpt_text(evidence, excerpt.before)
        sources = None
        if shown is not None:
            sources = code_shape.member_sources(shown)
        if base_text is None or sources is None:
            problems.append(f"{excerpt.path} cannot be compared at {code.base[:8]}")
            continue
        problems.extend(f"{key} in {excerpt.path} differs at {code.base[:8]}" for key, source in sources.items() if source not in base_text)
    paths = {excerpt.path for excerpt in excerpts}
    for probe in bearing_probes(evidence, paths):
        at_base = upstream_observation(evidence, probe.id, code.base)
        at_teaching = upstream_observation(evidence, probe.id, code.teaching_base)
        if at_base is None or at_teaching is None or outcome_key(at_base) != outcome_key(at_teaching):
            problems.append(f"probe {probe.id} does not give the same value at both bases")
    return problems


def bearing_probes(evidence: Evidence, paths: set[str]) -> tuple[Probe, ...]:
    """The probes whose values bear on the shown files: a harness probe whose target is shown, and every
    discriminating test, because a test reaches the shown code through whatever else it runs."""
    attributed = evidence.episode.discriminating
    found = []
    for probe in evidence.episode.probes:
        match probe.tier:
            case "harness":
                if target_path(probe) in paths:
                    found.append(probe)
            case "tests":
                if probe.id in attributed:
                    found.append(probe)
            case other:
                assert_never(other)
    return tuple(found)


def executed_in(evidence: Evidence, probe: Probe, found: Observation) -> set[tuple[str, int]]:
    """The executed lines of one observation, each in the blob of its file at the observed revision."""
    lines: set[tuple[str, int]] = set()
    for path, ran in executed(probe, found).items():
        version = blob_version(evidence.episode, path, found.revision)
        if version is not None:
            lines |= {(version.id, line) for line in ran}
    return lines


def gate_c3(context: GateContext) -> GateResult:
    problems = []
    for cut in plan_cuts(context):
        if cut.code is not None and cut.code.teaching_base != cut.code.base:
            problems.extend(teaching_base_problems(context, cut))
    return verdict("C3", problems)


def gate_c5(context: GateContext) -> GateResult:
    problems = []
    for excerpt, revision, text, _ in side_pairs(context):
        if excerpt.path.endswith(".py") and (text is None or (not holds_marker(text) and code_shape.parse(text) is None)):
            problems.append(f"{excerpt.path} at {revision[:8]} does not parse")
    return verdict("C5", problems)


def left_out_names(excerpt: Excerpt) -> set[str]:
    return {*excerpt.left_out, *(name.rsplit(".", 1)[-1] for name in excerpt.left_out)}


def covered_keys(blob: str, side: ExcerptSide) -> set[str]:
    """The members a side keeps, by their kept lines and the runs its markers stand for."""
    covered = lines_in(side.kept) | lines_in(side.markers)
    return {member.key for member in code_shape.members(blob) or () if set(range(member.start, member.end + 1)) <= covered}


def unnamed_changes(context: GateContext, cut: Cut, excerpt: Excerpt) -> list[str]:
    assert cut.code is not None, "a cut with excerpts compares code"
    evidence = context.evidence
    base = blob_version(evidence.episode, excerpt.path, cut.code.base)
    base_text = None
    if base is not None:
        base_text = version_text(evidence, base)
    if base_text is None and excerpt.before is not None:
        base_text = side_blob(evidence, excerpt.before)
    head_text = side_blob(evidence, excerpt.after)
    if base_text is None or head_text is None:
        return [f"{excerpt.path} has no blobs to compare"]
    old, new = code_shape.member_sources(base_text), code_shape.member_sources(head_text)
    changed = code_shape.changed_members(base_text, head_text)
    if old is None or new is None or changed is None:
        return [f"{excerpt.path} does not parse upstream"]
    shown_after = excerpt_text(evidence, excerpt.after) or ""
    covered_after = covered_keys(head_text, excerpt.after)
    shown_before = ""
    covered_before: set[str] = set()
    if excerpt.before is not None:
        shown_before = excerpt_text(evidence, excerpt.before) or ""
        before_blob = side_blob(evidence, excerpt.before)
        if before_blob is not None:
            covered_before = covered_keys(before_blob, excerpt.before)
    named = left_out_names(excerpt)
    problems = []
    for key in changed:
        if key in new and (new[key] in shown_after or key in covered_after):
            continue
        if key not in new and key in old and (old[key] in shown_before or key in covered_before):
            continue
        if key not in named and key.rsplit(".", 1)[-1] not in named:
            problems.append(f"{key} in {excerpt.path} changed, is not shown, and is not named as left out")
    return problems


def gate_c6(context: GateContext) -> GateResult:
    problems = []
    for cut in plan_cuts(context):
        for excerpt in cut_excerpts(context, cut):
            problems.extend(unnamed_changes(context, cut, excerpt))
    return verdict("C6", problems)


def gate_t1(context: GateContext) -> GateResult:
    plan, evidence = context.plan, context.evidence
    problems = []
    for view in before_views(plan, evidence):
        if view.cut is None:
            problems.append(f"{view.decision.id} names an unknown cut")
            continue
        boundary = view.cut.boundary
        for beat in plan.beats[:decide_index(plan, view.decision)]:
            for exhibit_id in beat.exhibits:
                exhibit = plan.exhibit(exhibit_id)
                if exhibit is not None and exhibit.disclose not in DISCLOSED_BEFORE:
                    problems.append(f"{exhibit_id} is disclosed after the decision but shown before it")
        for exhibit in view.exhibits:
            if exhibit.available_by is None or exhibit.available_by > boundary:
                problems.append(f"{exhibit.id} is not available by the boundary")
            if exhibit.kind == "event":
                event = evidence.episode.event(exhibit.ref)
                if event is None or event.at > boundary:
                    problems.append(f"{exhibit.id} tells an event after the boundary")
            for version in exhibit_versions(plan, evidence, exhibit):
                problems.extend(availability_problems(version, boundary, exhibit.id))
        for version_id in view.cut.admitted:
            problems.extend(availability_problems(evidence.episode.version(version_id), boundary, version_id))
    return verdict("T1", problems)


def availability_problems(version: ArtifactVersion | None, boundary: datetime, where: str) -> list[str]:
    if version is None:
        return [f"{where} names a version the episode does not hold"]
    if version.availability_basis == "unknown" or version.available_by is None:
        return [f"{version.native_id} has no proven availability"]
    if version.available_by > boundary:
        return [f"{version.native_id} is available only after the boundary"]
    return []


def admitted_excerpt(cut: Cut, excerpt: Excerpt) -> bool:
    if cut.code is None:
        return False
    revisions = {cut.code.base, cut.code.teaching_base, cut.code.reviewed}
    return all(side.revision in revisions and side.blob_version in cut.admitted for side in excerpt_sides(excerpt))


def gate_t2(context: GateContext) -> GateResult:
    evidence = context.evidence
    problems = []
    for view in before_views(context.plan, evidence):
        cut = view.cut
        if cut is None:
            problems.append(f"{view.decision.id} names an unknown cut")
            continue
        manifests = [manifest for manifest in context.composition.manifests if manifest.cut == cut.id]
        for stage in BLIND_STAGES:
            if not any(manifest.stage == stage for manifest in manifests):
                problems.append(f"no {stage} manifest is recorded for {cut.id}")
        for manifest in manifests:
            if manifest.stage not in BLIND_STAGES:
                continue
            problems.extend(f"{manifest.stage} read {version_id}, which is not admitted" for version_id in manifest.versions if version_id not in cut.admitted)
            for excerpt_id in manifest.excerpts:
                excerpt = evidence.excerpt(excerpt_id)
                if excerpt is None or not admitted_excerpt(cut, excerpt):
                    problems.append(f"{manifest.stage} read the excerpt {excerpt_id}, which is not admitted")
    return verdict("T2", problems)


def later_versions(evidence: Evidence, cut: Cut) -> tuple[ArtifactVersion, ...]:
    admitted = set(cut.admitted)
    found = []
    for version in evidence.episode.versions:
        if version.id in admitted:
            continue
        when = moment(version)
        if when is None or when > cut.boundary:
            found.append(version)
    return tuple(found)


def admitted_texts(evidence: Evidence, cut: Cut, excerpts: tuple[Excerpt, ...]) -> list[str]:
    texts = [text for version_id in cut.admitted if (version := evidence.episode.version(version_id)) is not None and (text := version_text(evidence, version)) is not None]
    for excerpt in excerpts:
        if admitted_excerpt(cut, excerpt):
            texts.extend(text for side in excerpt_sides(excerpt) if (text := excerpt_text(evidence, side)) is not None)
    if cut.subject_title is not None:
        texts.append(cut.subject_title)
    return texts


def later_word_text(version: ArtifactVersion, text: str) -> str:
    if version.kind == "commit":
        return text
    return text[:BODY_PREFIX]


def hindsight_problems(evidence: Evidence, cut: Cut, excerpts: tuple[Excerpt, ...], shown: tuple[Shown, ...]) -> list[str]:
    """T3: an identifier, or a run of two content words, in the shown text that only later text holds."""
    admitted = admitted_texts(evidence, cut, excerpts)
    admitted_tokens: set[str] = set().union(*(tokens(text) for text in admitted))
    admitted_pairs: set[tuple[str, str]] = set().union(*(word_pairs(text) for text in admitted))
    later_tokens: dict[str, str] = {}
    later_pairs: dict[tuple[str, str], str] = {}
    for version in later_versions(evidence, cut):
        text = version_text(evidence, version)
        if text is None:
            continue
        for token in identifier_tokens(text):
            later_tokens.setdefault(token, version.native_id)
        if version.kind in LATER_TEXT_KINDS:
            for pair in word_pairs(later_word_text(version, text)):
                later_pairs.setdefault(pair, version.native_id)
    problems = []
    for item in shown:
        for token in sorted(identifier_tokens(item.text) & set(later_tokens) - admitted_tokens):
            problems.append(f"{item.where} names {token!r}, known only after the boundary from {later_tokens[token]}")
        for pair in sorted(word_pairs(item.text) & set(later_pairs) - admitted_pairs):
            problems.append(f"{item.where} says {' '.join(pair)!r}, which only later text says, in {later_pairs[pair]}")
    return problems


def gate_t3(context: GateContext) -> GateResult:
    problems = []
    for view in before_views(context.plan, context.evidence):
        if view.cut is None:
            problems.append(f"{view.decision.id} names an unknown cut")
            continue
        problems.extend(hindsight_problems(context.evidence, view.cut, shown_excerpts(context.plan, context.evidence), view.shown))
    return verdict("T3", problems)


def without_title(text: str, title: str | None) -> str:
    if not title:
        return text
    return re.sub(re.escape(title), " ", text, flags=re.IGNORECASE)


def verdict_word_problems(title: str | None, shown: tuple[Shown, ...], words: tuple[str, ...]) -> list[str]:
    """T4: a word the family's record lists, outside code and outside the title as of the boundary."""
    problems = []
    for item in shown:
        for word in forbidden_words(without_title(without_code(item.text), title), words):
            problems.append(f"{item.where} says {word!r} before the decision")
    return problems


def gate_t4(context: GateContext) -> GateResult:
    problems = []
    for view in before_views(context.plan, context.evidence):
        title = None
        if view.cut is not None:
            title = view.cut.subject_title
        problems.extend(verdict_word_problems(title, view.shown, context.family.outcome_words))
    return verdict("T4", problems)


def rule_answers(findings: Iterable[tuple[str, str]], rules: tuple[str, ...]) -> list[str]:
    answers: dict[str, list[str]] = {rule: [] for rule in rules}
    for rule, verdict_given in findings:
        if rule in answers:
            answers[rule].append(verdict_given)
    problems = []
    for rule, given in answers.items():
        if not given:
            problems.append(f"the review gave no answer to {rule}")
        elif any(answer != "yes" for answer in given):
            problems.append(f"the review did not answer yes to {rule}")
    return problems


def gate_t5(context: GateContext) -> GateResult:
    if not context.plan.decisions:
        return verdict("T5", [])
    findings = [(finding.rule, finding.verdict) for finding in context.composition.findings]
    return verdict("T5", rule_answers(findings, BLIND_RULES))


def slot_problem(context: GateContext, slot: str, where: str, text: str, count: int) -> str | None:
    limit = context.limits.limit(slot)
    if limit is None:
        return None
    if len(text) > limit.characters:
        return f"{where} runs to {len(text)} characters, past {limit.characters}"
    if max(count, prose_sentences(text)) > limit.sentences:
        return f"{where} runs past {limit.sentences} sentences"
    return None


def joined(sentences: tuple[Sentence, ...]) -> str:
    return " ".join(sentence.rendered for sentence in sentences)


def authored(beat: Beat, slot: str) -> bool:
    """The entry's title is the pull request's own as of the boundary, shown as its author wrote it."""
    return beat.phase == "entry" and slot == "title"


def gate_p1(context: GateContext) -> GateResult:
    plan = context.plan
    checks = [(slot, f"{beat.id}.{slot}", joined(sentences), len(sentences)) for beat in plan.beats for slot, sentences in beat.prose.items() if not authored(beat, slot)]
    for decision in plan.decisions:
        for option in decision.options:
            where = f"{decision.id}.{option.role}"
            checks.append(("label", f"{where}.label", option.label, 1))
            checks.append(("detail", f"{where}.detail", option.detail, 1))
            checks.append(("response", f"{where}.response", joined(option.response), len(option.response)))
    checks.append(("payoff", "payoff", joined(plan.payoff), len(plan.payoff)))
    problems = [problem for slot, where, text, count in checks if (problem := slot_problem(context, slot, where, text, count)) is not None]
    return verdict("P1", problems)


def resolves(evidence: Evidence, kind: str, value: str) -> bool:
    episode = evidence.episode
    match kind:
        case "pr":
            return any(version.kind == "pull" and version.native_id == value for version in episode.versions)
        case "issue":
            return any(version.kind == "issue" and version.native_id == value for version in episode.versions)
        case "release":
            return any(event.release == value for event in episode.events) or any(
                version.kind == "tag" and version.native_id == value for version in episode.versions
            )
        case "date":
            return value in event_labels(episode)
        case "interval":
            parts = value.split(",")
            return len(parts) == 2 and all(part.strip() in event_labels(episode) for part in parts)
        case "advisory":
            return any(version.kind == "advisory" and value in (version.native_id, version.id) for version in episode.versions)
        case _:
            return False


def unbound_events(evidence: Evidence, sentence: Sentence, kind: str, value: str) -> list[str]:
    """The event labels a date or interval names that no claim bound to the sentence records. A sentence before a
    decision binds no claims and is checked only for resolving."""
    if kind not in ("date", "interval") or not sentence.claims:
        return []
    bound = {claim.event for claim_id in sentence.claims if (claim := evidence.claim(claim_id)) is not None and claim.event is not None}
    labels = event_labels(evidence.episode)
    return [label.strip() for label in value.split(",") if labels.get(label.strip()) not in bound]


def gate_p2(context: GateContext) -> GateResult:
    problems = []
    for sentence in all_sentences(context.plan):
        for placeholder in placeholders(sentence.template):
            if not resolves(context.evidence, placeholder.kind, placeholder.value):
                problems.append(f"{{{placeholder.kind}:{placeholder.value}}} names nothing in this episode")
                continue
            for label in unbound_events(context.evidence, sentence, placeholder.kind, placeholder.value):
                problems.append(f"{{{placeholder.kind}:{placeholder.value}}} names event {label}, which no claim bound to {sentence.rendered!r} records")
        if not follows_template(sentence.template, sentence.rendered):
            problems.append(f"{sentence.rendered!r} departs from its template outside placeholders")
    return verdict("P2", problems)


def probe_texts(evidence: Evidence, found: Observation) -> list[str]:
    probe = next((candidate for candidate in evidence.episode.probes if candidate.id == found.probe_id), None)
    texts = [json.dumps(found.value)]
    if probe is not None:
        texts.append(json.dumps(list(probe.args)))
        texts.extend(str(arg) for arg in probe.args)
    if isinstance(found.value, str):
        texts.append(found.value)
    if probe is not None and probe.tier == "tests":
        texts.append(probe.target.split("::")[-1])
        texts.extend(text for text in (found.exception, found.detail) if text is not None)
    return texts


def bound_texts(evidence: Evidence, claim_ids: Iterable[str], cites: Iterable[EvidenceRef]) -> list[str]:
    texts = [span for ref in cites if (span := span_text(evidence, ref)) is not None]
    for claim_id in claim_ids:
        claim = evidence.claim(claim_id)
        if claim is None:
            continue
        texts.extend(span for ref in claim.refs if (span := span_text(evidence, ref)) is not None)
        for observation_id in claim.observations:
            found = observation(evidence, observation_id)
            if found is not None:
                texts.extend(probe_texts(evidence, found))
    return texts


def literal_text(item: Shown) -> str:
    if item.sentence is None:
        return item.text
    return " ".join(literal_parts(item.sentence.template))


def item_claims(item: Shown) -> tuple[str, ...]:
    if item.sentence is None:
        return ()
    return item.sentence.claims


def gate_p3(context: GateContext) -> GateResult:
    code = shown_code(context.plan, context.evidence)
    allowed_from_code: set[str] = set().union(*(numbers(text) for text in code))
    problems = []
    for item in served_texts(context.plan):
        bound = bound_texts(context.evidence, item_claims(item), item.cites)
        allowed = allowed_from_code.union(*(numbers(text) for text in bound))
        problems.extend(f"{item.where} types the number {number}" for number in sorted(numbers(literal_text(item)) - allowed))
    return verdict("P3", problems)


def gate_p4(context: GateContext) -> GateResult:
    code = shown_code(context.plan, context.evidence)
    problems = []
    for item in served_texts(context.plan):
        pool = [*code, *bound_texts(context.evidence, item_claims(item), item.cites)]
        for span in backticked(item.text):
            if not any(span in text for text in pool):
                problems.append(f"{item.where} puts `{span}` in backticks, which no shown code or bound evidence holds")
    return verdict("P4", problems)


def gate_p5(context: GateContext) -> GateResult:
    plan, evidence = context.plan, context.evidence
    logins = sorted({version.author for version in evidence.episode.versions if version.author})
    texts = [(item.where, item.text) for item in served_texts(plan)]
    texts.extend((f"quote {quote.version_id}", quote_text(span)) for quote in plan.quotes if (span := span_text(evidence, quote)) is not None)
    problems = [f"{where} names {login}" for where, text in texts for login in logins if whole_word(login, text)]
    return verdict("P5", problems)


def beat_quote_versions(context: GateContext, beat_exhibits: tuple[str, ...]) -> set[str]:
    versions = set()
    for exhibit_id in beat_exhibits:
        exhibit = context.plan.exhibit(exhibit_id)
        if exhibit is None or exhibit.kind != "quote":
            continue
        quote = quote_for(context.plan, exhibit)
        if quote is not None:
            versions.add(quote.version_id)
    return versions


def gate_p6(context: GateContext) -> GateResult:
    evidence = context.evidence
    problems = []
    for item in after_sentences(context.plan):
        claims = [evidence.claim(claim_id) for claim_id in item.sentence.claims]
        if not claims:
            problems.append(f"{item.where} is shown after the decision and binds no claim")
            continue
        for claim_id, claim in zip(item.sentence.claims, claims, strict=True):
            if claim is None:
                problems.append(f"{item.where} binds the unknown claim {claim_id}")
            elif claim.kind == "interpretation" and item.slot != "payoff":
                problems.append(f"{item.where} binds an interpretation outside the payoff")
            elif claim.kind == "attributed_position" and item.beat is not None:
                quoted_versions = beat_quote_versions(context, item.beat.exhibits)
                if not any(ref.version_id in quoted_versions for ref in claim.refs):
                    problems.append(f"{item.where} reports a source its beat does not quote")
    return verdict("P6", problems)


def entry_quote_refs(plan: JourneyPlan) -> set[str]:
    """The quotes a reader meets at entry, which the case shows as a view of their own."""
    return {exhibit.ref for exhibit in plan.exhibits if exhibit.kind == "quote" and exhibit.disclose == "entry"}


def gate_p7(context: GateContext) -> GateResult:
    plan, evidence = context.plan, context.evidence
    limit = context.limits.limit("quote")
    problems = []
    by_version: dict[str, list[EvidenceRef]] = {}
    at_entry = entry_quote_refs(plan)
    for quote in plan.quotes:
        span = span_text(evidence, quote)
        if span is None or not ref_resolves(evidence, quote):
            problems.append(f"a quote of {quote.version_id} is not an exact span of its stored version")
            continue
        if quote.sha256 in at_entry:
            if len(span) > MAX_SAVED_SOURCE:
                problems.append(f"the quote of {quote.version_id} shown at entry runs past {MAX_SAVED_SOURCE} characters")
            continue
        text = quote_text(span)
        if limit is not None and (len(text) > limit.characters or quote_sentences(text) > limit.sentences):
            problems.append(f"a quote of {quote.version_id} runs past the adapter's quote limit")
        by_version.setdefault(quote.version_id, []).append(quote)
    for version_id, refs in by_version.items():
        version = evidence.episode.version(version_id)
        assert version is not None, "a resolved quote names a version of the episode"
        saved = saved_source(evidence, version, refs)
        if saved is None or len(saved) > MAX_SAVED_SOURCE:
            problems.append(f"the saved source of {version.native_id} would run past {MAX_SAVED_SOURCE} characters")
            continue
        for ref in refs:
            span = span_text(evidence, ref)
            if span is not None and plain(quote_text(span)) not in plain(saved):
                problems.append(f"the saved source of {version.native_id} does not hold its quote")
    return verdict("P7", problems)


def tolerated(context: GateContext, answer: str) -> bool:
    """An `unsure` from the second review stops a journey in auto mode, and in shadow mode heads its pull request."""
    if answer == "yes":
        return True
    return answer == "unsure" and context.policy.mode(context.evidence.episode.profile, context.family.key) == "shadow"


def gate_p8(context: GateContext) -> GateResult:
    findings = [(finding.rule, finding.verdict) for finding in context.composition.findings]
    accepted = [(rule, "yes") if tolerated(context, answer) else (rule, answer) for rule, answer in findings if rule not in BLIND_RULES]
    problems = rule_answers(accepted, JOURNEY_RULES)
    problems.extend(
        f"the review did not answer yes on {rule}"
        for rule, answer in accepted
        if rule not in JOURNEY_RULES and answer != "yes"
    )
    return verdict("P8", problems)


def code_identifiers(code: tuple[str, ...]) -> set[str]:
    found: set[str] = set()
    for text in code:
        sources = code_shape.member_sources(text)
        if sources is not None:
            found |= {key.rsplit(".", 1)[-1] for key in sources if key.isidentifier()}
        found |= {token for token in tokens(text) if is_identifier_like(token) and token.isidentifier()}
    return found


def names_identifier(name: str, text: str) -> bool:
    """An identifier written as code: in backticks, or spelled as only code spells it, with an underscore or a capital.
    An identifier that is an ordinary lowercase word, such as `url`, stays usable as that word."""
    if re.search(rf"`[^`]*(?<![\w]){re.escape(name)}(?![\w])[^`]*`", text) is not None:
        return True
    looks_like_code = "_" in name or name != name.lower()
    return looks_like_code and re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", text) is not None


def names_project(name: str, text: str) -> bool:
    """A bare repository name used as a name: in backticks, or capitalised anywhere but a sentence's start. A name that
    is also an ordinary word, such as "requests", stays usable as that word."""
    capitalised = re.escape(name[:1].upper() + name[1:])
    proper = re.search(rf"(?<![.!?]\s)(?<!^)(?<![\w-]){capitalised}(?![\w-])", text) is not None
    quoted = re.search(rf"`{re.escape(name)}`", text, re.IGNORECASE) is not None
    return proper or quoted


def gate_p9(context: GateContext) -> GateResult:
    plan, evidence = context.plan, context.evidence
    payoff = joined(plan.payoff)
    full_names = {version.repository for version in evidence.episode.versions if version.repository}
    bare_names = {name.split("/")[-1] for name in full_names}
    forbidden = set(full_names)
    for excerpt in shown_excerpts(plan, evidence):
        forbidden |= {excerpt.path, PurePosixPath(excerpt.path).name}
    problems = [f"the payoff names {name!r}" for name in sorted(forbidden) if whole_word(name, payoff)]
    problems += [f"the payoff names the identifier {name!r}" for name in sorted(code_identifiers(shown_code(plan, evidence))) if names_identifier(name, payoff)]
    problems += [f"the payoff names the project {name!r}" for name in sorted(bare_names) if names_project(name, payoff)]
    return verdict("P9", problems)


def gate_p10(context: GateContext) -> GateResult:
    problems = []
    for decision in context.plan.decisions:
        for option in decision.options:
            role = context.family.role(option.role)
            if role is None:
                problems.append(f"{option.role} is not a role of {context.family.key}")
                continue
            for sentence in option.response:
                for claim_id in sentence.claims:
                    claim = context.evidence.claim(claim_id)
                    if claim is not None and claim.kind not in role.response_claims:
                        problems.append(f"the {option.role} response binds a {claim.kind} claim its role does not allow")
    return verdict("P10", problems)


def binds_absence(evidence: Evidence, sentence: Sentence | None) -> bool:
    if sentence is None:
        return False
    return any((claim := evidence.claim(claim_id)) is not None and claim.kind == "absence" for claim_id in sentence.claims)


def gate_p11(context: GateContext) -> GateResult:
    evidence = context.evidence
    problems = [f"the review found an unsupported absence: {finding.note}" for finding in context.composition.findings if finding.rule == "P11" and finding.verdict != "yes"]
    items = [*shown_before_any_decision(context.plan)]
    items.extend(Shown(where=item.where, text=item.sentence.rendered, sentence=item.sentence, cites=()) for item in after_sentences(context.plan))
    problems.extend(f"{item.where} states an absence without an absence claim" for item in items if states_absence(item.text) and not binds_absence(evidence, item.sentence))
    return verdict("P11", problems)


def subject_url(evidence: Evidence, cut: Cut) -> str | None:
    version = evidence.episode.version(cut.subject)
    if version is None:
        return None
    return version.url.rstrip("/")


def changed_lines_of(evidence: Evidence, excerpts: Iterable[Excerpt]) -> frozenset[str]:
    found: set[str] = set()
    for excerpt in excerpts:
        before = ""
        if excerpt.before is not None:
            before = excerpt_text(evidence, excerpt.before) or ""
        after = excerpt_text(evidence, excerpt.after) or ""
        found |= code_shape.changed_lines(before, after)
    return frozenset(found)


def catalogued(evidence: Evidence, cut: Cut | None, excerpts: Iterable[Excerpt], catalogue: tuple[CatalogueEntry, ...]) -> list[str]:
    """K1: a published case that reviews the same pull request at the same cut, or shares half the changed lines.
    Decided from the cut and its excerpts alone, so a build can ask before composing."""
    lines = changed_lines_of(evidence, excerpts)
    url, reviewed = None, None
    if cut is not None:
        url = subject_url(evidence, cut)
        if cut.code is not None:
            reviewed = cut.code.reviewed
    problems = []
    for entry in catalogue:
        entry_url = None
        if entry.subject_url is not None:
            entry_url = entry.subject_url.rstrip("/")
        if url is not None and entry_url == url and entry.reviewed == reviewed:
            problems.append(f"{entry.case} already reviews this pull request at this cut")
        elif lines and 2 * len(lines & entry.changed_lines) >= len(lines):
            problems.append(f"{entry.case} shares half of this case's changed lines")
    return problems


def gate_k1(context: GateContext) -> GateResult:
    cut = plan_cut(context.plan, context.evidence)
    return verdict("K1", catalogued(context.evidence, cut, code_exhibits(context.plan, context.evidence), context.catalogue))


def introducing_cut_of(plan: JourneyPlan, evidence: Evidence) -> Cut | None:
    """The cut of the change that introduced the behaviour: the prerequisite the plan's cut assumes, or the plan's
    cut when a later cut names it as one. A correction shown alone has none."""
    cut = plan_cut(plan, evidence)
    if cut is None:
        return None
    if cut.prerequisite is not None:
        return evidence.episode.cut(cut.prerequisite)
    if any(candidate.prerequisite == cut.id for candidate in evidence.episode.cuts):
        return cut
    return None


def correcting_cut_of(plan: JourneyPlan, evidence: Evidence) -> Cut | None:
    """The cut of the correction: the plan's cut when it has a prerequisite or no cut names it as one, else the cut
    that names it."""
    cut = plan_cut(plan, evidence)
    if cut is None:
        return None
    if cut.prerequisite is not None:
        return cut
    follower = next((candidate for candidate in evidence.episode.cuts if candidate.prerequisite == cut.id), None)
    if follower is None:
        return cut
    return follower


def discriminating_probes(plan: JourneyPlan, evidence: Evidence) -> tuple[Probe, ...]:
    """Probes whose outcome differs between the correcting change's base and head, both a value or a telling raise."""
    fix = correcting_cut_of(plan, evidence)
    if fix is None or fix.code is None:
        return ()
    found = []
    for probe in evidence.episode.probes:
        before = upstream_observation(evidence, probe.id, fix.code.base)
        after = upstream_observation(evidence, probe.id, fix.code.reviewed)
        if before is not None and after is not None and deciding(before) and deciding(after) and outcome_key(before) != outcome_key(after):
            found.append(probe)
    return tuple(found)


def introducing_cut(context: GateContext) -> Cut | None:
    return introducing_cut_of(context.plan, context.evidence)


def correcting_cut(context: GateContext) -> Cut | None:
    return correcting_cut_of(context.plan, context.evidence)


def discriminating(context: GateContext) -> tuple[Probe, ...]:
    return discriminating_probes(context.plan, context.evidence)


def gate_e1(context: GateContext) -> GateResult:
    if correcting_cut(context) is None:
        return verdict("E1", ["the episode has no correcting cut to compare"])
    if not discriminating(context):
        return verdict("E1", ["no probe differs between the correction's base and head"])
    return verdict("E1", [])


def gate_e2(context: GateContext) -> GateResult:
    evidence = context.evidence
    fix = correcting_cut(context)
    depended: list[Observation | None] = []
    if fix is not None and fix.code is not None:
        for probe in discriminating(context):
            depended.append(upstream_observation(evidence, probe.id, fix.code.base))
            depended.append(upstream_observation(evidence, probe.id, fix.code.reviewed))
    for claim in bound_claims(context.plan, evidence):
        depended.extend(observation(evidence, observation_id) for observation_id in claim.observations)
    repeats = max(context.policy.sandbox.repeats, MIN_REPEATS)
    problems = []
    for found in depended:
        if found is None:
            problems.append("the journey depends on an observation the episode does not hold")
        elif found.repeats < repeats:
            problems.append(f"{found.id} ran {found.repeats} times, fewer than {repeats}")
    return verdict("E2", problems)


def gate_e3(context: GateContext) -> GateResult:
    attribution = context.evidence.episode.attribution
    if attribution is None:
        return verdict("E3", ["the episode carries no attribution"])
    if attribution.result not in ATTRIBUTED:
        return verdict("E3", [f"attribution is {attribution.result}"])
    cut = introducing_cut(context)
    number = None
    if cut is not None:
        number = pull_number(context.evidence.episode.version(cut.subject))
    if attribution.commit is None or number is None or attribution.pull != number:
        return verdict("E3", ["the attributed commit does not belong to the reviewed pull request"])
    return verdict("E3", [])


def report_beats(context: GateContext) -> list[tuple[str, tuple[EvidenceRef, ...], tuple[str, ...]]]:
    found = []
    for beat in context.plan.beats:
        event = None
        if beat.event is not None:
            event = context.evidence.episode.event(beat.event)
        if beat.phase in AFTER_PHASES and event is not None and event.kind == "reported":
            found.append((beat.id, beat.cites, beat.exhibits))
    return found


def gate_e4(context: GateContext) -> GateResult:
    beats = report_beats(context)
    if not beats:
        return verdict("E4", [])
    cut = introducing_cut(context)
    if cut is None or cut.code is None:
        return verdict("E4", ["the plan has no reviewed revision"])
    evidence = context.evidence
    executed: set[tuple[str, int]] = set()
    for probe in discriminating(context):
        found = upstream_observation(evidence, probe.id, cut.code.reviewed)
        if found is not None:
            executed |= executed_in(evidence, probe, found)
    problems = []
    for beat_id, cites, _ in beats:
        if not any((ref.version_id, line) in executed for ref in cites for line in range(ref.start, ref.end + 1)):
            problems.append(f"{beat_id} cites no line a discriminating probe executed at the reviewed revision")
    return verdict("E4", problems)


def probe_paths(context: GateContext) -> dict[str, tuple[Excerpt, ...]]:
    excerpts = code_exhibits(context.plan, context.evidence)
    return {path: tuple(excerpt for excerpt in excerpts if excerpt.path == path) for path in {excerpt.path for excerpt in excerpts}}


def tests_journey(context: GateContext) -> bool:
    probes = discriminating(context)
    return bool(probes) and all(probe.tier == "tests" for probe in probes)


def gate_e5(context: GateContext) -> GateResult:
    if tests_journey(context):
        return verdict("E5", hunk_problems(context, discriminating(context)))
    return verdict("E5", excerpt_run_problems(context))


def lines_in(ranges: tuple[tuple[int, int], ...]) -> set[int]:
    return {line for start, end in ranges for line in range(start, end + 1)}


def unshown_changes(blob: str, side: ExcerptSide, changed: frozenset[int]) -> list[str]:
    """The kept members of one side with a changed line that is not shown."""
    kept = lines_in(side.kept)
    covered = kept | lines_in(side.markers)
    return [unit.name for unit in units(blob) if set(unit.lines()) & covered and (changed & set(unit.lines())) - kept]


def hunk_problems(context: GateContext, probes: tuple[Probe, ...]) -> list[str]:
    """For tests the excerpt cannot run alone: every member of a shown file that the reviewed pull request changed and
    a discriminating test ran at the reviewed revision is kept, and every line it changed in a kept member is shown."""
    evidence = context.evidence
    cut = plan_cut(context.plan, evidence)
    if cut is None or cut.code is None:
        return ["the plan has no reviewed revision"]
    reviewed = cut.code.reviewed
    problems = []
    for excerpt in code_exhibits(context.plan, evidence):
        if excerpt.after.revision != reviewed:
            continue
        after_text = blob_text_at(evidence, excerpt.path, reviewed)
        before_revision = cut.code.base
        if excerpt.before is not None:
            before_revision = excerpt.before.revision
        before_text = blob_text_at(evidence, excerpt.path, before_revision)
        if after_text is None:
            problems.append(f"{excerpt.path} has no stored blob at {reviewed[:8]}")
            continue
        altered, _ = changed_names(before_text, after_text)
        ran: set[int] = set()
        for probe in probes:
            observed = upstream_observation(evidence, probe.id, reviewed)
            if observed is not None:
                ran |= executed(probe, observed).get(excerpt.path, frozenset())
        covered = lines_in(excerpt.after.kept) | lines_in(excerpt.after.markers)
        for unit in units(after_text):
            span = set(unit.lines())
            if unit.name in altered and span & ran and not span & covered:
                problems.append(f"{unit.name} of {excerpt.path} changed, ran at {reviewed[:8]} and is not kept")
        old, new = changed_lines_by_side(before_text, after_text)
        problems.extend(f"{name} of {excerpt.path} at {reviewed[:8]} hides a changed line" for name in unshown_changes(after_text, excerpt.after, new))
        if excerpt.before is not None and before_text is not None:
            problems.extend(f"{name} of {excerpt.path} at {before_revision[:8]} hides a changed line" for name in unshown_changes(before_text, excerpt.before, old))
    return problems


def blob_text_at(evidence: Evidence, path: str, revision: str) -> str | None:
    version = blob_version(evidence.episode, path, revision)
    if version is None:
        return None
    return version_text(evidence, version)


def excerpt_run_problems(context: GateContext) -> list[str]:
    evidence = context.evidence
    excerpts = code_exhibits(context.plan, evidence)
    shown_paths = {excerpt.path for excerpt in excerpts}
    probes = [probe for probe in evidence.episode.probes if probe.tier == "harness" and target_path(probe) in shown_paths]
    if not probes:
        return ["no probe targets a shown file"]
    sides: dict[str, set[str]] = {}
    for excerpt in excerpts:
        for side in excerpt_sides(excerpt):
            sides.setdefault(side.revision, set()).add(f"excerpt:{side.sha256}")
    problems = []
    for probe in probes:
        for revision, names in sides.items():
            upstream = upstream_observation(evidence, probe.id, revision)
            alone = next((found for found in evidence.excerpt_observations if found.probe_id == probe.id and found.revision in names), None)
            if upstream is None or alone is None:
                problems.append(f"probe {probe.id} was not run both upstream and on the excerpt at {revision[:8]}")
            elif outcome_key(upstream) != outcome_key(alone):
                problems.append(f"probe {probe.id} gives another value on the excerpt at {revision[:8]}")
    return problems


def report_version(context: GateContext) -> ArtifactVersion | None:
    episode = context.evidence.episode
    event = next((event for event in episode.events if event.kind == "reported"), None)
    if event is None:
        return None
    return episode.version(event.subject)


def closes_report(context: GateContext, report: ArtifactVersion) -> bool:
    fix = correcting_cut(context)
    if fix is None:
        return False
    return any(
        relation.kind == "closes" and relation.state == "explicit" and relation.source == fix.subject and same_artifact(context.evidence, relation.target, report)
        for relation in context.evidence.episode.relationships
    )


def same_artifact(evidence: Evidence, version_id: str, report: ArtifactVersion) -> bool:
    """Whether a version is any version of the report: its record, its body, or a recovered edit of either."""
    version = evidence.episode.version(version_id)
    if version is None:
        return False
    return (version.repository, version.kind, version.native_id) == (report.repository, report.kind, report.native_id)


def claim_kinds_into(evidence: Evidence, sentence: Sentence, report: ArtifactVersion) -> tuple[bool, bool]:
    claims = [claim for claim_id in sentence.claims if (claim := evidence.claim(claim_id)) is not None]
    into_report = any(claim.kind == "attributed_position" and any(same_artifact(evidence, ref.version_id, report) for ref in claim.refs) for claim in claims)
    observed = any(claim.kind == "observation" for claim in claims)
    return into_report, observed


def gate_e6(context: GateContext) -> GateResult:
    evidence = context.evidence
    report = report_version(context)
    beats = report_beats(context)
    if report is None:
        if beats:
            return verdict("E6", ["a report beat tells a report the episode does not hold"])
        return verdict("E6", [])
    problems = []
    joins_allowed = closes_report(context, report)
    for item in after_sentences(context.plan):
        into_report, observed = claim_kinds_into(evidence, item.sentence, report)
        if into_report and observed and not joins_allowed:
            problems.append(f"{item.where} joins the report to an observation, and the correction does not close the report")
    for beat_id, _, _ in beats:
        beat = next(candidate for candidate in context.plan.beats if candidate.id == beat_id)
        sentences = [sentence for slot in beat.prose.values() for sentence in slot]
        if not any(claim_kinds_into(evidence, sentence, report)[0] for sentence in sentences):
            problems.append(f"{beat_id} says what the report describes without an attributed claim into it")
    return verdict("E6", problems)


def kept_at(excerpts: tuple[Excerpt, ...], revision: str) -> set[int] | None:
    for excerpt in excerpts:
        for side in excerpt_sides(excerpt):
            if side.revision == revision:
                return {line for start, end in side.kept for line in range(start, end + 1)}
    return None


def compared_paths(probe: Probe, at_reviewed: Observation, at_fixed: Observation, shown: set[str]) -> tuple[str, ...]:
    """The files whose execution E7 compares: a harness probe's target, or each shown file a test ran on either side."""
    match probe.tier:
        case "harness":
            return (target_path(probe),)
        case "tests":
            ran = set(executed(probe, at_reviewed)) | set(executed(probe, at_fixed))
            return tuple(sorted(ran & shown))
        case other:
            assert_never(other)


def gate_e7(context: GateContext) -> GateResult:
    evidence = context.evidence
    cut = plan_cut(context.plan, evidence)
    compared = None
    if cut is not None:
        compared = compared_revisions(cut, evidence.episode.cuts)
    if compared is None:
        return verdict("E7", ["the reviewed and the fixed revisions are not both known"])
    paths = probe_paths(context)
    reviewed, fixed = compared
    problems = []
    checked = False
    for probe in discriminating(context):
        at_reviewed = upstream_observation(evidence, probe.id, reviewed)
        at_fixed = upstream_observation(evidence, probe.id, fixed)
        if at_reviewed is None or at_fixed is None:
            problems.append(f"probe {probe.id} lacks an observation at the reviewed or fixed revision")
            continue
        for path in compared_paths(probe, at_reviewed, at_fixed, set(paths)):
            blob_reviewed = blob_version(evidence.episode, path, reviewed)
            blob_fixed = blob_version(evidence.episode, path, fixed)
            text_reviewed, text_fixed = None, None
            if blob_reviewed is not None and blob_fixed is not None:
                text_reviewed, text_fixed = version_text(evidence, blob_reviewed), version_text(evidence, blob_fixed)
            if text_reviewed is None or text_fixed is None:
                problems.append(f"{path} has no stored text at both revisions")
                continue
            ran_reviewed = executed_texts(text_reviewed, executed(probe, at_reviewed).get(path, frozenset()))
            ran_fixed = executed_texts(text_fixed, executed(probe, at_fixed).get(path, frozenset()))
            differing = {reviewed: ran_differently(ran_reviewed, ran_fixed), fixed: ran_differently(ran_fixed, ran_reviewed)}
            for revision, lines in differing.items():
                kept = kept_at(paths.get(path, ()), revision)
                if kept is None:
                    continue
                checked = True
                problems.extend(f"line {line} of {path} at {revision[:8]} ran differently and is not shown" for line in sorted(lines - kept))
    if not checked and not problems:
        problems.append("the plan shows neither the reviewed nor the fixed revision of a discriminating probe's file")
    return verdict("E7", problems)


def gate_e8(context: GateContext) -> GateResult:
    report = report_version(context)
    if report is None:
        return verdict("E8", ["the episode records no report"])
    if report.use != "quote" or version_text(context.evidence, report) is None:
        return verdict("E8", ["the report is not a quotable stored source"])
    fix = correcting_cut(context)
    own_description = fix is not None and fix.subject == report.id
    if not (closes_report(context, report) or report.kind == "advisory" or own_description):
        return verdict("E8", ["the report is neither a closed issue, an advisory nor the correction's own description"])
    return verdict("E8", [])


def gate_e9(context: GateContext) -> GateResult:
    cut = plan_cut(context.plan, context.evidence)
    if cut is None or cut.prerequisite is None:
        return verdict("E9", ["the plan's cut names no prerequisite cut"])
    prerequisite = context.evidence.episode.cut(cut.prerequisite)
    if prerequisite is None:
        return verdict("E9", [f"the prerequisite cut {cut.prerequisite} is not in the episode"])
    if context.family.requires is not None and prerequisite.family != context.family.requires:
        return verdict("E9", [f"the prerequisite cut belongs to {prerequisite.family}, not {context.family.requires}"])
    if prerequisite.id not in context.passed_cuts:
        return verdict("E9", [f"the plan of the prerequisite cut {prerequisite.id} has not passed its gates"])
    return verdict("E9", [])


def entry_report_versions(context: GateContext) -> set[str]:
    """The versions a repair may open with: the episode's report and the fix's own description."""
    found = set()
    report = report_version(context)
    if report is not None:
        found.add(report.id)
    cut = plan_cut(context.plan, context.evidence)
    if cut is not None:
        found.add(cut.subject)
    return found


def gate_e10(context: GateContext) -> GateResult:
    """A repair shows its report at entry, and no pair from the same fix has passed its gates."""
    plan, evidence = context.plan, context.evidence
    cut = plan_cut(plan, evidence)
    if cut is None:
        return verdict("E10", ["the plan names no cut"])
    problems = []
    entry = next((beat for beat in plan.beats if beat.phase == "entry"), None)
    shown = []
    if entry is not None:
        shown = [exhibit for exhibit_id in entry.exhibits if (exhibit := plan.exhibit(exhibit_id)) is not None and exhibit.kind == "quote" and exhibit.disclose == "entry"]
    quoted = {quote.version_id for exhibit in shown if (quote := quote_for(plan, exhibit)) is not None}
    if not quoted & entry_report_versions(context):
        problems.append("the entry shows neither the report nor the fix's description")
    paired = [other for other in evidence.episode.cuts if other.subject == cut.subject and other.prerequisite is not None and other.id in context.passed_cuts]
    if paired:
        problems.append(f"the pair's correction {paired[0].id} already passed its gates")
    return verdict("E10", problems)


def excerpt_lines(text: str | None) -> int:
    if text is None:
        return 0
    return len(text.splitlines())


def size_problem(plan: JourneyPlan, evidence: Evidence, capacity: Capacity) -> str | None:
    code = code_exhibits(plan, evidence)
    views = view_exhibits(plan, evidence)
    if len(code) > capacity.files:
        return f"{len(code)} files, past {capacity.files}"
    shown_views = len(views) + len(entry_quote_refs(plan))
    if shown_views > capacity.views:
        return f"{shown_views} views, past {capacity.views}"
    changed = 0
    for excerpt in code:
        before = ""
        if excerpt.before is not None:
            before = excerpt_text(evidence, excerpt.before) or ""
            if excerpt_lines(before) > capacity.excerpt_lines:
                return f"{excerpt.path} runs past {capacity.excerpt_lines} lines"
        after = excerpt_text(evidence, excerpt.after) or ""
        if excerpt_lines(after) > capacity.excerpt_lines:
            return f"{excerpt.path} runs past {capacity.excerpt_lines} lines"
        changed += code_shape.changed_line_count(before, after)
    if changed > capacity.changed_lines:
        return f"the diff changes {changed} lines, past {capacity.changed_lines}"
    for excerpt in views:
        if excerpt_lines(excerpt_text(evidence, excerpt.after)) > capacity.view_lines:
            return f"the view of {excerpt.path} runs past {capacity.view_lines} lines"
    return None


def capacity_problem(plan: JourneyPlan, evidence: Evidence, capacity: Capacity) -> tuple[UnrenderedReason, str] | None:
    """Why a plan that passed its gates cannot be shown in this format, or None when it fits."""
    count = len(plan.decisions)
    if count not in capacity.decisions:
        if count == 0:
            return ("no_decision", "the plan holds no decision")
        return ("several_decisions", f"the plan holds {count} decisions")
    for decision in plan.decisions:
        roles = sorted(option.role for option in decision.options)
        if len(decision.options) not in capacity.options_per_decision or roles != sorted(capacity.roles):
            return ("options_do_not_map", f"{decision.id} offers {', '.join(roles)}")
    size = size_problem(plan, evidence, capacity)
    if size is not None:
        return ("over_capacity", size)
    for beat in plan.beats:
        if beat.phase not in AFTER_PHASES:
            continue
        event = None
        if beat.event is not None:
            event = evidence.episode.event(beat.event)
        if event is None:
            return ("event_kind_unsupported", f"{beat.id} tells no event")
        if event.kind not in capacity.events:
            return ("event_kind_unsupported", f"{beat.id} tells a {event.kind} event")
    return None


def gate_l0(context: GateContext) -> GateResult:
    problem = capacity_problem(context.plan, context.evidence, context.capacity)
    if problem is None:
        return verdict("L0", [])
    reason, detail = problem
    return verdict("L0", [f"{reason}: {detail}"])


GATES: dict[str, Gate] = {
    "W1": gate_w1,
    "W2": gate_w2,
    "S1": gate_s1,
    "S2": gate_s2,
    "S3": gate_s3,
    "C1": gate_c1,
    "C2": gate_c2,
    "C3": gate_c3,
    "C5": gate_c5,
    "C6": gate_c6,
    "C7": gate_c7,
    "T1": gate_t1,
    "T2": gate_t2,
    "T3": gate_t3,
    "T4": gate_t4,
    "T5": gate_t5,
    "P1": gate_p1,
    "P2": gate_p2,
    "P3": gate_p3,
    "P4": gate_p4,
    "P5": gate_p5,
    "P6": gate_p6,
    "P7": gate_p7,
    "P8": gate_p8,
    "P9": gate_p9,
    "P10": gate_p10,
    "P11": gate_p11,
    "K1": gate_k1,
    "E1": gate_e1,
    "E2": gate_e2,
    "E3": gate_e3,
    "E4": gate_e4,
    "E5": gate_e5,
    "E6": gate_e6,
    "E7": gate_e7,
    "E8": gate_e8,
    "E9": gate_e9,
    "E10": gate_e10,
    "L0": gate_l0,
}


DRAFT_GATES = ("P2", "P3", "P4", "P5", "P6", "P7", "P9", "P10", "P11", "E4", "E6")


def draft_problems(plan: JourneyPlan, evidence: Evidence, family: FamilySpec, policy: Policy, capacity: Capacity, limits: SlotLimits) -> list[str]:
    """The prose gates on a draft, before its review is paid for, so a failure goes back to the writer with its reason."""
    composition = Composition(plan=plan, findings=(), manifests=(), usage=ZERO_USAGE, attempts=0)
    context = GateContext(composition=composition, evidence=evidence, family=family, policy=policy, capacity=capacity, limits=limits, catalogue=(), passed_cuts=frozenset())
    applicable = [gate for gate in DRAFT_GATES if gate in UNIVERSAL_GATES or gate in family.gates]
    return [f"{gate}: {result.detail}" for gate in applicable if not (result := GATES[gate](context)).passed]
