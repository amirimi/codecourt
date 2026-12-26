"""A failed reply is journalled with its kind and charged at the usage it reports, or at what its request reserved when
it reports none, so a run's spend counts what its failures used."""

from datetime import UTC, datetime

import pytest

from curator.adapters.model import RecordedModel
from curator.adapters.store import FileStore
from curator.domain.contracts import Composition, Usage
from curator.domain.drafts import BlindReview
from curator.domain.outcome import Abstain
from curator.domain.runs import ModelCall
from curator.services.charging import failed_usage, reserved_tokens
from curator.services.compose.plan import plan
from curator.services.ports import ModelOutputInvalid, ModelRefused, ModelRequest
from tests.composing import composer, scripted
from tests.test_compose import BLIND_YES, SITUATION, claims_of, first_material, frame_answer, reveal_answer, review_yes

REQUEST = ModelRequest(stage="frame", system="r" * 300, content="c" * 600, tail="t" * 300, cached=False, block="frame", max_tokens=4_000, seconds=10.0)
REPORTED = Usage(requests=1, bytes=0, input_tokens=900, output_tokens=4_000, seconds=9.0, sandbox_seconds=0.0, cost_usd=0.0418, provider="anthropic")
SENT = datetime(2026, 12, 26, 9, tzinfo=UTC)


class Raising:
    route = "claude-code"

    def __init__(self, failed: Exception) -> None:
        self.failed = failed

    def exchange(self, request, output):
        raise self.failed


def journalled(tmp_path, policy, failed: Exception) -> ModelCall:
    store = FileStore(tmp_path)
    model = RecordedModel(store=store, live=Raising(failed), run_id="run1", model_policy_sha256="p", model_id="m", price=policy.price(), now=lambda: SENT)
    with pytest.raises(type(failed)):
        model.ask(REQUEST, BlindReview)
    (call,) = store.calls("run1")
    return call


def test_a_failure_that_reports_its_usage_is_journalled_at_that_usage(tmp_path, policy):
    call = journalled(tmp_path, policy, ModelOutputInvalid("the reply ran out of tokens", "truncated", REPORTED))
    assert (call.answered, call.failure, call.usage) == (False, "truncated", REPORTED)


def test_a_failure_that_reports_no_usage_is_journalled_at_what_its_request_reserved(tmp_path, policy):
    call = journalled(tmp_path, policy, ModelOutputInvalid("the stage passed its 10 seconds", "timed_out"))
    price = policy.price()
    assert reserved_tokens(REQUEST) == (400, 1_000)
    assert (call.failure, call.usage.input_tokens, call.usage.output_tokens) == ("timed_out", 400, 1_000)
    assert call.usage.cost_usd == pytest.approx((400 * price.input_per_million + 1_000 * price.output_per_million) / 1_000_000)


def test_a_refusal_is_journalled_too(tmp_path, policy):
    call = journalled(tmp_path, policy, ModelRefused("the model declined the request", REPORTED))
    assert (call.answered, call.failure, call.usage) == (False, "refused", REPORTED)


def test_a_call_recorded_before_failures_were_named_loads_without_one():
    earlier = {"stage": "frame", "block": "frame", "prefix_sha256": "a" * 64, "started_at": "2026-12-05T09:00:00Z", "answered": False, "usage": {"requests": 1, "bytes": 0, "input_tokens": 0, "output_tokens": 0, "seconds": 0.0, "sandbox_seconds": 0.0, "cost_usd": 0.0}}
    assert ModelCall.model_validate(earlier).failure is None


class FailingFirst:
    """Fails the first request of one stage and answers every other from the script."""

    def __init__(self, inner, stage: str, failed: Exception) -> None:
        self.inner, self.stage, self.failed = inner, stage, failed
        self.pending = True

    def ask(self, request, output):
        if self.pending and request.stage == self.stage:
            self.pending = False
            raise self.failed
        return self.inner.ask(request, output)


def script(claims):
    return scripted({
        "frame": [frame_answer(132, SITUATION)],
        "review_blind": [BLIND_YES],
        "reveal": [reveal_answer(claims, "An explicit port counts as a new origin.")],
        "review_reveal": [review_yes(14)],
    })


def test_the_episode_s_meter_and_its_composition_count_a_failed_reply(policy, limits):
    found = first_material()
    clean = composer(script(claims_of(found)), policy, limits)
    plan(found, clean)
    failing = composer(FailingFirst(script(claims_of(found)), "frame", ModelOutputInvalid("the reply ran out of tokens", "truncated", REPORTED)), policy, limits)
    composed = plan(found, failing)
    assert isinstance(composed, Composition), composed
    assert failing.meter.cost_usd == pytest.approx(clean.meter.cost_usd + REPORTED.cost_usd)
    assert failing.meter.model_requests == clean.meter.model_requests + 1
    assert composed.usage.cost_usd == pytest.approx(failing.meter.cost_usd)


def test_a_refused_request_is_charged_before_the_journey_stops(policy, limits):
    found = first_material()
    refusing = composer(FailingFirst(script(claims_of(found)), "frame", ModelRefused("the model declined the request", REPORTED)), policy, limits)
    stopped = plan(found, refusing)
    assert isinstance(stopped, Abstain) and stopped.reason == "model_refused"
    assert refusing.meter.cost_usd == pytest.approx(REPORTED.cost_usd)


def test_the_charge_of_a_failure_prefers_what_the_reply_reported(policy):
    assert failed_usage(policy.price(), REQUEST, ModelRefused("declined", REPORTED)) == REPORTED
