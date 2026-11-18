import json
from dataclasses import dataclass, field
from pathlib import Path

from illustrator.adapters.forge import CommandFailed, DockerFixtureCheck, Forge


@dataclass
class Runner:
    answers: dict[str, str] = field(default_factory=dict)
    calls: list[tuple[list[str], str | None]] = field(default_factory=list)

    def __call__(self, arguments: list[str], cwd: Path, stdin: str | None) -> str:
        self.calls.append((arguments, stdin))
        for prefix, answer in self.answers.items():
            if " ".join(arguments).startswith(prefix):
                if answer == "FAIL":
                    raise CommandFailed("failed")
                return answer
        return ""


def pull(number, head, paths, merged=None):
    return {"number": number, "headRefName": head, "mergedAt": merged, "files": [{"path": path} for path in paths]}


def test_open_pulls_name_only_illustrator_branches_and_their_cases():
    listed = json.dumps([
        pull(1, "illustrator/2026-11-07", ["app/fixtures/cases/netrc-hostname-lookup/illustration.svg", "app/fixtures/cases/netrc-hostname-lookup/case.yaml"]),
        pull(2, "topics", ["app/fixtures/cases/taskgroup-batch/case.yaml"]),
    ])
    runner = Runner({"gh repo view": "amirimi/licode-prototype\n", "gh pr list": listed})
    forge = Forge(Path("."), runner)
    assert forge.cases_in_open_pulls() == frozenset({"netrc-hostname-lookup"})
    assert runner.calls[1][0][:5] == ["gh", "pr", "list", "--repo", "amirimi/licode-prototype"]


def test_a_pull_is_opened_on_the_canonical_repository_with_the_body_on_stdin():
    runner = Runner({"gh repo view": "amirimi/licode-prototype\n", "gh pr create": "https://github.com/amirimi/licode-prototype/pull/7\n"})
    url = Forge(Path("."), runner).open_pull("illustrator/2026-11-07", "Illustrations", "body text")
    arguments, stdin = runner.calls[-1]
    assert url.endswith("/pull/7")
    assert arguments[arguments.index("--repo") + 1] == "amirimi/licode-prototype"
    assert arguments[arguments.index("--head") + 1] == "illustrator/2026-11-07"
    assert stdin == "body text"


def test_changed_cases_come_from_git_status_and_a_missing_file_on_main_is_none():
    runner = Runner({"git status": " M app/fixtures/cases/netrc-hostname-lookup/case.yaml\n?? app/fixtures/cases/netrc-hostname-lookup/illustration.svg\n", "git show": "FAIL"})
    forge = Forge(Path("."), runner)
    assert forge.changed_cases() == ("netrc-hostname-lookup",)
    assert forge.text_on_main("app/fixtures/cases/x/illustration.svg") is None


def test_the_fixture_check_runs_licodes_own_check_in_the_app_container():
    runner = Runner({"docker compose": "The fixtures load: 15 cases in 8 journeys.\n"})
    assert DockerFixtureCheck(Path("."), runner).run() == (True, "The fixtures load: 15 cases in 8 journeys.")
    assert runner.calls[0][0] == ["docker", "compose", "exec", "-T", "app", "python", "-m", "app.check_fixtures"]
    assert DockerFixtureCheck(Path("."), Runner({"docker compose": "FAIL"})).run()[0] is False


def test_a_pull_branch_starts_from_the_latest_main():
    runner = Runner()
    Forge(Path("."), runner).start_branch("illustrator/2026-11-07-netrc-hostname-lookup")
    assert [arguments for arguments, _ in runner.calls] == [
        ["git", "fetch", "-q", "origin", "main"],
        ["git", "switch", "-c", "illustrator/2026-11-07-netrc-hostname-lookup", "origin/main"],
    ]
