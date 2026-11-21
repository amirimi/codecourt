"""Prompt-cache misses, each given one cause.

A request misses the cache when it writes cached tokens for a block an earlier request of the same run already sent,
because a hit reads the whole prefix and writes nothing. Code compares the miss with the latest earlier request that
sent the block. The prefix changed when the block's bytes differ from that request's, the provider changed when another
provider served it, and the lifetime lapsed when more than the cache's five minutes passed since it was sent. Any other
miss is unexplained.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Literal

from curator.domain.contracts import Frozen
from curator.domain.runs import ModelCall

CACHE_LIFETIME = timedelta(minutes=5)
MissCause = Literal["prefix_changed", "provider_changed", "lifetime_lapsed", "unexplained"]
FAILING_CAUSES: frozenset[MissCause] = frozenset({"prefix_changed", "unexplained"})


class CacheMiss(Frozen):
    """A miss by its request's place in the run, its stage and block, its cause, and what the cause rests on."""

    request: int
    stage: str
    block: str
    cause: MissCause
    detail: str
    written_tokens: int


def miss_cause(earlier: ModelCall, call: ModelCall) -> tuple[MissCause, str]:
    if earlier.prefix_sha256 != call.prefix_sha256:
        return "prefix_changed", f"the block's bytes differ from the request sent at {earlier.started_at.isoformat()}"
    if earlier.usage.provider is not None and call.usage.provider is not None and earlier.usage.provider != call.usage.provider:
        return "provider_changed", f"{earlier.usage.provider} served the earlier request and {call.usage.provider} this one"
    gap = call.started_at - earlier.started_at
    if gap > CACHE_LIFETIME:
        return "lifetime_lapsed", f"{gap.total_seconds():.0f} seconds passed since the block was last sent"
    return "unexplained", f"{earlier.usage.provider or 'an unrecorded provider'} served both requests {gap.total_seconds():.0f} seconds apart"


def cache_misses(calls: tuple[ModelCall, ...]) -> tuple[CacheMiss, ...]:
    """Every miss among a run's answered requests, in order."""
    latest: dict[str, ModelCall] = {}
    misses = []
    for index, call in enumerate(calls):
        if not call.answered:
            continue
        earlier = latest.get(call.block)
        if earlier is not None and call.usage.cache_write_tokens > 0:
            cause, detail = miss_cause(earlier, call)
            misses.append(CacheMiss(request=index, stage=call.stage, block=call.block, cause=cause, detail=detail, written_tokens=call.usage.cache_write_tokens))
        latest[call.block] = call
    return tuple(misses)

