"""What became of one case: drawn, left undrawn by the model, dropped by a check or the review, or out of time."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field

from illustrator.domain.frozen import Frozen
from illustrator.domain.plan import Plan
from illustrator.domain.review import Finding


Stage = Literal["plan", "review", "layout"]


class Timing(Frozen):
    stage: Stage
    attempt: int
    seconds: float
    input_tokens: int
    output_tokens: int


class Drawn(Frozen):
    kind: Literal["drawn"] = "drawn"
    case: str
    plan: Plan
    findings: tuple[Finding, ...]
    svg: str
    timings: tuple[Timing, ...]
    sent_back: tuple[str, ...] = Field(description="Why the first attempt went back for a retry, or empty.")


class Undrawn(Frozen):
    kind: Literal["undrawn"] = "undrawn"
    case: str
    rule: str
    reason: str
    timings: tuple[Timing, ...]
    sent_back: tuple[str, ...] = Field(description="Why the first attempt went back for a retry, or empty.")


class Dropped(Frozen):
    kind: Literal["dropped"] = "dropped"
    case: str
    reasons: tuple[str, ...]
    timings: tuple[Timing, ...]
    sent_back: tuple[str, ...] = Field(description="Why the first attempt went back for a retry, or empty.")


class OutOfTime(Frozen):
    kind: Literal["out_of_time"] = "out_of_time"
    case: str
    stage: Stage
    silent: bool = Field(default=False, description="Whether the stream sent nothing for 15 seconds. Only runs on OpenRouter were stopped for that.")
    timings: tuple[Timing, ...]
    sent_back: tuple[str, ...] = Field(description="Why the first attempt went back for a retry, or empty.")


Outcome = Annotated[Drawn | Undrawn | Dropped | OutOfTime, Field(discriminator="kind")]


class Record(Frozen):
    """One run's outcome as `status` keeps it."""

    rulebook: int
    outcome: Outcome
