"""Where a command finds its GitHub token."""

from curator.commands.wiring import github_token


def test_the_server_s_service_reads_the_token_systemd_hands_it(monkeypatch, tmp_path):
    (tmp_path / "github-token").write_text("from-systemd\n")
    monkeypatch.setenv("CREDENTIALS_DIRECTORY", str(tmp_path))
    assert github_token() == "from-systemd"
