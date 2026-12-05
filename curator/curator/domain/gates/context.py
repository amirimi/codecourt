"""What every gate of section 10 reads, and the helpers more than one group of gates shares.

A gate is a function of one `GateContext` returning a `GateResult` whose id is the gate's own, so a failure is the
abstention reason of the same name.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable
from typing import assert_never

from curator.domain.contracts import (
    Capacity,
    CatalogueEntry,
    Composition,
    Cut,
    Evidence,
    EvidenceRef,
    FamilySpec,
    Frozen,
    GateResult,
    JourneyPlan,
    Observation,
    Probe,
    SlotLimits,
)
from curator.domain.observed import deciding, target_path
from curator.domain.plan_reading import plan_cut
from curator.domain.policy import Policy
from curator.domain.rules import rule_ids


BLIND_RULES = rule_ids("blind_review")


MIN_REPEATS = 2
SHOWN_PROBLEMS = 5


class GateContext(Frozen):
    composition: Composition
    evidence: Evidence
    family: FamilySpec
    policy: Policy
    capacity: Capacity
    limits: SlotLimits
    catalogue: tuple[CatalogueEntry, ...]
    passed_cuts: frozenset[str]

    @property
    def plan(self) -> JourneyPlan:
        return self.composition.plan


Gate = Callable[[GateContext], GateResult]


def verdict(gate_id: str, problems: Iterable[str]) -> GateResult:
    found = list(dict.fromkeys(problems))
    if not found:
        return GateResult(id=gate_id, passed=True, detail="holds")
    detail = "; ".join(found[:SHOWN_PROBLEMS])
    if len(found) > SHOWN_PROBLEMS:
        detail = f"{detail}; and {len(found) - SHOWN_PROBLEMS} more"
    return GateResult(id=gate_id, passed=False, detail=detail)


def outcome_key(found: Observation) -> tuple[str, str, str | None]:
    return (found.outcome, json.dumps(found.value, sort_keys=True), found.exception)


def upstream_observation(evidence: Evidence, probe_id: str, revision: str) -> Observation | None:
    return next(
        (found for found in evidence.episode.observations if found.probe_id == probe_id and found.revision == revision),
        None,
    )


def quoted(plan: JourneyPlan, ref: EvidenceRef) -> bool:
    shown = {exhibit.ref for exhibit in plan.exhibits if exhibit.kind == "quote"}
    return any(
        quote.version_id == ref.version_id and quote.start <= ref.start and ref.end <= quote.end and quote.sha256 in shown
        for quote in plan.quotes
    )


def bearing_probes(evidence: Evidence, paths: set[str]) -> tuple[Probe, ...]:
    """The probes whose values bear on the shown files: a harness probe whose target is shown, and every
    discriminating test, because a test reaches the shown code through whatever else it runs."""
    attributed = evidence.episode.discriminating
    found = []
    for probe in evidence.episode.probes:
        match probe.tier:
            case "harness":
                if target_path(probe) in paths:
                    found.append(probe)
            case "tests":
                if probe.id in attributed:
                    found.append(probe)
            case other:
                assert_never(other)
    return tuple(found)


def rule_answers(findings: Iterable[tuple[str, str]], rules: tuple[str, ...]) -> list[str]:
    answers: dict[str, list[str]] = {rule: [] for rule in rules}
    for rule, verdict_given in findings:
        if rule in answers:
            answers[rule].append(verdict_given)
    problems = []
    for rule, given in answers.items():
        if not given:
            problems.append(f"the review gave no answer to {rule}")
        elif any(answer != "yes" for answer in given):
            problems.append(f"the review did not answer yes to {rule}")
    return problems


def entry_quote_refs(plan: JourneyPlan) -> set[str]:
    """The quotes a reader meets at entry, which the case shows as a view of their own."""
    return {exhibit.ref for exhibit in plan.exhibits if exhibit.kind == "quote" and exhibit.disclose == "entry"}


def correcting_cut_of(plan: JourneyPlan, evidence: Evidence) -> Cut | None:
    """The cut of the correction: the plan's cut when it has a prerequisite or no cut names it as one, else the cut
    that names it."""
    cut = plan_cut(plan, evidence)
    if cut is None:
        return None
    if cut.prerequisite is not None:
        return cut
    follower = next((candidate for candidate in evidence.episode.cuts if candidate.prerequisite == cut.id), None)
    if follower is None:
        return cut
    return follower


def discriminating_probes(plan: JourneyPlan, evidence: Evidence) -> tuple[Probe, ...]:
    """Probes whose outcome differs between the correcting change's base and head, both a value or a telling raise."""
    fix = correcting_cut_of(plan, evidence)
    if fix is None or fix.code is None:
        return ()
    found = []
    for probe in evidence.episode.probes:
        before = upstream_observation(evidence, probe.id, fix.code.base)
        after = upstream_observation(evidence, probe.id, fix.code.reviewed)
        if before is not None and after is not None and deciding(before) and deciding(after) and outcome_key(before) != outcome_key(after):
            found.append(probe)
    return tuple(found)


def discriminating(context: GateContext) -> tuple[Probe, ...]:
    return discriminating_probes(context.plan, context.evidence)


def tests_journey(context: GateContext) -> bool:
    probes = discriminating(context)
    return bool(probes) and all(probe.tier == "tests" for probe in probes)


def lines_in(ranges: tuple[tuple[int, int], ...]) -> set[int]:
    return {line for start, end in ranges for line in range(start, end + 1)}
