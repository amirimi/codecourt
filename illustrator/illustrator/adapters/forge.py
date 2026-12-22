"""Git and GitHub through the owner's own `git` and `gh`. Opening a pull request is the only write outside the
working tree."""

from __future__ import annotations

import json
import re
import subprocess
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from illustrator.services.ports import ClosedPull


CASE_PATH = re.compile(r"^app/fixtures/cases/([a-z0-9-]+)/")
BRANCH_PREFIX = "illustrator/"
CLOSED_PULLS = "50"


class CommandFailed(RuntimeError):
    pass


def run_command(arguments: list[str], cwd: Path, stdin: str | None = None) -> str:
    finished = subprocess.run(arguments, cwd=cwd, input=stdin, capture_output=True, text=True, check=False)
    if finished.returncode != 0:
        raise CommandFailed(f"{' '.join(arguments[:3])} failed: {finished.stderr.strip()}")
    return finished.stdout


Runner = Callable[[list[str], Path, str | None], str]


def cases_in(paths: list[str]) -> tuple[str, ...]:
    keys = [found.group(1) for path in paths if (found := CASE_PATH.match(path)) is not None]
    return tuple(dict.fromkeys(keys))


@dataclass
class Forge:
    root: Path
    runner: Runner = run_command
    repository: str | None = field(default=None)

    def run(self, *arguments: str, stdin: str | None = None) -> str:
        return self.runner(list(arguments), self.root, stdin)

    def name_with_owner(self) -> str:
        """The repository's canonical name on GitHub, which follows a renamed owner."""
        if self.repository is None:
            self.repository = self.run("gh", "repo", "view", "--json", "nameWithOwner", "-q", ".nameWithOwner").strip()
        return self.repository

    def current_branch(self) -> str:
        return self.run("git", "rev-parse", "--abbrev-ref", "HEAD").strip()

    def start_branch(self, branch: str) -> None:
        """A new branch from the latest main. Uncommitted drafts of other cases stay in the working tree."""
        self.fetch_main()
        self.run("git", "switch", "-c", branch, "origin/main")

    def switch_to(self, branch: str) -> None:
        self.run("git", "switch", branch)

    def changed_cases(self) -> tuple[str, ...]:
        lines = self.run("git", "status", "--porcelain", "--untracked-files=all", "app/fixtures/cases").splitlines()
        return cases_in([line[3:] for line in lines])

    def commit_case(self, key: str, message: str) -> None:
        self.run("git", "add", f"app/fixtures/cases/{key}")
        self.run("git", "commit", "-q", "-F", "-", stdin=message)

    def push(self, branch: str) -> None:
        self.run("git", "push", "-q", "-u", "origin", branch)

    def open_pull(self, branch: str, title: str, body: str) -> str:
        return self.run(
            "gh", "pr", "create", "--repo", self.name_with_owner(), "--base", "main", "--head", branch,
            "--title", title, "--body-file", "-", stdin=body,
        ).strip()

    def pulls(self, state: str) -> list[dict]:
        listed = self.run(
            "gh", "pr", "list", "--repo", self.name_with_owner(), "--state", state, "--limit", CLOSED_PULLS,
            "--json", "number,headRefName,mergedAt,files",
        )
        return [pull for pull in json.loads(listed) if pull["headRefName"].startswith(BRANCH_PREFIX)]

    def cases_in_open_pulls(self) -> frozenset[str]:
        return frozenset(key for pull in self.pulls("open") for key in cases_in([file["path"] for file in pull["files"]]))

    def closed_pulls(self) -> tuple[ClosedPull, ...]:
        return tuple(
            ClosedPull(number=pull["number"], merged=pull["mergedAt"] is not None, cases=cases_in([file["path"] for file in pull["files"]]))
            for pull in self.pulls("closed")
        )

    def fetch_main(self) -> None:
        self.run("git", "fetch", "-q", "origin", "main")

    def text_on_main(self, path: str) -> str | None:
        try:
            return self.run("git", "show", f"origin/main:{path}")
        except CommandFailed:
            return None


@dataclass(frozen=True)
class DockerFixtureCheck:
    """CodeCourt's own fixture check, run in the local stack's app container, which mounts the working tree's fixtures."""

    root: Path
    runner: Runner = run_command

    def run(self) -> tuple[bool, str]:
        try:
            output = self.runner(["docker", "compose", "exec", "-T", "app", "python", "-m", "app.check_fixtures"], self.root, None)
        except CommandFailed as refused:
            return False, str(refused)
        return True, output.strip()
