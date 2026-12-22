"""The live git side of delivery against a local remote: the base's cases, a branch in its own worktree, a commit, a
push, and the worktree and local branch gone afterwards, with the owner's checkout untouched."""

import subprocess
from dataclasses import replace
from pathlib import Path

from curator.adapters.delivery import GitWorktrees


def git(cwd: Path, *arguments: str) -> str:
    return subprocess.run(["git", *arguments], cwd=cwd, capture_output=True, text=True, check=True).stdout


def test_a_branch_is_made_from_the_remote_base_pushed_and_its_worktree_removed(tmp_path, codecourt):
    remote, owner = tmp_path / "remote.git", tmp_path / "owner"
    git(tmp_path, "init", "--quiet", "--bare", "--initial-branch=main", str(remote))
    git(tmp_path, "clone", "--quiet", str(remote), str(owner))
    for setting in (("user.email", "owner@example.com"), ("user.name", "Owner"), ("commit.gpgsign", "false")):
        git(owner, "config", *setting)
    (owner / "app" / "fixtures" / "cases" / "old").mkdir(parents=True)
    (owner / "app" / "fixtures" / "cases" / "old" / "case.yaml").write_text("key: old\n")
    git(owner, "add", "--all")
    git(owner, "commit", "--quiet", "-m", "Base")
    git(owner, "push", "--quiet", "origin", "main")
    worktrees = GitWorktrees(checkout=replace(codecourt, root=owner), remote="origin", base="main", worktrees=tmp_path / "deliveries")
    assert worktrees.base_cases() == frozenset({"old"})
    root = worktrees.branch("curator/2026-11-18-new")
    (root / "app" / "fixtures" / "cases" / "new").mkdir()
    (root / "app" / "fixtures" / "cases" / "new" / "case.yaml").write_text("key: new\n")
    worktrees.commit(root, "Add the curated case new")
    worktrees.push(root, "curator/2026-11-18-new")
    worktrees.discard(root, "curator/2026-11-18-new")
    assert not root.exists()
    assert git(owner, "branch", "--list", "curator/*") == ""
    assert "Add the curated case new" in git(remote, "log", "--format=%s", "curator/2026-11-18-new")
    assert not (owner / "app" / "fixtures" / "cases" / "new").exists()
