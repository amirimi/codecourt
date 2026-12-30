"""A deploy whose runner cannot reach the server runs again on a new runner. A deploy that started, a failed test and a
run that a newer push replaced are left alone."""

import os
import subprocess
from pathlib import Path

import pytest
import yaml


RUN = "100"
UNREACHABLE = "true"
REACHED = "false"
FAKE_GH = """gh() {{
    case "$*" in
        "run rerun {run} --repo owner/project --failed") echo rerun >> "$STATE/reruns" ;;
        *"/runs/{run}/attempts/"*"/jobs"*) local url=${{2%/jobs}}; cat "$STATE/attempt-${{url##*/}}" ;;
        *"/runs/{run}/attempts/"*) echo completed ;;
        *"/workflows/ci-cd.yml/runs"*) cat "$STATE/newest" ;;
        *) echo "unexpected: $*" >&2; return 1 ;;
    esac
}}
"""


@pytest.fixture
def root(pytestconfig: pytest.Config) -> Path:
    return pytestconfig.rootpath


def reruns(root: Path, state: Path, attempts: tuple[str, ...], newest: str) -> int:
    gh = state / "gh.sh"
    gh.write_text(FAKE_GH.format(run=RUN))
    for number, answer in enumerate(attempts, start=1):
        (state / f"attempt-{number}").write_text(answer)
    (state / "newest").write_text(newest)
    log = state / "reruns"
    log.touch()
    environment = {
        "PATH": os.defpath,
        "BASH_ENV": str(gh),
        "STATE": str(state),
        "GITHUB_REPOSITORY": "owner/project",
        "POLL_SECONDS": "0",
    }
    subprocess.run(["bash", str(root / "deploy" / "rerun-unreachable"), RUN], env=environment, check=True, timeout=20)
    return len(log.read_text().splitlines())


@pytest.mark.parametrize(
    ("attempts", "expected"),
    [
        ((REACHED,), 0),
        ((UNREACHABLE, REACHED), 1),
        ((UNREACHABLE, UNREACHABLE, REACHED), 2),
        ((UNREACHABLE, UNREACHABLE, UNREACHABLE, UNREACHABLE), 3),
    ],
)
def test_a_run_starts_again_only_while_it_cannot_reach_the_server(root, tmp_path, attempts, expected):
    assert reruns(root, tmp_path, attempts, RUN) == expected


def test_a_run_that_a_newer_push_replaced_does_not_start_again(root, tmp_path):
    assert reruns(root, tmp_path, (UNREACHABLE,), "101") == 0


def test_a_question_github_does_not_answer_fails_the_retry(root, tmp_path):
    with pytest.raises(subprocess.CalledProcessError):
        reruns(root, tmp_path, (), RUN)


def test_the_check_the_retry_looks_for_comes_directly_before_the_deploy(root):
    workflow = yaml.safe_load((root / ".github" / "workflows" / "ci-cd.yml").read_text())
    names = [step.get("name") for step in workflow["jobs"]["build-test-deploy"]["steps"]]
    assert names.index("Reach the server") + 1 == names.index("Deploy")
    assert '"Reach the server"' in (root / "deploy" / "rerun-unreachable").read_text()
