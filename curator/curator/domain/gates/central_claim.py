"""W1 and W2: the central claim, its evidence and the structural query it rests on (section 10, "The central claim").
"""

from __future__ import annotations

import re
from typing import assert_never

from curator.domain.contracts import Claim, Evidence, EvidenceRef, GateResult, JourneyPlan, StructuralQuery
from curator.domain.evidence_text import blob_version, ref_resolves, version_intact, version_text
from curator.domain.gates.context import MIN_REPEATS, GateContext, verdict
from curator.domain.observed import DECIDING
from curator.domain.plan_reading import observation


def problems_for_claim(context: GateContext, claim: Claim) -> list[str]:
    evidence, plan = context.evidence, context.plan
    match claim.kind:
        case "observation":
            if not claim.observations:
                return [f"{claim.id} binds no observation"]
            problems = []
            for observation_id in claim.observations:
                found = observation(evidence, observation_id)
                if found is None:
                    problems.append(f"{claim.id} names the unknown observation {observation_id}")
                elif found.repeats < MIN_REPEATS or found.outcome not in DECIDING:
                    problems.append(f"{observation_id} did not give a value twice")
            return problems
        case "structural" | "absence":
            return query_problems(evidence, claim)
        case "recorded_fact":
            if claim.event is None or evidence.episode.event(claim.event) is None:
                return [f"{claim.id} names no event of the episode"]
            return []
        case "attributed_position":
            if not claim.refs:
                return [f"{claim.id} cites no span"]
            problems = []
            for ref in claim.refs:
                if not ref_resolves(evidence, ref):
                    problems.append(f"{claim.id} cites a span that does not resolve")
                elif not quoted(plan, ref):
                    problems.append(f"{claim.id} cites a span the plan does not quote")
            return problems
        case "interpretation":
            return [f"{claim.id} is an interpretation, which never warrants a central claim"]
        case _:
            assert_never(claim.kind)


def quoted(plan: JourneyPlan, ref: EvidenceRef) -> bool:
    shown = {exhibit.ref for exhibit in plan.exhibits if exhibit.kind == "quote"}
    return any(
        quote.version_id == ref.version_id and quote.start <= ref.start and ref.end <= quote.end and quote.sha256 in shown
        for quote in plan.quotes
    )


def query_found(evidence: Evidence, query: StructuralQuery) -> bool | None:
    try:
        pattern = re.compile(query.pattern, re.MULTILINE)
    except re.error:
        return None
    found = False
    for path in query.paths:
        version = blob_version(evidence.episode, path, query.revision)
        if version is None:
            return None
        text = version_text(evidence, version)
        if text is None or not version_intact(evidence, version):
            return None
        found = found or pattern.search(text) is not None
    return found


def query_problems(evidence: Evidence, claim: Claim) -> list[str]:
    if claim.query is None:
        return [f"{claim.id} carries no query"]
    found = query_found(evidence, claim.query)
    if found is None:
        return [f"{claim.id} queries blobs the evidence does not hold"]
    if found != claim.query.found:
        return [f"{claim.id} no longer gives its recorded result"]
    if claim.kind == "absence" and found:
        return [f"{claim.id} is an absence whose pattern is found"]
    if claim.kind == "structural" and not found:
        return [f"{claim.id} is structural and its pattern is not found"]
    return []


def gate_w1(context: GateContext) -> GateResult:
    claim = context.evidence.claim(context.plan.central_claim)
    if claim is None:
        return verdict("W1", [f"the central claim {context.plan.central_claim} is not in the evidence"])
    if claim.kind not in context.family.central_claim_kinds:
        return verdict("W1", [f"a {claim.kind} central claim is not one {context.family.key} allows"])
    return verdict("W1", [])


def gate_w2(context: GateContext) -> GateResult:
    claim = context.evidence.claim(context.plan.central_claim)
    if claim is None:
        return verdict("W2", ["the central claim does not resolve"])
    return verdict("W2", problems_for_claim(context, claim))
