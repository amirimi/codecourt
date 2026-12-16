"""`curator search`: a repository's pairs of merged pull requests where the later one corrects the earlier.

Git reads what every merged pull request since the horizon changed, function by function. A later pull request is a
candidate fix when it makes a small tested change to a function an earlier pull request changed in a small way. Only
the candidate fixes are read for correction links, so an issue is fetched only when a candidate names it. A link
becomes a pair for each function both pull requests changed within the limits."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Protocol

from curator.domain.corrections import (
    LINK_ORDER,
    SMALL_CHANGE,
    Link,
    MergedPull,
    Pair,
    PullIndex,
    issue_links,
    mentioned_issues,
    named_links,
    revert_links,
)
from curator.domain.lineage import ChangeKind, FunctionChange, Lineage, function_change
from curator.domain.profile import Source
from curator.domain.readers import reader_for
from curator.domain.source_shape import SourceReader
from curator.services.lineage import FileChanges, History, decoded, is_test_path
from curator.services.observe import under
from curator.services.ports import GitObjects


class PullTexts(Protocol):
    def merged_pulls(self) -> tuple[MergedPull, ...]: ...

    def issue_text(self, number: int) -> str | None: ...


@dataclass(frozen=True)
class Edit:
    """What one merge commit did to one function, with the lines it changed in the function's file."""

    change: FunctionChange
    member: str
    lines: int

    @property
    def function(self) -> str:
        return f"{self.change.path}::{self.member}"

    def small(self) -> bool:
        return self.lines <= SMALL_CHANGE


@dataclass(frozen=True)
class Searched:
    horizon: date
    pulls: int
    on_branch: int
    fixes: int
    issues: int
    links: tuple[Link, ...]
    pairs: tuple[Pair, ...]


def changed_members(git: GitObjects, reader: SourceReader, sha: str, parent: str, path: str) -> dict[str, ChangeKind]:
    """Each function of the file the commit created or whose syntax tree it changed."""
    after = reader.function_trees(decoded(git.blob(sha, path)) or "")
    before = reader.function_trees(decoded(git.blob(parent, path)) or "")
    found: dict[str, ChangeKind] = {}
    for member, tree in after.items():
        if member not in before:
            found[member] = "created"
        elif before[member] != tree:
            found[member] = "changed"
    return found


def package_path(path: str, source: Source) -> bool:
    return reader_for(source.language).is_source(path) and under(path, source.package_roots) and not is_test_path(path, source)


@dataclass
class Edits:
    """Each merge commit's function edits, read once."""

    git: GitObjects
    source: Source
    history: History
    sizes: FileChanges
    read: dict[str, dict[str, Edit]] = field(default_factory=dict)

    def of(self, sha: str) -> dict[str, Edit]:
        if sha not in self.read:
            self.read[sha] = self.measured(sha)
        return self.read[sha]

    def measured(self, sha: str) -> dict[str, Edit]:
        info = self.history.commit(sha)
        if not info.parents:
            return {}
        parent = info.parents[0]
        found: dict[str, Edit] = {}
        for path in self.git.changed_paths(sha, parent):
            if not package_path(path, self.source):
                continue
            for member, kind in changed_members(self.git, reader_for(self.source.language), sha, parent, path).items():
                change = function_change(sha, path, kind, info.committed_at, info.message, member, self.history.suite_edit(sha))
                edit = Edit(change=change, member=member, lines=self.sizes.size(sha, path))
                found[edit.function] = edit
        return found


def on_branch(git: GitObjects, sha: str, branch: str) -> bool:
    """Whether the commit sits on the branch. The question names the branch's ref, whose answer for a commit never
    changes as the branch moves on, so a replay asks what the live search asked whatever head the store first saw."""
    return git.commit(sha) is not None and git.is_ancestor(sha, f"refs/heads/{branch}")


def candidate(later: MergedPull, landed: tuple[MergedPull, ...], edits: Edits) -> bool:
    """Whether the pull request makes a small tested change to a function an earlier one changed in a small way."""
    earlier = tuple(pull for pull in landed if pull.merged_at < later.merged_at)
    for function, fix in edits.of(later.merge_commit).items():
        if fix.small() and fix.change.tested and any(small_edit(edits, pull.merge_commit, function) for pull in earlier):
            return True
    return False


def small_edit(edits: Edits, sha: str, function: str) -> bool:
    found = edits.of(sha).get(function)
    return found is not None and found.small()


@dataclass
class Issues:
    """Each issue's text, fetched once however many candidate fixes name it."""

    texts: PullTexts
    read: dict[int, str | None] = field(default_factory=dict)

    def text(self, number: int) -> str | None:
        if number not in self.read:
            self.read[number] = self.texts.issue_text(number)
        return self.read[number]


def links_of(later: MergedPull, message: str, index: PullIndex, issues: Issues, repository: str) -> tuple[Link, ...]:
    found = [*revert_links(later, message, index, repository), *named_links(later, message, index, repository)]
    for number in mentioned_issues(later, message, index, repository):
        text = issues.text(number)
        if text is not None:
            found.extend(issue_links(later, number, text, index, repository))
    return tuple(found)


def pairs_of(links: tuple[Link, ...], landed: tuple[MergedPull, ...], edits: Edits) -> tuple[Pair, ...]:
    """A pair for each function both pull requests of a link changed within the limits, the later one tested. A pair
    that several links give keeps the most direct one, and pairs come most direct first, then newest fix first."""
    by_number = {pull.number: pull for pull in landed}
    kept: dict[tuple[int, int, str], Pair] = {}
    for link in sorted(links, key=lambda found: LINK_ORDER.index(found.kind)):
        earlier, later = by_number[link.earlier], by_number[link.later]
        if earlier.merged_at >= later.merged_at:
            continue
        broke_edits = edits.of(earlier.merge_commit)
        for function, fix in edits.of(later.merge_commit).items():
            broke = broke_edits.get(function)
            if broke is None or not broke.small() or not fix.small() or not fix.change.tested:
                continue
            kept.setdefault((link.earlier, link.later, function), Pair(link=link, path=fix.change.path, member=fix.member, earlier=broke.change, later=fix.change, earlier_lines=broke.lines, later_lines=fix.lines))
    return tuple(sorted(kept.values(), key=lambda pair: (LINK_ORDER.index(pair.link.kind), -by_number[pair.link.later].merged_at.timestamp(), pair.key)))


def search(git: GitObjects, texts: PullTexts, source: Source, horizon: date) -> Searched:
    pulls = texts.merged_pulls()
    history = History(git=git, source=source)
    edits = Edits(git=git, source=source, history=history, sizes=FileChanges(git=git))
    landed = tuple(sorted((pull for pull in pulls if pull.merged_at.date() >= horizon and on_branch(git, pull.merge_commit, source.default_branch)), key=lambda pull: pull.merged_at))
    index = PullIndex(pulls=landed)
    fixes = tuple(pull for pull in landed if candidate(pull, landed, edits))
    issues = Issues(texts=texts)
    links = tuple(link for later in fixes for link in links_of(later, history.commit(later.merge_commit).message, index, issues, source.repository))
    return Searched(horizon=horizon, pulls=len(pulls), on_branch=len(landed), fixes=len(fixes), issues=len(issues.read), links=links, pairs=pairs_of(links, landed, edits))


def pair_lineage(git: GitObjects, source: Source, path: str, member: str, span: tuple[str, str]) -> Lineage | None:
    """The function's lineage of the pair's two merge commits, or None when either commit leaves the function as it was
    or without it."""
    history = History(git=git, source=source)
    changes: list[FunctionChange] = []
    for sha in span:
        info = history.commit(sha)
        if not info.parents:
            return None
        kind = changed_members(git, reader_for(source.language), sha, info.parents[0], path).get(member)
        if kind is None:
            return None
        changes.append(function_change(sha, path, kind, info.committed_at, info.message, member, history.suite_edit(sha)))
    return Lineage(path=path, member=member, changes=tuple(changes))
