"""The live side of `curator deliver`: git worktrees of the CodeCourt checkout, the owner's `gh` session, and CodeCourt's
checks run from a worktree. Every CodeCourt path and test comes from the checkout's case contract. The owner's own git
configuration and hooks apply to every commit."""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from pydantic import JsonValue

from curator.adapters.codecourt_case import CodeCourtCase
from curator.adapters.codecourt_contract import Checkout, open_checkout
from curator.adapters.codecourt_environment import EnvironmentFailed, CodeCourtEnvironment
from curator.domain.contracts import GateResult
from curator.domain.profile import Profile

COMMAND_SECONDS = 600
CURATOR_BRANCH = "curator/"


class DeliveryFailed(RuntimeError):
    pass


def run(command: list[str], cwd: Path, given: str | None) -> str:
    finished = subprocess.run(command, cwd=cwd, input=given, capture_output=True, text=True, timeout=COMMAND_SECONDS, check=False)
    if finished.returncode != 0:
        raise DeliveryFailed(f"{' '.join(command[:3])} failed: {finished.stderr.strip()}")
    return finished.stdout


def cases_path(checkout: Checkout) -> PurePosixPath:
    return PurePosixPath(checkout.contract.fixtures) / "cases"


def curator_cases(listed: list[dict[str, JsonValue]], cases: PurePosixPath) -> frozenset[str]:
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
            if path.parts[: len(cases.parts)] == cases.parts and len(path.parts) > len(cases.parts):
                keys.add(path.parts[len(cases.parts)])
    return frozenset(keys)


@dataclass(frozen=True)
class GitWorktrees:
    """Branches made from the remote base in worktrees under `worktrees`, so the owner's checkout is never touched."""

    checkout: Checkout
    remote: str
    base: str
    worktrees: Path

    def base_cases(self) -> frozenset[str]:
        run(["git", "fetch", "--quiet", self.remote, self.base], self.checkout.root, None)
        listed = run(["git", "ls-tree", "--name-only", f"{self.remote}/{self.base}", f"{cases_path(self.checkout)}/"], self.checkout.root, None)
        return frozenset(PurePosixPath(line).name for line in listed.splitlines() if line)

    def base_file(self, path: str) -> bytes | None:
        finished = subprocess.run(["git", "show", f"{self.remote}/{self.base}:{path}"], cwd=self.checkout.root, capture_output=True, timeout=COMMAND_SECONDS, check=False)
        if finished.returncode != 0:
            return None
        return finished.stdout

    def branch(self, name: str) -> Path:
        root = self.worktrees / name.replace("/", "-")
        self.worktrees.mkdir(parents=True, exist_ok=True)
        run(["git", "worktree", "add", "--quiet", "-b", name, str(root), f"{self.remote}/{self.base}"], self.checkout.root, None)
        return root

    def commit(self, root: Path, message: str) -> None:
        run(["git", "add", "--all", *(path for path in self.checkout.contract.delivered_paths if (root / path).exists())], root, None)
        run(["git", "commit", "--quiet", "-m", message], root, None)

    def modified(self, root: Path) -> tuple[str, ...]:
        listed = run(["git", "diff", "--name-only", "--diff-filter=MDRT", f"{self.remote}/{self.base}", "HEAD"], root, None)
        return tuple(line for line in listed.splitlines() if line)

    def push(self, root: Path, name: str) -> None:
        run(["git", "push", "--quiet", self.remote, name], root, None)

    def discard(self, root: Path, name: str) -> None:
        run(["git", "worktree", "remove", "--force", str(root)], self.checkout.root, None)
        run(["git", "branch", "-D", name], self.checkout.root, None)


@dataclass(frozen=True)
class GhPullRequests:
    """Pull requests through the owner's `gh` session."""

    repository: str
    base: str
    checkout: Checkout

    def open_cases(self) -> frozenset[str]:
        listed = run(["gh", "pr", "list", "--repo", self.repository, "--state", "open", "--limit", "100", "--json", "headRefName,files"], self.checkout.root, None)
        return curator_cases(json.loads(listed), cases_path(self.checkout))

    def open(self, branch: str, title: str, body: str) -> str:
        created = run(["gh", "pr", "create", "--repo", self.repository, "--base", self.base, "--head", branch, "--title", title, "--body-file", "-"], self.checkout.root, body)
        return created.strip().splitlines()[-1]


def tail(text: str) -> str:
    return " ".join(text.strip().splitlines()[-3:])


@dataclass(frozen=True)
class WorktreeChecks:
    """CodeCourt's steps run from a worktree with that worktree's own contract and pinned requirements, in an environment
    kept apart from the owner's. The card renderer borrows the owner's installed frontend packages through a link in
    the worktree, which no commit stages."""

    environment: CodeCourtEnvironment
    checkout: Checkout

    def worktree(self, root: Path) -> tuple[Checkout, Path]:
        worktree = open_checkout(root)
        try:
            return worktree, self.environment.python(worktree)
        except EnvironmentFailed as failed:
            raise DeliveryFailed(str(failed)) from failed

    def render_cards(self, root: Path) -> GateResult:
        cards = self.environment.root.parent / "cards.json"
        try:
            worktree, python = self.worktree(root)
            contract = worktree.contract
            cards.write_text(run([str(python), "-m", contract.cards_module], root, None))
            linked = root / contract.frontend / "node_modules"
            if not linked.exists():
                linked.symlink_to(self.checkout.root / contract.frontend / "node_modules", target_is_directory=True)
            run(["node", contract.cards_renderer, str(cards)], root / contract.frontend, None)
        except DeliveryFailed as failed:
            return GateResult(id="L4", passed=False, detail=str(failed))
        return GateResult(id="L4", passed=True, detail="the link-preview cards rendered")

    def check(self, root: Path, profile: Profile) -> tuple[GateResult, ...]:
        worktree, python = self.worktree(root)
        contract = worktree.contract
        gates = CodeCourtCase(profile=profile, checkout=worktree, python=python).check(worktree.fixtures())
        command = [str(python), "-m", "pytest", "-q", "-p", "no:cacheprovider", "-k", contract.delivery_test_filter, *contract.delivery_tests]
        finished = subprocess.run(command, cwd=root, capture_output=True, text=True, timeout=COMMAND_SECONDS, check=False)
        tests = GateResult(id="L3", passed=finished.returncode == 0, detail=tail(finished.stdout or finished.stderr))
        return (*gates, tests)
