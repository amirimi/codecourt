"""What a request holds, what a reply holds, and the ways a request ends without one. A caller's domain types can use
these without loading a model library."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

FailureKind = Literal["refused", "truncated", "schema_broken", "timed_out", "connection_lost", "unavailable", "unreadable"]
Effort = Literal["low", "medium", "high"]
UNKNOWN_RESET = "a time the route did not give"


@dataclass(frozen=True)
class StructuredRequest:
    system: str
    prompt: str
    max_tokens: int
    seconds: float


@dataclass(frozen=True)
class Tokens:
    """A reply's tokens. `fresh` counts the input neither read from nor written to the prompt cache."""

    fresh: int
    cache_read: int
    cache_write: int
    output: int

    def sent(self) -> int:
        return self.fresh + self.cache_read + self.cache_write


@dataclass(frozen=True)
class Reply:
    raw: str
    tokens: Tokens


class RequestFailed(RuntimeError):
    """A request that was sent and gave no usable reply, with the tokens it used when the reply counted them, and the
    text of a reply that broke its schema."""

    def __init__(self, detail: str, kind: FailureKind, tokens: Tokens | None, raw: str | None = None) -> None:
        super().__init__(detail)
        self.kind = kind
        self.tokens = tokens
        self.raw = raw


class PlanLimited(RuntimeError):
    """The subscription's usage limit is reached. `resets_at` is None when the route gave no time."""

    def __init__(self, resets_at: datetime | None) -> None:
        super().__init__("the subscription's usage limit is reached")
        self.resets_at = resets_at

    def reset_text(self) -> str:
        if self.resets_at is None:
            return UNKNOWN_RESET
        return self.resets_at.astimezone().strftime("%Y-%m-%d %H:%M %Z")


class SignInRefused(RuntimeError):
    """The route refused the subscription's sign-in or says it is out of credit, so no later request can pass."""
