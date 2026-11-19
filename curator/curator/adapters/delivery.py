"""The live side of `curator deliver`: git worktrees of the LiCode repository, the owner's `gh` session, and LiCode's
checks run from a worktree. The owner's own git configuration and hooks apply to every commit."""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from pydantic import JsonValue

from curator.adapters.licode_case import LicodeCase
from curator.domain.contracts import GateResult
from curator.domain.profile import Profile

CASES = PurePosixPath("app") / "fixtures" / "cases"
COMMAND_SECONDS = 600
CURATOR_BRANCH = "curator/"
DELIVERED_PATHS = ("app/fixtures", "docs/journey-stats.sql", "frontend/public/og")
APP_PYTHON_VERSION = "3.12"
SERVER_TESTS = "not served and not head_request"
FIXTURE_TESTS = (
    "tests/test_check_fixtures.py",
    "tests/test_journey_evidence.py",
    "tests/test_journey_stats.py::test_the_stats_file_keeps_every_journey_in_fixture_order",
    "tests/test_link_preview.py",
    "tests/test_practice.py",
)


class DeliveryFailed(RuntimeError):
    pass


def run(command: list[str], cwd: Path, given: str | None) -> str:
    finished = subprocess.run(command, cwd=cwd, input=given, capture_output=True, text=True, timeout=COMMAND_SECONDS, check=False)
    if finished.returncode != 0:
        raise DeliveryFailed(f"{' '.join(command[:3])} failed: {finished.stderr.strip()}")
    return finished.stdout


def curator_cases(listed: list[dict[str, JsonValue]]) -> frozenset[str]:
    """The case folders open curator pull requests add, from `gh pr list --json headRefName,files`."""
    keys = set()
    for pull in listed:
        head, files = pull["headRefName"], pull["files"]
        assert isinstance(head, str) and isinstance(files, list), "gh lists a head name and files for each pull request"
        if not head.startswith(CURATOR_BRANCH):
            continue
        for changed in files:
            assert isinstance(changed, dict) and isinstance(changed["path"], str), "gh lists a path for each file"
            path = PurePosixPath(changed["path"])
            if path.parts[: len(CASES.parts)] == CASES.parts and len(path.parts) > len(CASES.parts):
                keys.add(path.parts[len(CASES.parts)])
    return frozenset(keys)


@dataclass(frozen=True)
class GitWorktrees:
    """Branches made from the remote base in worktrees under `worktrees`, so the owner's checkout is never touched."""

    repository: Path
    remote: str
    base: str
    worktrees: Path

    def base_cases(self) -> frozenset[str]:
        run(["git", "fetch", "--quiet", self.remote, self.base], self.repository, None)
        listed = run(["git", "ls-tree", "--name-only", f"{self.remote}/{self.base}", f"{CASES}/"], self.repository, None)
        return frozenset(PurePosixPath(line).name for line in listed.splitlines() if line)

    def base_file(self, path: str) -> bytes | None:
        finished = subprocess.run(["git", "show", f"{self.remote}/{self.base}:{path}"], cwd=self.repository, capture_output=True, timeout=COMMAND_SECONDS, check=False)
        if finished.returncode != 0:
            return None
        return finished.stdout

    def branch(self, name: str) -> Path:
        root = self.worktrees / name.replace("/", "-")
        self.worktrees.mkdir(parents=True, exist_ok=True)
        run(["git", "worktree", "add", "--quiet", "-b", name, str(root), f"{self.remote}/{self.base}"], self.repository, None)
        return root

    def commit(self, root: Path, message: str) -> None:
        run(["git", "add", "--all", *(path for path in DELIVERED_PATHS if (root / path).exists())], root, None)
        run(["git", "commit", "--quiet", "-m", message], root, None)

    def push(self, root: Path, name: str) -> None:
        run(["git", "push", "--quiet", self.remote, name], root, None)

    def discard(self, root: Path, name: str) -> None:
        run(["git", "worktree", "remove", "--force", str(root)], self.repository, None)
        run(["git", "branch", "-D", name], self.repository, None)


@dataclass(frozen=True)
class GhPullRequests:
    """Pull requests through the owner's `gh` session."""

    repository: str
    base: str
    cwd: Path

    def open_cases(self) -> frozenset[str]:
        return curator_cases(json.loads(run(["gh", "pr", "list", "--repo", self.repository, "--state", "open", "--limit", "100", "--json", "headRefName,files"], self.cwd, None)))

    def open(self, branch: str, title: str, body: str) -> str:
        created = run(["gh", "pr", "create", "--repo", self.repository, "--base", self.base, "--head", branch, "--title", title, "--body-file", "-"], self.cwd, body)
        return created.strip().splitlines()[-1]


def tail(text: str) -> str:
    return " ".join(text.strip().splitlines()[-3:])


@dataclass(frozen=True)
class WorktreeChecks:
    """LiCode's steps run with the checkout's own pinned requirements, in an environment `uv` keeps under `environment`,
    so the owner's virtual environment is never changed. The card renderer borrows the owner's installed frontend
    packages through a link in the worktree, which no commit stages."""

    environment: Path
    node_modules: Path

    def python(self, root: Path) -> Path:
        interpreter = self.environment / "bin" / "python"
        if not interpreter.is_file():
            run(["uv", "venv", "--quiet", "--python", APP_PYTHON_VERSION, str(self.environment)], root, None)
        run(["uv", "pip", "install", "--quiet", "--python", str(interpreter), "-r", "requirements.txt"], root, None)
        return interpreter

    def render_cards(self, root: Path) -> GateResult:
        cards = self.environment.parent / "cards.json"
        try:
            cards.write_text(run([str(self.python(root)), "-m", "app.link_preview"], root, None))
            linked = root / "frontend" / "node_modules"
            if not linked.exists():
                linked.symlink_to(self.node_modules, target_is_directory=True)
            run(["node", "scripts/render-og.mjs", str(cards)], root / "frontend", None)
        except DeliveryFailed as failed:
            return GateResult(id="cards", passed=False, detail=str(failed))
        return GateResult(id="cards", passed=True, detail="the link-preview cards rendered")

    def check(self, root: Path, profile: Profile) -> tuple[GateResult, ...]:
        python = self.python(root)
        gates = LicodeCase(profile=profile, repository_root=root, python=python).check(root / "app" / "fixtures")
        finished = subprocess.run([str(python), "-m", "pytest", "-q", "-p", "no:cacheprovider", "-k", SERVER_TESTS, *FIXTURE_TESTS], cwd=root, capture_output=True, text=True, timeout=COMMAND_SECONDS, check=False)
        tests = GateResult(id="L3", passed=finished.returncode == 0, detail=tail(finished.stdout or finished.stderr))
        return (*gates, tests)
