"""One structured request through the `claude` binary: what the binary is given, that nothing else of the shell reaches
it, and what each way of failing is called."""

import json
import os
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from pydantic import BaseModel, ConfigDict

from inference.claude_code import claude_code_reply
from inference.contracts import UNKNOWN_RESET, PlanLimited, RequestFailed, SignInRefused, StructuredRequest, Tokens
from inference.fake_claude import fake_claude, refusal, rejected, reply, result

SECRETS = ("OPEN_ROUTER_API_KEY", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL", "OPENAI_API_KEY", "GH_TOKEN")
SHELL_NAMES = {"PWD", "SHLVL", "_", "LC_CTYPE", "OLDPWD"}
LISTED = {
    "PATH", "HOME", "CLAUDE_CONFIG_DIR", "CLAUDE_CODE_OAUTH_TOKEN", "CLAUDE_CODE_MAX_OUTPUT_TOKENS", "CLAUDE_CODE_PROMPT_CACHE_TTL",
    "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_AGENT_SDK_CLIENT_APP", "CLAUDE_CODE_MAX_RETRIES", "MAX_STRUCTURED_OUTPUT_RETRIES",
    "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC", "CLAUDE_CODE_DISABLE_ATTACHMENTS", "CLAUDE_CODE_DISABLE_CLAUDE_MDS",
    "CLAUDE_CODE_DISABLE_AUTO_MEMORY", "CLAUDE_CODE_SKIP_PROMPT_HISTORY", "CLAUDE_CODE_DISABLE_REFUSAL_FALLBACK",
    "CLAUDE_CODE_DISABLE_NONSTREAMING_FALLBACK", "DISABLE_TELEMETRY", "DISABLE_AUTO_COMPACT", "DISABLE_COMPACT",
}


class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    verdict: str


RAW = '{"verdict": "yes — kept"}'
REQUEST = StructuredRequest(system="the rules", prompt="the brief\n\nthe repair", max_tokens=900, seconds=20.0)
COUNTED = Tokens(fresh=12, cache_read=3000, cache_write=400, output=80)


@pytest.fixture
def scripted(tmp_path, monkeypatch):
    def script(frames, sleep=0.0, exits=False):
        fake = fake_claude(tmp_path / "bin", frames, sleep, exits)
        monkeypatch.setenv("PATH", f"{fake.folder}:/usr/bin:/bin")
        monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "sk-ant-oat01-token")
        for name in SECRETS:
            monkeypatch.setenv(name, "planted")
        return fake

    return script


def ask(request: StructuredRequest = REQUEST):
    return claude_code_reply("claude-sonnet-5-5", "medium", request, Answer)


def failed(request: StructuredRequest = REQUEST) -> RequestFailed:
    with pytest.raises(RequestFailed) as raised:
        ask(request)
    return raised.value


def test_a_reply_keeps_its_text_as_received_and_its_token_counts(scripted):
    fake = scripted(reply(RAW))
    found = ask()
    assert found.raw == RAW and found.tokens == COUNTED
    assert fake.attempts() == 1


def test_the_binary_is_given_the_rules_the_prompt_the_schema_and_no_tools_settings_or_sessions(scripted):
    fake = scripted(reply(RAW))
    ask()
    found = fake.seen()
    options = found["options"]
    assert found["system"] == "the rules"
    assert found["message"]["content"] == [{"type": "text", "text": "the brief\n\nthe repair"}]
    assert found["workdir"] == []
    for flag, value in (("--model", "claude-sonnet-5-5"), ("--effort", "medium"), ("--tools", "")):
        assert options[flag] == value
    assert "--strict-mcp-config" in options
    assert json.loads(options["--json-schema"])["required"] == ["verdict"]


def test_the_binary_sees_the_listed_variables_an_empty_home_and_nothing_else_of_the_shell(scripted):
    fake = scripted(reply(RAW))
    ask()
    environment = fake.seen()["environment"]
    assert set(environment) - SHELL_NAMES == LISTED
    assert "planted" not in environment.values()
    assert (environment["CLAUDE_CODE_MAX_RETRIES"], environment["MAX_STRUCTURED_OUTPUT_RETRIES"]) == ("0", "0")
    assert (environment["CLAUDE_CODE_OAUTH_TOKEN"], environment["CLAUDE_CODE_MAX_OUTPUT_TOKENS"]) == ("sk-ant-oat01-token", "900")
    assert environment["HOME"] == environment["CLAUDE_CONFIG_DIR"] != str(Path.home())
    assert not Path(environment["HOME"]).exists()


@pytest.mark.parametrize(
    ("frames", "kind", "tokens"),
    [
        (refusal(), "refused", COUNTED),
        (reply('{"answer": "yes"}'), "schema_broken", COUNTED),
        ([result(is_error=True, result="API Error: 529 overloaded", api_error_status=529)], "unavailable", None),
        ([*reply(RAW)[:3], result(is_error=True, result="API Error: 500")], "unavailable", None),
        ([result(is_error=True, result="API Error: 429 slow down", api_error_status=429)], "unavailable", None),
    ],
    ids=["refused", "schema", "overloaded", "partway", "busy"],
)
def test_each_failure_is_named_after_one_attempt(scripted, frames, kind, tokens):
    fake = scripted(frames)
    found = failed()
    assert (found.kind, found.tokens) == (kind, tokens)
    assert fake.attempts() == 1


def test_a_reply_cut_at_its_token_limit_is_truncated(scripted):
    scripted(reply('{"verdict": "y', stop_reason="max_tokens"))
    found = failed(StructuredRequest(system="r", prompt="p", max_tokens=COUNTED.output, seconds=20.0))
    assert (found.kind, found.tokens) == ("truncated", COUNTED)


def test_a_binary_that_dies_is_unavailable(scripted):
    scripted([], exits=True)
    assert failed().kind == "unavailable"


def test_a_request_past_its_seconds_is_stopped_and_leaves_no_process(scripted):
    fake = scripted(reply(RAW), sleep=30.0)
    started = time.monotonic()
    found = failed(StructuredRequest(system="r", prompt="p", max_tokens=10, seconds=1.5))
    assert found.kind == "timed_out" and found.tokens is None
    assert time.monotonic() - started < 12
    with pytest.raises(ProcessLookupError):
        os.kill(fake.seen()["pid"], 0)


def test_the_plan_s_usage_limit_gives_its_reset_time_and_is_not_a_failed_reply(scripted):
    resets = datetime.now(UTC) + timedelta(hours=3)
    fake = scripted([rejected(resets.timestamp()), result(is_error=True, result="You've hit your limit", api_error_status=429)])
    with pytest.raises(PlanLimited) as raised:
        ask()
    assert raised.value.resets_at is not None and abs(raised.value.resets_at - resets) < timedelta(seconds=30)
    assert fake.attempts() == 1


def test_a_usage_limit_met_partway_through_a_reply_has_no_reset_time(scripted):
    scripted([*reply(RAW)[:3], rejected(None), result(is_error=True, result="You've hit your limit")])
    with pytest.raises(PlanLimited) as raised:
        ask()
    assert raised.value.resets_at is None


def test_a_refused_sign_in_stops_rather_than_counting_as_a_failed_reply(scripted):
    scripted([{"type": "assistant", "parent_tool_use_id": None, "error": "authentication_failed", "message": {"model": "m", "content": [{"type": "text", "text": "Invalid token"}]}}, result(is_error=True, result="Invalid token", api_error_status=401)])
    with pytest.raises(SignInRefused, match="Invalid token"):
        ask()


def test_a_limit_with_no_reset_time_says_so():
    assert PlanLimited(None).reset_text() == UNKNOWN_RESET


def test_a_reply_that_breaks_its_schema_names_the_field(scripted):
    scripted(reply('{"verdict": 3}'))
    found = failed()
    assert "Answer schema at verdict: Input should be a valid string" in str(found)
    assert found.raw == '{"verdict": 3}'
