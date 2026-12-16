"""P1 to P11: slot limits, placeholders, literal text bound to evidence, quotes, the second review's answers and the
payoff's terms (section 10, "Prose").
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from pathlib import PurePosixPath

from curator.domain import code_shape
from curator.domain.claims import call_text
from curator.domain.contracts import Beat, Evidence, EvidenceRef, GateResult, Observation, Sentence
from curator.domain.evidence_text import MAX_SAVED_SOURCE, quote_fits, quote_text, ref_resolves, saved_source, span_text
from curator.domain.gates.context import BLIND_RULES, GateContext, entry_quote_refs, rule_answers, verdict
from curator.domain.placeholders import event_labels
from curator.domain.plan_reading import (
    Shown,
    after_sentences,
    all_sentences,
    observation,
    quote_for,
    served_texts,
    shown_before_any_decision,
    shown_code,
    shown_sources,
    shown_excerpts,
)
from curator.domain.readers import reader_at
from curator.domain.prose_check import (
    backticked,
    follows_template,
    is_identifier_like,
    literal_parts,
    numbers,
    placeholders,
    states_absence,
    tokens,
    whole_word,
)
from curator.domain.rules import rule_ids


JOURNEY_RULES = rule_ids("second_review")


def slot_problem(context: GateContext, slot: str, where: str, text: str, count: int) -> str | None:
    limit = context.limits.limit(slot)
    if limit is None:
        return None
    if len(text) > limit.characters:
        return f"{where} runs to {len(text)} characters, past {limit.characters}"
    if max(count, context.limits.prose_sentences(text)) > limit.sentences:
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
    """What an observation binds: its value as JSON and as Python prints it, and its probe's call, whole and by
    argument, since the probe ran exactly that call."""
    probe = next((candidate for candidate in evidence.episode.probes if candidate.id == found.probe_id), None)
    texts = [json.dumps(found.value), str(found.value)]
    if probe is not None:
        texts.append(call_text(probe))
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
        if limit is not None and not quote_fits(span, limit, context.limits):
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
            if span is not None and context.limits.plain(quote_text(span)) not in context.limits.plain(saved):
                problems.append(f"the saved source of {version.native_id} does not hold its quote")
    return verdict("P7", problems)


def tolerated(answer: str) -> bool:
    """An `unsure` from the second review passes and heads the challenge's pull request, where the owner reads it."""
    return answer in ("yes", "unsure")


def gate_p8(context: GateContext) -> GateResult:
    findings = [(finding.rule, finding.verdict) for finding in context.composition.findings]
    accepted = [(rule, "yes") if tolerated(answer) else (rule, answer) for rule, answer in findings if rule not in BLIND_RULES]
    problems = rule_answers(accepted, JOURNEY_RULES)
    problems.extend(
        f"the review did not answer yes on {rule}"
        for rule, answer in accepted
        if rule not in JOURNEY_RULES and answer != "yes"
    )
    return verdict("P8", problems)


def code_identifiers(code: tuple[tuple[str, str], ...]) -> set[str]:
    found: set[str] = set()
    for path, text in code:
        sources = code_shape.member_sources(reader_at(path), text)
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
    problems += [f"the payoff names the identifier {name!r}" for name in sorted(code_identifiers(shown_sources(plan, evidence))) if names_identifier(name, payoff)]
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
