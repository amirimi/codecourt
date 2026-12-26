"""The Claude Code route runs the published `claude` binary once per request, with nothing of the owner's shell or
settings but the token, and turns its JSON result into the same exchange the OpenRouter route returns."""

import json
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

from curator.adapters.model import ClaudeCodeModel, Exchange, OpenRouterModel, RecordedModel, reply_cost
from curator.adapters.store import FileStore
from curator.cli import parser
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
USAGE = {"input_tokens": 12, "output_tokens": 80, "cache_read_input_tokens": 3000, "cache_creation_input_tokens": 400}
FAKE = f"""#!{sys.executable}
import json, os, sys, time
from pathlib import Path
here = Path(__file__).parent
given = json.loads((here / "given.json").read_text())
arguments = sys.argv[1:]
system = Path(arguments[arguments.index("--system-prompt-file") + 1]).read_text()
seen = {{"arguments": arguments, "stdin": sys.stdin.read(), "environment": dict(os.environ), "workdir": sorted(os.listdir(".")), "system": system}}
(here / "seen.json").write_text(json.dumps(seen))
time.sleep(given["sleep"])
sys.stdout.write(given["stdout"])
sys.stderr.write(given["stderr"])
sys.exit(given["exit"])
"""


def result(**fields: object) -> str:
    found: dict[str, object] = {"type": "result", "subtype": "success", "is_error": False, "stop_reason": "tool_use", "result": "", "structured_output": REPLY.model_dump(mode="json"), "usage": USAGE}
    found.update(fields)
    return json.dumps(found)


def fake_claude(tmp_path: Path, stdout: str, exit_code: int = 0, sleep: float = 0.0, stderr: str = "") -> Path:
    folder = tmp_path / "bin"
    folder.mkdir()
    binary = folder / "claude"
    binary.write_text(FAKE)
    binary.chmod(0o755)
    (folder / "given.json").write_text(json.dumps({"stdout": stdout, "exit": exit_code, "sleep": sleep, "stderr": stderr}))
    return binary


def seen(binary: Path) -> dict[str, object]:
    return json.loads((binary.parent / "seen.json").read_text())


def model(binary: Path, policy) -> ClaudeCodeModel:
    return ClaudeCodeModel(binary=binary, token="sk-ant-oat01-token", model="claude-sonnet-5-5", policy=policy.model, price=policy.price(), search_path="/usr/bin:/bin", clock=lambda: 0.0)


def test_a_reply_becomes_an_exchange_with_its_cache_figures_and_list_price(tmp_path, policy):
    binary = fake_claude(tmp_path, result())
    found = model(binary, policy).exchange(REQUEST, BlindReview)
    assert BlindReview.model_validate_json(found.raw) == REPLY
    cost = round(reply_cost(policy.price(), 12, 3000, 400, 80), 6)
    assert (found.usage.provider, found.usage.input_tokens, found.usage.cache_read_tokens, found.usage.cache_write_tokens, found.usage.cost_usd) == ("anthropic", 3412, 3000, 400, cost)


def test_the_binary_gets_the_rules_as_its_whole_system_prompt_and_no_tools_settings_or_sessions(tmp_path, policy):
    binary = fake_claude(tmp_path, result())
    model(binary, policy).exchange(REQUEST, BlindReview)
    found = seen(binary)
    arguments = found["arguments"]
    assert found["system"] == "the rules"
    assert found["stdin"] == "the plan\n\nthe repair"
    assert found["workdir"] == []
    for flag, value in (("--output-format", "json"), ("--model", "claude-sonnet-5-5"), ("--effort", policy.model.effort), ("--tools", ""), ("--setting-sources", "")):
        assert arguments[arguments.index(flag) + 1] == value
    assert {"--print", "--strict-mcp-config", "--no-session-persistence"} <= set(arguments)
    assert "--bare" not in arguments
    assert json.loads(arguments[arguments.index("--json-schema") + 1])["type"] == "object"


def test_the_binary_sees_the_token_and_an_empty_home_and_nothing_else_of_the_shell(tmp_path, policy, monkeypatch):
    monkeypatch.setenv("OPEN_ROUTER_API_KEY", "sk-or-secret")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-secret")
    monkeypatch.setenv("GH_TOKEN", "gh-secret")
    binary = fake_claude(tmp_path, result())
    model(binary, policy).exchange(REQUEST, BlindReview)
    environment = seen(binary)["environment"]
    assert set(environment) - {"PWD", "SHLVL", "_", "LC_CTYPE"} == {"CLAUDE_CODE_OAUTH_TOKEN", "PATH", "HOME", "CLAUDE_CONFIG_DIR", "CLAUDE_CODE_MAX_OUTPUT_TOKENS", "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC", "CLAUDE_CODE_MAX_RETRIES", "MAX_STRUCTURED_OUTPUT_RETRIES"}
    assert (environment["CLAUDE_CODE_MAX_RETRIES"], environment["MAX_STRUCTURED_OUTPUT_RETRIES"]) == ("0", "0")
    assert (environment["CLAUDE_CODE_OAUTH_TOKEN"], environment["PATH"], environment["CLAUDE_CODE_MAX_OUTPUT_TOKENS"]) == ("sk-ant-oat01-token", "/usr/bin:/bin", "900")
    assert environment["CLAUDE_CONFIG_DIR"].startswith(environment["HOME"])
    assert not environment["HOME"].startswith(str(Path.home()))


def test_a_refusal_raises_model_refused(tmp_path, policy):
    binary = fake_claude(tmp_path, result(stop_reason="refusal", is_error=True, structured_output=None))
    with pytest.raises(ModelRefused):
        model(binary, policy).exchange(REQUEST, BlindReview)


def test_an_error_result_names_what_the_binary_said(tmp_path, policy):
    failed = json.dumps({"type": "result", "subtype": "error_during_execution", "is_error": True, "errors": ["the tool call failed"], "usage": USAGE})
    binary = fake_claude(tmp_path, failed, exit_code=1)
    with pytest.raises(ModelOutputInvalid, match="the tool call failed"):
        model(binary, policy).exchange(REQUEST, BlindReview)


def test_the_usage_limit_raises_model_limited_with_its_reset_time_and_records_no_reply(tmp_path, policy):
    limited = result(is_error=True, structured_output=None, result="You've hit your 5-hour limit · resets 4:20am (UTC)")
    binary = fake_claude(tmp_path, limited)
    with pytest.raises(ModelLimited) as raised:
        model(binary, policy).exchange(REQUEST, BlindReview)
    assert raised.value.resets == "4:20am"
    store = FileStore(tmp_path / "store")
    recorded = RecordedModel(store=store, live=model(binary, policy), run_id="run", model_policy_sha256="p", model_id="m", price=policy.price(), now=lambda: SENT)
    with pytest.raises(ModelLimited):
        recorded.ask(REQUEST, BlindReview)
    assert store.calls("run") == ()


def test_a_reply_that_breaks_its_schema_is_invalid(tmp_path, policy):
    binary = fake_claude(tmp_path, result(structured_output={"findings": "none"}))
    with pytest.raises(ModelOutputInvalid, match="BlindReview"):
        model(binary, policy).exchange(REQUEST, BlindReview)


@pytest.mark.parametrize(
    ("fields", "failure"),
    [
        ({"structured_output": {"findings": "none"}}, "schema_broken"),
        ({"structured_output": None, "is_error": True, "subtype": "error_max_structured_output_retries"}, "schema_broken"),
        ({"structured_output": None, "stop_reason": "max_tokens"}, "truncated"),
        ({"structured_output": None, "stop_reason": "max_tokens", "is_error": True}, "truncated"),
        ({"structured_output": None, "is_error": True, "result": "API Error: 529"}, "unavailable"),
        ({"structured_output": None}, "schema_broken"),
    ],
)
def test_a_failed_reply_names_its_kind_and_reports_the_usage_the_binary_counted(tmp_path, policy, fields, failure):
    binary = fake_claude(tmp_path, result(**fields))
    with pytest.raises(ModelOutputInvalid) as raised:
        model(binary, policy).exchange(REQUEST, BlindReview)
    assert raised.value.failure == failure
    assert raised.value.usage is not None
    assert raised.value.usage.cost_usd == round(reply_cost(policy.price(), 12, 3000, 400, 80), 6)


def test_a_run_with_no_json_result_names_the_binary_s_error_output(tmp_path, policy):
    binary = fake_claude(tmp_path, "", exit_code=1, stderr="Invalid API key")
    with pytest.raises(ModelOutputInvalid, match="Invalid API key"):
        model(binary, policy).exchange(REQUEST, BlindReview)


def test_a_request_past_its_seconds_is_stopped(tmp_path, policy):
    binary = fake_claude(tmp_path, result(), sleep=5.0)
    slow = ModelRequest(**{**REQUEST.__dict__, "seconds": 0.5})
    with pytest.raises(ModelOutputInvalid, match="passed its"):
        model(binary, policy).exchange(slow, BlindReview)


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


def test_the_cli_builds_the_chosen_route_from_its_own_credential_alone(policy, monkeypatch, tmp_path):
    binary = fake_claude(tmp_path, result())
    monkeypatch.setenv("PATH", str(binary.parent))
    monkeypatch.setenv("OPEN_ROUTER_API_KEY", "sk-or-secret")
    monkeypatch.delenv("CLAUDE_CODE_OAUTH_TOKEN", raising=False)
    assert live_model(policy, "claude-code") is None
    with pytest.raises(CommandStopped, match="CLAUDE_CODE_OAUTH_TOKEN"):
        eval_model(True, policy, "claude-code")
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "sk-ant-oat01-token")
    found = live_model(policy, "claude-code")
    assert isinstance(found, ClaudeCodeModel)
    assert (found.binary, found.model, found.search_path) == (binary, "claude-sonnet-5-5", str(binary.parent))
    assert isinstance(live_model(policy, "openrouter"), OpenRouterModel)


def test_the_claude_code_route_stops_when_the_binary_is_not_on_path(policy, monkeypatch, tmp_path):
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "sk-ant-oat01-token")
    with pytest.raises(CommandStopped, match="claude binary"):
        live_model(policy, "claude-code")


def test_every_command_that_calls_the_model_takes_via_and_it_defaults_to_openrouter():
    for command in (["build", "p", "f", "--tree", "t", "--codecourt", "l"], ["run", "p", "--tree", "t", "--codecourt", "l"], ["eval", "r"], ["record", "reference", "--codecourt", "l"]):
        assert parser().parse_args(command).via == "openrouter"
        assert parser().parse_args([*command, "--via", "claude-code"]).via == "claude-code"


def test_a_binary_found_through_a_relative_path_entry_is_kept_absolute(policy, monkeypatch, tmp_path):
    binary = fake_claude(tmp_path, result())
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PATH", "bin")
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "sk-ant-oat01-token")
    found = live_model(policy, "claude-code")
    assert isinstance(found, ClaudeCodeModel) and found.binary == binary
    found.exchange(REQUEST, BlindReview)
