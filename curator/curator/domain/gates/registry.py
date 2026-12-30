"""Every gate by its id, and the prose gates a draft meets before its review is paid for."""

from __future__ import annotations

from curator.domain.contracts import ZERO_USAGE, Capacity, Composition, Evidence, FamilySpec, JourneyPlan, SlotLimits
from curator.domain.gates.adapter import gate_l0
from curator.domain.gates.catalogue import gate_k1
from curator.domain.gates.central_claim import gate_w1, gate_w2
from curator.domain.gates.code_excerpts import gate_c1, gate_c2, gate_c5, gate_c6, gate_c7
from curator.domain.gates.context import Gate, GateContext
from curator.domain.gates.family import gate_e1, gate_e2, gate_e3, gate_e4, gate_e5, gate_e6, gate_e7, gate_e8, gate_r1
from curator.domain.gates.prose import (
    gate_p1,
    gate_p10,
    gate_p11,
    gate_p2,
    gate_p3,
    gate_p4,
    gate_p5,
    gate_p6,
    gate_p7,
    gate_p8,
    gate_p9,
)
from curator.domain.gates.review import gate_v1, gate_v2
from curator.domain.gates.sources import gate_s1, gate_s2, gate_s3
from curator.domain.gates.timeline import gate_t1, gate_t2, gate_t3, gate_t4, gate_t5
from curator.domain.outcome import UNIVERSAL_GATES
from curator.domain.policy import Policy


GATES: dict[str, Gate] = {
    "W1": gate_w1,
    "W2": gate_w2,
    "S1": gate_s1,
    "S2": gate_s2,
    "S3": gate_s3,
    "C1": gate_c1,
    "C2": gate_c2,
    "C5": gate_c5,
    "C6": gate_c6,
    "C7": gate_c7,
    "T1": gate_t1,
    "T2": gate_t2,
    "T3": gate_t3,
    "T4": gate_t4,
    "T5": gate_t5,
    "P1": gate_p1,
    "P2": gate_p2,
    "P3": gate_p3,
    "P4": gate_p4,
    "P5": gate_p5,
    "P6": gate_p6,
    "P7": gate_p7,
    "P8": gate_p8,
    "P9": gate_p9,
    "P10": gate_p10,
    "P11": gate_p11,
    "K1": gate_k1,
    "E1": gate_e1,
    "E2": gate_e2,
    "E3": gate_e3,
    "E4": gate_e4,
    "E5": gate_e5,
    "E6": gate_e6,
    "E7": gate_e7,
    "E8": gate_e8,
    "R1": gate_r1,
    "V1": gate_v1,
    "V2": gate_v2,
    "L0": gate_l0,
}


DRAFT_GATES = ("P2", "P3", "P4", "P5", "P6", "P7", "P9", "P10", "P11", "E4", "E6", "R1")


def draft_problems(plan: JourneyPlan, evidence: Evidence, family: FamilySpec, policy: Policy, capacity: Capacity, limits: SlotLimits) -> list[str]:
    """The prose gates on a draft, before its review is paid for, so a failure goes back to the writer with its reason."""
    composition = Composition(plan=plan, findings=(), manifests=(), usage=ZERO_USAGE, attempts=0)
    context = GateContext(composition=composition, evidence=evidence, family=family, policy=policy, capacity=capacity, limits=limits, catalogue=(), passed_cuts=frozenset())
    applicable = [gate for gate in DRAFT_GATES if gate in UNIVERSAL_GATES or gate in family.gates]
    return [f"{gate}: {result.detail}" for gate in applicable if not (result := GATES[gate](context)).passed]
