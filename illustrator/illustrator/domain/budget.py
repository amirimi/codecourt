"""The time guardian. A case has 120 seconds from its brief to its written files, and every stage runs inside what
is left. Stopping a request takes the `claude` binary a few seconds, so a stage ends that much before the case does. A retry
mends a plan in 9 to 24 seconds and a review takes up to 21, so a retry starts only when 50 seconds remain."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass


TOTAL_SECONDS = 120.0
PLAN_SECONDS = 45.0
REVIEW_SECONDS = 25.0
STOP_SECONDS = 5.0
RETRY_FLOOR_SECONDS = 50.0
PLAN_MAX_TOKENS = 8_000
REVIEW_MAX_TOKENS = 3_000


@dataclass(frozen=True)
class Deadline:
    clock: Callable[[], float]
    started: float
    total: float = TOTAL_SECONDS

    @classmethod
    def start(cls, clock: Callable[[], float]) -> Deadline:
        return cls(clock=clock, started=clock())

    def elapsed(self) -> float:
        return self.clock() - self.started

    def remaining(self) -> float:
        return self.total - self.elapsed()

    def allow(self, stage_cap: float) -> float:
        """The seconds a stage may take: its own cap, or what is left of the case's 120 less the time to stop it, whichever
        is less."""
        return max(0.0, min(stage_cap, self.remaining() - STOP_SECONDS))

    def can_retry(self) -> bool:
        return self.remaining() >= RETRY_FLOOR_SECONDS
