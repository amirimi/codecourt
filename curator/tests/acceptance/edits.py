"""Edits to the hand-built pair that each break one rule, written as small functions over frozen records."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TypeVar

from curator.adapters.codecourt_case import CAPACITY
from curator.domain.contracts import (
    ArtifactVersion,
    Beat,
    CatalogueEntry,
    Claim,
    Composition,
    Decision,
    Episode,
    Evidence,
    Excerpt,
    FamilySpec,
    Frozen,
    GateResult,
    JourneyPlan,
    Observation,
    Option,
    SlotLimits,
)
from curator.domain.policy import Policy
from curator.services.validate import validate
from tests.acceptance.pair import Journey

Record = TypeVar("Record", bound=Frozen)


def changed(record: Record, matches: bool, update: dict) -> Record:
    if matches:
        return record.model_copy(update=update)
    return record


@dataclass(frozen=True)
class Run:
    journey: Journey
    family: FamilySpec
    catalogue: tuple[CatalogueEntry, ...]
    passed: frozenset[str]


def results(run: Run, policy: Policy, limits: SlotLimits) -> tuple[GateResult, ...]:
    return validate(run.journey.composition, run.journey.evidence, run.family, policy, CAPACITY, limits, run.catalogue, run.passed)


def gate(found: tuple[GateResult, ...], gate_id: str) -> GateResult:
    return next(result for result in found if result.id == gate_id)


def plan_of(journey: Journey) -> JourneyPlan:
    return journey.composition.plan


def with_plan(journey: Journey, plan: JourneyPlan) -> Journey:
    return replace(journey, composition=journey.composition.model_copy(update={"plan": plan}))


def with_composition(journey: Journey, composition: Composition) -> Journey:
    return replace(journey, composition=composition)


def with_evidence(journey: Journey, evidence: Evidence) -> Journey:
    return replace(journey, evidence=evidence)


def with_episode(journey: Journey, episode: Episode) -> Journey:
    return with_evidence(journey, journey.evidence.model_copy(update={"episode": episode}))


def edit_plan(journey: Journey, update: dict) -> Journey:
    return with_plan(journey, plan_of(journey).model_copy(update=update))


def edit_beat(journey: Journey, beat_id: str, update: dict) -> Journey:
    plan = plan_of(journey)
    beats = tuple(changed(beat, beat.id == beat_id, update) for beat in plan.beats)
    return edit_plan(journey, {"beats": beats})


def beat(journey: Journey, beat_id: str) -> Beat:
    return next(found for found in plan_of(journey).beats if found.id == beat_id)


def edit_option(journey: Journey, role: str, update: dict) -> Journey:
    plan = plan_of(journey)
    decision = plan.decisions[0]
    options = tuple(changed(option, option.role == role, update) for option in decision.options)
    return edit_plan(journey, {"decisions": (decision.model_copy(update={"options": options}), *plan.decisions[1:])})


def option(journey: Journey, role: str) -> Option:
    return next(found for found in plan_of(journey).decisions[0].options if found.role == role)


def edit_decision(journey: Journey, decision: Decision) -> Journey:
    return edit_plan(journey, {"decisions": (decision,)})


def edit_version(journey: Journey, version_id: str, update: dict) -> Journey:
    episode = journey.evidence.episode
    versions = tuple(changed(version, version.id == version_id, update) for version in episode.versions)
    return with_episode(journey, episode.model_copy(update={"versions": versions}))


def version(journey: Journey, version_id: str) -> ArtifactVersion:
    found = journey.evidence.episode.version(version_id)
    assert found is not None
    return found


def edit_claim(journey: Journey, claim_id: str, update: dict) -> Journey:
    claims = tuple(changed(claim, claim.id == claim_id, update) for claim in journey.evidence.claims)
    return with_evidence(journey, journey.evidence.model_copy(update={"claims": claims}))


def add_claim(journey: Journey, claim: Claim) -> Journey:
    return with_evidence(journey, journey.evidence.model_copy(update={"claims": (*journey.evidence.claims, claim)}))


def edit_observation(journey: Journey, observation_id: str, update: dict) -> Journey:
    episode = journey.evidence.episode
    found = tuple(changed(each, each.id == observation_id, update) for each in episode.observations)
    return with_episode(journey, episode.model_copy(update={"observations": found}))


def observation(journey: Journey, observation_id: str) -> Observation:
    return next(each for each in journey.evidence.episode.observations if each.id == observation_id)


def edit_excerpt(journey: Journey, excerpt: Excerpt, texts: dict[str, str]) -> Journey:
    evidence = journey.evidence
    excerpts = [each for each in evidence.excerpts if each.id != excerpt.id]
    excerpts.append(excerpt)
    return with_evidence(journey, evidence.model_copy(update={"excerpts": tuple(excerpts), "texts": {**evidence.texts, **texts}}))


def excerpt(journey: Journey, excerpt_id: str) -> Excerpt:
    found = journey.evidence.excerpt(excerpt_id)
    assert found is not None
    return found
