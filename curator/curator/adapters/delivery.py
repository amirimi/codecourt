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

    def branch(self, name: str) -> Path:
        root = self.worktrees / name.replace("/", "-")
        self.worktrees.mkdir(parents=True, exist_ok=True)
        run(["git", "worktree", "add", "--quiet", "-b", name, str(root), f"{self.remote}/{self.base}"], self.repository, None)
        return root

    def commit(self, root: Path, message: str) -> None:
        run(["git", "add", "--all", "app/fixtures"], root, None)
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


@dataclass(frozen=True)
class WorktreeChecks:
    """LiCode's fixture and evidence checks, run with the application code of the checkout being delivered."""

    python: Path

    def check(self, root: Path, profile: Profile) -> tuple[GateResult, ...]:
        return LicodeCase(profile=profile, repository_root=root, python=self.python).check(root / "app" / "fixtures")
