"""Why a candidate stopped. A gate's failure is an abstention reason of the gate's own id, and the other reasons stop
a candidate before any gate is reached. Each is stored with the candidate and
counted by `curator status`."""

from __future__ import annotations

from typing import Literal, get_args

from curator.domain.contracts import Frozen


GateId = Literal[
    "W1", "W2",
    "S1", "S2", "S3",
    "C1", "C2", "C5", "C6", "C7",
    "T1", "T2", "T3", "T4", "T5",
    "P1", "P2", "P3", "P4", "P5", "P6", "P7", "P8", "P9", "P10", "P11",
    "K1",
    "E1", "E2", "E3", "E4", "E5", "E6", "E7", "E8",
    "R1",
    "V1", "V2",
    "L0", "L1", "L2", "L3", "L4",
]
StopReason = Literal[
    "family_not_enabled",
    "fix_without_introducer",
    "no_discriminating_probe",
    "unharnessable",
    "environment_unresolved",
    "environment_confound",
    "changed_again",
    "held",
    "unknown",
    "ambiguous",
    "unstable",
    "no_report",
    "no_admissible_report",
    "over_capacity",
    "source_gap",
    "budget_paused",
    "model_limited",
    "model_refused",
    "review_refused_twice",
    "editorial_unread",
]
Reason = GateId | StopReason
GATE_IDS: tuple[str, ...] = get_args(GateId)
STOP_REASONS: tuple[str, ...] = get_args(StopReason)
UNIVERSAL_GATES: tuple[GateId, ...] = (
    "W1", "W2", "S1", "S2", "S3", "C1", "C2", "C5", "C6", "C7",
    "T1", "T2", "T3", "T4", "T5", "P1", "P2", "P3", "P4", "P5", "P6", "P7", "P8", "P9", "P10", "P11", "K1",
)


class Abstain(Frozen):
    """A candidate that stopped, with the one reason and the gate or stage that produced it."""

    reason: Reason
    stage: str
    detail: str

