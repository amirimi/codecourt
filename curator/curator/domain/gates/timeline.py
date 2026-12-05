"""T1 to T5: nothing before the decision is dated after its boundary or carries later words, and the blind review's
findings hold (section 10, "Time").
"""

from __future__ import annotations

import re
from datetime import datetime

from curator.domain.contracts import ArtifactVersion, Cut, Evidence, Excerpt, GateResult
from curator.domain.evidence_text import excerpt_sides, excerpt_text, version_text
from curator.domain.gates.context import BLIND_RULES, GateContext, rule_answers, verdict
from curator.domain.plan_reading import (
    DISCLOSED_BEFORE,
    Shown,
    before_views,
    decide_index,
    exhibit_versions,
    shown_excerpts,
)
from curator.domain.prose_check import forbidden_words, identifier_tokens, tokens, without_code, word_pairs


BLIND_STAGES = ("frame", "review_blind")


LATER_TEXT_KINDS = frozenset({"commit", "pull", "issue", "issue_comment", "review", "review_comment", "advisory", "document"})
BODY_PREFIX = 500


def moment(version: ArtifactVersion) -> datetime | None:
    if version.created_at is not None:
        return version.created_at
    return version.available_by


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


def gate_t5(context: GateContext) -> GateResult:
    if not context.plan.decisions:
        return verdict("T5", [])
    findings = [(finding.rule, finding.verdict) for finding in context.composition.findings]
    return verdict("T5", rule_answers(findings, BLIND_RULES))
