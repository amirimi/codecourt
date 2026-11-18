"""Git through a blobless clone, with blobs fetched on demand, and its recording and replay twins.

The live adapter runs `git` with hooks, submodules and external diff off. A commit absent from every ref is fetched
by hash, and `refs/pull/<n>/head` is fetched for each pull request asked about. The recording adapter stores every
answer, and every blob's bytes, in the store's git journal, so the replay adapter answers from the store alone."""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from pydantic import JsonValue

from curator.domain.contracts import GitAnswer
from curator.services.ports import CommitInfo, FileCommit, GitObjects, ReplayMiss, Store, TagRef


SAFE_CONFIG = (
    "-c", "core.hooksPath=/dev/null",
    "-c", "diff.external=",
    "-c", "submodule.recurse=false",
    "-c", "protocol.file.allow=never",
    "-c", "core.fsmonitor=false",
)
GIT_SECONDS = 300


class GitFailed(RuntimeError):
    pass


def git(clone: Path, arguments: list[str], allow_failure: bool) -> subprocess.CompletedProcess[bytes]:
    finished = subprocess.run(
        ["git", *SAFE_CONFIG, "-C", str(clone), *arguments],
        capture_output=True,
        timeout=GIT_SECONDS,
        check=False,
    )
    if finished.returncode != 0 and not allow_failure:
        raise GitFailed(f"git {' '.join(arguments[:2])} failed: {finished.stderr.decode(errors='replace').strip()}")
    return finished


def ensure_clone(home: Path, repository: str) -> Path:
    """The blobless clone of a repository under the curator's home, created on first use and fetched after."""
    clone = home / "clones" / repository.replace("/", "-").lower()
    if not (clone / ".git").is_dir() and not (clone / "HEAD").is_file():
        clone.parent.mkdir(parents=True, exist_ok=True)
        finished = subprocess.run(
            ["git", *SAFE_CONFIG, "clone", "--quiet", "--filter=blob:none", "--no-checkout", "--no-recurse-submodules",
             f"https://github.com/{repository}.git", str(clone)],
            capture_output=True,
            timeout=GIT_SECONDS,
            check=False,
        )
        if finished.returncode != 0:
            raise GitFailed(f"cloning {repository} failed: {finished.stderr.decode(errors='replace').strip()}")
        git(clone, ["fetch", "--quiet", "--tags", "origin"], allow_failure=True)
    return clone


def full_clone(clone: Path, repository: str) -> Path:
    """A full bare clone, made on first use and brought up to date after. A function's history reads one blob per
    commit, which a blobless clone would fetch one request at a time."""
    if not (clone / "HEAD").is_file():
        clone.parent.mkdir(parents=True, exist_ok=True)
        finished = subprocess.run(
            ["git", *SAFE_CONFIG, "clone", "--quiet", "--bare", "--no-recurse-submodules", f"https://github.com/{repository}.git", str(clone)],
            capture_output=True,
            timeout=GIT_SECONDS * 6,
            check=False,
        )
        if finished.returncode != 0:
            raise GitFailed(f"cloning {repository} in full failed: {finished.stderr.decode(errors='replace').strip()}")
        return clone
    git(clone, ["fetch", "--quiet", "--tags", "origin", "+refs/heads/*:refs/heads/*"], allow_failure=True)
    return clone


@dataclass
class LiveGit:
    clone: Path

    def run(self, arguments: list[str]) -> str:
        return git(self.clone, arguments, allow_failure=False).stdout.decode()

    def present(self, sha: str) -> bool:
        return git(self.clone, ["cat-file", "-e", f"{sha}^{{commit}}"], allow_failure=True).returncode == 0

    def ensure(self, sha: str) -> bool:
        if self.present(sha):
            return True
        git(self.clone, ["fetch", "--quiet", "--filter=blob:none", "origin", sha], allow_failure=True)
        return self.present(sha)

    def commit(self, sha: str) -> CommitInfo | None:
        if not self.ensure(sha):
            return None
        output = self.run(["show", "-s", "--format=%H%x00%P%x00%T%x00%ct%x00%B", sha])
        full, parents, tree, committed, message = output.split("\x00", 4)
        return CommitInfo(
            sha=full,
            parents=tuple(parents.split()),
            tree=tree,
            message=message.rstrip("\n"),
            committed_at=datetime.fromtimestamp(int(committed), UTC),
        )

    def blob(self, commit: str, path: str) -> bytes | None:
        if not self.ensure(commit):
            return None
        finished = git(self.clone, ["cat-file", "blob", f"{commit}:{path}"], allow_failure=True)
        if finished.returncode != 0:
            return None
        return finished.stdout

    def changed_paths(self, commit: str, parent: str) -> tuple[str, ...]:
        output = self.run(["diff-tree", "--no-commit-id", "--name-only", "-r", "--no-renames", parent, commit])
        return tuple(line for line in output.splitlines() if line)

    def merge_base(self, left: str, right: str) -> str | None:
        finished = git(self.clone, ["merge-base", left, right], allow_failure=True)
        if finished.returncode != 0:
            return None
        return finished.stdout.decode().strip()

    def is_ancestor(self, ancestor: str, descendant: str) -> bool:
        return git(self.clone, ["merge-base", "--is-ancestor", ancestor, descendant], allow_failure=True).returncode == 0

    def pull_head(self, number: int) -> str | None:
        ref = f"refs/remotes/origin/pull/{number}"
        git(self.clone, ["fetch", "--quiet", "--filter=blob:none", "origin", f"+refs/pull/{number}/head:{ref}"], allow_failure=True)
        finished = git(self.clone, ["rev-parse", "--verify", "--quiet", ref], allow_failure=True)
        if finished.returncode != 0:
            return None
        return finished.stdout.decode().strip()

    def tags(self, pattern: str) -> tuple[TagRef, ...]:
        output = self.run(["for-each-ref", "--format=%(refname:short)%00%(*objectname)%00%(objectname)", f"refs/tags/{pattern}"])
        found = []
        for line in output.splitlines():
            name, peeled, direct = line.split("\x00")
            found.append(TagRef(name=name, commit=peeled or direct))
        return tuple(found)

    def commits_between(self, base: str, head: str) -> tuple[str, ...]:
        output = self.run(["rev-list", "--reverse", f"{base}..{head}"])
        return tuple(output.split())

    def paths(self, commit: str, prefix: str) -> tuple[str, ...]:
        output = self.run(["ls-tree", "-r", "--name-only", commit, "--", prefix])
        return tuple(line for line in output.splitlines() if line)

    def head(self, branch: str) -> str:
        return self.run(["rev-parse", "--verify", f"refs/heads/{branch}"]).strip()

    def file_log(self, head: str, path: str) -> tuple[FileCommit, ...]:
        """The commits on `head` that changed a file, oldest first, following renames."""
        output = self.run(["log", "--follow", "--format=@@%H", "--name-only", head, "--", path])
        found: list[FileCommit] = []
        sha = ""
        for line in output.splitlines():
            if line.startswith("@@"):
                sha = line[2:]
            elif line.strip() and sha:
                found.append(FileCommit(sha=sha, path=line.strip()))
                sha = ""
        return tuple(reversed(found))


def commit_answer(info: CommitInfo | None) -> JsonValue:
    if info is None:
        return None
    return {"sha": info.sha, "parents": list(info.parents), "tree": info.tree, "message": info.message, "committed_at": info.committed_at.isoformat()}


def commit_from(answer: JsonValue) -> CommitInfo | None:
    if answer is None:
        return None
    assert isinstance(answer, dict)
    return CommitInfo(
        sha=str(answer["sha"]),
        parents=tuple(str(parent) for parent in answer["parents"] or []),
        tree=str(answer["tree"]),
        message=str(answer["message"]),
        committed_at=datetime.fromisoformat(str(answer["committed_at"])),
    )


def tags_answer(tags: tuple[TagRef, ...]) -> JsonValue:
    return [[tag.name, tag.commit] for tag in tags]


def tags_from(answer: JsonValue) -> tuple[TagRef, ...]:
    assert isinstance(answer, list)
    return tuple(TagRef(name=str(pair[0]), commit=str(pair[1])) for pair in answer if isinstance(pair, list))


def file_log_answer(found: tuple[FileCommit, ...]) -> JsonValue:
    return [[item.sha, item.path] for item in found]


def file_log_from(answer: JsonValue) -> tuple[FileCommit, ...]:
    assert isinstance(answer, list)
    return tuple(FileCommit(sha=str(pair[0]), path=str(pair[1])) for pair in answer if isinstance(pair, list))


def strings(answer: JsonValue) -> tuple[str, ...]:
    assert isinstance(answer, list)
    return tuple(str(item) for item in answer)


@dataclass
class RecordingGit:
    """Answers from the live clone and journals each answer, with blob bytes as stored objects."""

    live: GitObjects
    store: Store
    repository: str

    def keep(self, operation: str, arguments: tuple[str, ...], answer: JsonValue, sha256: str | None) -> None:
        self.store.record_git(self.repository, GitAnswer(operation=operation, arguments=arguments, answer=answer, object_sha256=sha256))

    def commit(self, sha: str) -> CommitInfo | None:
        info = self.live.commit(sha)
        self.keep("commit", (sha,), commit_answer(info), None)
        return info

    def blob(self, commit: str, path: str) -> bytes | None:
        data = self.live.blob(commit, path)
        sha256 = None
        if data is not None:
            sha256 = self.store.put_object(data)
        self.keep("blob", (commit, path), data is not None, sha256)
        return data

    def changed_paths(self, commit: str, parent: str) -> tuple[str, ...]:
        paths = self.live.changed_paths(commit, parent)
        self.keep("changed_paths", (commit, parent), list(paths), None)
        return paths

    def merge_base(self, left: str, right: str) -> str | None:
        base = self.live.merge_base(left, right)
        self.keep("merge_base", (left, right), base, None)
        return base

    def is_ancestor(self, ancestor: str, descendant: str) -> bool:
        answer = self.live.is_ancestor(ancestor, descendant)
        self.keep("is_ancestor", (ancestor, descendant), answer, None)
        return answer

    def pull_head(self, number: int) -> str | None:
        head = self.live.pull_head(number)
        self.keep("pull_head", (str(number),), head, None)
        return head

    def tags(self, pattern: str) -> tuple[TagRef, ...]:
        found = self.live.tags(pattern)
        self.keep("tags", (pattern,), tags_answer(found), None)
        return found

    def commits_between(self, base: str, head: str) -> tuple[str, ...]:
        found = self.live.commits_between(base, head)
        self.keep("commits_between", (base, head), list(found), None)
        return found

    def paths(self, commit: str, prefix: str) -> tuple[str, ...]:
        found = self.live.paths(commit, prefix)
        self.keep("paths", (commit, prefix), list(found), None)
        return found

    def head(self, branch: str) -> str:
        found = self.live.head(branch)
        self.keep("head", (branch,), found, None)
        return found

    def file_log(self, head: str, path: str) -> tuple[FileCommit, ...]:
        found = self.live.file_log(head, path)
        self.keep("file_log", (head, path), file_log_answer(found), None)
        return found


@dataclass
class ReplayGit:
    """Answers every operation from the store's git journal and refuses one it never recorded."""

    store: Store
    repository: str

    def answer(self, operation: str, arguments: tuple[str, ...]) -> GitAnswer:
        found = self.store.git_answer(self.repository, operation, arguments)
        if found is None:
            raise ReplayMiss(f"no recorded git answer for {operation} {json.dumps(arguments)}")
        return found

    def commit(self, sha: str) -> CommitInfo | None:
        return commit_from(self.answer("commit", (sha,)).answer)

    def blob(self, commit: str, path: str) -> bytes | None:
        found = self.answer("blob", (commit, path))
        if found.object_sha256 is None:
            return None
        return self.store.get_object(found.object_sha256)

    def changed_paths(self, commit: str, parent: str) -> tuple[str, ...]:
        return strings(self.answer("changed_paths", (commit, parent)).answer)

    def merge_base(self, left: str, right: str) -> str | None:
        answer = self.answer("merge_base", (left, right)).answer
        if answer is None:
            return None
        return str(answer)

    def is_ancestor(self, ancestor: str, descendant: str) -> bool:
        return self.answer("is_ancestor", (ancestor, descendant)).answer is True

    def pull_head(self, number: int) -> str | None:
        answer = self.answer("pull_head", (str(number),)).answer
        if answer is None:
            return None
        return str(answer)

    def tags(self, pattern: str) -> tuple[TagRef, ...]:
        return tags_from(self.answer("tags", (pattern,)).answer)

    def commits_between(self, base: str, head: str) -> tuple[str, ...]:
        return strings(self.answer("commits_between", (base, head)).answer)

    def paths(self, commit: str, prefix: str) -> tuple[str, ...]:
        return strings(self.answer("paths", (commit, prefix)).answer)

    def head(self, branch: str) -> str:
        return str(self.answer("head", (branch,)).answer)

    def file_log(self, head: str, path: str) -> tuple[FileCommit, ...]:
        return file_log_from(self.answer("file_log", (head, path)).answer)
