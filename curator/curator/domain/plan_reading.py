"""How the gates read a plan: which content a reader meets before each decision, which sentences come after, what each
exhibit resolves to, and which cuts and claims a plan names.

Content before decision D is every exhibit disclosed at entry or on request in a beat before D's `decide` beat, those
beats' prose and the decide beat's own, D's question, and each of D's options' label and detail. Sentences after a
decision are the prose of `reveal` and `after` beats, every option's response, and the payoff.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

from curator.domain.contracts import (
    ArtifactVersion,
    Beat,
    Claim,
    Cut,
    Decision,
    Evidence,
    EvidenceRef,
    Excerpt,
    Exhibit,
    JourneyPlan,
    Observation,
    Sentence,
)
from curator.domain.evidence_text import excerpt_sides, excerpt_text

BEFORE_PHASES = frozenset({"entry", "explore", "decide"})
AFTER_PHASES = frozenset({"reveal", "after"})
DISCLOSED_BEFORE = frozenset({"entry", "on_request"})


@dataclass(frozen=True)
class Shown:
    """One piece of served text, with where it sits and the references it may lean on."""

    where: str
    text: str
    sentence: Sentence | None
    cites: tuple[EvidenceRef, ...]


@dataclass(frozen=True)
class AfterSentence:
    where: str
    slot: str
    sentence: Sentence
    beat: Beat | None
    role: str | None


@dataclass(frozen=True)
class BeforeView:
    """What a reader meets before one decision."""

    decision: Decision
    cut: Cut | None
    exhibits: tuple[Exhibit, ...]
    shown: tuple[Shown, ...]


def decide_index(plan: JourneyPlan, decision: Decision) -> int:
    found = [index for index, beat in enumerate(plan.beats) if beat.phase == "decide" and beat.decision == decision.id]
    if found:
        return found[0]
    return len(plan.beats)


def beat_shown(beat: Beat) -> tuple[Shown, ...]:
    return tuple(
        Shown(where=f"{beat.id}.{slot}", text=sentence.rendered, sentence=sentence, cites=beat.cites)
        for slot, sentences in beat.prose.items()
        for sentence in sentences
    )


def option_shown(decision: Decision) -> tuple[Shown, ...]:
    shown: list[Shown] = []
    if decision.question is not None:
        shown.append(Shown(where=f"{decision.id}.question", text=decision.question, sentence=None, cites=()))
    for option in decision.options:
        shown.append(Shown(where=f"{decision.id}.{option.role}.label", text=option.label, sentence=None, cites=option.cites))
        shown.append(Shown(where=f"{decision.id}.{option.role}.detail", text=option.detail, sentence=None, cites=option.cites))
    return tuple(shown)


def before_view(plan: JourneyPlan, evidence: Evidence, decision: Decision) -> BeforeView:
    index = decide_index(plan, decision)
    earlier = plan.beats[:index]
    exhibits = tuple(
        exhibit
        for beat in earlier
        for exhibit_id in beat.exhibits
        if (exhibit := plan.exhibit(exhibit_id)) is not None and exhibit.disclose in DISCLOSED_BEFORE
    )
    shown = [item for beat in earlier for item in beat_shown(beat)]
    if index < len(plan.beats):
        shown.extend(beat_shown(plan.beats[index]))
    shown.extend(option_shown(decision))
    return BeforeView(decision=decision, cut=evidence.episode.cut(decision.cut), exhibits=exhibits, shown=tuple(shown))


def before_views(plan: JourneyPlan, evidence: Evidence) -> tuple[BeforeView, ...]:
    return tuple(before_view(plan, evidence, decision) for decision in plan.decisions)


def shown_before_any_decision(plan: JourneyPlan) -> tuple[Shown, ...]:
    """Prose a reader meets outside the after-decision beats, with every option's label and detail."""
    shown = [item for beat in plan.beats if beat.phase in BEFORE_PHASES for item in beat_shown(beat)]
    for decision in plan.decisions:
        shown.extend(option_shown(decision))
    return tuple(shown)


def after_sentences(plan: JourneyPlan) -> tuple[AfterSentence, ...]:
    found: list[AfterSentence] = []
    for beat in plan.beats:
        if beat.phase not in AFTER_PHASES:
            continue
        for slot, sentences in beat.prose.items():
            for sentence in sentences:
                found.append(AfterSentence(where=f"{beat.id}.{slot}", slot=slot, sentence=sentence, beat=beat, role=None))
    for decision in plan.decisions:
        for option in decision.options:
            for sentence in option.response:
                found.append(AfterSentence(where=f"{decision.id}.{option.role}.response", slot="response", sentence=sentence, beat=None, role=option.role))
    for sentence in plan.payoff:
        found.append(AfterSentence(where="payoff", slot="payoff", sentence=sentence, beat=None, role=None))
    return tuple(found)


def all_sentences(plan: JourneyPlan) -> Iterator[Sentence]:
    for beat in plan.beats:
        for sentences in beat.prose.values():
            yield from sentences
    for decision in plan.decisions:
        for option in decision.options:
            yield from option.response
    yield from plan.payoff


def served_texts(plan: JourneyPlan) -> tuple[Shown, ...]:
    """Every piece of prose a reader can meet, before or after a decision, but the entry's title, which is the pull
    request's own and is held to none of the writer's rules."""
    shown = [item for beat in plan.beats for item in beat_shown(beat) if not (beat.phase == "entry" and item.where.endswith(".title"))]
    for decision in plan.decisions:
        shown.extend(option_shown(decision))
        for option in decision.options:
            shown.extend(Shown(where=f"{decision.id}.{option.role}.response", text=sentence.rendered, sentence=sentence, cites=()) for sentence in option.response)
    shown.extend(Shown(where="payoff", text=sentence.rendered, sentence=sentence, cites=()) for sentence in plan.payoff)
    return tuple(shown)


def quote_for(plan: JourneyPlan, exhibit: Exhibit) -> EvidenceRef | None:
    return next((quote for quote in plan.quotes if quote.sha256 == exhibit.ref), None)


def exhibit_excerpt(evidence: Evidence, exhibit: Exhibit) -> Excerpt | None:
    if exhibit.kind not in ("code", "view"):
        return None
    return evidence.excerpt(exhibit.ref)


def code_exhibits(plan: JourneyPlan, evidence: Evidence) -> tuple[Excerpt, ...]:
    found = []
    for exhibit in plan.exhibits:
        excerpt = exhibit_excerpt(evidence, exhibit)
        if excerpt is not None and exhibit.kind == "code":
            found.append(excerpt)
    return tuple(found)


def view_exhibits(plan: JourneyPlan, evidence: Evidence) -> tuple[Excerpt, ...]:
    found = []
    for exhibit in plan.exhibits:
        excerpt = exhibit_excerpt(evidence, exhibit)
        if excerpt is not None and exhibit.kind == "view":
            found.append(excerpt)
    return tuple(found)


def shown_excerpts(plan: JourneyPlan, evidence: Evidence) -> tuple[Excerpt, ...]:
    return (*code_exhibits(plan, evidence), *view_exhibits(plan, evidence))


def shown_sources(plan: JourneyPlan, evidence: Evidence) -> tuple[tuple[str, str], ...]:
    """Every side of code the plan shows, as its path and its text."""
    found = []
    for excerpt in shown_excerpts(plan, evidence):
        for side in excerpt_sides(excerpt):
            text = excerpt_text(evidence, side)
            if text is not None:
                found.append((excerpt.path, text))
    return tuple(found)


def shown_code(plan: JourneyPlan, evidence: Evidence) -> tuple[str, ...]:
    return tuple(text for _, text in shown_sources(plan, evidence))


def exhibit_versions(plan: JourneyPlan, evidence: Evidence, exhibit: Exhibit) -> tuple[ArtifactVersion | None, ...]:
    """The stored versions an exhibit shows, None standing for one the episode does not hold."""
    episode = evidence.episode
    match exhibit.kind:
        case "code" | "view":
            excerpt = evidence.excerpt(exhibit.ref)
            if excerpt is None:
                return (None,)
            return tuple(episode.version(side.blob_version) for side in excerpt_sides(excerpt))
        case "quote":
            quote = quote_for(plan, exhibit)
            if quote is None:
                return (None,)
            return (episode.version(quote.version_id),)
        case "event":
            event = episode.event(exhibit.ref)
            if event is None:
                return (None,)
            return (episode.version(event.subject),)
        case "observation":
            return ()


def observation(evidence: Evidence, observation_id: str) -> Observation | None:
    pool = (*evidence.episode.observations, *evidence.excerpt_observations)
    return next((found for found in pool if found.id == observation_id), None)


def bound_claims(plan: JourneyPlan, evidence: Evidence) -> tuple[Claim, ...]:
    """The central claim and every claim a sentence binds, that the evidence holds."""
    ids = [plan.central_claim, *(claim for sentence in all_sentences(plan) for claim in sentence.claims)]
    return tuple(claim for claim_id in dict.fromkeys(ids) if (claim := evidence.claim(claim_id)) is not None)


def plan_cut(plan: JourneyPlan, evidence: Evidence) -> Cut | None:
    """The cut a plan's first decision takes a position at, else its first cut."""
    if plan.decisions:
        return evidence.episode.cut(plan.decisions[0].cut)
    if plan.cuts:
        return evidence.episode.cut(plan.cuts[0])
    return None


def all_refs(plan: JourneyPlan, evidence: Evidence) -> tuple[EvidenceRef, ...]:
    refs = list(plan.quotes)
    refs.extend(ref for beat in plan.beats for ref in beat.cites)
    refs.extend(ref for decision in plan.decisions for option in decision.options for ref in option.cites)
    refs.extend(ref for claim in bound_claims(plan, evidence) for ref in claim.refs)
    return tuple(refs)
