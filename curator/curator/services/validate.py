"""Validation: every universal gate, then the gates the plan's family names, in a fixed order. A failure is the
abstention reason of the same name, and the first failure is the one a candidate stops with."""

from __future__ import annotations

from curator.domain.contracts import (
    Capacity,
    CatalogueEntry,
    Composition,
    Evidence,
    FamilySpec,
    GateResult,
    SlotLimits,
)
from curator.domain.gates.context import GateContext
from curator.domain.gates.registry import GATES
from curator.domain.outcome import UNIVERSAL_GATES, Abstain
from curator.domain.policy import Policy


def gate_order(family: FamilySpec) -> tuple[str, ...]:
    order = [*UNIVERSAL_GATES, *family.gates]
    for gate_id in order:
        assert gate_id in GATES, f"{family.key} names the gate {gate_id}, which code does not decide"
    return tuple(dict.fromkeys(order))


def validate(
    composition: Composition,
    evidence: Evidence,
    family: FamilySpec,
    policy: Policy,
    capacity: Capacity,
    limits: SlotLimits,
    catalogue: tuple[CatalogueEntry, ...],
    passed_cuts: frozenset[str] = frozenset(),
) -> tuple[GateResult, ...]:
    """Every gate that applies to the plan. `passed_cuts` holds the cuts whose plans passed every gate, which E9 reads
    for a family that requires another."""
    context = GateContext(
        composition=composition,
        evidence=evidence,
        family=family,
        policy=policy,
        capacity=capacity,
        limits=limits,
        catalogue=catalogue,
        passed_cuts=passed_cuts,
    )
    return tuple(GATES[gate_id](context) for gate_id in gate_order(family))


def first_failure(results: tuple[GateResult, ...]) -> Abstain | None:
    """The abstention a candidate stops with: the first failed gate's id as its reason, or None when all hold."""
    failed = next((result for result in results if not result.passed), None)
    if failed is None:
        return None
    return Abstain.model_validate({"reason": failed.id, "stage": "validate", "detail": failed.detail})
