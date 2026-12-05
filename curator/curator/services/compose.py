"""`plan`: the journey for one cut, composed in order (section 9).

The family's skeleton lays out the beats by code, and code decides which options the decision offers: the required
roles, a request when a participant's demand is still open at the cut and a probe ran the line it concerns, and a
narrower option when a participant proposed one and some proper subset of the change's hunks behaves, through the
change's entry points, unlike both the code before the change and the full change. `frame` then words those options and the entry from the
admitted view alone, with its input manifest recorded, and the blind review answers B1 to B5. `reveal` writes every later beat, each
option's response and the payoff from numbered claims, and the second review answers for every sentence and U1 to U5.
Code checks every reference in each reply first. Each refusal is located to its slot, and up to two repair rounds
rewrite only the refused slots while every other slot keeps its text. A frame slot still refused stops the candidate
with `review_refused_twice`. A reveal slot still refused takes its template, an aside is dropped, and a slot with no
template stops the candidate the same way. Gates are decided elsewhere.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field, replace
from itertools import combinations
from typing import TypeVar

from pydantic import BaseModel

from curator.domain.budget import BudgetExhausted, Meter
from curator.domain.change_hunks import partial_texts, parses
from curator.domain.claims import build_claims, central_claim
from curator.domain.contracts import (
    Beat,
    Capacity,
    Claim,
    Composition,
    Evidence,
    Decision,
    EvidenceRef,
    Exhibit,
    Finding,
    Frozen,
    InputManifest,
    JourneyPlan,
    Observation,
    Probe,
    Option,
    Sentence,
    SlotLimits,
    Usage,
    Verdict,
    sha256_text,
    short_id,
)
from curator.domain.drafts import (
    BlindReview,
    DraftSentence,
    FrameAnswer,
    FrameOption,
    FrameReply,
    chosen_answer,
    RevealAnswer,
    RevealBeat,
    RevealReview,
    ShownLine,
    bound_slot,
    frame_problems,
    quoted_span,
    rendered_slot,
    resolve_cites,
    shown_lines,
)
from curator.domain.offers import Offer, Remark, offer
from curator.domain.outcome import Abstain
from curator.domain.plan import SKELETONS, Skeleton, SkeletonBeat
from curator.domain.gates.registry import draft_problems
from curator.domain.gates.timeline import hindsight_problems, verdict_word_problems
from curator.domain.policy import Policy
from curator.domain.plan_reading import Shown
from curator.domain.prose_check import backticked, literal_parts, numbers, states_absence
from curator.domain.templates import beat_template, end_state_template, response_template, said_by
from curator.domain.rules import rule_ids
from curator.services.rulebook import prompt
from curator.services.briefs import Brief, Located, Material, beat_labels, blind_brief, frame_brief, frame_context, reveal_brief, reveal_context, review_brief, version_name
from curator.services.ports import Model, ModelOutputInvalid, ModelRefused, ModelRequest, Partials
from curator.services.slots import Refusals, cited_slots, located_problems


STAGE_SECONDS = 240.0
FRAME_TOKENS = 12_000
BLIND_TOKENS = 6_000
REVEAL_TOKENS = 16_000
REVIEW_TOKENS = 8_000
EXPECTED_OUTPUT_SHARE = 4
CHARACTERS_PER_TOKEN = 3
BLIND_RULES = rule_ids("blind_review")
ENTRY_SLOTS = ("topic", "area", "situation", "context")
REVEAL_RULES = rule_ids("second_review")
REVEAL_FIELDS = ("tab", "title", "text", "aside")
REPAIR_ROUNDS = 2
REPAIRED_STAGES = ("frame", "reveal")
MAX_PARTIALS = 15

Answer = TypeVar("Answer", bound=BaseModel)


class Prompts(Frozen):
    frame: str
    review_blind: str
    reveal: str
    review_reveal: str


def load_prompts() -> Prompts:
    return Prompts(frame=prompt("frame"), review_blind=prompt("review_blind"), reveal=prompt("reveal"), review_reveal=prompt("review_reveal"))


@dataclass(frozen=True)
class Composer:
    model: Model
    meter: Meter
    limits: SlotLimits
    target: str
    prompts: Prompts
    policy: Policy
    capacity: Capacity
    partials: Partials


class Decided(Frozen):
    """What code decided the decision offers: its roles in the family's order, the hunks a narrower option keeps, and
    the participant's sentence a request quotes."""

    roles: tuple[str, ...]
    hunks: tuple[int, ...]
    request: Remark | None


class Stopped(RuntimeError):
    def __init__(self, abstain: Abstain) -> None:
        super().__init__(abstain.detail)
        self.abstain = abstain


@dataclass
class Session:
    """What one plan's composition has spent and recorded so far."""

    composer: Composer
    material: Material
    decided: Decided
    usages: list[Usage] = field(default_factory=list)
    manifests: list[InputManifest] = field(default_factory=list)
    attempts: int = 0

    def ask(self, stage: str, system: str, brief: Brief, tail: str, output: type[Answer], max_tokens: int) -> Answer:
        estimate = (len(system) + len(brief.content) + len(tail)) // CHARACTERS_PER_TOKEN
        try:
            self.composer.meter.reserve_model(estimate, max_tokens // EXPECTED_OUTPUT_SHARE)
        except BudgetExhausted as spent:
            raise Stopped(Abstain(reason="budget_paused", stage=stage, detail=str(spent))) from spent
        self.manifests.append(InputManifest(stage=stage, cut=self.material.cut.id, versions=brief.versions, excerpts=brief.excerpts, rulebook_sha256=sha256_text(system)))
        cached = stage in REPAIRED_STAGES
        request = ModelRequest(stage=stage, system=system, content=brief.content, tail=tail, cached=cached, block=self.block(stage, cached), max_tokens=max_tokens, seconds=STAGE_SECONDS)
        try:
            answer, usage = self.composer.model.ask(request, output)
        except ModelRefused as refused:
            raise Stopped(Abstain(reason="model_refused", stage=stage, detail=str(refused))) from refused
        self.composer.meter.charge_model(usage)
        self.usages.append(usage)
        return answer

    def block(self, stage: str, cached: bool) -> str:
        """What the request's cached prefix holds: the stage's rules alone, or with the brief of this plan's cut and
        family, which every repair round of the stage sends again."""
        if not cached:
            return stage
        return f"{stage} {self.material.cut.id} {self.material.family.key}"

    def usage(self) -> Usage:
        return Usage(
            requests=sum(usage.requests for usage in self.usages),
            bytes=sum(usage.bytes for usage in self.usages),
            input_tokens=sum(usage.input_tokens for usage in self.usages),
            output_tokens=sum(usage.output_tokens for usage in self.usages),
            seconds=round(sum(usage.seconds for usage in self.usages), 3),
            sandbox_seconds=0.0,
            cost_usd=round(sum(usage.cost_usd for usage in self.usages), 6),
            cache_read_tokens=sum(usage.cache_read_tokens for usage in self.usages),
            cache_write_tokens=sum(usage.cache_write_tokens for usage in self.usages),
        )


class Framed(Frozen):
    answer: FrameAnswer
    entry: dict[str, tuple[Sentence, ...]]
    options: tuple[Option, ...]
    findings: tuple[Finding, ...]


class Revealed(Frozen):
    prose: dict[str, dict[str, tuple[Sentence, ...]]]
    quotes: dict[str, EvidenceRef]
    cites: dict[str, tuple[EvidenceRef, ...]]
    responses: dict[str, tuple[Sentence, ...]]
    payoff: tuple[Sentence, ...]
    findings: tuple[Finding, ...]
    templated: tuple[str, ...]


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


def review_findings(answers: tuple[tuple[str, Verdict, tuple[str, ...], str], ...], rules: tuple[str, ...]) -> tuple[Finding, ...]:
    """Findings for every rule, an unanswered rule recorded as `unsure`."""
    given = {rule: Finding(rule=rule, verdict=verdict, cites=cites, note=note) for rule, verdict, cites, note in answers}
    return tuple(given.get(rule, Finding(rule=rule, verdict="unsure", cites=(), note="the review gave no answer")) for rule in rules)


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


def answer_texts(answer: FrameAnswer, skeleton: Skeleton) -> dict[str, str]:
    texts = {"topic": answer.topic, "area": answer.area, "situation": answer.situation, "context": answer.context}
    for role in skeleton.roles:
        option = next((option for option in answer.options if option.role == role), None)
        if option is not None:
            texts[f"{role}.label"] = option.label
            texts[f"{role}.detail"] = option.detail
    return texts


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


@dataclass(frozen=True)
class FrameRound:
    """One frame round: the answer, what refuses it, and the blind review's findings."""

    answer: FrameAnswer | None
    refusals: Refusals
    findings: tuple[Finding, ...] = ()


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


class Written(Frozen):
    prose: dict[str, dict[str, tuple[Sentence, ...]]]
    quotes: dict[str, EvidenceRef]
    cites: dict[str, tuple[EvidenceRef, ...]]
    responses: dict[str, tuple[Sentence, ...]]
    payoff: tuple[Sentence, ...]
    located: tuple[Located, ...]


def located(entries: list[Located], where: str, drafts: tuple[DraftSentence, ...], sentences: tuple[Sentence, ...]) -> None:
    for draft, sentence in zip(drafts, sentences, strict=False):
        entries.append(Located(label=f"S{len(entries) + 1}", where=where, rendered=sentence.rendered, claims=draft.claims))


def beat_prose(material: Material, beat: SkeletonBeat, written: RevealBeat, claims: tuple[Claim, ...], composer: Composer, label: str, entries: list[Located]) -> tuple[dict[str, tuple[Sentence, ...]], list[str]]:
    context = reveal_context(material)
    prose: dict[str, tuple[Sentence, ...]] = {}
    problems: list[str] = []
    for slot, drafts, required in (("tab", written.tab, True), ("title", written.title, True), ("text", written.text, True), ("aside", written.aside, False)):
        sentences, found = bound_slot(drafts, slot, claims, context, composer.limits, f"beat {label}", required)
        problems += found
        if sentences:
            prose[slot] = sentences
            located(entries, f"{label} {slot}", drafts, sentences)
    return prose, problems


def code_quote(material: Material, beat: SkeletonBeat, claims: tuple[Claim, ...], limits: SlotLimits) -> int | None:
    """The claim a code-written beat quotes: the first sentence of its source that names no one and fits the quote
    limit, a sentence naming the change's pull request first when the source has one."""
    assert beat.quote_source is not None, "a told beat quotes a source"
    pull = material.episode.version(material.cut.subject)
    marker = None
    if pull is not None and pull.kind == "pull":
        marker = f"#{pull.native_id}"
    candidates = [
        number for number, claim in enumerate(claims, start=1)
        if claim.kind == "attributed_position" and claim.refs[0].version_id == beat.quote_source and "@" not in said_by(claim)
    ]
    preferred = [number for number in candidates if marker is not None and marker in claims[number - 1].text]
    for number in (*preferred, *candidates):
        quote, problems = quoted_span(number, number, beat.quote_source, claims, material.texts, material.episode, limits, "a code-written beat")
        if quote is not None and not problems:
            return number
    return None


def code_beat(material: Material, skeleton: Skeleton, beat: SkeletonBeat, claims: tuple[Claim, ...], limits: SlotLimits) -> RevealBeat:
    """A beat that tells only a merge or a release, written by code from its event: its tab, title and text from the
    event's templates, the quote code chooses, and no aside or cite."""
    label = beat_labels(skeleton)[beat.id]
    event = None
    if beat.event is not None:
        event = material.episode.event(beat.event)
    quoted = code_quote(material, beat, claims, limits)
    if event is None or quoted is None:
        raise Stopped(Abstain(reason="source_gap", stage="reveal", detail=f"code cannot write beat {label}: its event or a quotable sentence of its source is missing"))
    slots = {field: beat_template(material.episode, event, claims, field, quoted) for field in ("tab", "title", "text")}
    tab, title, text = slots["tab"], slots["title"], slots["text"]
    if tab is None or title is None or text is None:
        raise Stopped(Abstain(reason="source_gap", stage="reveal", detail=f"code cannot write beat {label}: its event has no template"))
    return RevealBeat(beat=label, tab=tab, title=title, text=text, aside=(), quote_first=quoted, quote_last=quoted, cites=())


def with_code_beats(material: Material, skeleton: Skeleton, claims: tuple[Claim, ...], answer: RevealAnswer, limits: SlotLimits) -> RevealAnswer:
    """The answer with every beat code writes in its place, whatever the model returned for it."""
    labels = beat_labels(skeleton)
    written = {beat.beat: beat for beat in answer.beats}
    beats = []
    for beat in skeleton.told():
        if beat.by_code:
            beats.append(code_beat(material, skeleton, beat, claims, limits))
        elif labels[beat.id] in written:
            beats.append(written[labels[beat.id]])
    return answer.model_copy(update={"beats": tuple(beats)})


def written_beats(material: Material, skeleton: Skeleton, answer: RevealAnswer, claims: tuple[Claim, ...], composer: Composer, entries: list[Located]) -> tuple[Written, list[str]]:
    labels = beat_labels(skeleton)
    by_label = {beat.beat: beat for beat in answer.beats}
    shown = shown_lines(material.excerpts)
    prose: dict[str, dict[str, tuple[Sentence, ...]]] = {}
    quotes: dict[str, EvidenceRef] = {}
    cites: dict[str, tuple[EvidenceRef, ...]] = {}
    problems: list[str] = []
    if sorted(by_label) != sorted(labels.values()):
        problems.append(f"the beats written are {sorted(by_label)}, and the beats to write are {sorted(labels.values())}")
    for beat in skeleton.told():
        label = labels[beat.id]
        written = by_label.get(label)
        if written is None:
            continue
        reviewed = entries
        if beat.by_code:
            reviewed = []
        prose[beat.id], found = beat_prose(material, beat, written, claims, composer, label, reviewed)
        problems += found
        assert beat.quote_source is not None
        quote, quote_problems = quoted_span(written.quote_first, written.quote_last, beat.quote_source, claims, material.texts, material.episode, composer.limits, f"beat {label}")
        problems += quote_problems
        if quote is not None:
            quotes[beat.id] = quote
        cites[beat.id], cite_problems = resolve_cites(written.cites, shown, f"beat {label}")
        problems += cite_problems
        if beat.cites_executed and not written.cites:
            problems.append(f"beat {label} must cite a line a discriminating probe executed, and cites none")
    responses, response_problems = written_responses(material, answer, claims, composer, entries, skeleton.roles)
    payoff, payoff_problems = bound_slot(answer.payoff, "payoff", claims, reveal_context(material), composer.limits, "the payoff", True)
    located(entries, "payoff", answer.payoff, payoff)
    result = Written(prose=prose, quotes=quotes, cites=cites, responses=responses, payoff=payoff, located=tuple(entries))
    return result, problems + response_problems + payoff_problems


def written_responses(material: Material, answer: RevealAnswer, claims: tuple[Claim, ...], composer: Composer, entries: list[Located], roles: tuple[str, ...]) -> tuple[dict[str, tuple[Sentence, ...]], list[str]]:
    """One response for each option the frame offered, and none for a role it left out."""
    wanted = list(roles)
    given = {response.role: response for response in answer.responses}
    problems: list[str] = []
    if sorted(given) != sorted(wanted):
        problems.append(f"the responses take the roles {sorted(given)}, and the options offered are exactly {wanted}")
    responses: dict[str, tuple[Sentence, ...]] = {}
    for role in wanted:
        response = given.get(role)
        if response is None:
            continue
        sentences, found = bound_slot(response.sentences, "response", claims, reveal_context(material), composer.limits, f"the {role} response", True)
        problems += found
        responses[role] = sentences
        located(entries, f"{role} response", response.sentences, sentences)
    return responses, problems


def quote_texts(material: Material, skeleton: Skeleton, quotes: dict[str, EvidenceRef]) -> dict[str, str]:
    labels = beat_labels(skeleton)
    written = {beat.id for beat in skeleton.written()}
    found = {}
    for beat_id, ref in quotes.items():
        if beat_id not in written:
            continue
        version = material.episode.version(ref.version_id)
        assert version is not None and version.text_sha256 is not None
        found[f"{labels[beat_id]} quotes {version_name(material, ref.version_id)}"] = material.texts[version.text_sha256][ref.start:ref.end]
    return found


def reveal_slots(skeleton: Skeleton, roles: tuple[str, ...]) -> tuple[str, ...]:
    labels = beat_labels(skeleton)
    beats = tuple(f"{labels[beat.id]}.{field}" for beat in skeleton.written() for field in (*REVEAL_FIELDS, "quote"))
    return (*beats, *(f"{role}.response" for role in roles), "payoff")


def reveal_wheres(material: Material, skeleton: Skeleton) -> dict[str, str]:
    """How each reveal check and gate names a slot, mapped to the slot. A slot written before the decision maps to
    `frame`, which reveal cannot repair."""
    labels = beat_labels(skeleton)
    wheres: dict[str, str] = {"the payoff": "payoff", "payoff": "payoff"}
    for beat in skeleton.told():
        label = labels[beat.id]
        wheres[f"beat {label}"] = f"{label}.quote"
        wheres[beat.id] = f"{label}.quote"
        for field in REVEAL_FIELDS:
            wheres[f"beat {label} {field}"] = f"{label}.{field}"
            wheres[f"beat {label} has no {field}"] = f"{label}.{field}"
            wheres[f"{beat.id}.{field}"] = f"{label}.{field}"
    for role in skeleton.roles:
        wheres[f"the {role} response"] = f"{role}.response"
        wheres[f".{role}.response"] = f"{role}.response"
        wheres[f".{role}.label"] = "frame"
        wheres[f".{role}.detail"] = "frame"
    for slot in ENTRY_SLOTS:
        wheres[f":entry.{slot}"] = "frame"
    return wheres


def entry_slot(entry: Located) -> str:
    """The slot a reviewed sentence sits in, from its place: `R1 text`, `accept response` or `payoff`."""
    if entry.where == "payoff":
        return "payoff"
    owner, field = entry.where.rsplit(" ", 1)
    return f"{owner}.{field}"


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


def gate_problems_in_draft(material: Material, skeleton: Skeleton, claims: tuple[Claim, ...], central: int, framed: Framed, written: Written, composer: Composer) -> list[str]:
    """The prose gates on the draft plan, by the rules validation applies, before the second review is paid for."""
    draft = Revealed(prose=written.prose, quotes=written.quotes, cites=written.cites, responses=written.responses, payoff=written.payoff, findings=(), templated=())
    plan = assembled(material, skeleton, framed, draft, claims[central - 1].id, composer.target)
    evidence = Evidence(episode=material.episode, excerpts=material.excerpts.excerpts, excerpt_observations=(), claims=claims, texts=material.texts)
    return draft_problems(plan, evidence, material.family, composer.policy, composer.capacity, composer.limits)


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


@dataclass(frozen=True)
class RevealRound:
    """One reveal round: the answer, what refuses it, and what it wrote."""

    answer: RevealAnswer | None
    refusals: Refusals
    written: Written | None = None
    findings: tuple[Finding, ...] = ()
    rule_slots: dict[str, frozenset[str]] = field(default_factory=dict)
    reviewed: Written | None = None

    def carrying(self, prior: RevealRound) -> RevealRound:
        """This round, with the last review a round reached when this one reached none."""
        if self.reviewed is not None:
            return self
        return replace(self, findings=prior.findings, rule_slots=prior.rule_slots, reviewed=prior.reviewed)


def drafted_reveal(session: Session, brief: Brief, tail: str) -> RevealAnswer | str:
    session.attempts += 1
    try:
        return session.ask("reveal", session.composer.prompts.reveal, brief, tail, RevealAnswer, REVEAL_TOKENS)
    except ModelOutputInvalid as invalid:
        return str(invalid)


def judged_reveal(session: Session, skeleton: Skeleton, claims: tuple[Claim, ...], central: int, framed: Framed, answer: RevealAnswer) -> RevealRound:
    """Code checks and the prose gates, then the second review once they hold. P8 reads every finding, so every refusal
    is repaired."""
    material, composer = session.material, session.composer
    wheres = reveal_wheres(material, skeleton)
    written, problems = written_beats(material, skeleton, answer, claims, composer, [])
    if not problems:
        problems = gate_problems_in_draft(material, skeleton, claims, central, framed, written, composer)
    code = located_problems(problems, wheres)
    if not code.empty():
        return RevealRound(answer=answer, refusals=code, written=written)
    review = review_brief(material, written.located, quote_texts(material, skeleton, written.quotes), framed.answer, claims, central)
    try:
        verdicts = session.ask("review_reveal", composer.prompts.review_reveal, review, "", RevealReview, REVIEW_TOKENS)
    except ModelOutputInvalid as invalid:
        return RevealRound(answer=answer, refusals=Refusals(unlocated=[f"the second review could not be read: {invalid}"]), written=written)
    findings, refusals, rule_slots = review_refusals(verdicts, written)
    return RevealRound(answer=answer, refusals=refusals, written=written, findings=findings, rule_slots=rule_slots, reviewed=written)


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


def templated_reveal(session: Session, skeleton: Skeleton, claims: tuple[Claim, ...], central: int, framed: Framed, current: RevealRound) -> Revealed:
    """The last round's answer with its refused slots templated. A template is sent to no review, and the prose gates
    hold for it by construction. A check the last round did not reach may still refuse a slot the model wrote, so
    that slot takes its template too, until the draft holds or a refused slot has none."""
    material, composer = session.material, session.composer
    if current.answer is None:
        raise Stopped(Abstain(reason="review_refused_twice", stage="reveal", detail="; ".join(current.refusals.reasons())))
    answer, refusals = current.answer, current.refusals
    templated: set[str] = set()
    every = frozenset(reveal_slots(skeleton, skeleton.roles))
    for _ in range(len(every)):
        found = with_fallbacks(material, skeleton, claims, answer, refusals, composer.limits)
        if isinstance(found, Abstain):
            raise Stopped(found)
        answer, slots = found
        templated |= set(slots)
        written, problems = written_beats(material, skeleton, answer, claims, composer, [])
        if not problems:
            problems = gate_problems_in_draft(material, skeleton, claims, central, framed, written, composer)
        if not problems:
            unreviewed = unreviewed_slots(current, written, frozenset(templated))
            if not unreviewed:
                return revealed_from(written, templated_findings(current, written, frozenset(templated)), tuple(sorted(templated)))
            refusals = Refusals(located={slot: ["changed after the last review"] for slot in unreviewed})
            continue
        refusals = located_problems(problems, reveal_wheres(material, skeleton))
        if refusals.unlocated or set(refusals.located) <= templated:
            break
    raise Stopped(Abstain(reason="review_refused_twice", stage="reveal", detail=f"a template did not hold: {'; '.join(refusals.reasons())}"))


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


def with_end_state(material: Material, skeleton: Skeleton, claims: tuple[Claim, ...], answer: RevealAnswer) -> RevealAnswer:
    """The answer with the last beat's aside set to the chain's end state when the chain held, written by code from
    the observation at the newest change to the function."""
    sentence = end_state_template(material.episode, claims)
    told = skeleton.told()
    if sentence is None or not told:
        return answer
    last = beat_labels(skeleton)[told[-1].id]
    beats = tuple(beat.model_copy(update={"aside": sentence}) if beat.beat == last else beat for beat in answer.beats)
    return answer.model_copy(update={"beats": beats})


def reveal(session: Session, skeleton: Skeleton, claims: tuple[Claim, ...], central: int, framed: Framed) -> Revealed:
    """A draft, then up to two repair rounds that rewrite only the refused slots, and a third when only lengths are
    refused, then a template for each slot still refused. A slot with no template stops the journey."""
    material, composer = session.material, session.composer
    brief = reveal_brief(material, skeleton, claims, framed.answer, composer.limits)
    every = frozenset(reveal_slots(skeleton, skeleton.roles))
    current = RevealRound(answer=None, refusals=Refusals())
    for attempt in range(REPAIR_ROUNDS + 2):
        if attempt == REPAIR_ROUNDS + 1 and not current.refusals.only_length():
            break
        previous = current.answer
        tail = ""
        changed = every
        if previous is not None:
            changed = current.refusals.slots(every)
            if "frame" in changed:
                raise Stopped(Abstain(reason="review_refused_twice", stage="reveal", detail="; ".join(current.refusals.reasons())))
            tail = repair_tail(previous.model_dump_json(), current.refusals, changed)
        drafted = drafted_reveal(session, brief, tail)
        if isinstance(drafted, str):
            current = RevealRound(answer=previous, refusals=Refusals(unlocated=[drafted])).carrying(current)
            continue
        answer = drafted
        if previous is not None:
            answer = merged_reveal(previous, drafted, changed)
        answer = with_end_state(material, skeleton, claims, with_code_beats(material, skeleton, claims, answer, composer.limits))
        current = judged_reveal(session, skeleton, claims, central, framed, answer).carrying(current)
        if current.refusals.empty() and current.written is not None:
            return revealed_from(current.written, current.findings, ())
    return templated_reveal(session, skeleton, claims, central, framed, current)


def quote_exhibit(material: Material, beat_id: str, ref: EvidenceRef) -> Exhibit:
    version = material.episode.version(ref.version_id)
    assert version is not None
    return Exhibit(id=short_id("exhibit", ref.sha256, beat_id), kind="quote", ref=ref.sha256, disclose="after_decision", available_by=version.available_by)


def plan_beats(skeleton: Skeleton, framed: Framed, revealed: Revealed, quote_ids: dict[str, str]) -> tuple[Beat, ...]:
    beats = []
    for beat in skeleton.beats:
        match beat.phase:
            case "entry":
                beats.append(Beat(id=beat.id, phase=beat.phase, exhibits=beat.exhibits, prose=framed.entry, event=None, cites=(), decision=None))
            case "explore":
                beats.append(Beat(id=beat.id, phase=beat.phase, exhibits=beat.exhibits, prose={}, event=None, cites=(), decision=None))
            case "decide":
                beats.append(Beat(id=beat.id, phase=beat.phase, exhibits=(), prose={}, event=None, cites=(), decision=skeleton.decision))
            case "reveal" | "after":
                beats.append(Beat(
                    id=beat.id,
                    phase=beat.phase,
                    exhibits=(*beat.exhibits, quote_ids[beat.id]),
                    prose=revealed.prose[beat.id],
                    event=beat.event,
                    cites=revealed.cites[beat.id],
                    decision=None,
                ))
    return tuple(beats)


def assembled(material: Material, skeleton: Skeleton, framed: Framed, revealed: Revealed, central: str, target: str) -> JourneyPlan:
    quote_exhibits = {beat_id: quote_exhibit(material, beat_id, ref) for beat_id, ref in revealed.quotes.items()}
    options = tuple(option.model_copy(update={"response": revealed.responses[option.role]}) for option in framed.options)
    return JourneyPlan(
        id=short_id("plan", material.family.key, material.cut.id),
        family=material.family.key,
        episode=material.episode.id,
        cuts=(material.cut.id,),
        exhibits=(*skeleton.exhibits, *quote_exhibits.values()),
        quotes=(*skeleton.entry_quotes, *revealed.quotes.values()),
        templated=revealed.templated,
        beats=plan_beats(skeleton, framed, revealed, {beat_id: exhibit.id for beat_id, exhibit in quote_exhibits.items()}),
        decisions=(Decision(id=skeleton.decision, cut=material.cut.id, question=None, options=options),),
        central_claim=central,
        payoff=revealed.payoff,
        target=target,
    )


def material_claims(material: Material, skeleton: Skeleton) -> tuple[Claim, ...]:
    """The claims a plan for this material binds, built the same way every time, so the evidence can be rebuilt. The
    remark a request quotes is a quoted source, so its response can bind the participant's words."""
    sources = skeleton.quote_sources()
    request = offer(material.family, material.episode, material.cut, material.texts, material.anchors).request
    if request is not None:
        sources = (*sources, request.version)
    return build_claims(material.episode, material.cut, sources, material.texts, material.tests)


def partial_label(texts: dict[str, str]) -> str:
    return f"partial:{sha256_text(json.dumps(texts, sort_keys=True))[:16]}"


def same_result(found: Observation, wanted: Observation) -> bool:
    return (found.outcome, found.value, found.exception) == (wanted.outcome, wanted.value, wanted.exception)


class EntryPoint(Frozen):
    """A discriminating probe that reaches the code through something that stood before the change, with what it gave
    before the change and with the whole change."""

    probe: Probe
    before: Observation
    after: Observation


def entry_points(material: Material) -> tuple[EntryPoint, ...]:
    """The discriminating probes observed both before the change, where their target was present, and at its head. A
    probe whose target the change itself introduced calls a helper no caller reached, so it judges no partial version."""
    code = material.cut.code
    if code is None:
        return ()
    found = []
    for probe in material.episode.probes:
        if probe.id not in material.episode.discriminating:
            continue
        before = next((item for item in material.episode.observations if item.probe_id == probe.id and item.revision == code.base), None)
        after = next((item for item in material.episode.observations if item.probe_id == probe.id and item.revision == code.reviewed), None)
        if before is not None and after is not None and before.outcome != "absent":
            found.append(EntryPoint(probe=probe, before=before, after=after))
    return tuple(found)


def distinct(points: tuple[EntryPoint, ...], found: tuple[Observation, ...]) -> bool:
    """Whether a partial version gives the whole change's result where that differs from the code before it on some
    input, and differs from the whole change on another, so it is neither alternative under another name."""
    given = {observation.probe_id: observation for observation in found}
    fixes = any(point.probe.id in given and same_result(given[point.probe.id], point.after) and not same_result(point.after, point.before) for point in points)
    leaves = any(point.probe.id in given and not same_result(given[point.probe.id], point.after) for point in points)
    return fixes and leaves


def kept_hunks(material: Material, composer: Composer) -> tuple[int, ...]:
    """The smallest proper subset of the change's hunks, first in number order, whose partial version parses and is
    distinct through the change's entry points. None is tried past `MAX_PARTIALS` partial versions, a change with no
    entry point keeps nothing, and none found keeps nothing."""
    code = material.cut.code
    points = entry_points(material)
    if code is None or not points:
        return ()
    probes = tuple(point.probe for point in points)
    numbers = [hunk.number for hunk in material.hunks]
    tried = 0
    for size in range(1, len(numbers)):
        for kept in combinations(numbers, size):
            texts = partial_texts(material.bases, material.hunks, kept)
            if not all(parses(path, text) for path, text in texts.items()):
                continue
            if tried == MAX_PARTIALS:
                return ()
            tried += 1
            if distinct(points, composer.partials.observe(probes, code.base, texts, partial_label(texts))):
                return kept
    return ()


def decide(material: Material, composer: Composer, offered: Offer) -> Decided:
    """The roles the decision offers, in the family's order: each required role, a narrower option when a participant
    proposed one and code finds hunks for it, and a request when a participant's demand is still open."""
    hunks: tuple[int, ...] = ()
    if offered.proposal is not None:
        hunks = kept_hunks(material, composer)
    wanted = set(offered.required)
    if hunks:
        wanted.add("accept_narrower")
    if offered.request is not None:
        wanted.add("request")
    roles = tuple(role.key for role in material.family.option_roles if role.key in wanted)
    return Decided(roles=roles, hunks=hunks, request=offered.request)


def narrowed(material: Material, composer: Composer, hunks: tuple[int, ...]) -> tuple[Material, tuple[Observation, ...]]:
    """The material with the narrower option's partial version run on the discriminating probes, when there is one."""
    code = material.cut.code
    if not hunks or code is None:
        return material, ()
    texts = partial_texts(material.bases, material.hunks, hunks)
    label = partial_label(texts)
    probes = tuple(probe for probe in material.episode.probes if probe.id in material.episode.discriminating)
    found = composer.partials.observe(probes, code.base, texts, label)
    episode = material.episode.model_copy(update={"observations": (*material.episode.observations, *found), "narrower": label})
    return material.model_copy(update={"episode": episode}), found


def plan(material: Material, composer: Composer) -> Composition | Abstain:
    """The journey for one cut, or the reason it stopped. Code decides which options the decision offers, the frame
    words them, and the reveal writes a response for each."""
    rule = SKELETONS.get(material.family.skeleton)
    assert rule is not None, f"no skeleton is named {material.family.skeleton}"
    skeleton = rule(material.episode, material.cut, material.family, material.excerpts, material.texts)
    if isinstance(skeleton, Abstain):
        return skeleton
    claims = material_claims(material, skeleton)
    central = central_claim(material.episode, material.cut, claims)
    if central is None:
        return Abstain(reason="no_discriminating_probe", stage="plan", detail="no observation at the reviewed revision can be the central claim")
    try:
        decided = decide(material, composer, offer(material.family, material.episode, material.cut, material.texts, material.anchors))
        built, observations = narrowed(material, composer, decided.hunks)
    except BudgetExhausted as spent:
        return Abstain(reason="budget_paused", stage="plan", detail=str(spent))
    skeleton = skeleton.model_copy(update={"roles": decided.roles})
    session = Session(composer=composer, material=built, decided=decided)
    try:
        framed = frame(session, skeleton)
        claims = material_claims(built, skeleton)
        number = next(index for index, claim in enumerate(claims, start=1) if claim.id == central)
        revealed = reveal(session, skeleton, claims, number, framed)
    except Stopped as stopped:
        return stopped.abstain
    return Composition(
        plan=assembled(built, skeleton, framed, revealed, central, composer.target),
        findings=(*framed.findings, *revealed.findings),
        manifests=tuple(session.manifests),
        usage=session.usage(),
        attempts=session.attempts,
        narrower=built.episode.narrower,
        narrowed=observations,
    )
