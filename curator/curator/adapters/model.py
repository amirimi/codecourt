"""The Model port on the owner's Claude subscription, and its recording twin.

The live adapter sends each stage through the shared `inference` package, which runs the installed `claude` binary with
the stage's rules as its whole system prompt and nothing of the owner's shell but the token. It prices a reply from the
policy's price table, cache reads and writes included. That price is the list price of plan quota, never a bill. The
recording adapter keys each request as section 4 says, by stage, input hashes, policy hash, prompt hash and model id,
stores the reply's bytes as received under that key, and answers a repeated request from the store alone, so replay
needs no network. Every request it sends to the live model is journalled with its cached block, when it was sent and
what it cost, and a failed one with how it failed.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import ClassVar, Protocol

from inference.claude_code import claude_code_reply
from inference.contracts import FailureKind, PlanLimited, RequestFailed, StructuredRequest, Tokens

from curator.domain.contracts import Frozen, ModelProvider, ModelRoute, Usage
from curator.domain.policy import Effort, Price
from curator.domain.runs import ModelCall
from curator.services.charging import failed_usage
from curator.services.ports import Answer, ModelFailed, ModelLimited, ModelOutputInvalid, ModelRefused, ModelRequest, ReplayMiss, Store


UNKNOWN_RESET = "a time the route did not give"


class Exchange(Frozen):
    """One reply: its text exactly as received, and what it cost."""

    raw: str
    usage: Usage


class StoredReply(Frozen):
    stage: str
    model: str
    schema_name: str
    raw: str
    usage: Usage


class Exchanger(Protocol):
    route: ClassVar[ModelRoute]

    def exchange(self, request: ModelRequest, output: type[Answer]) -> Exchange: ...


def reply_cost(price: Price, fresh: int, cache_read: int, cache_write: int, output: int) -> float:
    return (
        fresh * price.input_per_million
        + cache_read * price.cache_read_per_million
        + cache_write * price.cache_write_per_million
        + output * price.output_per_million
    ) / 1_000_000


def priced(price: Price, raw: str, tokens: Tokens, seconds: float, provider: ModelProvider) -> Usage:
    """One reply's usage, `input_tokens` counting every input token, those read from and written to the cache included."""
    return Usage(
        requests=1,
        bytes=len(raw.encode()),
        input_tokens=tokens.fresh + tokens.cache_read + tokens.cache_write,
        output_tokens=tokens.output,
        seconds=round(seconds, 3),
        sandbox_seconds=0.0,
        cost_usd=round(reply_cost(price, tokens.fresh, tokens.cache_read, tokens.cache_write, tokens.output), 6),
        cache_read_tokens=tokens.cache_read,
        cache_write_tokens=tokens.cache_write,
        provider=provider,
    )


def prompt_text(request: ModelRequest) -> str:
    return "\n\n".join(part for part in (request.content, request.tail) if part)


def reset_text(resets_at: datetime | None) -> str:
    if resets_at is None:
        return UNKNOWN_RESET
    return resets_at.astimezone().strftime("%Y-%m-%d %H:%M %Z")


@dataclass(frozen=True)
class ClaudeSubscription:
    """Claude through the owner's `claude` binary, signed in with the token from `claude setup-token` that the shell
    holds."""

    model: str
    effort: Effort
    price: Price
    clock: Callable[[], float]
    route: ClassVar[ModelRoute] = "claude-code"

    def exchange(self, request: ModelRequest, output: type[Answer]) -> Exchange:
        started = self.clock()
        asked = StructuredRequest(system=request.system, prompt=prompt_text(request), max_tokens=request.max_tokens, seconds=request.seconds)
        try:
            reply = claude_code_reply(self.model, self.effort, asked, output)
        except PlanLimited as limited:
            raise ModelLimited(reset_text(limited.resets_at)) from limited
        except RequestFailed as failed:
            raise self.failure(failed, self.clock() - started) from failed
        return Exchange(raw=reply.raw, usage=priced(self.price, reply.raw, reply.tokens, self.clock() - started, "anthropic"))

    def failure(self, failed: RequestFailed, seconds: float) -> ModelFailed:
        usage = None
        if failed.tokens is not None:
            usage = priced(self.price, "", failed.tokens, seconds, "anthropic")
        if failed.kind == "refused":
            return ModelRefused(str(failed), usage)
        return ModelOutputInvalid(str(failed), failed.kind, usage)


def sha256_of(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def job_key(stage: str, input_hashes: tuple[str, ...], model_policy_sha256: str, prompt_sha256: str, model_id: str) -> str:
    """Section 4's job key: the stage, its input hashes in canonical order, the model's policy fields, the prompt and
    the model."""
    canonical = json.dumps([stage, sorted(input_hashes), model_policy_sha256, prompt_sha256, model_id])
    return sha256_of(canonical)


def prefix_sha256(request: ModelRequest) -> str:
    """The SHA-256 of what the request marks for the prompt cache: the rules, and the content when it is cached."""
    cached = [request.system]
    if request.cached:
        cached.append(request.content)
    return sha256_of(json.dumps(cached))


def request_key(request: ModelRequest, output: type[Answer], model_policy_sha256: str, model_id: str) -> str:
    inputs = (sha256_of(request.content + request.tail), sha256_of(output.__name__), sha256_of(str(request.max_tokens)))
    return job_key(request.stage, inputs, model_policy_sha256, sha256_of(request.system), model_id)


@dataclass(frozen=True)
class RecordedModel:
    """Answers a request recorded under its job key from the store, and otherwise asks the live model, when there is
    one, and records the reply before returning it. A failed request is journalled at the usage it reported, or at its
    reservation at `price`. A replay with no live model refuses an unrecorded request. `now` stamps each request sent to
    the live model with the wall-clock time, which the cache's lifetime is measured in."""

    store: Store
    live: Exchanger | None
    run_id: str
    model_policy_sha256: str
    model_id: str
    price: Price
    now: Callable[[], datetime]

    def ask(self, request: ModelRequest, output: type[Answer]) -> tuple[Answer, Usage]:
        key = request_key(request, output, self.model_policy_sha256, self.model_id)
        found = self.store.find_job(key)
        if found is not None:
            stored = StoredReply.model_validate_json(found)
            return output.model_validate_json(stored.raw), stored.usage
        if self.live is None:
            raise ReplayMiss(f"no recorded {request.stage} reply under job {key}")
        started = self.now()
        route = self.live.route
        try:
            exchanged = self.live.exchange(request, output)
        except ModelFailed as failed:
            self.store.record_call(self.run_id, self.call(request, route, started, failed_usage(self.price, request, failed), failed.failure))
            raise
        stored = StoredReply(stage=request.stage, model=self.model_id, schema_name=output.__name__, raw=exchanged.raw, usage=exchanged.usage)
        self.store.commit_job(self.run_id, key, stored.model_dump_json())
        self.store.record_call(self.run_id, self.call(request, route, started, exchanged.usage, None))
        return output.model_validate_json(exchanged.raw), exchanged.usage

    def call(self, request: ModelRequest, route: ModelRoute, started: datetime, usage: Usage, failure: FailureKind | None) -> ModelCall:
        return ModelCall(stage=request.stage, block=request.block, prefix_sha256=prefix_sha256(request), started_at=started, answered=failure is None, usage=usage, route=route, failure=failure)
