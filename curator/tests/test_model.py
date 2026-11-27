"""The recording model stores each reply under its section 4 job key and replays it with no live model."""

from datetime import UTC, datetime

import pytest

from curator.adapters.model import POSSIBLY_BILLED, Exchange, RecordedModel, content_blocks, job_key, prefix_sha256, reply_cost, reply_provider, request_key
from curator.adapters.store import FileStore
from curator.domain.contracts import Usage
from curator.domain.drafts import BlindFinding, BlindReview
from curator.services.ports import ModelOutputInvalid, ModelRefused, ModelRequest, ReplayMiss


REQUEST = ModelRequest(stage="review_blind", system="rules", content="the plan", tail="", cached=False, block="review_blind", max_tokens=100, seconds=10.0)
REPLY = BlindReview(findings=(BlindFinding(rule="B1", verdict="yes", cites=(), note="Holds."),))
USAGE = Usage(requests=1, bytes=10, input_tokens=50, output_tokens=5, seconds=1.0, sandbox_seconds=0.0, cost_usd=0.00015, cache_read_tokens=30, cache_write_tokens=0, provider="anthropic")
SENT = datetime(2026, 11, 21, 9, tzinfo=UTC)


class OneReply:
    def __init__(self) -> None:
        self.calls = 0

    def exchange(self, request, output):
        self.calls += 1
        return Exchange(raw=REPLY.model_dump_json(), usage=USAGE)


class Failing:
    def __init__(self, error):
        self.error = error

    def exchange(self, request, output):
        raise self.error


def recorded(store, live):
    return RecordedModel(store=store, live=live, run_id="run1", model_policy_sha256="p" * 64, model_id="anthropic/claude-sonnet-5.5", now=lambda: SENT)


def test_a_reply_is_recorded_once_and_replayed_from_the_store_alone(tmp_path):
    live = OneReply()
    answer, usage = recorded(FileStore(tmp_path), live).ask(REQUEST, BlindReview)
    assert answer == REPLY and usage == USAGE
    replayed, _ = recorded(FileStore(tmp_path), None).ask(REQUEST, BlindReview)
    assert replayed == REPLY and live.calls == 1


def test_replay_refuses_a_request_it_never_recorded(tmp_path):
    with pytest.raises(ReplayMiss):
        recorded(FileStore(tmp_path), None).ask(REQUEST, BlindReview)


def test_the_job_key_changes_with_the_prompt_the_policy_the_model_and_the_input():
    base = request_key(REQUEST, BlindReview, "p" * 64, "m")
    assert request_key(REQUEST.__class__(**{**REQUEST.__dict__, "system": "other rules"}), BlindReview, "p" * 64, "m") != base
    assert request_key(REQUEST, BlindReview, "q" * 64, "m") != base
    assert request_key(REQUEST, BlindReview, "p" * 64, "n") != base
    assert request_key(REQUEST.__class__(**{**REQUEST.__dict__, "content": "another plan"}), BlindReview, "p" * 64, "m") != base
    assert job_key("s", ("b", "a"), "p", "q", "m") == job_key("s", ("a", "b"), "p", "q", "m")


@pytest.mark.parametrize("error", [ModelOutputInvalid("the stage passed its 10 seconds"), ModelRefused("the model declined")])
def test_a_request_that_fails_after_it_was_sent_is_logged_as_possibly_billed(tmp_path, error):
    store = FileStore(tmp_path)
    with pytest.raises(type(error)) as raised:
        recorded(store, Failing(error)).ask(REQUEST, BlindReview)
    assert raised.value is error
    (call,) = store.calls("run1")
    assert (call.stage, call.answered, call.usage, call.started_at) == ("review_blind", False, POSSIBLY_BILLED, SENT)


def test_cost_counts_cache_reads_and_writes_from_the_price_table(policy):
    price = policy.price()
    assert reply_cost(price, 1_000_000, 0, 0, 0) == price.input_per_million
    assert reply_cost(price, 0, 1_000_000, 1_000_000, 1_000_000) == price.cache_read_per_million + price.cache_write_per_million + price.output_per_million


def test_the_job_key_holds_the_content_and_tail_as_one_text_so_splitting_them_keeps_recorded_replies():
    whole = ModelRequest(stage="frame", system="rules", content="brief\n\nrepair", tail="", cached=False, block="frame", max_tokens=100, seconds=10.0)
    split = ModelRequest(stage="frame", system="rules", content="brief", tail="\n\nrepair", cached=True, block="frame c1 lineage", max_tokens=100, seconds=10.0)
    assert request_key(whole, BlindReview, "p", "m") == request_key(split, BlindReview, "p", "m")
    assert content_blocks(split) == [{"type": "text", "text": "brief", "cache_control": {"type": "ephemeral"}}, {"type": "text", "text": "\n\nrepair"}]


def test_each_live_request_is_journalled_with_its_block_prefix_time_and_figures_and_a_replay_journals_none(tmp_path):
    store = FileStore(tmp_path)
    recorded(store, OneReply()).ask(REQUEST, BlindReview)
    recorded(store, None).ask(REQUEST, BlindReview)
    (call,) = store.calls("run1")
    assert (call.stage, call.block, call.prefix_sha256, call.started_at, call.answered) == ("review_blind", "review_blind", prefix_sha256(REQUEST), SENT, True)
    assert (call.usage.cache_read_tokens, call.usage.provider) == (30, "anthropic")


def test_the_cached_prefix_holds_the_content_only_when_the_request_caches_it():
    brief = ModelRequest(stage="frame", system="rules", content="brief", tail="", cached=True, block="frame c1 lineage", max_tokens=100, seconds=10.0)
    repair = ModelRequest(stage="frame", system="rules", content="brief", tail="\n\nrepair", cached=True, block="frame c1 lineage", max_tokens=100, seconds=10.0)
    uncached = ModelRequest(stage="frame", system="rules", content="brief", tail="", cached=False, block="frame", max_tokens=100, seconds=10.0)
    other = ModelRequest(stage="frame", system="rules", content="another brief", tail="", cached=False, block="frame", max_tokens=100, seconds=10.0)
    assert prefix_sha256(brief) == prefix_sha256(repair) != prefix_sha256(uncached) == prefix_sha256(other)


def test_the_provider_is_read_from_the_reply_s_id():
    assert reply_provider("msg_01XFDUDYJgAACzvnptvVoYEL") == "anthropic"
    assert reply_provider("msg_vrtx_01Hb3c") == "google-vertex"
    assert reply_provider("msg_bdrk_01Hb3c") == "amazon-bedrock"
    assert reply_provider("gen-1732186000-abc") == "other"
