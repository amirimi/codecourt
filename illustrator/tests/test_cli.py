from datetime import UTC, datetime

import pytest
from inference.contracts import PlanLimited, SignInRefused

from illustrator.cli import MODEL_LIMITED_EXIT, TOKEN_VARIABLE, draft_exit, main
from illustrator.services.commands import Drafted


CASE = "netrc-hostname-lookup"


def test_drafting_without_the_token_stops_before_touching_anything(monkeypatch, capsys, repository):
    monkeypatch.delenv(TOKEN_VARIABLE, raising=False)
    assert main(["--repo", str(repository.root), "draft", CASE]) == 2
    assert f"Set {TOKEN_VARIABLE}" in capsys.readouterr().err


@pytest.mark.parametrize("path", ["", "tools"])
def test_drafting_needs_the_claude_binary_on_an_absolute_path(monkeypatch, capsys, repository, tmp_path, path):
    folder = tmp_path / "tools"
    folder.mkdir()
    (folder / "claude").write_text("#!/bin/sh\n")
    (folder / "claude").chmod(0o755)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(TOKEN_VARIABLE, "token")
    monkeypatch.setattr("illustrator.cli.repository_root", lambda _start: repository.root)
    monkeypatch.setenv("PATH", path)
    assert main(["draft", CASE]) == 2
    assert "claude binary" in capsys.readouterr().err


def test_a_usage_limit_exits_with_its_own_code_and_the_reset_time(capsys):
    limited = PlanLimited(datetime(2026, 12, 27, 9, 0, tzinfo=UTC))
    assert draft_exit(Drafted(outcomes=(), stopped=limited)) == MODEL_LIMITED_EXIT
    assert limited.reset_text() in capsys.readouterr().err


def test_a_refused_sign_in_and_a_finished_draft_exit_apart(capsys):
    assert draft_exit(Drafted(outcomes=(), stopped=SignInRefused("expired"))) == 2
    assert "expired" in capsys.readouterr().err
    assert draft_exit(Drafted(outcomes=(), stopped=None)) == 0
