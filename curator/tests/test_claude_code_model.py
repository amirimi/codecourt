"""The Claude route sends a stage through the owner's `claude` binary, prices the reply at list price, and turns every
way of failing into the Model port's own. What the binary sees of the shell is held by the `inference` package's tests."""

from datetime import UTC, datetime, timedelta

import pytest
from inference.contracts import SignInRefused
from inference.fake_claude import fake_claude, refusal, rejected, reply, result

from curator.adapters.model import UNKNOWN_RESET, ClaudeSubscription, Exchange, RecordedModel, reply_cost, reset_text
from curator.adapters.store import FileStore
from curator.cli import main, parser
from curator.commands.evals import eval_model
from curator.commands.wiring import CommandStopped, live_model
from curator.domain.contracts import Usage
from curator.domain.drafts import BlindFinding, BlindReview
from curator.domain.runs import ModelCall
from curator.services.eval import stage_costs, stage_line
from curator.services.ports import ModelLimited, ModelOutputInvalid, ModelRefused, ModelRequest


REQUEST = ModelRequest(stage="review_blind", system="the rules", content="the plan", tail="the repair", cached=True, block="review_blind", max_tokens=900, seconds=20.0)
REPLY = BlindReview(findings=(BlindFinding(rule="B1", verdict="yes", cites=(), note="Holds."),))
SENT = datetime(2026, 12, 5, 9, tzinfo=UTC)
LIMITED = result(is_error=True, result="You've hit your limit", api_error_status=429)


@pytest.fixture
def signed_in(tmp_path, monkeypatch):
    """Puts a scripted `claude` on PATH beside a token."""

    def script(frames):
        fake = fake_claude(tmp_path / "bin", frames)
        monkeypatch.setenv("PATH", f"{fake.folder}:/usr/bin:/bin")
        monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "sk-ant-oat01-token")
        return fake

    return script


def model(policy) -> ClaudeSubscription:
    return ClaudeSubscription(model="claude-sonnet-5-5", effort=policy.model.effort, price=policy.price(), clock=lambda: 0.0)


def listed_cost(policy) -> float:
    return round(reply_cost(policy.price(), 12, 3000, 400, 80), 6)


def test_a_reply_becomes_an_exchange_with_its_cache_figures_and_list_price(signed_in, policy):
    signed_in(reply(REPLY.model_dump_json()))
    found = model(policy).exchange(REQUEST, BlindReview)
    assert found.raw == REPLY.model_dump_json()
    assert (found.usage.provider, found.usage.input_tokens, found.usage.cache_read_tokens, found.usage.cache_write_tokens, found.usage.cost_usd) == ("anthropic", 3412, 3000, 400, listed_cost(policy))


def test_a_refusal_raises_model_refused_with_its_usage(signed_in, policy):
    signed_in(refusal())
    with pytest.raises(ModelRefused) as raised:
        model(policy).exchange(REQUEST, BlindReview)
    assert raised.value.usage is not None and raised.value.usage.cost_usd == listed_cost(policy)


def test_a_reply_that_breaks_its_schema_is_invalid_and_keeps_its_usage(signed_in, policy):
    signed_in(reply('{"findings": "none"}'))
    with pytest.raises(ModelOutputInvalid, match="BlindReview") as raised:
        model(policy).exchange(REQUEST, BlindReview)
    assert raised.value.failure == "schema_broken"
    assert raised.value.usage is not None and raised.value.usage.cost_usd == listed_cost(policy)


def test_a_failure_the_binary_counted_no_tokens_for_reports_no_usage(signed_in, policy):
    signed_in([result(is_error=True, result="API Error: 529", api_error_status=529)])
    with pytest.raises(ModelOutputInvalid) as raised:
        model(policy).exchange(REQUEST, BlindReview)
    assert (raised.value.failure, raised.value.usage) == ("unavailable", None)


def test_the_usage_limit_raises_model_limited_with_its_reset_time_and_records_no_call(signed_in, policy, tmp_path):
    resets = datetime.now(UTC) + timedelta(hours=3)
    signed_in([rejected(resets.timestamp()), LIMITED])
    store = FileStore(tmp_path / "store")
    recorded = RecordedModel(store=store, live=model(policy), run_id="run", model_policy_sha256="p", model_id="m", price=policy.price(), now=lambda: SENT)
    with pytest.raises(ModelLimited) as raised:
        recorded.ask(REQUEST, BlindReview)
    assert raised.value.resets in {reset_text(resets), reset_text(resets + timedelta(minutes=1)), reset_text(resets - timedelta(minutes=1))}
    assert store.calls("run") == ()


def test_a_limit_with_no_reset_time_says_so():
    assert reset_text(None) == UNKNOWN_RESET


class ViaClaudeCode:
    route = "claude-code"

    def exchange(self, request, output):
        return Exchange(raw=REPLY.model_dump_json(), usage=Usage(requests=1, bytes=10, input_tokens=5, output_tokens=5, seconds=1.0, sandbox_seconds=0.0, cost_usd=0.001, provider="anthropic"))


def test_each_journalled_call_names_its_route_and_a_reply_replays_whichever_route_recorded_it(tmp_path, policy):
    store = FileStore(tmp_path)
    recording = RecordedModel(store=store, live=ViaClaudeCode(), run_id="run1", model_policy_sha256="p" * 64, model_id="anthropic/claude-sonnet-5.5", price=policy.price(), now=lambda: SENT)
    recording.ask(REQUEST, BlindReview)
    assert [call.route for call in store.calls("run1")] == ["claude-code"]
    replaying = RecordedModel(store=FileStore(tmp_path), live=None, run_id="run2", model_policy_sha256="p" * 64, model_id="anthropic/claude-sonnet-5.5", price=policy.price(), now=lambda: SENT)
    assert replaying.ask(REQUEST, BlindReview)[0] == REPLY


def test_a_call_recorded_before_routes_loads_as_openrouter():
    earlier = {"stage": "frame", "block": "frame", "prefix_sha256": "a" * 64, "started_at": "2026-11-21T09:00:00Z", "answered": True, "usage": {"requests": 1, "bytes": 1, "input_tokens": 1, "output_tokens": 1, "seconds": 1.0, "sandbox_seconds": 0.0, "cost_usd": 0.0}}
    assert ModelCall.model_validate(earlier).route == "openrouter"


def test_an_eval_stage_keeps_each_route_apart_and_its_line_says_claude_code_is_not_billed():
    usage = Usage(requests=1, bytes=1, input_tokens=1, output_tokens=1, seconds=1.0, sandbox_seconds=0.0, cost_usd=0.01, provider="anthropic")
    calls = tuple(ModelCall(stage="frame", block="frame", prefix_sha256="a" * 64, started_at=SENT, answered=True, usage=usage, route=route) for route in ("openrouter", "claude-code"))
    stages = stage_costs(calls)
    assert [(stage.stage, stage.route) for stage in stages] == [("frame", "claude-code"), ("frame", "openrouter")]
    assert stage_line(1, stages[0]).endswith("0.0100 US dollars at list price on the Claude Code plan quota, not billed, 0 tokens read from the cache, 0 written")
    assert stage_line(1, stages[1]) == "  build 1 frame: 1 requests, 0.0100 US dollars, 0 tokens read from the cache, 0 written"


def test_the_cli_builds_the_claude_route_from_its_own_credential_alone(signed_in, policy, monkeypatch):
    signed_in([])
    for name in ("OPEN_ROUTER_API_KEY", "ANTHROPIC_API_KEY", "OPENAI_API_KEY"):
        monkeypatch.setenv(name, "planted")
    monkeypatch.delenv("CLAUDE_CODE_OAUTH_TOKEN")
    assert live_model(policy, "claude-code") is None
    with pytest.raises(CommandStopped, match="CLAUDE_CODE_OAUTH_TOKEN"):
        eval_model(True, policy, "claude-code")
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "sk-ant-oat01-token")
    found = live_model(policy, "claude-code")
    assert isinstance(found, ClaudeSubscription) and found.model == "claude-sonnet-5-5"


@pytest.mark.parametrize("path", ["/nonexistent", "bin"], ids=["missing", "relative"])
def test_the_claude_route_stops_when_no_absolute_path_entry_holds_the_binary(signed_in, policy, monkeypatch, tmp_path, path):
    signed_in([])
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PATH", path)
    with pytest.raises(CommandStopped, match="claude binary"):
        live_model(policy, "claude-code")


COMMANDS = (["build", "p", "f", "--tree", "t", "--codecourt", "l"], ["run", "p", "--tree", "t", "--codecourt", "l"], ["eval", "r"], ["record", "reference", "--codecourt", "l"])


def test_every_command_that_calls_the_model_defaults_to_claude_and_takes_no_openrouter(capsys):
    for command in COMMANDS:
        assert parser().parse_args(command).via == "claude-code"
        with pytest.raises(SystemExit):
            parser().parse_args([*command, "--via", "openrouter"])


def test_a_refused_sign_in_ends_the_command_with_what_the_route_said(monkeypatch, capsys):
    def refused(arguments):
        raise SignInRefused("the token expired")

    monkeypatch.setattr("curator.cli.run_status", refused)
    assert main(["status"]) == 2
    assert "the token expired" in capsys.readouterr().err
