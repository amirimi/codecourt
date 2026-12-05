"""The Model port on Claude through OpenRouter's Anthropic Messages endpoint, and its recording twin.

The live adapter authenticates with the OpenRouter key alone, puts the stage's rules in a cached system prefix and,
for a stage that repairs, its brief in a cached first block, sends the policy's provider order with fallback as
allowed, holds
the reply to its schema with structured output, sets effort from `policy.yaml`, and streams so a stage that passes its
time limit is stopped. Cost comes from the policy's price table, cache reads and writes included, and each reply
records its cache reads, cache writes and the provider its id names. The recording adapter keys each request as section
4 says, by stage, input hashes, policy hash, prompt hash and model id, stores the reply's bytes as received under that
key, and answers a repeated request from the store alone, so replay needs no network. Every request it sends to the
live model is journalled with its cached block, when it was sent and what it cost.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

import anthropic
from anthropic.types.beta.parsed_beta_message import ParsedBetaMessage
from pydantic import ValidationError

from curator.domain.contracts import Frozen, ModelProvider, Usage
from curator.domain.policy import ModelPolicy, Price, RoutingPolicy
from curator.domain.runs import ModelCall
from curator.services.ports import Answer, ModelOutputInvalid, ModelRefused, ModelRequest, ReplayMiss, Store


CONNECT_SECONDS = 10.0
SILENCE_SECONDS = 60.0
TRANSIENT_STATUS = 500
PROVIDER_PREFIXES: tuple[tuple[str, ModelProvider], ...] = (("msg_vrtx_", "google-vertex"), ("msg_bdrk_", "amazon-bedrock"), ("msg_", "anthropic"))
POSSIBLY_BILLED = Usage(requests=1, bytes=0, input_tokens=0, output_tokens=0, seconds=0.0, sandbox_seconds=0.0, cost_usd=0.0)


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
    def exchange(self, request: ModelRequest, output: type[Answer]) -> Exchange: ...


def openrouter_client(key: str, base_url: str) -> anthropic.Anthropic:
    """A client that authenticates with the OpenRouter key alone, so no Anthropic key in the shell is ever sent."""
    return anthropic.Anthropic(base_url=base_url, auth_token=key, api_key=None)


def reply_cost(price: Price, fresh: int, cache_read: int, cache_write: int, output: int) -> float:
    return (
        fresh * price.input_per_million
        + cache_read * price.cache_read_per_million
        + cache_write * price.cache_write_per_million
        + output * price.output_per_million
    ) / 1_000_000


def content_blocks(request: ModelRequest) -> list[dict[str, object]]:
    """The content, marked for the prompt cache when the request says so, then the tail."""
    first: dict[str, object] = {"type": "text", "text": request.content}
    if request.cached:
        first["cache_control"] = {"type": "ephemeral"}
    blocks = [first]
    if request.tail:
        blocks.append({"type": "text", "text": request.tail})
    return blocks


def reply_provider(message_id: str) -> ModelProvider:
    """The provider a reply's id names: Vertex and Bedrock prefix their own, and Anthropic's carry `msg_` alone."""
    for prefix, provider in PROVIDER_PREFIXES:
        if message_id.startswith(prefix):
            return provider
    return "other"


def reply_text(message: ParsedBetaMessage[Answer]) -> str:
    return "".join(block.text for block in message.content if block.type == "text")


def checked(message: ParsedBetaMessage[Answer], output: type[Answer]) -> str:
    if message.stop_reason == "refusal":
        raise ModelRefused("the model declined the request")
    if message.stop_reason == "max_tokens":
        raise ModelOutputInvalid("the reply ran out of tokens before it was complete")
    raw = reply_text(message)
    try:
        output.model_validate_json(raw)
    except ValidationError as invalid:
        raise ModelOutputInvalid(f"the reply broke its {output.__name__} schema: {invalid.errors()[0]['msg']}") from invalid
    return raw


@dataclass(frozen=True)
class OpenRouterModel:
    client: anthropic.Anthropic
    policy: ModelPolicy
    routing: RoutingPolicy
    price: Price
    clock: Callable[[], float]

    def exchange(self, request: ModelRequest, output: type[Answer]) -> Exchange:
        started = self.clock()
        message = self.stream(request, output, started)
        usage = message.usage
        cache_read = usage.cache_read_input_tokens or 0
        cache_write = usage.cache_creation_input_tokens or 0
        raw = checked(message, output)
        return Exchange(
            raw=raw,
            usage=Usage(
                requests=1,
                bytes=len(raw.encode()),
                input_tokens=usage.input_tokens + cache_read + cache_write,
                output_tokens=usage.output_tokens,
                seconds=round(self.clock() - started, 3),
                sandbox_seconds=0.0,
                cost_usd=round(reply_cost(self.price, usage.input_tokens, cache_read, cache_write, usage.output_tokens), 6),
                cache_read_tokens=cache_read,
                cache_write_tokens=cache_write,
                provider=reply_provider(message.id),
            ),
        )

    def stream(self, request: ModelRequest, output: type[Answer], started: float) -> ParsedBetaMessage[Answer]:
        timeout = anthropic.Timeout(request.seconds, read=SILENCE_SECONDS, connect=CONNECT_SECONDS)
        try:
            with self.client.with_options(timeout=timeout, max_retries=0).beta.messages.stream(
                model=self.policy.id,
                max_tokens=request.max_tokens,
                system=[{"type": "text", "text": request.system, "cache_control": {"type": "ephemeral"}}],
                messages=[{"role": "user", "content": content_blocks(request)}],
                output_config={"effort": self.policy.effort},
                output_format=output,
                extra_body={"provider": {"order": list(self.routing.order), "allow_fallbacks": self.routing.allow_fallbacks}},
            ) as stream:
                for _event in stream:
                    if self.clock() - started > request.seconds:
                        raise ModelOutputInvalid(f"the {request.stage} stage passed its {request.seconds:.0f} seconds")
                return stream.get_final_message()
        except anthropic.APITimeoutError as silent:
            raise ModelOutputInvalid(f"the stream sent nothing for {SILENCE_SECONDS:.0f} seconds") from silent
        except anthropic.APIConnectionError as lost:
            raise ModelOutputInvalid(f"the connection failed: {lost}") from lost
        except anthropic.APIStatusError as error:
            if error.status_code == 429 or error.status_code >= TRANSIENT_STATUS:
                raise ModelOutputInvalid(f"the API answered {error.status_code}") from error
            raise
        except ValidationError as invalid:
            raise ModelOutputInvalid(f"the reply broke its schema: {invalid.errors()[0]['msg']}") from invalid

    def ask(self, request: ModelRequest, output: type[Answer]) -> tuple[Answer, Usage]:
        found = self.exchange(request, output)
        return output.model_validate_json(found.raw), found.usage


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
    one, and records the reply before returning it. A replay with no live model refuses an unrecorded request. `now`
    stamps each request sent to the live model with the wall-clock time, which the cache's lifetime is measured in."""

    store: Store
    live: Exchanger | None
    run_id: str
    model_policy_sha256: str
    model_id: str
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
        try:
            exchanged = self.live.exchange(request, output)
        except ModelOutputInvalid:
            self.store.record_call(self.run_id, self.call(request, started, False, POSSIBLY_BILLED))
            raise
        stored = StoredReply(stage=request.stage, model=self.model_id, schema_name=output.__name__, raw=exchanged.raw, usage=exchanged.usage)
        self.store.commit_job(self.run_id, key, stored.model_dump_json())
        self.store.record_call(self.run_id, self.call(request, started, True, exchanged.usage))
        return output.model_validate_json(exchanged.raw), exchanged.usage

    def call(self, request: ModelRequest, started: datetime, answered: bool, usage: Usage) -> ModelCall:
        return ModelCall(stage=request.stage, block=request.block, prefix_sha256=prefix_sha256(request), started_at=started, answered=answered, usage=usage)
