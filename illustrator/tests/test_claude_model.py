"""The plan and the review as the `claude` binary gets them, and the cache in front of it."""

import json

import pytest
from inference.contracts import RequestFailed
from inference.fake_claude import fake_claude, reply

from illustrator.adapters.cache import CachedReply, ResponseCache
from illustrator.adapters.claude_model import ClaudeModel, plan_parts, read_plan, reply_key, review_parts
from illustrator.adapters.policy import load_policy
from illustrator.domain.budget import PLAN_MAX_TOKENS, REVIEW_MAX_TOKENS
from illustrator.domain.outcome import Record
from illustrator.domain.plan import FlatPlanAnswer, Plan, PlanAnswer, Undrawn
from illustrator.domain.protocols import PlanBrief, ReviewBrief
from illustrator.domain.review import ReviewAnswers
from tests.conftest import recorded_plan


PLAN = PlanBrief(system="rules", case="<case/>", feedback=("R4: too wide",), previous='{"layout": "flow"}')
REVIEW = ReviewBrief(system="review rules", case="<case/>", plan='{"layout": "flow"}')
PLAN_KEY = "55eacfd31368c76af33189c92ef293a167c99d4827dc06a137a368b3f73a2612"
REVIEW_KEY = "2bdc409a7467badbdb943a338750c1bc14229845a15ea99aa4ecb69dd998b2ea"
ANSWER = PlanAnswer(kind="plan", plan=recorded_plan("shared-ssl-context"), undrawn=None)
FLAT = FlatPlanAnswer(kind="plan", rule=None, reason=None, **{name: value for name, value in recorded_plan("shared-ssl-context")})
NO_DRAWING = FlatPlanAnswer(kind="undrawn", layout=None, label=None, parts=(), rows=(), wires=(), scenes=(), rule="R11", reason="A recursion.")


@pytest.fixture
def signed_in(tmp_path, monkeypatch):
    def script(frames):
        fake = fake_claude(tmp_path / "bin", frames)
        monkeypatch.setenv("PATH", f"{fake.folder}:/usr/bin:/bin")
        monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "token")
        for name in ("OPEN_ROUTER_API_KEY", "ANTHROPIC_API_KEY", "OPENAI_API_KEY"):
            monkeypatch.setenv(name, "planted")
        return fake

    return script


def model(tmp_path) -> ClaudeModel:
    return ClaudeModel(policy=load_policy(), cache=ResponseCache(tmp_path / "cache"), clock=lambda: 0.0)


def prompt_of(seen: dict) -> str:
    content = seen["message"]["content"]
    if isinstance(content, str):
        return content
    return "".join(block["text"] for block in content)


def test_the_plan_is_asked_of_sonnet_at_medium_effort_with_its_cap_and_no_key_of_the_shell(signed_in, tmp_path):
    fake = signed_in(reply(FLAT.model_dump_json()))
    found = model(tmp_path).plan(PLAN, 45.0)
    seen = fake.seen()
    assert (seen["options"]["--model"], seen["options"]["--effort"], seen["system"]) == ("claude-sonnet-5-5", "medium", "rules")
    assert seen["environment"]["CLAUDE_CODE_MAX_OUTPUT_TOKENS"] == str(PLAN_MAX_TOKENS)
    assert "planted" not in seen["environment"].values()
    prompt = prompt_of(seen)
    assert prompt.startswith('<case/>\n\n<previous_plan>\n{"layout": "flow"}\n</previous_plan>\n\n<feedback>')
    assert "R4: too wide" in prompt and "change nothing the reasons do not touch" in prompt
    assert (found.answer, found.usage.input_tokens, found.usage.output_tokens) == (ANSWER, 3412, 80)


def test_the_review_carries_the_case_and_the_plan_and_its_own_cap(signed_in, tmp_path):
    fake = signed_in(reply(ReviewAnswers(answers=()).model_dump_json()))
    model(tmp_path).review(REVIEW, 25.0)
    seen = fake.seen()
    assert (seen["system"], prompt_of(seen)) == ("review rules", '<case/>\n\n<plan>\n{"layout": "flow"}\n</plan>')
    assert seen["environment"]["CLAUDE_CODE_MAX_OUTPUT_TOKENS"] == str(REVIEW_MAX_TOKENS)


def test_an_unchanged_request_is_answered_from_the_cache_with_no_second_process(signed_in, tmp_path):
    fake = signed_in(reply(FLAT.model_dump_json()))
    first = model(tmp_path).plan(PLAN, 45.0)
    again = model(tmp_path).plan(PLAN, 45.0)
    assert (again.answer, again.usage.output_tokens, fake.attempts()) == (first.answer, 0, 1)


def test_a_reply_cached_through_openrouter_still_answers(tmp_path):
    """The two keys were computed by the code that ran on OpenRouter."""
    policy = load_policy()
    assert reply_key(policy, PLAN.system, plan_parts(PLAN), PlanAnswer, PLAN_MAX_TOKENS) == PLAN_KEY
    assert reply_key(policy, REVIEW.system, review_parts(REVIEW), ReviewAnswers, REVIEW_MAX_TOKENS) == REVIEW_KEY
    asked = model(tmp_path)
    asked.cache.put(PLAN_KEY, CachedReply(output=ANSWER.model_dump_json(), input_tokens=1, output_tokens=1))
    assert asked.plan(PLAN, 45.0).answer == ANSWER


def test_a_reply_that_breaks_its_schema_fails_once_and_is_not_cached(signed_in, tmp_path):
    fake = signed_in(reply('{"kind": "perhaps"}'))
    with pytest.raises(RequestFailed) as raised:
        model(tmp_path).plan(PLAN, 45.0)
    assert (raised.value.kind, fake.attempts(), (tmp_path / "cache").exists()) == ("schema_broken", 1, False)


def test_a_record_of_a_run_that_fell_silent_on_openrouter_still_loads():
    old = {"rulebook": 2, "outcome": {"kind": "out_of_time", "case": "a", "stage": "plan", "silent": True, "timings": [], "sent_back": []}}
    assert Record.model_validate_json(json.dumps(old)).outcome.silent


def test_the_plan_is_asked_for_with_its_own_fields_at_the_top_level(signed_in, tmp_path):
    """Nested in one object, live replies often lacked that object's last brace."""
    fake = signed_in(reply(FLAT.model_dump_json()))
    model(tmp_path).plan(PLAN, 45.0)
    asked = json.loads(fake.seen()["options"]["--json-schema"])["properties"]
    assert set(Plan.model_fields) <= set(asked) and "plan" not in asked


def test_an_undrawn_answer_keeps_its_rule_and_a_half_filled_one_holds_nothing():
    assert NO_DRAWING.answer() == PlanAnswer(kind="undrawn", plan=None, undrawn=Undrawn(rule="R11", reason="A recursion."))
    assert NO_DRAWING.model_copy(update={"rule": None}).answer().undrawn is None
    assert FLAT.model_copy(update={"layout": None}).answer().plan is None


def test_a_field_left_out_reads_as_null_or_none(signed_in, tmp_path):
    """Live reviews left `url` out of a line's citation, and broke the schema for it."""
    cite = {"kind": "line", "path": "a.py", "side": "new", "text": "x = 1"}
    signed_in(reply(json.dumps({"answers": [{"rule": "R3", "verdict": "yes", "reason": "Holds.", "cites": [cite]}, {"rule": "R4", "verdict": "yes", "reason": "Holds."}]})))
    first, second = model(tmp_path).review(REVIEW, 25.0).answers.answers
    assert (first.cites[0].url, first.cites[0].view, second.cites) == (None, None, ())


def test_an_undrawn_reply_may_hold_its_rule_and_reason_alone_and_an_empty_plan_is_none():
    assert read_plan('{"kind": "undrawn", "rule": "R11", "reason": "A recursion."}') == NO_DRAWING.answer()
    assert read_plan('{"kind": "plan", "layout": "flow", "label": "Nothing"}').plan is None


def test_a_review_whose_list_lost_its_last_bracket_is_read_and_cached_whole(signed_in, tmp_path):
    answers = '[{"rule": "R4", "verdict": "yes", "reason": "It says `a[0]` and \\"{\\".", "cites": []}'
    fake = signed_in(reply(json.dumps({"answers": answers})))
    first = model(tmp_path).review(REVIEW, 25.0)
    again = model(tmp_path).review(REVIEW, 25.0)
    assert first.answers.answers[0].reason == 'It says `a[0]` and "{".'
    assert (first.usage.output_tokens, again.answers, fake.attempts()) == (80, first.answers, 1)
