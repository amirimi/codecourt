"""What the command services need from the outside: the cases on disk, git and GitHub, LiCode's fixture check, and
the run records."""

from __future__ import annotations

from typing import Literal, Protocol

from illustrator.domain.case import Case
from illustrator.domain.frozen import Frozen
from illustrator.domain.outcome import Record, Timing
from illustrator.domain.plan import Plan
from illustrator.domain.protocols import PlanBrief, ReviewBrief
from illustrator.domain.rulebook import Rulebook


class ClosedPull(Frozen):
    number: int
    merged: bool
    cases: tuple[str, ...]


class CaseStore(Protocol):
    def practice_order(self) -> tuple[str, ...]: ...
    def read_case(self, key: str) -> Case: ...
    def case_yaml(self, key: str) -> str: ...
    def write_case(self, key: str, case_yaml: str, svg: str) -> None: ...
    def rulebook(self) -> Rulebook: ...


class Forge(Protocol):
    def current_branch(self) -> str: ...
    def switch_to(self, branch: str) -> None: ...
    def changed_cases(self) -> tuple[str, ...]: ...
    def commit_case(self, key: str, message: str) -> None: ...
    def push(self, branch: str) -> None: ...
    def open_pull(self, branch: str, title: str, body: str) -> str: ...
    def cases_in_open_pulls(self) -> frozenset[str]: ...
    def closed_pulls(self) -> tuple[ClosedPull, ...]: ...
    def fetch_main(self) -> None: ...
    def text_on_main(self, path: str) -> str | None: ...


class FixtureCheck(Protocol):
    def run(self) -> tuple[bool, str]: ...


class Records(Protocol):
    def save(self, record: Record) -> None: ...
    def get(self, key: str) -> Record | None: ...
    def all(self) -> tuple[Record, ...]: ...


class BatchItem(Frozen):
    custom_id: str
    plan: PlanBrief | None
    review: ReviewBrief | None


class BatchResult(Frozen):
    """One request's reply: its text, or the problem that kept it from one."""

    text: str | None
    problem: str | None
    input_tokens: int
    output_tokens: int


class Batcher(Protocol):
    def submit(self, items: tuple[BatchItem, ...]) -> str: ...
    def collect(self, batch: str) -> dict[str, BatchResult] | None: ...


class Pending(Frozen):
    """A case waiting on a batch: the stage it is in, its attempt, and the plan the review is judging."""

    case: str
    stage: Literal["plan", "review"]
    attempt: int
    feedback: tuple[str, ...]
    batch: str
    plan: Plan | None
    timings: tuple[Timing, ...]

    @property
    def custom_id(self) -> str:
        return custom_id(self.case, self.stage, self.attempt)


def custom_id(case: str, stage: str, attempt: int) -> str:
    return f"{case}--{stage}--{attempt}"


class PendingStore(Protocol):
    def save(self, pending: Pending) -> None: ...
    def drop(self, case: str) -> None: ...
    def all(self) -> tuple[Pending, ...]: ...
