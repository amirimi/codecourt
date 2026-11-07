"""What the services ask of the model, so a stub can stand in for it in tests."""

from __future__ import annotations

from typing import Protocol

from illustrator.domain.frozen import Frozen
from illustrator.domain.plan import PlanAnswer
from illustrator.domain.review import ReviewAnswers


class PlanBrief(Frozen):
    system: str
    case: str
    feedback: tuple[str, ...]
    previous: str | None


class ReviewBrief(Frozen):
    system: str
    case: str
    plan: str


class Usage(Frozen):
    input_tokens: int
    output_tokens: int
    seconds: float


class PlanReply(Frozen):
    answer: PlanAnswer
    usage: Usage


class ReviewReply(Frozen):
    answers: ReviewAnswers
    usage: Usage


class Planner(Protocol):
    def plan(self, brief: PlanBrief, seconds: float) -> PlanReply: ...


class Reviewer(Protocol):
    def review(self, brief: ReviewBrief, seconds: float) -> ReviewReply: ...
