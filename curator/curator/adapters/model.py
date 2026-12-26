"""The Model port on Claude by two routes, OpenRouter's Anthropic Messages endpoint and the published `claude` binary,
and their recording twin.

The OpenRouter adapter authenticates with the OpenRouter key alone, puts the stage's rules in a cached system prefix and,
for a stage that repairs, its brief in a cached first block, sends the policy's provider order with fallback as
allowed, holds
the reply to its schema with structured output, sets effort from `policy.yaml`, and streams so a stage that passes its
time limit is stopped. The Claude Code adapter runs the unmodified `claude` binary once per request on the owner's
subscription token, with the stage's rules as its whole system prompt, no tools, no settings, no session, and an empty
home, so nothing of the owner's shell or configuration reaches it. Both price a reply from the policy's price table,
cache reads and writes included, and record its cache reads, cache writes and provider. On the Claude Code route that
price is the list price of plan quota, never a bill. The recording adapter keys each request as section
4 says, by stage, input hashes, policy hash, prompt hash and model id, stores the reply's bytes as received under that
key, and answers a repeated request from the store alone, so replay needs no network. Every request it sends to the
live model is journalled with its cached block, when it was sent and what it cost, and a failed one with how it failed.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import ClassVar, Protocol

import anthropic
from anthropic.types.beta.parsed_beta_message import ParsedBetaMessage
from pydantic import BaseModel, ConfigDict, JsonValue, ValidationError

from curator.domain.contracts import Frozen, ModelProvider, ModelRoute, Usage
from curator.domain.policy import ModelPolicy, Price, RoutingPolicy
from curator.domain.runs import FailureKind, ModelCall
from curator.services.charging import failed_usage
from curator.services.ports import Answer, ModelFailed, ModelLimited, ModelOutputInvalid, ModelRefused, ModelRequest, ReplayMiss, Store


CONNECT_SECONDS = 10.0
SILENCE_SECONDS = 60.0
TRANSIENT_STATUS = 500
USAGE_LIMIT = re.compile(r"hit your .*?limit\W+resets (?P<resets>[^(\n]+)")
TRUNCATED = re.compile(r"exceeded the .*output token maximum")
RETRIES_SPENT = "error_max_structured_output_retries"
PROVIDER_PREFIXES: tuple[tuple[str, ModelProvider], ...] = (("msg_vrtx_", "google-vertex"), ("msg_bdrk_", "amazon-bedrock"), ("msg_", "anthropic"))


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


def priced(price: Price, raw: str, fresh: int, cache_read: int, cache_write: int, output: int, seconds: float, provider: ModelProvider) -> Usage:
    """One reply's usage, `input_tokens` counting every input token, those read from and written to the cache included."""
    return Usage(
        requests=1,
        bytes=len(raw.encode()),
        input_tokens=fresh + cache_read + cache_write,
        output_tokens=output,
        seconds=round(seconds, 3),
        sandbox_seconds=0.0,
        cost_usd=round(reply_cost(price, fresh, cache_read, cache_write, output), 6),
        cache_read_tokens=cache_read,
        cache_write_tokens=cache_write,
        provider=provider,
    )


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


def check_message(message: ParsedBetaMessage[Answer], raw: str, output: type[Answer], usage: Usage) -> None:
    if message.stop_reason == "refusal":
        raise ModelRefused("the model declined the request", usage)
    if message.stop_reason == "max_tokens":
        raise ModelOutputInvalid("the reply ran out of tokens before it was complete", "truncated", usage)
    check_schema(raw, output, usage)


def check_schema(raw: str, output: type[Answer], usage: Usage) -> None:
    try:
        output.model_validate_json(raw)
    except ValidationError as invalid:
        raise ModelOutputInvalid(f"the reply broke its {output.__name__} schema: {invalid.errors()[0]['msg']}", "schema_broken", usage) from invalid


@dataclass(frozen=True)
class OpenRouterModel:
    client: anthropic.Anthropic
    policy: ModelPolicy
    routing: RoutingPolicy
    price: Price
    clock: Callable[[], float]
    route: ClassVar[ModelRoute] = "openrouter"

    def exchange(self, request: ModelRequest, output: type[Answer]) -> Exchange:
        started = self.clock()
        message = self.stream(request, output, started)
        raw = reply_text(message)
        seconds = self.clock() - started
        counted = message.usage
        cache_read = counted.cache_read_input_tokens or 0
        cache_write = counted.cache_creation_input_tokens or 0
        usage = priced(self.price, raw, counted.input_tokens, cache_read, cache_write, counted.output_tokens, seconds, reply_provider(message.id))
        check_message(message, raw, output, usage)
        return Exchange(raw=raw, usage=usage)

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
                        raise ModelOutputInvalid(f"the {request.stage} stage passed its {request.seconds:.0f} seconds", "timed_out")
                return stream.get_final_message()
        except anthropic.APITimeoutError as silent:
            raise ModelOutputInvalid(f"the stream sent nothing for {SILENCE_SECONDS:.0f} seconds", "timed_out") from silent
        except anthropic.APIConnectionError as lost:
            raise ModelOutputInvalid(f"the connection failed: {lost}", "connection_lost") from lost
        except anthropic.APIStatusError as error:
            if error.status_code == 429 or error.status_code >= TRANSIENT_STATUS:
                raise ModelOutputInvalid(f"the API answered {error.status_code}", "unavailable") from error
            raise
        except ValidationError as invalid:
            raise ModelOutputInvalid(f"the reply broke its schema: {invalid.errors()[0]['msg']}", "schema_broken") from invalid

    def ask(self, request: ModelRequest, output: type[Answer]) -> tuple[Answer, Usage]:
        found = self.exchange(request, output)
        return output.model_validate_json(found.raw), found.usage


class CliUsage(BaseModel):
    model_config = ConfigDict(frozen=True, extra="ignore")

    input_tokens: int
    output_tokens: int
    cache_read_input_tokens: int = 0
    cache_creation_input_tokens: int = 0


class CliResult(BaseModel):
    """The fields of `claude --output-format json` the adapter reads. The binary adds others between releases, so the
    rest are ignored."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    subtype: str
    is_error: bool
    stop_reason: str | None = None
    result: str = ""
    errors: tuple[str, ...] = ()
    structured_output: JsonValue = None
    usage: CliUsage


def cli_result(finished: subprocess.CompletedProcess[str]) -> CliResult:
    try:
        return CliResult.model_validate_json(finished.stdout)
    except ValidationError as unreadable:
        said = finished.stderr.strip()[:300] or "no result"
        raise ModelOutputInvalid(f"claude exited {finished.returncode} with no JSON result: {said}", "unreadable") from unreadable


def structured_text(found: CliResult) -> str:
    if found.structured_output is None:
        return ""
    return json.dumps(found.structured_output, ensure_ascii=False)


def error_kind(found: CliResult, said: str) -> FailureKind:
    if TRUNCATED.search(said) is not None:
        return "truncated"
    if found.subtype == RETRIES_SPENT:
        return "schema_broken"
    return "unavailable"


def check_result(found: CliResult, raw: str, output: type[Answer], usage: Usage) -> None:
    if found.stop_reason == "refusal":
        raise ModelRefused("the model declined the request", usage)
    limit = USAGE_LIMIT.search(found.result)
    if found.is_error and limit is not None:
        raise ModelLimited(limit["resets"].strip())
    if found.stop_reason == "max_tokens":
        raise ModelOutputInvalid("the reply ran out of tokens before it was complete", "truncated", usage)
    if found.is_error:
        said = "; ".join(found.errors) or found.result
        raise ModelOutputInvalid(f"claude answered {found.subtype}: {said[:300]}", error_kind(found, said), usage)
    if found.structured_output is None:
        raise ModelOutputInvalid("the reply carried no structured output", "schema_broken", usage)
    check_schema(raw, output, usage)


def prompt_text(request: ModelRequest) -> str:
    return "\n\n".join(part for part in (request.content, request.tail) if part)


@dataclass(frozen=True)
class ClaudeCodeModel:
    """Claude through the published `claude` binary, signed in with a token from `claude setup-token`. `search_path` is
    the shell's PATH, read by the CLI and handed down, because this module reads no environment."""

    binary: Path
    token: str
    model: str
    policy: ModelPolicy
    price: Price
    search_path: str
    clock: Callable[[], float]
    route: ClassVar[ModelRoute] = "claude-code"

    def exchange(self, request: ModelRequest, output: type[Answer]) -> Exchange:
        started = self.clock()
        with tempfile.TemporaryDirectory(prefix="curator-claude-") as scratch:
            found = cli_result(self.run(request, output, Path(scratch)))
        raw = structured_text(found)
        seconds = self.clock() - started
        counted = found.usage
        usage = priced(self.price, raw, counted.input_tokens, counted.cache_read_input_tokens, counted.cache_creation_input_tokens, counted.output_tokens, seconds, "anthropic")
        check_result(found, raw, output, usage)
        return Exchange(raw=raw, usage=usage)

    def run(self, request: ModelRequest, output: type[Answer], scratch: Path) -> subprocess.CompletedProcess[str]:
        home, workdir = scratch / "home", scratch / "work"
        home.mkdir()
        workdir.mkdir()
        rules = scratch / "rules.md"
        rules.write_text(request.system)
        try:
            return subprocess.run(
                self.arguments(output, rules),
                input=prompt_text(request),
                capture_output=True,
                text=True,
                timeout=request.seconds,
                cwd=workdir,
                env=self.environment(request, home),
                check=False,
            )
        except subprocess.TimeoutExpired as late:
            raise ModelOutputInvalid(f"the {request.stage} stage passed its {request.seconds:.0f} seconds", "timed_out") from late

    def arguments(self, output: type[Answer], rules: Path) -> list[str]:
        return [
            str(self.binary),
            "--print",
            "--output-format", "json",
            "--json-schema", json.dumps(anthropic.transform_schema(output)),
            "--system-prompt-file", str(rules),
            "--model", self.model,
            "--effort", self.policy.effort,
            "--tools", "",
            "--strict-mcp-config",
            "--setting-sources", "",
            "--no-session-persistence",
        ]

    def environment(self, request: ModelRequest, home: Path) -> dict[str, str]:
        """The token and an empty home with its own configuration folder, so no setting, memory, plugin or stored
        account of the owner's reaches the binary, and no other secret of the shell does either. Retries are off, as on
        the OpenRouter route, so one request spends one reply of plan quota and a failure goes to the stage's own
        repair round."""
        return {
            "CLAUDE_CODE_OAUTH_TOKEN": self.token,
            "PATH": self.search_path,
            "HOME": str(home),
            "CLAUDE_CONFIG_DIR": str(home / ".claude"),
            "CLAUDE_CODE_MAX_OUTPUT_TOKENS": str(request.max_tokens),
            "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
            "CLAUDE_CODE_MAX_RETRIES": "0",
            "MAX_STRUCTURED_OUTPUT_RETRIES": "0",
        }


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
