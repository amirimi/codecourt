from __future__ import annotations

from typing import Literal


Decision = Literal["merge", "request_changes", "need_context"]

DECISION_LABELS: dict[Decision, str] = {
    "merge": "Merge",
    "request_changes": "Request changes",
    "need_context": "Need more context",
}

CONFIDENCE_LABELS: dict[int, str] = {
    1: "Guessing",
    2: "Leaning",
    3: "Fairly sure",
    4: "Confident",
    5: "Certain",
}
