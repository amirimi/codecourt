from dataclasses import dataclass, field
from types import SimpleNamespace

import anthropic
import httpx2
import pytest

from illustrator.adapters.anthropic_model import AnthropicPlanner, AnthropicReviewer, Streamer, openrouter_client
from illustrator.adapters.cache import ResponseCache
from illustrator.domain.errors import ModelOutputInvalid, ModelRefused, ModelSilent, ModelTimedOut
from illustrator.domain.plan import PlanAnswer
from illustrator.domain.protocols import PlanBrief, ReviewBrief
from illustrator.domain.review import ReviewAnswers
from tests.conftest import recorded_plan


@dataclass
class Clock:
    now: float = 0.0

    def __call__(self) -> float:
        return self.now


@dataclass
class FakeStream:
    clock: Clock
    message: SimpleNamespace
    events: int = 3
    tick: float = 1.0
    error: Exception | None = None
    closed: bool = False

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self.closed = True
        return False

    def __iter__(self):
        for _ in range(self.events):
            self.clock.now += self.tick
            if self.error is not None:
                raise self.error
            yield SimpleNamespace(type="ping")

    def get_final_message(self):
        return self.message


@dataclass
class FakeClient:
    stream: FakeStream
    options: list[dict] = field(default_factory=list)
    requests: list[dict] = field(default_factory=list)

    def with_options(self, **options):
        self.options.append(options)
        return self

    @property
    def beta(self):
        return SimpleNamespace(messages=SimpleNamespace(stream=self.open))

    def open(self, **request):
        self.requests.append(request)
        return self.stream


def message(parsed, stop_reason="end_turn", stop_details=None):
    return SimpleNamespace(stop_reason=stop_reason, stop_details=stop_details, parsed_output=parsed, usage=SimpleNamespace(input_tokens=21_000, output_tokens=3_400))


def planner(tmp_path, stream: FakeStream) -> tuple[AnthropicPlanner, FakeClient]:
    client = FakeClient(stream=stream)
    return AnthropicPlanner(Streamer(client=client, cache=ResponseCache(tmp_path), clock=stream.clock)), client


def answer() -> PlanAnswer:
    return PlanAnswer(kind="plan", plan=recorded_plan("shared-ssl-context"), undrawn=None)


BRIEF = PlanBrief(system="rules", case="<case/>", feedback=("R4: too wide",), previous='{"layout": "flow"}')


def test_the_plan_request_is_sonnet_at_medium_effort_with_a_cached_prefix_and_its_caps(tmp_path):
    clock = Clock()
    model, client = planner(tmp_path, FakeStream(clock=clock, message=message(answer())))
    reply = model.plan(BRIEF, 45.0)
    request = client.requests[0]
    assert request["model"] == "anthropic/claude-sonnet-5.5"
    assert request["max_tokens"] == 8_000
    assert request["output_config"] == {"effort": "medium"}
    assert request["output_format"] is PlanAnswer
    assert "betas" not in request and "fallbacks" not in request
    assert request["system"] == [{"type": "text", "text": "rules", "cache_control": {"type": "ephemeral"}}]
    blocks = [block["text"] for block in request["messages"][0]["content"]]
    assert blocks[:2] == ["<case/>", '<previous_plan>\n{"layout": "flow"}\n</previous_plan>']
    assert "R4: too wide" in blocks[2] and "change nothing the reasons do not touch" in blocks[2]
    timeout = client.options[0]["timeout"]
    assert (timeout.read, timeout.connect, client.options[0]["max_retries"]) == (15.0, 5.0, 0)
    assert (reply.usage.input_tokens, reply.usage.output_tokens, reply.usage.seconds) == (21_000, 3_400, 3.0)


def test_an_unchanged_request_is_answered_from_the_cache_with_no_call(tmp_path):
    clock = Clock()
    model, client = planner(tmp_path, FakeStream(clock=clock, message=message(answer())))
    first = model.plan(BRIEF, 45.0)
    again = model.plan(BRIEF, 45.0)
    assert len(client.requests) == 1
    assert again.answer == first.answer
    assert again.usage.output_tokens == 0


def test_a_stage_that_runs_past_its_seconds_is_cut_and_its_stream_closed(tmp_path):
    stream = FakeStream(clock=Clock(), message=message(answer()), events=100, tick=1.0)
    model, _ = planner(tmp_path, stream)
    with pytest.raises(ModelTimedOut):
        model.plan(BRIEF, 45.0)
    assert stream.closed
    assert stream.clock.now == 46.0


def test_fifteen_silent_seconds_end_the_stage(tmp_path):
    silence = anthropic.APITimeoutError(request=httpx2.Request("POST", "https://api.anthropic.com/v1/messages"))
    model, _ = planner(tmp_path, FakeStream(clock=Clock(), message=message(answer()), error=silence))
    with pytest.raises(ModelSilent):
        model.plan(BRIEF, 45.0)


@pytest.mark.parametrize(
    ("final", "error"),
    [
        (message(None, stop_reason="refusal", stop_details=SimpleNamespace(category="cyber")), ModelRefused),
        (message(None, stop_reason="max_tokens"), ModelOutputInvalid),
        (message(None), ModelOutputInvalid),
    ],
)
def test_a_refusal_a_cut_reply_or_no_reply_is_named(tmp_path, final, error):
    model, _ = planner(tmp_path, FakeStream(clock=Clock(), message=final))
    with pytest.raises(error):
        model.plan(BRIEF, 45.0)


def test_the_review_request_carries_the_case_and_the_plan_and_its_own_cap(tmp_path):
    clock = Clock()
    stream = FakeStream(clock=clock, message=message(ReviewAnswers(answers=())))
    client = FakeClient(stream=stream)
    reviewer = AnthropicReviewer(Streamer(client=client, cache=ResponseCache(tmp_path), clock=clock))
    reviewer.review(ReviewBrief(system="review rules", case="<case/>", plan='{"layout": "flow"}'), 25.0)
    request = client.requests[0]
    assert request["max_tokens"] == 3_000
    assert request["output_format"] is ReviewAnswers
    assert [block["text"] for block in request["messages"][0]["content"]] == ["<case/>", '<plan>\n{"layout": "flow"}\n</plan>']


def test_the_client_sends_only_the_openrouter_key_even_beside_an_anthropic_key(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-not-for-openrouter")
    client = openrouter_client("sk-or-owner")
    assert str(client.base_url).rstrip("/") == "https://openrouter.ai/api"
    assert client.auth_headers == {"Authorization": "Bearer sk-or-owner"}
