"""Keeps which step a repository is in and how far its scan has come, beside the scan's results."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from curator.adapters.store import append_line, read_lines, write_atomically
from curator.domain.steps import Progress, Step, StepRecord, StepState, Tally
from curator.services.scan import Settled

STEPS_FILE = "steps.jsonl"
PROGRESS_FILE = "progress.json"
PROGRESS_EVERY = timedelta(seconds=30)


def latest_steps(folder: Path) -> dict[Step, StepRecord]:
    records = (StepRecord.model_validate_json(line) for line in read_lines(folder / STEPS_FILE))
    return {record.step: record for record in records}


def read_progress(folder: Path) -> Progress | None:
    path = folder / PROGRESS_FILE
    if not path.is_file():
        return None
    return Progress.model_validate_json(path.read_text())


@dataclass
class StepLog:
    """One repository's record. `changed` runs after every record, which is when the dashboard's figures are written."""

    folder: Path
    now: Callable[[], datetime]
    stored_runs: Callable[[], int]
    changed: Callable[[], object]
    settled: Counter[Tally] = field(default_factory=Counter)
    written: datetime | None = None

    def record(self, state: StepState, steps: tuple[Step, ...]) -> None:
        for step in steps:
            append_line(self.folder / STEPS_FILE, StepRecord(step=step, state=state, at=self.now()).model_dump_json())
        self.changed()

    @contextmanager
    def step(self, step: Step, stopped: tuple[type[BaseException], ...]) -> Iterator[None]:
        """A step that is done when its block ends. An error in `stopped` leaves every running step stopped, to go
        on at the next run, and any other leaves it failed."""
        self.record("running", (step,))
        try:
            yield
        except stopped:
            self.end_running("stopped")
            raise
        except BaseException:
            self.end_running("failed")
            raise
        self.end_running("done")

    def end_running(self, state: StepState) -> None:
        self.record(state, tuple(step for step, record in latest_steps(self.folder).items() if record.state == "running"))

    def report(self, settled: Settled) -> None:
        """One more merged pull request settled. The first one ends the listing and starts the two steps that alternate
        from then on."""
        pull = settled.judged.pull
        self.settled[Tally(outcome=pull.outcome, reason=pull.reason, count=1)] += 1
        if settled.number == 1:
            self.record("done", ("list",))
            self.record("running", ("link", "prove"))
        if self.written is None or settled.number == settled.total or self.now() - self.written >= PROGRESS_EVERY:
            self.write_progress(settled)

    def write_progress(self, settled: Settled) -> None:
        tallies = tuple(tally.model_copy(update={"count": count}) for tally, count in self.settled.items())
        progress = Progress(settled=settled.number, total=settled.total, stored_runs=self.stored_runs(), tallies=tallies)
        write_atomically(self.folder / PROGRESS_FILE, progress.model_dump_json().encode())
        self.written = self.now()
        self.changed()
