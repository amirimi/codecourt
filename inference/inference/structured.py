"""One structured request to a Pydantic AI model: one attempt under one deadline, answered with the reply's text as
received and its token counts, or failed with one named kind."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import pydantic_ai
from pydantic import BaseModel, ValidationError
from pydantic_ai.direct import model_request_stream_sync
from pydantic_ai.exceptions import (
    ModelAPIError,
    ModelAuthenticationError,
    ModelConnectionError,
    ModelHTTPError,
    ModelQuotaExceededError,
    ModelRateLimitError,
    ModelRequestRejectedError,
    ModelRequestTimeout,
    ModelTimeoutError,
    UnexpectedModelBehavior,
)
from pydantic_ai.messages import ModelRequest, ModelResponse, UserPromptPart
from pydantic_ai.models import Model, ModelRequestParameters
from pydantic_ai.output import OutputObjectDefinition
from pydantic_ai.settings import ModelSettings

from inference.contracts import PlanLimited, Reply, RequestFailed, SignInRefused, StructuredRequest, Tokens

pydantic_ai.BANNER_ENABLED = False

def utc_now() -> datetime:
    return datetime.now(UTC)


def tokens_of(response: ModelResponse) -> Tokens:
    usage = response.usage
    return Tokens(
        fresh=usage.input_tokens - usage.cache_read_tokens - usage.cache_write_tokens,
        cache_read=usage.cache_read_tokens,
        cache_write=usage.cache_write_tokens,
        output=usage.output_tokens,
    )


def breach(invalid: ValidationError) -> str:
    """The first field that broke, by its path, and why."""
    first = invalid.errors()[0]
    if not first["loc"]:
        return f": {first['msg']}"
    return f" at {'.'.join(str(step) for step in first['loc'])}: {first['msg']}"


def checked(response: ModelResponse, output: type[BaseModel], max_tokens: int) -> Reply:
    """The reply, held to its schema. The Claude route reports a structured reply cut at its token limit as finished,
    so a broken reply that used every token it had is named truncated."""
    tokens = tokens_of(response)
    if response.finish_reason == "content_filter":
        raise RequestFailed("the model declined the request", "refused", tokens)
    raw = response.text or ""
    try:
        output.model_validate_json(raw)
    except ValidationError as invalid:
        if response.finish_reason == "length" or tokens.output >= max_tokens:
            raise RequestFailed("the reply ran out of tokens before it was complete", "truncated", tokens) from invalid
        raise RequestFailed(f"the reply broke its {output.__name__} schema{breach(invalid)}", "schema_broken", tokens, raw) from invalid
    return Reply(raw=raw, tokens=tokens)


def plan_limit(limited: ModelRateLimitError, now: datetime) -> PlanLimited | None:
    """The plan's limit, or None for a passing rate limit. The route gives a plan's limit a time to retry after, or
    reports it inside an open stream."""
    if limited.retry_after is not None:
        return PlanLimited(now + timedelta(seconds=limited.retry_after))
    if limited.in_stream:
        return PlanLimited(None)
    return None


def failure(error: ModelAPIError, seconds: float, now: datetime) -> RuntimeError:
    """What a provider's error means to the caller. A request the route rejects outright is a bug here, so it is
    returned as it came."""
    match error:
        case ModelRequestTimeout():
            return RequestFailed(f"the request passed its {seconds:.0f} seconds", "timed_out", None)
        case ModelTimeoutError():
            return RequestFailed("the route stopped answering", "timed_out", None)
        case ModelConnectionError():
            return RequestFailed(f"the connection failed: {error}", "connection_lost", None)
        case ModelRateLimitError():
            return plan_limit(error, now) or RequestFailed(f"the route is busy: {error}", "unavailable", None)
        case ModelAuthenticationError() | ModelQuotaExceededError():
            return SignInRefused(str(error))
        case ModelRequestRejectedError():
            return error
        case ModelHTTPError():
            return RequestFailed(f"the route answered {error.status_code}: {error}", "unavailable", None)
        case _:
            return RequestFailed(f"the route failed: {error}", "unavailable", None)


def structured_reply(model: Model, settings: ModelSettings, request: StructuredRequest, output: type[BaseModel], now: Callable[[], datetime] = utc_now) -> Reply:
    message = ModelRequest(parts=[UserPromptPart(content=request.prompt)], instructions=request.system)
    parameters = ModelRequestParameters(
        output_mode="native",
        output_object=OutputObjectDefinition(json_schema=output.model_json_schema(), name=output.__name__, strict=True),
        allow_text_output=True,
    )
    limits = ModelSettings(max_tokens=request.max_tokens, max_retries=0, request_timeout=request.seconds)
    try:
        with model_request_stream_sync(model, [message], model_settings={**settings, **limits}, model_request_parameters=parameters) as stream:
            for _ in stream:
                pass
            response = stream.response
    except ModelAPIError as error:
        raise failure(error, request.seconds, now()) from error
    except UnexpectedModelBehavior as unreadable:
        raise RequestFailed(f"the reply could not be read: {unreadable}", "unreadable", None) from unreadable
    return checked(response, output, request.max_tokens)
