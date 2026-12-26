"""The recording model stores each reply under its section 4 job key and replays it with no live model."""

from dataclasses import dataclass, field
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from curator.adapters.model import Exchange, OpenRouterModel, RecordedModel, content_blocks, job_key, prefix_sha256, reply_cost, reply_provider, request_key
from curator.adapters.store import FileStore
from curator.domain.contracts import Usage
from curator.domain.drafts import BlindFinding, BlindReview
from curator.domain.policy import Price
from curator.services.ports import ModelOutputInvalid, ModelRequest, ReplayMiss


REQUEST = ModelRequest(stage="review_blind", system="rules", content="the plan", tail="", cached=False, block="review_blind", max_tokens=100, seconds=10.0)
REPLY = BlindReview(findings=(BlindFinding(rule="B1", verdict="yes", cites=(), note="Holds."),))
USAGE = Usage(requests=1, bytes=10, input_tokens=50, output_tokens=5, seconds=1.0, sandbox_seconds=0.0, cost_usd=0.00015, cache_read_tokens=30, cache_write_tokens=0, provider="anthropic")
SENT = datetime(2026, 11, 21, 9, tzinfo=UTC)


class OneReply:
    route = "openrouter"

    def __init__(self) -> None:
        self.calls = 0

    def exchange(self, request, output):
        self.calls += 1
        return Exchange(raw=REPLY.model_dump_json(), usage=USAGE)


class Failing:
    route = "openrouter"

    def exchange(self, request, output):
        raise ModelOutputInvalid("the stage passed its 10 seconds", "timed_out")


PRICE = Price(input_per_million=2.0, output_per_million=10.0, cache_read_per_million=0.1, cache_write_per_million=2.5)


def recorded(store, live):
    return RecordedModel(store=store, live=live, run_id="run1", model_policy_sha256="p" * 64, model_id="anthropic/claude-sonnet-5.5", price=PRICE, now=lambda: SENT)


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


def test_a_request_that_fails_after_it_was_sent_is_logged_as_possibly_billed(tmp_path):
    store = FileStore(tmp_path)
    with pytest.raises(ModelOutputInvalid):
        recorded(store, Failing()).ask(REQUEST, BlindReview)
    (call,) = store.calls("run1")
    assert (call.stage, call.answered, call.usage.requests, call.started_at) == ("review_blind", False, 1, SENT)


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


@dataclass
class Stream:
    """A finished stream that yields no events and returns one message."""

    message: object

    def __enter__(self):
        return self

    def __exit__(self, *raised):
        return False

    def __iter__(self):
        return iter(())

    def get_final_message(self):
        return self.message


@dataclass
class Client:
    """Stands in for the Anthropic client: keeps each stream's arguments and answers with one message."""

    message: object
    sent: list[dict] = field(default_factory=list)

    def with_options(self, timeout, max_retries):
        return self

    @property
    def beta(self):
        return self

    @property
    def messages(self):
        return self

    def stream(self, **arguments):
        self.sent.append(arguments)
        return Stream(self.message)


def message(message_id: str) -> SimpleNamespace:
    usage = SimpleNamespace(input_tokens=900, output_tokens=80, cache_read_input_tokens=26_034, cache_creation_input_tokens=0)
    text = SimpleNamespace(type="text", text=REPLY.model_dump_json())
    return SimpleNamespace(id=message_id, usage=usage, content=[text], stop_reason="end_turn")


def test_every_request_names_anthropic_first_with_fallback_and_each_reply_records_its_provider_and_cache(policy):
    client = Client(message=message("msg_vrtx_01Hb3c"))
    live = OpenRouterModel(client=client, policy=policy.model, routing=policy.routing, price=policy.price(), clock=lambda: 0.0)
    found = live.exchange(REQUEST, BlindReview)
    assert client.sent[0]["extra_body"] == {"provider": {"order": ["anthropic"], "allow_fallbacks": True}}
    assert (found.usage.provider, found.usage.cache_read_tokens, found.usage.cache_write_tokens, found.usage.input_tokens) == ("google-vertex", 26_034, 0, 26_934)
