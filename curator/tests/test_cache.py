"""Prompt-cache misses on recorded figures: a request that writes a block an earlier request of the run sent is a miss,
given one cause, and a hit, a first request or a failed request is none."""

from datetime import UTC, datetime, timedelta

from curator.domain.cache import cache_misses
from curator.domain.contracts import ModelProvider, Usage
from curator.domain.runs import ModelCall
from curator.services.runs import request_lines

SENT = datetime(2026, 11, 21, 9, tzinfo=UTC)
BRIEF = 26_034


def call(seconds: int, provider: ModelProvider | None, read: int, written: int, prefix: str = "a" * 64, block: str = "reveal c1 lineage", answered: bool = True) -> ModelCall:
    usage = Usage(requests=1, bytes=10, input_tokens=read + written + 900, output_tokens=800, seconds=7.0, sandbox_seconds=0.0, cost_usd=0.02, cache_read_tokens=read, cache_write_tokens=written, provider=provider)
    return ModelCall(stage="reveal", block=block, prefix_sha256=prefix, started_at=SENT + timedelta(seconds=seconds), answered=answered, usage=usage)


def causes(*calls: ModelCall) -> list[tuple[int, str]]:
    return [(miss.request, miss.cause) for miss in cache_misses(calls)]


def test_a_repair_that_reads_the_block_is_no_miss():
    assert causes(call(0, "anthropic", 0, BRIEF), call(60, "anthropic", BRIEF, 0)) == []


def test_the_first_request_of_each_block_is_no_miss_whatever_it_writes():
    assert causes(call(0, "anthropic", 0, BRIEF), call(10, "anthropic", 0, BRIEF, block="frame c1 lineage")) == []


def test_a_block_written_again_with_other_bytes_is_prefix_changed():
    assert causes(call(0, "anthropic", 0, BRIEF), call(60, "anthropic", 0, BRIEF, prefix="b" * 64)) == [(1, "prefix_changed")]


def test_a_block_written_again_by_another_provider_is_provider_changed():
    found = cache_misses((call(0, "anthropic", 0, BRIEF), call(60, "google-vertex", 0, BRIEF)))
    assert [(miss.cause, miss.written_tokens) for miss in found] == [("provider_changed", BRIEF)]
    assert "anthropic served the earlier request and google-vertex this one" in found[0].detail


def test_a_block_written_again_after_five_minutes_is_lifetime_lapsed():
    assert causes(call(0, "anthropic", 0, BRIEF), call(301, "anthropic", 0, BRIEF)) == [(1, "lifetime_lapsed")]


def test_the_lifetime_runs_from_the_latest_request_that_sent_the_block():
    assert causes(call(0, "anthropic", 0, BRIEF), call(200, "anthropic", BRIEF, 0), call(400, "anthropic", BRIEF, 0)) == []


def test_a_block_written_again_by_the_same_provider_within_the_lifetime_is_unexplained():
    assert causes(call(0, "anthropic", 0, BRIEF), call(60, "anthropic", 0, BRIEF)) == [(1, "unexplained")]


def test_the_rules_read_while_the_brief_is_written_again_is_still_a_miss():
    assert causes(call(0, "anthropic", 0, BRIEF + 4000), call(60, "google-vertex", 4000, BRIEF)) == [(1, "provider_changed")]


def test_a_request_that_failed_after_it_was_sent_is_neither_a_miss_nor_the_earlier_request():
    assert causes(call(0, "anthropic", 0, BRIEF), call(30, None, 0, 0, answered=False), call(60, "anthropic", BRIEF, 0)) == []


def test_a_reply_recorded_before_providers_were_is_never_provider_changed():
    assert causes(call(0, None, 0, BRIEF), call(60, "anthropic", 0, BRIEF)) == [(1, "unexplained")]


def test_status_shows_each_provider_the_cache_figures_and_each_miss_with_its_cause():
    lines = request_lines((call(0, "anthropic", 0, BRIEF), call(60, "google-vertex", 0, BRIEF), call(90, "google-vertex", BRIEF, 0)))
    assert lines[0] == f"  3 model requests (1 from anthropic, 2 from google-vertex), {BRIEF} tokens read from the cache, {2 * BRIEF} written"
    assert lines[1].startswith(f"  cache miss at request 2, reveal c1 lineage: provider_changed, {BRIEF} tokens written again")
    assert len(lines) == 2


def test_status_counts_the_claude_code_requests_apart_and_never_calls_their_price_a_bill():
    by_claude_code = call(60, "anthropic", BRIEF, 0).model_copy(update={"route": "claude-code"})
    lines = request_lines((call(0, "anthropic", 0, BRIEF), by_claude_code))
    assert lines[1] == "  1 request by Claude Code on the plan quota, 0.0200 US dollars at list price, not billed"
