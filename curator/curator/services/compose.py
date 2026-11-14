"""`plan`: the journey for one cut, composed in order (section 9).

The family's skeleton lays out the beats by code. `frame` then writes the entry and the options from the admitted view
alone, with its input manifest recorded, and the blind review answers B1 to B4. `reveal` writes every later beat, each
option's response and the payoff from numbered claims, and the second review answers for every sentence and U1 to U4.
Code checks every reference in each reply first. A draft refused by those checks or by a review `no` goes back once
with the reasons, and a second refusal stops the candidate with `review_refused_twice`. Gates are decided elsewhere.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from importlib.resources import files
from typing import TypeVar

from pydantic import BaseModel

from curator.domain.budget import BudgetExhausted, Meter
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
from curator.domain.outcome import Abstain
from curator.domain.plan import SKELETONS, Skeleton, SkeletonBeat
from curator.domain.gates import draft_problems, hindsight_problems, verdict_word_problems
from curator.domain.policy import Policy
from curator.domain.plan_reading import Shown
from curator.domain.prose_check import states_absence
from curator.services.briefs import Brief, Located, Material, beat_labels, blind_brief, frame_brief, frame_context, reveal_brief, reveal_context, review_brief, version_name
from curator.services.ports import Model, ModelOutputInvalid, ModelRefused, ModelRequest


STAGE_SECONDS = 240.0
FRAME_TOKENS = 12_000
BLIND_TOKENS = 6_000
REVEAL_TOKENS = 16_000
REVIEW_TOKENS = 8_000
EXPECTED_OUTPUT_SHARE = 4
CHARACTERS_PER_TOKEN = 3
BLIND_RULES = ("B1", "B2", "B3", "B4")
REVEAL_RULES = ("U1", "U2", "U3", "U4")

Answer = TypeVar("Answer", bound=BaseModel)


class Prompts(Frozen):
    frame: str
    review_blind: str
    reveal: str
    review_reveal: str


def load_prompts() -> Prompts:
    folder = files("curator").joinpath("prompts")
    return Prompts(
        frame=folder.joinpath("frame.md").read_text(),
        review_blind=folder.joinpath("review_blind.md").read_text(),
        reveal=folder.joinpath("reveal.md").read_text(),
        review_reveal=folder.joinpath("review_reveal.md").read_text(),
    )


@dataclass(frozen=True)
class Composer:
    model: Model
    meter: Meter
    limits: SlotLimits
    target: str
    prompts: Prompts
    policy: Policy
    capacity: Capacity


class Stopped(RuntimeError):
    def __init__(self, abstain: Abstain) -> None:
        super().__init__(abstain.detail)
        self.abstain = abstain


@dataclass
class Session:
    """What one plan's composition has spent and recorded so far."""

    composer: Composer
    material: Material
    usages: list[Usage] = field(default_factory=list)
    manifests: list[InputManifest] = field(default_factory=list)
    attempts: int = 0

    def ask(self, stage: str, system: str, brief: Brief, content: str, output: type[Answer], max_tokens: int) -> Answer:
        estimate = (len(system) + len(content)) // CHARACTERS_PER_TOKEN
        try:
            self.composer.meter.reserve_model(estimate, max_tokens // EXPECTED_OUTPUT_SHARE)
        except BudgetExhausted as spent:
            raise Stopped(Abstain(reason="budget_paused", stage=stage, detail=str(spent))) from spent
        self.manifests.append(InputManifest(stage=stage, cut=self.material.cut.id, versions=brief.versions, excerpts=brief.excerpts, rulebook_sha256=sha256_text(system)))
        request = ModelRequest(stage=stage, system=system, content=content, max_tokens=max_tokens, seconds=STAGE_SECONDS)
        try:
            answer, usage = self.composer.model.ask(request, output)
        except ModelRefused as refused:
            raise Stopped(Abstain(reason="model_refused", stage=stage, detail=str(refused))) from refused
        self.composer.meter.charge_model(usage)
        self.usages.append(usage)
        return answer

    def usage(self) -> Usage:
        return Usage(
            requests=sum(usage.requests for usage in self.usages),
            bytes=sum(usage.bytes for usage in self.usages),
            input_tokens=sum(usage.input_tokens for usage in self.usages),
            output_tokens=sum(usage.output_tokens for usage in self.usages),
            seconds=round(sum(usage.seconds for usage in self.usages), 3),
            sandbox_seconds=0.0,
            cost_usd=round(sum(usage.cost_usd for usage in self.usages), 6),
        )


def with_feedback(content: str, previous: str | None, feedback: tuple[str, ...]) -> str:
    if not feedback:
        return content
    parts = [content]
    if previous is not None:
        parts.append(f"<previous_draft>\n{previous}\n</previous_draft>")
    reasons = "\n".join(f"- {reason}" for reason in feedback)
    parts.append(f"<feedback>\nThe previous draft was refused for these reasons. Fix every one, and change nothing the reasons do not touch.\n{reasons}\n</feedback>")
    return "\n\n".join(parts)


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


def entry_prose(material: Material, answer: FrameAnswer, limits: SlotLimits) -> tuple[dict[str, tuple[Sentence, ...]], list[str]]:
    context = frame_context(material)
    title = material.cut.subject_title or ""
    prose: dict[str, tuple[Sentence, ...]] = {"title": (Sentence(template=title, rendered=title, claims=()),)}
    problems: list[str] = []
    for slot, text in (("topic", answer.topic), ("area", answer.area), ("situation", answer.situation)):
        sentence, found = rendered_slot(text, context, slot, limits, "the entry")
        problems += found
        if sentence is not None:
            prose[slot] = (sentence,)
    return prose, problems


def framed_options(material: Material, answer: FrameAnswer, shown: dict[tuple[str, str, int], ShownLine], limits: SlotLimits) -> tuple[tuple[Option, ...], list[str]]:
    context = frame_context(material)
    options: list[Option] = []
    problems: list[str] = []
    for option in answer.options:
        label, label_problems = rendered_slot(option.label, context, "label", limits, f"the {option.role} option")
        detail, detail_problems = rendered_slot(option.detail, context, "detail", limits, f"the {option.role} option")
        cites, _ = resolve_cites(option.cites, shown, f"the {option.role} option")
        problems += label_problems + detail_problems
        if label is not None and detail is not None:
            options.append(Option(role=option.role, label=label.rendered, detail=detail.rendered, cites=cites, grounding=option.grounding, response=()))
    return tuple(options), problems


def review_findings(answers: tuple[tuple[str, Verdict, tuple[str, ...], str], ...], rules: tuple[str, ...]) -> tuple[tuple[Finding, ...], list[str]]:
    """Findings for every rule, an unanswered rule recorded as `unsure`, and the reasons of every `no`."""
    given = {rule: Finding(rule=rule, verdict=verdict, cites=cites, note=note) for rule, verdict, cites, note in answers}
    findings = tuple(given.get(rule, Finding(rule=rule, verdict="unsure", cites=(), note="the review gave no answer")) for rule in rules)
    refusals = [f"review {finding.rule}: {finding.note}" for finding in findings if finding.verdict == "no"]
    return findings, refusals


def frame_once(session: Session, skeleton: Skeleton, content: str) -> Framed | tuple[list[str], str | None]:
    material, composer = session.material, session.composer
    brief = frame_brief(material, composer.limits)
    try:
        reply = session.ask("frame", composer.prompts.frame, brief, content, FrameReply, FRAME_TOKENS)
    except ModelOutputInvalid as invalid:
        return [str(invalid)], None
    answer = chosen_answer(reply, frame_context(material), composer.limits)
    shown = shown_lines(material.excerpts)
    entry, entry_problems = entry_prose(material, answer, composer.limits)
    options, option_problems = framed_options(material, answer, shown, composer.limits)
    problems = frame_problems(answer, material.family, shown) + entry_problems + option_problems + hindsight_in_frame(material, answer)
    if problems:
        return problems, answer.model_dump_json()
    blind = blind_brief(material, answer)
    try:
        review = session.ask("review_blind", composer.prompts.review_blind, blind, blind.content, BlindReview, BLIND_TOKENS)
    except ModelOutputInvalid as invalid:
        return [f"the blind review could not be read: {invalid}"], answer.model_dump_json()
    findings, refusals = review_findings(tuple((entry.rule, entry.verdict, entry.cites, entry.note) for entry in review.findings), BLIND_RULES)
    if refusals:
        return refusals, answer.model_dump_json()
    ordered = tuple(option for role in skeleton.roles for option in options if option.role == role)
    return Framed(answer=answer, entry=entry, options=ordered, findings=findings)


def frame_shown(answer: FrameAnswer) -> tuple[Shown, ...]:
    shown = [
        Shown(where="the entry topic", text=answer.topic, sentence=None, cites=()),
        Shown(where="the entry area", text=answer.area, sentence=None, cites=()),
        Shown(where="the entry situation", text=answer.situation, sentence=None, cites=()),
    ]
    for option in answer.options:
        shown.append(Shown(where=f"the {option.role} label", text=option.label, sentence=None, cites=()))
        shown.append(Shown(where=f"the {option.role} detail", text=option.detail, sentence=None, cites=()))
    return tuple(shown)


def hindsight_in_frame(material: Material, answer: FrameAnswer) -> list[str]:
    """T3, T4 and P11 on the draft before the blind review is paid for, by the same rules the gates apply. Nothing
    before a decision binds a claim, so no frame text may state an absence, and reveal could not repair one."""
    evidence = Evidence(episode=material.episode, excerpts=material.excerpts.excerpts, excerpt_observations=(), claims=(), texts=material.texts)
    shown = frame_shown(answer)
    absences = [f"{item.where} states that something does not exist or was not done, which nothing before a decision may say" for item in shown if states_absence(item.text)]
    return hindsight_problems(evidence, material.cut, material.excerpts.excerpts, shown) + verdict_word_problems(material.cut.subject_title, shown, material.family.outcome_words) + absences


def frame(session: Session, skeleton: Skeleton) -> Framed:
    brief = frame_brief(session.material, session.composer.limits)
    feedback: tuple[str, ...] = ()
    previous: str | None = None
    for _ in range(2):
        session.attempts += 1
        result = frame_once(session, skeleton, with_feedback(brief.content, previous, feedback))
        if isinstance(result, Framed):
            return result
        feedback, previous = tuple(result[0]), result[1]
    raise Stopped(Abstain(reason="review_refused_twice", stage="frame", detail="; ".join(feedback)))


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
        prose[beat.id], found = beat_prose(material, beat, written, claims, composer, label, entries)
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
    responses, response_problems = written_responses(material, answer, claims, composer, entries)
    payoff, payoff_problems = bound_slot(answer.payoff, "payoff", claims, reveal_context(material), composer.limits, "the payoff", True)
    located(entries, "payoff", answer.payoff, payoff)
    result = Written(prose=prose, quotes=quotes, cites=cites, responses=responses, payoff=payoff, located=tuple(entries))
    return result, problems + response_problems + payoff_problems


def written_responses(material: Material, answer: RevealAnswer, claims: tuple[Claim, ...], composer: Composer, entries: list[Located]) -> tuple[dict[str, tuple[Sentence, ...]], list[str]]:
    wanted = [role.key for role in material.family.option_roles]
    given = {response.role: response for response in answer.responses}
    problems: list[str] = []
    if sorted(given) != sorted(wanted):
        problems.append(f"the responses take the roles {sorted(given)}, and the family offers exactly {wanted}")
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
    found = {}
    for beat_id, ref in quotes.items():
        version = material.episode.version(ref.version_id)
        assert version is not None and version.text_sha256 is not None
        found[f"{labels[beat_id]} quotes {version_name(material, ref.version_id)}"] = material.texts[version.text_sha256][ref.start:ref.end]
    return found


def sentence_findings(review: RevealReview, written: Written) -> tuple[tuple[Finding, ...], list[str]]:
    given = {verdict.sentence.strip(): verdict for verdict in review.sentences}
    findings = []
    refusals = []
    for entry in written.located:
        verdict = given.get(entry.label) or given.get(entry.rendered.strip())
        if verdict is None:
            findings.append(Finding(rule=f"sentence:{entry.label}", verdict="unsure", cites=(), note="the review gave no verdict"))
            continue
        findings.append(Finding(rule=f"sentence:{entry.label}", verdict=verdict.verdict, cites=tuple(str(number) for number in verdict.claims), note=verdict.note))
        if verdict.verdict == "no":
            refusals.append(f"sentence {entry.label} ({entry.where}, \"{entry.rendered}\"): {verdict.note}")
    return tuple(findings), refusals


def reveal_once(session: Session, skeleton: Skeleton, claims: tuple[Claim, ...], central: int, framed: Framed, content: str) -> Revealed | tuple[list[str], str | None]:
    material, composer = session.material, session.composer
    brief = reveal_brief(material, skeleton, claims, framed.answer, composer.limits)
    try:
        answer = session.ask("reveal", composer.prompts.reveal, brief, content, RevealAnswer, REVEAL_TOKENS)
    except ModelOutputInvalid as invalid:
        return [str(invalid)], None
    written, problems = written_beats(material, skeleton, answer, claims, composer, [])
    if not problems:
        problems = gate_problems_in_draft(material, skeleton, claims, central, framed, written, composer)
    if problems:
        return problems, answer.model_dump_json()
    review = review_brief(material, written.located, quote_texts(material, skeleton, written.quotes), framed.answer, claims, central)
    try:
        verdicts = session.ask("review_reveal", composer.prompts.review_reveal, review, review.content, RevealReview, REVIEW_TOKENS)
    except ModelOutputInvalid as invalid:
        return [f"the second review could not be read: {invalid}"], answer.model_dump_json()
    per_sentence, sentence_refusals = sentence_findings(verdicts, written)
    rules, rule_refusals = review_findings(tuple((entry.rule, entry.verdict, entry.cites, entry.note) for entry in verdicts.findings), REVEAL_RULES)
    if sentence_refusals or rule_refusals:
        return sentence_refusals + rule_refusals, answer.model_dump_json()
    return Revealed(prose=written.prose, quotes=written.quotes, cites=written.cites, responses=written.responses, payoff=written.payoff, findings=(*per_sentence, *rules))


def gate_problems_in_draft(material: Material, skeleton: Skeleton, claims: tuple[Claim, ...], central: int, framed: Framed, written: Written, composer: Composer) -> list[str]:
    """The prose gates on the draft plan, by the rules validation applies, before the second review is paid for."""
    draft = Revealed(prose=written.prose, quotes=written.quotes, cites=written.cites, responses=written.responses, payoff=written.payoff, findings=())
    plan = assembled(material, skeleton, framed, draft, claims[central - 1].id, composer.target)
    evidence = Evidence(episode=material.episode, excerpts=material.excerpts.excerpts, excerpt_observations=(), claims=claims, texts=material.texts)
    return draft_problems(plan, evidence, material.family, composer.policy, composer.capacity, composer.limits)


def reveal(session: Session, skeleton: Skeleton, claims: tuple[Claim, ...], central: int, framed: Framed) -> Revealed:
    brief = reveal_brief(session.material, skeleton, claims, framed.answer, session.composer.limits)
    feedback: tuple[str, ...] = ()
    previous: str | None = None
    for _ in range(2):
        session.attempts += 1
        result = reveal_once(session, skeleton, claims, central, framed, with_feedback(brief.content, previous, feedback))
        if isinstance(result, Revealed):
            return result
        feedback, previous = tuple(result[0]), result[1]
    raise Stopped(Abstain(reason="review_refused_twice", stage="reveal", detail="; ".join(feedback)))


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
        beats=plan_beats(skeleton, framed, revealed, {beat_id: exhibit.id for beat_id, exhibit in quote_exhibits.items()}),
        decisions=(Decision(id=skeleton.decision, cut=material.cut.id, question=None, options=options),),
        central_claim=central,
        payoff=revealed.payoff,
        target=target,
    )


def material_claims(material: Material, skeleton: Skeleton) -> tuple[Claim, ...]:
    """The claims a plan for this material binds, built the same way every time, so the evidence can be rebuilt."""
    return build_claims(material.episode, material.cut, skeleton.quote_sources(), material.texts, material.tests)


def plan(material: Material, composer: Composer) -> Composition | Abstain:
    """The journey for one cut, or the reason it stopped."""
    rule = SKELETONS.get(material.family.skeleton)
    assert rule is not None, f"no skeleton is named {material.family.skeleton}"
    skeleton = rule(material.episode, material.cut, material.family, material.excerpts, material.texts)
    if isinstance(skeleton, Abstain):
        return skeleton
    claims = material_claims(material, skeleton)
    central = central_claim(material.episode, material.cut, claims)
    if central is None:
        return Abstain(reason="no_discriminating_probe", stage="plan", detail="no observation at the reviewed revision can be the central claim")
    session = Session(composer=composer, material=material)
    try:
        framed = frame(session, skeleton)
        number = next(index for index, claim in enumerate(claims, start=1) if claim.id == central)
        revealed = reveal(session, skeleton, claims, number, framed)
    except Stopped as stopped:
        return stopped.abstain
    return Composition(
        plan=assembled(material, skeleton, framed, revealed, central, composer.target),
        findings=(*framed.findings, *revealed.findings),
        manifests=tuple(session.manifests),
        usage=session.usage(),
        attempts=session.attempts,
    )
