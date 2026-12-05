"""`frame`: the options and the entry worded from the admitted view alone, with its input manifest recorded, then judged
by code and the blind review. A frame slot still refused after two repair rounds stops the candidate with
`review_refused_twice`.
"""

from __future__ import annotations

from curator.domain.contracts import Evidence, Finding, Option, Sentence, SlotLimits
from curator.domain.drafts import (
    BlindReview,
    FrameAnswer,
    FrameOption,
    FrameReply,
    ShownLine,
    chosen_answer,
    frame_problems,
    rendered_slot,
    resolve_cites,
    shown_lines,
)
from curator.domain.gates.timeline import hindsight_problems, verdict_word_problems
from curator.domain.outcome import Abstain
from curator.domain.plan import Skeleton
from curator.domain.plan_reading import Shown
from curator.domain.prose_check import backticked, literal_parts, numbers, states_absence
from curator.domain.rules import rule_ids
from curator.services.briefs import Brief, Material, blind_brief, frame_brief, frame_context
from curator.services.compose.repair import merged_answer, repair_tail
from curator.services.compose.reviews import blind_refusals, review_findings
from curator.services.compose.session import (
    ENTRY_SLOTS,
    REPAIR_ROUNDS,
    Decided,
    FrameRound,
    Framed,
    Session,
    Stopped,
    answer_texts,
)
from curator.services.ports import ModelOutputInvalid
from curator.services.slots import Refusals, located_problems


FRAME_TOKENS = 12_000
BLIND_TOKENS = 6_000


BLIND_RULES = rule_ids("blind_review")


def entry_prose(material: Material, answer: FrameAnswer, limits: SlotLimits) -> dict[str, tuple[Sentence, ...]]:
    context = frame_context(material)
    title = material.cut.subject_title or ""
    prose: dict[str, tuple[Sentence, ...]] = {"title": (Sentence(template=title, rendered=title, claims=()),)}
    for slot, text in (("topic", answer.topic), ("area", answer.area), ("situation", answer.situation), ("context", answer.context)):
        sentence, problems = rendered_slot(text, context, slot, limits, "the entry")
        assert sentence is not None and not problems, "a framed slot passed its checks"
        prose[slot] = (sentence,)
    return prose


def framed_options(material: Material, decided: Decided, answer: FrameAnswer, shown: dict[tuple[str, str, int], ShownLine], limits: SlotLimits) -> tuple[Option, ...]:
    """The worded options, with the hunks and the quoted request code decided."""
    context = frame_context(material)
    options: list[Option] = []
    for option in answer.options:
        label, _ = rendered_slot(option.label, context, "label", limits, f"the {option.role} option")
        detail, _ = rendered_slot(option.detail, context, "detail", limits, f"the {option.role} option")
        cites, _ = resolve_cites(option.cites, shown, f"the {option.role} option")
        assert label is not None and detail is not None, "a framed option passed its checks"
        hunks: tuple[int, ...] = ()
        request = ""
        if option.role == "accept_narrower":
            hunks = decided.hunks
        if option.role == "request" and decided.request is not None:
            request = decided.request.sentence
        options.append(Option(role=option.role, label=label.rendered, detail=detail.rendered, cites=cites, grounding=option.grounding, response=(), hunks=hunks, request=request))
    return tuple(options)


def frame_slots(skeleton: Skeleton) -> tuple[str, ...]:
    return (*ENTRY_SLOTS, *(f"{role}.{field}" for role in skeleton.roles for field in ("label", "detail")))


def frame_wheres(skeleton: Skeleton) -> dict[str, str]:
    """How each frame check names a slot, mapped to the slot."""
    wheres = {f"the entry {slot}": slot for slot in ENTRY_SLOTS}
    for role in skeleton.roles:
        for field in ("label", "detail"):
            wheres[f"the {role} option {field}"] = f"{role}.{field}"
            wheres[f"the {role} {field}"] = f"{role}.{field}"
        wheres[f"the {role} option"] = f"{role}.detail"
    return wheres


def slot_shown(slot: str, text: str) -> Shown:
    where = f"the entry {slot}"
    if "." in slot:
        role, field = slot.split(".")
        where = f"the {role} {field}"
    return Shown(where=where, text=text, sentence=None, cites=())


def frame_slot_problems(material: Material, limits: SlotLimits, slot: str, text: str) -> list[str]:
    """One frame slot's own checks: placeholders, length, T3, T4 and P11, by the rules the gates apply."""
    kind, where = slot, "the entry"
    if "." in slot:
        role, kind = slot.split(".")
        where = f"the {role} option"
    _, problems = rendered_slot(text, frame_context(material), kind, limits, where)
    shown = (slot_shown(slot, text),)
    evidence = Evidence(episode=material.episode, excerpts=material.excerpts.excerpts, excerpt_observations=(), claims=(), texts=material.texts)
    problems += hindsight_problems(evidence, material.cut, material.excerpts.excerpts, shown)
    problems += verdict_word_problems(material.cut.subject_title, shown, material.family.outcome_words)
    if states_absence(text):
        problems.append(f"{shown[0].where} states that something does not exist or was not done, which nothing before a decision may say")
    return problems + code_reference_problems(material, shown[0].where, text)


def code_reference_problems(material: Material, where: str, text: str) -> list[str]:
    """P3 and P4 on frame text: a number typed outside a placeholder, or a span in backticks, must stand in the shown
    code, because nothing before a decision binds a claim that could hold it."""
    code = [material.excerpts.texts[side.sha256] for excerpt in material.excerpts.excerpts for side in (excerpt.before, excerpt.after) if side is not None]
    allowed = set().union(*(numbers(found) for found in code))
    problems = [f"{where} types the number {number}" for number in sorted(numbers(" ".join(literal_parts(text))) - allowed)]
    problems += [f"{where} puts `{span}` in backticks, which no shown code holds" for span in backticked(text) if not any(span in found for found in code)]
    return problems


def offered_only(answer: FrameAnswer, roles: tuple[str, ...]) -> FrameAnswer:
    """The answer without any option for a role code did not offer, each offered role once."""
    kept: dict[str, FrameOption] = {}
    for option in answer.options:
        if option.role in roles and option.role not in kept:
            kept[option.role] = option
    return answer.model_copy(update={"options": tuple(kept.values())})


def frame_code_refusals(material: Material, limits: SlotLimits, skeleton: Skeleton, answer: FrameAnswer) -> Refusals:
    problems = frame_problems(answer, skeleton.roles, shown_lines(material.excerpts))
    for slot, text in answer_texts(answer, skeleton).items():
        problems += frame_slot_problems(material, limits, slot, text)
    return located_problems(problems, frame_wheres(skeleton))


def drafted_frame(session: Session, brief: Brief, tail: str) -> FrameAnswer | str:
    material, composer = session.material, session.composer
    session.attempts += 1
    try:
        reply = session.ask("frame", composer.prompts.frame, brief, tail, FrameReply, FRAME_TOKENS)
    except ModelOutputInvalid as invalid:
        return str(invalid)
    chosen = chosen_answer(reply, lambda slot, text: frame_slot_problems(material, composer.limits, slot, text))
    return offered_only(chosen, session.decided.roles)


def judged_frame(session: Session, skeleton: Skeleton, answer: FrameAnswer) -> FrameRound:
    """Code checks, then the blind review once they hold. T5 reads every finding, so every refusal is repaired."""
    material, composer = session.material, session.composer
    code = frame_code_refusals(material, composer.limits, skeleton, answer)
    if not code.empty():
        return FrameRound(answer=answer, refusals=code)
    blind = blind_brief(material, answer, skeleton)
    try:
        review = session.ask("review_blind", composer.prompts.review_blind, blind, "", BlindReview, BLIND_TOKENS)
    except ModelOutputInvalid as invalid:
        return FrameRound(answer=answer, refusals=Refusals(unlocated=[f"the blind review could not be read: {invalid}"]))
    findings = review_findings(tuple((entry.rule, entry.verdict, entry.cites, entry.note) for entry in review.findings), BLIND_RULES)
    return FrameRound(answer=answer, refusals=blind_refusals(findings, answer, skeleton), findings=findings)


def frame(session: Session, skeleton: Skeleton) -> Framed:
    """A draft, then up to two repair rounds that rewrite only the refused slots. A frame slot has no fallback, so one
    refused through both rounds stops the journey, an option code offered included."""
    material, composer = session.material, session.composer
    brief = frame_brief(material, composer.limits, skeleton, session.decided.hunks, session.decided.request)
    every = frozenset(frame_slots(skeleton))
    current = FrameRound(answer=None, refusals=Refusals())
    for _ in range(REPAIR_ROUNDS + 1):
        previous = current.answer
        tail = ""
        changed = every
        if previous is not None:
            changed = current.refusals.slots(every)
            tail = repair_tail(previous.model_dump_json(), current.refusals, changed)
        drafted = drafted_frame(session, brief, tail)
        if isinstance(drafted, str):
            current = FrameRound(answer=previous, refusals=Refusals(unlocated=[drafted]))
            continue
        answer = drafted
        if previous is not None:
            answer = merged_answer(previous, drafted, changed)
        current = judged_frame(session, skeleton, answer)
        if current.refusals.empty():
            return framed_from(session, skeleton, answer, current.findings)
    raise Stopped(Abstain(reason="review_refused_twice", stage="frame", detail="; ".join(current.refusals.reasons())))


def framed_from(session: Session, skeleton: Skeleton, answer: FrameAnswer, findings: tuple[Finding, ...]) -> Framed:
    material, composer = session.material, session.composer
    options = framed_options(material, session.decided, answer, shown_lines(material.excerpts), composer.limits)
    ordered = tuple(option for role in skeleton.roles for option in options if option.role == role)
    return Framed(answer=answer, entry=entry_prose(material, answer, composer.limits), options=ordered, findings=findings)
