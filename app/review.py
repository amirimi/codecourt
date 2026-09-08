from __future__ import annotations

from typing import Literal, assert_never


Decision = Literal["merge", "request_changes", "need_context"]
CarryOutcome = Literal["found", "looked_nothing", "not_now"]

DECISIONS: tuple[Decision, ...] = ("merge", "request_changes", "need_context")
DECISION_LABELS: dict[Decision, str] = {
    "merge": "Merge",
    "request_changes": "Request changes",
    "need_context": "Need more context",
}

CONFIDENCE_LEVELS = (1, 2, 3, 4, 5)
CONFIDENCE_LABELS: dict[int, str] = {
    1: "Guessing",
    2: "Leaning",
    3: "Fairly sure",
    4: "Confident",
    5: "Certain",
}

CARRY_OUTCOMES: tuple[CarryOutcome, ...] = ("found", "looked_nothing", "not_now")
CARRY_OUTCOME_LABELS: dict[CarryOutcome, str] = {
    "found": "Yes, found something",
    "looked_nothing": "Looked, nothing there",
    "not_now": "Not now",
}

MINIMUM_RESPONSES_FOR_PERCENTAGES = 5


Classification = Literal["defect", "clean", "rejected", "unresolved"]


def surfaced(decision: str) -> bool:
    """A motif counts as surfaced when the reviewer blocked the change before the reveal."""
    return decision == "request_changes"


def matches_record(classification: Classification, decision: str) -> bool | None:
    """Whether the later record supports this call, or None where there is no record to check."""
    match classification:
        case "clean":
            return decision == "merge"
        case "defect" | "rejected":
            return decision == "request_changes"
        case "unresolved":
            return None
        case _:
            assert_never(classification)
