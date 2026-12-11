"""`curator lineage`: every function of a profile's package with its lineage, ranked by interest. Git alone answers,
so the command makes no model request and starts no container."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from curator.domain.code_shape import changed_line_count
from curator.domain.lineage import ChangeKind, FunctionChange, Lineage, SuiteEdit, function_change, function_trees, ranked, suite_edit
from curator.domain.profile import Source
from curator.domain.screen import small_pairs
from curator.services.observe import under
from curator.services.ports import CommitInfo, FileCommit, GitObjects


def is_test_path(path: str, source: Source) -> bool:
    name = path.rsplit("/", 1)[-1]
    return path.endswith(".py") and (under(path, source.test_roots) or name.startswith("test_") or name.endswith("_test.py"))


def package_files(git: GitObjects, head: str, source: Source) -> tuple[str, ...]:
    found: list[str] = []
    for root in source.package_roots:
        found.extend(path for path in git.paths(head, root) if path.endswith(".py") and not is_test_path(path, source))
    return tuple(sorted(set(found)))


def decoded(data: bytes | None) -> str | None:
    if data is None:
        return None
    return data.decode("utf-8", errors="replace")


@dataclass
class History:
    """Commit facts and test edits read once per commit, since many functions share a commit."""

    git: GitObjects
    source: Source
    commits: dict[str, CommitInfo] = field(default_factory=dict)
    edits: dict[str, SuiteEdit] = field(default_factory=dict)

    def commit(self, sha: str) -> CommitInfo:
        if sha not in self.commits:
            info = self.git.commit(sha)
            assert info is not None, f"the lineage names {sha}, which git cannot read"
            self.commits[sha] = info
        return self.commits[sha]

    def suite_edit(self, sha: str) -> SuiteEdit:
        if sha not in self.edits:
            info = self.commit(sha)
            parent = next(iter(info.parents), None)
            pairs: list[tuple[str | None, str | None]] = []
            if parent is not None:
                for path in self.git.changed_paths(sha, parent):
                    if is_test_path(path, self.source):
                        pairs.append((decoded(self.git.blob(parent, path)), decoded(self.git.blob(sha, path))))
            self.edits[sha] = suite_edit(tuple(pairs))
        return self.edits[sha]


@dataclass(frozen=True)
class Touch:
    sha: str
    path: str
    kind: ChangeKind


def touches(git: GitObjects, log: tuple[FileCommit, ...]) -> dict[str, list[Touch]]:
    """For each function in a file's history, the commits that created or changed its syntax tree, oldest first."""
    found: dict[str, list[Touch]] = {}
    previous: dict[str, str] = {}
    for entry in log:
        source = decoded(git.blob(entry.sha, entry.path))
        if source is None:
            previous = {}
            continue
        current = function_trees(source)
        for name, tree in current.items():
            if name not in previous:
                if name not in found:
                    found[name] = [Touch(sha=entry.sha, path=entry.path, kind="created")]
            elif previous[name] != tree:
                found.setdefault(name, []).append(Touch(sha=entry.sha, path=entry.path, kind="changed"))
        previous = current
    return found


def lineage_of(path: str, member: str, items: list[Touch], history: History) -> Lineage:
    changes: list[FunctionChange] = []
    for item in items:
        info = history.commit(item.sha)
        changes.append(function_change(item.sha, item.path, item.kind, info.committed_at, info.message, member, history.suite_edit(item.sha)))
    return Lineage(path=path, member=member, changes=tuple(changes))


def lineages(git: GitObjects, source: Source, head: str, paths: tuple[str, ...]) -> tuple[Lineage, ...]:
    """The lineage of every function under the given files at `head`, or under the whole package when none is given."""
    history = History(git=git, source=source)
    files = paths or package_files(git, head, source)
    found: list[Lineage] = []
    for path in files:
        standing = function_trees(decoded(git.blob(head, path)) or "")
        for member, items in touches(git, git.file_log(head, path)).items():
            if member in standing:
                found.append(lineage_of(path, member, items, history))
    return tuple(found)


@dataclass
class FileChanges:
    """The lines each commit changes in one file, measured against its first parent, once per commit and file however
    many functions share the edit."""

    git: GitObjects
    measured: dict[tuple[str, str], int] = field(default_factory=dict)

    def size(self, sha: str, path: str) -> int:
        if (sha, path) not in self.measured:
            info = self.git.commit(sha)
            assert info is not None, f"the lineage names {sha}, which git cannot read"
            before = ""
            if info.parents:
                before = decoded(self.git.blob(info.parents[0], path)) or ""
            self.measured[(sha, path)] = changed_line_count(before, decoded(self.git.blob(sha, path)) or "")
        return self.measured[(sha, path)]

    def sizes(self, lineage: Lineage) -> dict[str, int]:
        return {change.sha: self.size(change.sha, change.path) for change in lineage.changes}


def pair_counts(git: GitObjects, found: tuple[Lineage, ...], horizon: date) -> dict[str, int]:
    """Each lineage's count of small corrected pairs since the horizon, by its key."""
    changes = FileChanges(git=git)
    return {lineage.key: len(small_pairs(lineage, changes.sizes(lineage), horizon)) for lineage in found}


def ranked_lineages(git: GitObjects, source: Source, paths: tuple[str, ...], horizon: date) -> tuple[tuple[Lineage, ...], dict[str, int]]:
    """The ranked lineages, with the pair counts that ranked them."""
    found = lineages(git, source, git.head(source.default_branch), paths)
    pairs = pair_counts(git, found, horizon)
    return ranked(found, horizon, pairs), pairs
