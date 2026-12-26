"""What a model request is charged: its reservation before it is sent, and what a failed one used. The run's journal
and the episode's meter both charge a failure from here, so the two agree."""

from __future__ import annotations

from curator.domain.budget import model_cost
from curator.domain.contracts import Usage
from curator.domain.policy import Price
from curator.services.ports import ModelFailed, ModelRequest

EXPECTED_OUTPUT_SHARE = 4
CHARACTERS_PER_TOKEN = 3


def reserved_tokens(request: ModelRequest) -> tuple[int, int]:
    """The input and output tokens a request is expected to use."""
    characters = len(request.system) + len(request.content) + len(request.tail)
    return characters // CHARACTERS_PER_TOKEN, request.max_tokens // EXPECTED_OUTPUT_SHARE


def failed_usage(price: Price, request: ModelRequest, failed: ModelFailed) -> Usage:
    """The usage the failed reply reported, or the request's reservation when it reported none."""
    if failed.usage is not None:
        return failed.usage
    input_tokens, output_tokens = reserved_tokens(request)
    return Usage(
        requests=1,
        bytes=0,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        seconds=0.0,
        sandbox_seconds=0.0,
        cost_usd=round(model_cost(price, input_tokens, output_tokens), 6),
    )
