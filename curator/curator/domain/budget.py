"""The per-episode budget of section 16. A meter refuses the spend that would pass a limit, and the stage that asked
stops with `budget_paused`, which is never read as complete."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from curator.domain.contracts import Usage
from curator.domain.policy import EpisodeBudget, Price


class BudgetExhausted(RuntimeError):
    pass


def no_time() -> float:
    """The stopwatch of a replay. Every answer comes from the store, so no batch takes time and a replayed bundle is
    the same on every run."""
    return 0.0


def model_cost(price: Price, input_tokens: int, output_tokens: int) -> float:
    return (input_tokens * price.input_per_million + output_tokens * price.output_per_million) / 1_000_000


@dataclass
class Meter:
    """What one episode has spent. Model cost is reserved before a request from the price table, and sandbox time is
    read from `stopwatch`."""

    limits: EpisodeBudget
    price: Price
    stopwatch: Callable[[], float]
    requests: int = 0
    bytes: int = 0
    model_requests: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    sandbox_seconds: float = 0.0
    tests_seconds: float = 0.0
    seconds: float = 0.0
    cost_usd: float = 0.0
    spent: list[str] = field(default_factory=list)

    def charge_request(self, size: int) -> None:
        if self.requests + 1 > self.limits.http_requests:
            raise BudgetExhausted(f"the episode reached {self.limits.http_requests} HTTP requests")
        if self.bytes + size > self.limits.source_bytes:
            raise BudgetExhausted(f"the episode reached {self.limits.source_bytes} stored bytes")
        self.requests += 1
        self.bytes += size

    def reserve_model(self, input_tokens: int, output_tokens: int) -> None:
        if self.model_requests + 1 > self.limits.model_requests:
            raise BudgetExhausted(f"the episode reached {self.limits.model_requests} model requests")
        if self.input_tokens + input_tokens > self.limits.input_tokens:
            raise BudgetExhausted(f"the episode would pass {self.limits.input_tokens} input tokens")
        if self.output_tokens + output_tokens > self.limits.output_tokens:
            raise BudgetExhausted(f"the episode would pass {self.limits.output_tokens} output tokens")
        if self.cost_usd + model_cost(self.price, input_tokens, output_tokens) > self.limits.cost_usd:
            raise BudgetExhausted(f"the episode would pass {self.limits.cost_usd:.2f} US dollars")

    def charge_model(self, usage: Usage) -> None:
        self.model_requests += 1
        self.input_tokens += usage.input_tokens
        self.output_tokens += usage.output_tokens
        self.cache_read_tokens += usage.cache_read_tokens
        self.cache_write_tokens += usage.cache_write_tokens
        self.seconds += usage.seconds
        self.cost_usd += usage.cost_usd

    def charge_sandbox(self, seconds: float) -> None:
        if self.sandbox_seconds + seconds > self.limits.sandbox_cpu_seconds:
            raise BudgetExhausted(f"the episode reached {self.limits.sandbox_cpu_seconds} sandbox seconds")
        self.sandbox_seconds += seconds

    def charge_tests(self, seconds: float) -> None:
        if self.tests_seconds + seconds > self.limits.tests_sandbox_seconds:
            raise BudgetExhausted(f"the episode reached {self.limits.tests_sandbox_seconds} seconds of test runs")
        self.tests_seconds += seconds

    def usage(self) -> Usage:
        return Usage(
            requests=self.requests,
            bytes=self.bytes,
            input_tokens=self.input_tokens,
            output_tokens=self.output_tokens,
            seconds=self.seconds,
            sandbox_seconds=self.sandbox_seconds + self.tests_seconds,
            cost_usd=round(self.cost_usd, 6),
            cache_read_tokens=self.cache_read_tokens,
            cache_write_tokens=self.cache_write_tokens,
        )
