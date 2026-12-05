"""The two reviews' refusals: the blind review's answers B1 to B5 on the frame and the second review's answers on every
reveal sentence and U1 to U5, each refusal located to its slot.
"""

from __future__ import annotations

from curator.domain.contracts import Finding, Verdict
from curator.domain.drafts import FrameAnswer, RevealReview
from curator.domain.plan import Skeleton
from curator.services.compose.session import REVEAL_RULES, Written, answer_texts, entry_slot
from curator.services.slots import Refusals, cited_slots


def review_findings(answers: tuple[tuple[str, Verdict, tuple[str, ...], str], ...], rules: tuple[str, ...]) -> tuple[Finding, ...]:
    """Findings for every rule, an unanswered rule recorded as `unsure`."""
    given = {rule: Finding(rule=rule, verdict=verdict, cites=cites, note=note) for rule, verdict, cites, note in answers}
    return tuple(given.get(rule, Finding(rule=rule, verdict="unsure", cites=(), note="the review gave no answer")) for rule in rules)


BLIND_DEFAULTS = {"B2": ("situation",), "B5": ("context",)}


def blind_refusals(findings: tuple[Finding, ...], answer: FrameAnswer, skeleton: Skeleton) -> Refusals:
    """Each blind review `no`, located by the text it cites. B4 compares options, so it rewrites every option it cites
    but the first. A `no` that cites no slot's text rewrites the slots its rule judges."""
    texts = answer_texts(answer, skeleton)
    found = Refusals()
    for finding in findings:
        if finding.verdict != "no":
            continue
        reason = f"review {finding.rule}: {finding.note}"
        slots = cited_slots(finding.cites, texts)
        if finding.rule == "B4":
            roles = list(dict.fromkeys(slot.split(".")[0] for slot in slots if "." in slot))
            slots = [slot for slot in slots if "." in slot and slot.split(".")[0] in roles[1:]]
        if not slots:
            slots = list(BLIND_DEFAULTS.get(finding.rule, tuple(texts)))
        for slot in slots:
            found.add(slot, reason)
    return found


def review_refusals(review: RevealReview, written: Written) -> tuple[tuple[Finding, ...], Refusals, dict[str, frozenset[str]]]:
    """Each sentence the second review refuses, located by its place, and each rule it refuses, located by the
    sentences it cites."""
    given = {verdict.sentence.strip(): verdict for verdict in review.sentences}
    findings: list[Finding] = []
    found = Refusals()
    for entry in written.located:
        verdict = given.get(entry.label) or given.get(entry.rendered.strip())
        if verdict is None:
            findings.append(Finding(rule=f"sentence:{entry.label}", verdict="unsure", cites=(), note="the review gave no verdict"))
            continue
        findings.append(Finding(rule=f"sentence:{entry.label}", verdict=verdict.verdict, cites=tuple(str(number) for number in verdict.claims), note=verdict.note))
        if verdict.verdict == "no":
            found.add(entry_slot(entry), f"sentence {entry.label} (\"{entry.rendered}\"): {verdict.note}")
    rules = review_findings(tuple((entry.rule, entry.verdict, entry.cites, entry.note) for entry in review.findings), REVEAL_RULES)
    texts = {f"{entry.label}": entry.rendered for entry in written.located}
    slots_by_label = {entry.label: entry_slot(entry) for entry in written.located}
    rule_slots: dict[str, frozenset[str]] = {}
    for finding in rules:
        if finding.verdict != "no":
            continue
        cited = cited_slots(finding.cites, texts)
        reason = f"review {finding.rule}: {finding.note}"
        rule_slots[finding.rule] = frozenset(slots_by_label[label] for label in cited)
        if not cited:
            found.unlocated.append(reason)
        for label in cited:
            found.add(slots_by_label[label], reason)
    return (*findings, *rules), found, rule_slots
