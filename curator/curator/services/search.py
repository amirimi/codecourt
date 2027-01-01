"""`curator search`: a repository's pairs of merged pull requests where the later one corrects the earlier.

Git reads what every merged pull request since the horizon changed, function by function, and every pull request's own
text is read for correction links. A later pull request is a candidate fix when it makes a small tested change to a
function an earlier pull request changed in a small way, and only the issues a candidate names are fetched and read for
links. A link becomes a pair for each function both pull requests changed within the limits, when either edits a test.
A fix copied to another branch makes no pair when the fix it copies makes the same one.

The report says why each link that made no pair was dropped."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Literal, Protocol

from curator.domain.corrections import (
    LINK_ORDER,
    SMALL_CHANGE,
    IssueText,
    Link,
    MergedPull,
    Pair,
    PullIndex,
    copied_from,
    issue_links,
    mentioned_issues,
    named_links,
    paired_changes,
    revert_links,
)
from curator.domain.lineage import ChangeKind, FunctionChange, Lineage, SuiteEdit, function_change
from curator.domain.profile import Source
from curator.domain.readers import reader_for
from curator.domain.source_shape import SourceReader
from curator.services.lineage import FileChanges, History, decoded, is_test_path
from curator.services.observe import under
from curator.services.ports import GitObjects


LossReason = Literal[
    "not_earlier",
    "fix_edits_no_function",
    "earlier_edits_no_function",
    "no_shared_function",
    "over_sixty_lines",
    "no_edited_test",
    "copied_fix",
]
LOSS_ORDER: tuple[LossReason, ...] = (
    "not_earlier",
    "fix_edits_no_function",
    "earlier_edits_no_function",
    "no_shared_function",
    "over_sixty_lines",
    "no_edited_test",
    "copied_fix",
)


class PullTexts(Protocol):
    def merged_pulls(self) -> tuple[MergedPull, ...]: ...

    def issue(self, number: int) -> IssueText | None: ...


@dataclass(frozen=True)
class Edit:
    """What one merge commit did to one function, with the lines it changed in the function's file."""

    change: FunctionChange
    member: str
    lines: int
    suite: SuiteEdit

    @property
    def function(self) -> str:
        return f"{self.change.path}::{self.member}"

    def small(self) -> bool:
        return self.lines <= SMALL_CHANGE


@dataclass(frozen=True)
class Loss:
    """A link to an earlier pull request that made no pair, with the first rule it failed."""

    link: Link
    reason: LossReason


@dataclass(frozen=True)
class Searched:
    horizon: date
    pulls: int
    on_branch: int
    fixes: int
    issues: int
    links: tuple[Link, ...]
    pairs: tuple[Pair, ...]
    losses: tuple[Loss, ...]

    @property
    def paired_pulls(self) -> int:
        return len({(pair.link.earlier, pair.link.later) for pair in self.pairs})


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
                suite = self.history.suite_edit(sha)
                change = function_change(sha, path, kind, info.committed_at, info.message, member, suite)
                edit = Edit(change=change, member=member, lines=self.sizes.size(sha, path), suite=suite)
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
    """Each issue, fetched once however many candidate fixes name it."""

    texts: PullTexts
    read: dict[int, IssueText | None] = field(default_factory=dict)

    def issue(self, number: int) -> IssueText | None:
        if number not in self.read:
            self.read[number] = self.texts.issue(number)
        return self.read[number]


def text_links(later: MergedPull, message: str, index: PullIndex, repository: str) -> tuple[Link, ...]:
    return (*revert_links(later, message, index, repository), *named_links(later, message, index, repository))


def blamed_in_issues(later: MergedPull, message: str, index: PullIndex, issues: Issues, repository: str) -> tuple[Link, ...]:
    found: list[Link] = []
    for number in mentioned_issues(later, message, index, repository):
        issue = issues.issue(number)
        if issue is not None:
            found.extend(issue_links(later, number, issue.text, index, repository))
    return tuple(found)


def observed_changes(broke: Edit, fix: Edit) -> tuple[FunctionChange, FunctionChange] | None:
    """The two changes a pair holds, or None when one is too large or no test of either could observe them."""
    if not broke.small() or not fix.small():
        return None
    earlier, later = paired_changes(broke.change, broke.suite, fix.change, fix.suite)
    if not earlier.tested and not later.tested:
        return None
    return earlier, later


def pairs_of(links: tuple[Link, ...], landed: tuple[MergedPull, ...], edits: Edits) -> tuple[Pair, ...]:
    """A pair for each function both pull requests of a link changed within the limits, with a test to observe it. A pair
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
            if broke is None:
                continue
            changes = observed_changes(broke, fix)
            if changes is None:
                continue
            kept.setdefault((link.earlier, link.later, function), Pair(link=link, path=fix.change.path, member=fix.member, earlier=changes[0], later=changes[1], earlier_lines=broke.lines, later_lines=fix.lines))
    return tuple(sorted(kept.values(), key=lambda pair: (LINK_ORDER.index(pair.link.kind), -by_number[pair.link.later].merged_at.timestamp(), pair.key)))


def unfit(earlier: MergedPull, later: MergedPull, edits: Edits) -> LossReason | None:
    """The first rule two linked pull requests fail, in the order of `LOSS_ORDER`, or None when they fit a pair."""
    if earlier.merged_at >= later.merged_at:
        return "not_earlier"
    broke = edits.of(earlier.merge_commit)
    fixed = edits.of(later.merge_commit)
    if not fixed:
        return "fix_edits_no_function"
    if not broke:
        return "earlier_edits_no_function"
    shared = broke.keys() & fixed.keys()
    if not shared:
        return "no_shared_function"
    small = [function for function in shared if broke[function].small() and fixed[function].small()]
    if not small:
        return "over_sixty_lines"
    if all(observed_changes(broke[function], fixed[function]) is None for function in small):
        return "no_edited_test"
    return None


def copied_links(links: tuple[Link, ...], landed: tuple[MergedPull, ...], index: PullIndex, edits: Edits) -> frozenset[tuple[int, int]]:
    """The links whose later pull request copies a fix that needs no second pair: it copies the earlier pull request
    itself, or the fix it copies is linked to the same earlier one and fits a pair with it. Any other copy stays, since
    it can hold the only link to the change it corrects."""
    by_number = {pull.number: pull for pull in landed}
    linked = {(link.earlier, link.later) for link in links}
    found: set[tuple[int, int]] = set()
    for earlier, later in linked:
        for original in copied_from(by_number[later], index):
            if original == earlier or ((earlier, original) in linked and unfit(by_number[earlier], by_number[original], edits) is None):
                found.add((earlier, later))
    return frozenset(found)


def losses_of(links: tuple[Link, ...], landed: tuple[MergedPull, ...], copies: frozenset[tuple[int, int]], edits: Edits) -> tuple[Loss, ...]:
    """Each two pull requests the links name that made no pair, once, by reason and then newest fix first."""
    by_number = {pull.number: pull for pull in landed}
    first: dict[tuple[int, int], Link] = {}
    for link in sorted(links, key=lambda found: LINK_ORDER.index(found.kind)):
        first.setdefault((link.earlier, link.later), link)
    found: list[Loss] = []
    for link in first.values():
        reason = unfit(by_number[link.earlier], by_number[link.later], edits)
        if reason is None and (link.earlier, link.later) in copies:
            reason = "copied_fix"
        if reason is not None:
            found.append(Loss(link=link, reason=reason))
    return tuple(sorted(found, key=lambda loss: (LOSS_ORDER.index(loss.reason), -loss.link.later, loss.link.earlier)))


def search(git: GitObjects, texts: PullTexts, source: Source, horizon: date) -> Searched:
    pulls = texts.merged_pulls()
    history = History(git=git, source=source)
    edits = Edits(git=git, source=source, history=history, sizes=FileChanges(git=git))
    landed = tuple(sorted((pull for pull in pulls if pull.merged_at.date() >= horizon and on_branch(git, pull.merge_commit, source.default_branch)), key=lambda pull: pull.merged_at))
    index = PullIndex(pulls=landed)
    fixes = tuple(pull for pull in landed if candidate(pull, landed, edits))
    issues = Issues(texts=texts)
    named = tuple(link for pull in landed for link in text_links(pull, history.commit(pull.merge_commit).message, index, source.repository))
    blamed = tuple(link for later in fixes for link in blamed_in_issues(later, history.commit(later.merge_commit).message, index, issues, source.repository))
    links = (*named, *blamed)
    copies = copied_links(links, landed, index, edits)
    return Searched(
        horizon=horizon,
        pulls=len(pulls),
        on_branch=len(landed),
        fixes=len(fixes),
        issues=len(issues.read),
        links=links,
        pairs=pairs_of(tuple(link for link in links if (link.earlier, link.later) not in copies), landed, edits),
        losses=losses_of(links, landed, copies, edits),
    )


def pair_lineage(git: GitObjects, source: Source, path: str, member: str, span: tuple[str, str]) -> Lineage | None:
    """The function's lineage of the pair's two merge commits, or None when either commit leaves the function as it was
    or without it."""
    history = History(git=git, source=source)
    earlier = commit_change(git, history, source, path, member, span[0])
    later = commit_change(git, history, source, path, member, span[1])
    if earlier is None or later is None:
        return None
    changes = paired_changes(earlier, history.suite_edit(span[0]), later, history.suite_edit(span[1]))
    return Lineage(path=path, member=member, changes=changes)


def commit_change(git: GitObjects, history: History, source: Source, path: str, member: str, sha: str) -> FunctionChange | None:
    info = history.commit(sha)
    if not info.parents:
        return None
    kind = changed_members(git, reader_for(source.language), sha, info.parents[0], path).get(member)
    if kind is None:
        return None
    return function_change(sha, path, kind, info.committed_at, info.message, member, history.suite_edit(sha))
