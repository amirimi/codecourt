"""The steps a repository moves through and the steps that turn its pieces into journeys, as the Curator dashboard shows
them (docs/curator.md, "The figures")."""

from __future__ import annotations

from datetime import datetime
from typing import Literal, assert_never, get_args

from curator.domain.contracts import Frozen
from curator.domain.scan import Outcome, Reason

Step = Literal["admit", "clone", "list", "link", "prove", "archive", "check", "delete"]
MatcherStep = Literal["screen", "label", "group", "propose", "build", "read", "send", "record"]
StepState = Literal["waiting", "running", "done", "stopped", "failed", "not_needed", "not_built"]
STEPS: tuple[Step, ...] = get_args(Step)
MATCHER_STEPS: tuple[MatcherStep, ...] = get_args(MatcherStep)


class StepRecord(Frozen):
    step: Step
    state: StepState
    at: datetime


class Tally(Frozen):
    outcome: Outcome
    reason: Reason | None
    count: int


class Progress(Frozen):
    """How far a running scan is through the merged pull requests, and what became of those it settled."""

    settled: int
    total: int
    stored_runs: int
    tallies: tuple[Tally, ...]


def state_number(state: StepState) -> int:
    """The number a figure carries for a state. The dashboard names each one."""
    match state:
        case "waiting":
            return 0
        case "running":
            return 1
        case "done":
            return 2
        case "stopped":
            return 3
        case "failed":
            return 4
        case "not_needed":
            return 5
        case "not_built":
            return 6
        case _:
            assert_never(state)
