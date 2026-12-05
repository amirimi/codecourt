"""Repair: each round rewrites only the refused slots while every other slot keeps its text. A reveal slot still refused
after two rounds takes its template, an aside is dropped, and a slot with no template stops the candidate.
"""

from __future__ import annotations

from curator.domain.contracts import Claim, Finding, SlotLimits
from curator.domain.drafts import DraftSentence, FrameAnswer, FrameOption, RevealAnswer
from curator.domain.outcome import Abstain
from curator.domain.plan import Skeleton
from curator.domain.templates import beat_template, response_template
from curator.services.briefs import Material, beat_labels
from curator.services.compose.session import REVEAL_FIELDS, REVEAL_RULES, RevealRound, Revealed, Written, entry_slot
from curator.services.slots import Refusals


def picked(slot: str, slots: frozenset[str], old: str, new: str) -> str:
    if slot in slots:
        return new
    return old


def merged_option(option: FrameOption, fresh: FrameOption, slots: frozenset[str]) -> FrameOption:
    """An option with its refused label or detail taken from the new draft. A detail carries its cites and grounding."""
    if f"{option.role}.detail" in slots:
        option = option.model_copy(update={"detail": fresh.detail, "grounding": fresh.grounding, "cites": fresh.cites})
    if f"{option.role}.label" in slots:
        option = option.model_copy(update={"label": fresh.label})
    return option


def merged_answer(previous: FrameAnswer, drafted: FrameAnswer, slots: frozenset[str]) -> FrameAnswer:
    """The previous answer with only the given slots taken from the new draft, and any option the previous answer
    lacked taken whole from it."""
    options = []
    for option in previous.options:
        fresh = next((candidate for candidate in drafted.options if candidate.role == option.role), None)
        if fresh is None:
            options.append(option)
        else:
            options.append(merged_option(option, fresh, slots))
    held = {option.role for option in previous.options}
    options.extend(option for option in drafted.options if option.role not in held)
    return FrameAnswer(
        topic=picked("topic", slots, previous.topic, drafted.topic),
        area=picked("area", slots, previous.area, drafted.area),
        situation=picked("situation", slots, previous.situation, drafted.situation),
        context=picked("context", slots, previous.context, drafted.context),
        options=tuple(options),
    )


def repair_tail(previous: str, refusals: Refusals, slots: frozenset[str]) -> str:
    """What a repair round sends after the brief: the previous draft and the refused slots with their reasons."""
    reasons = "\n".join(f"- {reason}" for reason in refusals.reasons())
    names = ", ".join(sorted(slots))
    return "\n\n" + "\n\n".join([
        f"<previous_draft>\n{previous}\n</previous_draft>",
        f"<repair>\nRewrite only these slots: {names}. They were refused for these reasons. Fix every one. Code keeps every other slot of the previous draft exactly as it was, so return those unchanged.\n{reasons}\n</repair>",
    ])


def merged_reveal(previous: RevealAnswer, drafted: RevealAnswer, slots: frozenset[str]) -> RevealAnswer:
    """The previous answer with only the given slots taken from the new draft."""
    data = previous.model_dump()
    fresh_beats = {beat["beat"]: beat for beat in drafted.model_dump()["beats"]}
    for beat in data["beats"]:
        fresh = fresh_beats.get(beat["beat"])
        if fresh is None:
            continue
        for field in REVEAL_FIELDS:
            if f"{beat['beat']}.{field}" in slots:
                beat[field] = fresh[field]
        if f"{beat['beat']}.quote" in slots:
            beat.update({"quote_first": fresh["quote_first"], "quote_last": fresh["quote_last"], "cites": fresh["cites"]})
    fresh_responses = {response["role"]: response for response in drafted.model_dump()["responses"]}
    for response in data["responses"]:
        fresh = fresh_responses.get(response["role"])
        if fresh is not None and f"{response['role']}.response" in slots:
            response["sentences"] = fresh["sentences"]
    if "payoff" in slots:
        data["payoff"] = drafted.model_dump()["payoff"]
    return RevealAnswer.model_validate(data)


def fallback_for(material: Material, skeleton: Skeleton, claims: tuple[Claim, ...], answer: RevealAnswer, slot: str, limits: SlotLimits) -> tuple[DraftSentence, ...] | None:
    """The template a refused reveal slot takes, an empty aside, or None for a slot with no fallback."""
    if slot == "payoff" or "." not in slot:
        return None
    owner, field = slot.rsplit(".", 1)
    match field:
        case "aside":
            return ()
        case "response":
            limit = limits.limit("response")
            assert limit is not None, "the adapter limits every response"
            return response_template(material.episode, material.cut, claims, owner, limit.characters)
        case "tab" | "title" | "text":
            beat = next((beat for beat in skeleton.told() if beat_labels(skeleton)[beat.id] == owner), None)
            event = None
            if beat is not None and beat.event is not None:
                event = material.episode.event(beat.event)
            if event is None:
                return None
            written = next((found for found in answer.beats if found.beat == owner), None)
            quoted = None
            if written is not None:
                quoted = written.quote_first
            return beat_template(material.episode, event, claims, field, quoted)
        case _:
            return None


def with_fallbacks(material: Material, skeleton: Skeleton, claims: tuple[Claim, ...], answer: RevealAnswer, refusals: Refusals, limits: SlotLimits) -> tuple[RevealAnswer, tuple[str, ...]] | Abstain:
    """The answer with every slot refused through both rounds replaced by its fallback, or the reason one has none."""
    stopped = Abstain(reason="review_refused_twice", stage="reveal", detail="; ".join(refusals.reasons()))
    if refusals.unlocated:
        return stopped
    data = answer.model_dump()
    for slot in refusals.located:
        found = fallback_for(material, skeleton, claims, answer, slot, limits)
        if found is None:
            return stopped
        owner, field = slot.rsplit(".", 1)
        drafts = [draft.model_dump() for draft in found]
        if field == "response":
            for response in data["responses"]:
                if response["role"] == owner:
                    response["sentences"] = drafts
        else:
            for beat in data["beats"]:
                if beat["beat"] == owner:
                    beat[field] = drafts
    return RevealAnswer.model_validate(data), tuple(sorted(refusals.located))


def revealed_from(written: Written, findings: tuple[Finding, ...], templated: tuple[str, ...]) -> Revealed:
    return Revealed(prose=written.prose, quotes=written.quotes, cites=written.cites, responses=written.responses, payoff=written.payoff, findings=findings, templated=templated)


def unreviewed_slots(current: RevealRound, written: Written, templated: frozenset[str]) -> frozenset[str]:
    """The slots whose text no review saw: changed after the last review and not templated."""
    if current.reviewed is None:
        return frozenset(entry_slot(entry) for entry in written.located) - templated
    seen = {entry.rendered for entry in current.reviewed.located}
    return frozenset(entry_slot(entry) for entry in written.located if entry.rendered not in seen) - templated


def templated_findings(current: RevealRound, written: Written, templated: frozenset[str]) -> tuple[Finding, ...]:
    """The last review's findings for the journey as it now stands. A templated sentence was sent to no review and has
    no finding. Every other sentence keeps the verdict its text was given. A rule refused only for sentences that took
    templates no longer holds against the journey."""
    assert current.reviewed is not None, "templating keeps only a journey a review has read"
    reviewed = {entry.label: entry.rendered for entry in current.reviewed.located}
    verdicts = {reviewed[finding.rule.removeprefix("sentence:")]: finding for finding in current.findings if finding.rule.startswith("sentence:") and finding.rule.removeprefix("sentence:") in reviewed}
    found: list[Finding] = []
    for entry in written.located:
        if entry_slot(entry) in templated:
            continue
        given = verdicts.get(entry.rendered)
        if given is None:
            found.append(Finding(rule=f"sentence:{entry.label}", verdict="unsure", cites=(), note="no review saw this sentence"))
        else:
            found.append(given.model_copy(update={"rule": f"sentence:{entry.label}"}))
    for finding in current.findings:
        if finding.rule not in REVEAL_RULES:
            continue
        slots = current.rule_slots.get(finding.rule)
        if finding.verdict == "no" and slots and slots <= templated:
            found.append(Finding(rule=finding.rule, verdict="yes", cites=(), note=f"Every sentence it refused took a template: {', '.join(sorted(slots))}."))
        else:
            found.append(finding)
    return tuple(found)
