"""E1 to E8 and R1: the lineage family's evidence gates. They find the introducing and the correcting cut from the
plan's cut and its prerequisite, never from a family's name (section 10, "The lineage family").
"""

from __future__ import annotations

from typing import assert_never

from curator.domain.contracts import (
    ArtifactVersion,
    Cut,
    Evidence,
    EvidenceRef,
    Excerpt,
    ExcerptSide,
    GateResult,
    JourneyPlan,
    Observation,
    Probe,
    Sentence,
)
from curator.domain.distil import changed_lines_by_side, compared_revisions
from curator.domain.elision import changed_names
from curator.domain.evidence_text import blob_version, excerpt_sides, version_text
from curator.domain.gates.context import (
    MIN_REPEATS,
    GateContext,
    correcting_cut_of,
    discriminating,
    lines_in,
    outcome_key,
    tests_journey,
    upstream_observation,
    verdict,
)
from curator.domain.observed import executed, executed_texts, ran_differently, target_path
from curator.domain.plan_reading import (
    AFTER_PHASES,
    after_sentences,
    bound_claims,
    code_exhibits,
    observation,
    plan_cut,
)
from curator.domain.readers import reader_at
from curator.domain.source_shape import SourceReader


ATTRIBUTED = frozenset({"regressed", "introduced_with_target"})


def pull_number(version: ArtifactVersion | None) -> int | None:
    if version is None or not version.native_id.isdigit():
        return None
    return int(version.native_id)


def executed_in(evidence: Evidence, probe: Probe, found: Observation) -> set[tuple[str, int]]:
    """The executed lines of one observation, each in the blob of its file at the observed revision."""
    lines: set[tuple[str, int]] = set()
    for path, ran in executed(probe, found).items():
        version = blob_version(evidence.episode, path, found.revision)
        if version is not None:
            lines |= {(version.id, line) for line in ran}
    return lines


def introducing_cut_of(plan: JourneyPlan, evidence: Evidence) -> Cut | None:
    """The cut of the change that introduced the behaviour: the prerequisite the plan's cut assumes, or the plan's
    cut when a later cut names it as one or its record outcome is a plain merge, as for a change that held. A
    correction shown alone has none."""
    cut = plan_cut(plan, evidence)
    if cut is None:
        return None
    if cut.prerequisite is not None:
        return evidence.episode.cut(cut.prerequisite)
    if any(candidate.prerequisite == cut.id for candidate in evidence.episode.cuts):
        return cut
    if any(found.cut == cut.id and found.outcome == "merged" for found in evidence.episode.outcomes):
        return cut
    return None


def introducing_cut(context: GateContext) -> Cut | None:
    return introducing_cut_of(context.plan, context.evidence)


def correcting_cut(context: GateContext) -> Cut | None:
    return correcting_cut_of(context.plan, context.evidence)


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


def gate_e5(context: GateContext) -> GateResult:
    if tests_journey(context):
        return verdict("E5", hunk_problems(context, discriminating(context)))
    return verdict("E5", excerpt_run_problems(context))


def unshown_changes(reader: SourceReader, blob: str, side: ExcerptSide, changed: frozenset[int]) -> list[str]:
    """The kept members of one side with a changed line that is not shown."""
    kept = lines_in(side.kept)
    covered = kept | lines_in(side.markers)
    return [unit.name for unit in reader.units(blob) if set(unit.lines()) & covered and (changed & set(unit.lines())) - kept]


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
        reader = reader_at(excerpt.path)
        altered, _ = changed_names(reader, before_text, after_text)
        ran: set[int] = set()
        for probe in probes:
            observed = upstream_observation(evidence, probe.id, reviewed)
            if observed is not None:
                ran |= executed(probe, observed).get(excerpt.path, frozenset())
        covered = lines_in(excerpt.after.kept) | lines_in(excerpt.after.markers)
        for unit in reader.units(after_text):
            span = set(unit.lines())
            if unit.name in altered and span & ran and not span & covered:
                problems.append(f"{unit.name} of {excerpt.path} changed, ran at {reviewed[:8]} and is not kept")
        old, new = changed_lines_by_side(before_text, after_text)
        problems.extend(f"{name} of {excerpt.path} at {reviewed[:8]} hides a changed line" for name in unshown_changes(reader, after_text, excerpt.after, new))
        if excerpt.before is not None and before_text is not None:
            problems.extend(f"{name} of {excerpt.path} at {before_revision[:8]} hides a changed line" for name in unshown_changes(reader, before_text, excerpt.before, old))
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
            problems.append(f"{beat_id}.text says what the report describes without an attributed claim into it")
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


HISTORY_CLAIMS = frozenset({"observation", "absence", "attributed_position"})


def gate_r1(context: GateContext) -> GateResult:
    """Every option's response binds a claim from the table or a quoted participant, so no response restates only a
    merge or a release."""
    problems = []
    for decision in context.plan.decisions:
        for option in decision.options:
            kinds = {claim.kind for sentence in option.response for claim_id in sentence.claims if (claim := context.evidence.claim(claim_id)) is not None}
            if not kinds & HISTORY_CLAIMS:
                problems.append(f"the {option.role} response binds no observation, absence or quoted position")
    return verdict("R1", problems)
