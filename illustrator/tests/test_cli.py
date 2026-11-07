from illustrator.cli import KEY_VARIABLE, main


def test_drafting_without_the_openrouter_key_stops_before_touching_anything(monkeypatch, capsys, repository):
    monkeypatch.delenv(KEY_VARIABLE, raising=False)
    assert main(["--repo", str(repository.root), "draft", "netrc-hostname-lookup"]) == 2
    assert capsys.readouterr().err.strip() == f"Set {KEY_VARIABLE} in your shell to draft."
