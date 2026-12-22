"""`reveal`: every later beat, each option's response and the payoff, written from numbered claims and judged by code and
the second review. Code beats and the end state are written by code, and the last round's refused slots take their
templates.
"""

from __future__ import annotations

import re

from curator.domain.claims import names_someone, says_nothing
from curator.domain.contracts import (
    Claim,
    Episode,
    Evidence,
    EvidenceRef,
    Sentence,
    SlotLimits,
)
from curator.domain.drafts import (
    DraftSentence,
    RevealAnswer,
    RevealBeat,
    RevealReview,
    bound_slot,
    quoted_span,
    resolve_cites,
    shown_lines,
)
from curator.domain.evidence_text import item_around
from curator.domain.gates.registry import draft_problems
from curator.domain.outcome import Abstain
from curator.domain.plan import Skeleton, SkeletonBeat, related
from curator.domain.templates import beat_template, end_state_template, said_by
from curator.services.briefs import (
    Brief,
    Located,
    Material,
    beat_labels,
    reveal_brief,
    reveal_context,
    review_brief,
    version_name,
)
from curator.services.compose.assembly import assembled
from curator.services.compose.repair import (
    merged_reveal,
    repair_tail,
    revealed_from,
    templated_findings,
    unreviewed_slots,
    with_fallbacks,
)
from curator.services.compose.reviews import review_refusals
from curator.services.compose.session import (
    ENTRY_SLOTS,
    REPAIR_ROUNDS,
    REVEAL_FIELDS,
    Composer,
    Framed,
    Revealed,
    RevealRound,
    Session,
    Stopped,
    Written,
)
from curator.services.ports import ModelOutputInvalid
from curator.services.slots import Refusals, located_problems

REVEAL_TOKENS = 16_000
REVIEW_TOKENS = 8_000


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


def pull_markers(episode: Episode, version_ids: set[str]) -> tuple[str, ...]:
    """How a changelog or a pull request names each of the given versions that is a pull request."""
    found = (episode.version(version_id) for version_id in sorted(version_ids))
    return tuple(f"#{version.native_id}" for version in found if version is not None and version.kind == "pull")


def names_pull(line: str, markers: tuple[str, ...]) -> bool:
    return any(re.search(rf"{re.escape(marker)}(?!\d)", line) for marker in markers)


def shown_before(sentence: str, title: str | None) -> bool:
    """A sentence the case's title already holds, which CodeCourt shows before the decision."""
    return title is not None and sentence in title


def claim_item(material: Material, claim: Claim) -> str:
    """The list item or line of its source that holds an attributed claim, or its own words when the source is not
    stored."""
    ref = claim.refs[0]
    version = material.episode.version(ref.version_id)
    if version is None or version.text_sha256 is None or version.text_sha256 not in material.texts:
        return claim.text
    return item_around(material.texts[version.text_sha256], ref.start, ref.end)


def named_first(preferred: list[int], candidates: list[int], empty: set[int]) -> list[int]:
    """The order a code-written beat tries its sentences in: those naming a pull request, a sentence that says
    something before one of links alone, then the rest in source order."""
    spoken = [number for number in preferred if number not in empty]
    bare = [number for number in preferred if number in empty]
    return [*spoken, *bare, *(number for number in candidates if number not in preferred)]


def code_quote(material: Material, beat: SkeletonBeat, claims: tuple[Claim, ...], limits: SlotLimits) -> int | None:
    """The claim a code-written beat quotes: the first sentence of its source that names no one and fits the quote
    limit, a sentence whose list item or line names the change's pull request, or one the quoted release shipped,
    first. A sentence of links and numbers alone is quoted only when it names one of those pull requests, and a
    sentence the case's title holds is never quoted, since the title shows before the decision."""
    assert beat.quote_source is not None, "a told beat quotes a source"
    markers = pull_markers(material.episode, {material.cut.subject, *related(material.episode, "releases", beat.quote_source, None)})
    candidates = [
        number for number, claim in enumerate(claims, start=1)
        if claim.kind == "attributed_position" and claim.refs[0].version_id == beat.quote_source and not names_someone(said_by(claim))
    ]
    preferred = [number for number in candidates if names_pull(claim_item(material, claims[number - 1]), markers)]
    candidates = [number for number in candidates if number in preferred or not says_nothing(said_by(claims[number - 1]))]
    candidates = [number for number in candidates if not shown_before(said_by(claims[number - 1]), material.cut.subject_title)]
    preferred = [number for number in preferred if number in candidates]
    empty = {number for number in candidates if says_nothing(said_by(claims[number - 1]))}
    for number in named_first(preferred, candidates, empty):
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


def gate_problems_in_draft(material: Material, skeleton: Skeleton, claims: tuple[Claim, ...], central: int, framed: Framed, written: Written, composer: Composer) -> list[str]:
    """The prose gates on the draft plan, by the rules validation applies, before the second review is paid for."""
    draft = Revealed(prose=written.prose, quotes=written.quotes, cites=written.cites, responses=written.responses, payoff=written.payoff, findings=(), templated=())
    plan = assembled(material, skeleton, framed, draft, claims[central - 1].id, composer.target)
    evidence = Evidence(episode=material.episode, excerpts=material.excerpts.excerpts, excerpt_observations=(), claims=claims, texts=material.texts)
    return draft_problems(plan, evidence, material.family, composer.policy, composer.capacity, composer.limits)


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
