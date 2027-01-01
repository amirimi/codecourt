"""The scan's map from each bug to the pull requests that fix it, and the earlier change of a fix no test proves
(docs/curator.md, "The scan"). Pull requests join in the order they merged, so an earlier attempt is already there."""

from __future__ import annotations

from dataclasses import dataclass, field

from curator.domain.bugs import Mapped, closed_by, mapped
from curator.domain.corrections import IssueText, LinkKind, MergedPull, PullIndex
from curator.domain.scan import Bug, MappedFix, ScannedLink, StatedFix, StatedKind
from curator.services.linking import Landed, Linker, fixed_functions
from curator.services.search import Issues

BLAMING: tuple[LinkKind, ...] = ("revert", "named")
NAMING: tuple[LinkKind, ...] = ("issue", "mentioned")


@dataclass(frozen=True)
class Candidate:
    """An earlier change a fix may correct, with what names it."""

    earlier: int
    kind: StatedKind
    link: str


@dataclass(frozen=True)
class Edited:
    """The functions of the fix and of its earlier change that a reader is shown."""

    later: tuple[str, ...]
    earlier: tuple[str, ...]


def shown_functions(landed: Landed, candidate: Candidate, later: MergedPull) -> Edited | None:
    """The functions both change in a small way. A change the text blames, or an earlier attempt, may have changed
    another function, and is shown with its own. None when the earlier change is too large to show or shares nothing."""
    ours, theirs = fixed_functions(landed, later), fixed_functions(landed, landed.pull(candidate.earlier))
    shared = tuple(sorted(set(ours) & set(theirs)))
    if shared:
        return Edited(later=shared, earlier=shared)
    if not theirs or candidate.kind in (*NAMING, "lines"):
        return None
    return Edited(later=tuple(sorted(ours)), earlier=tuple(sorted(theirs)))


def of_kinds(links: tuple[ScannedLink, ...], kinds: tuple[LinkKind, ...]) -> tuple[Candidate, ...]:
    return tuple(Candidate(earlier=link.earlier, kind=link.kind, link=link.evidence) for link in links if link.earlier is not None and link.kind in kinds)


@dataclass
class BugMap:
    landed: Landed
    linker: Linker
    index: PullIndex
    issues: Issues
    repository: str
    fixes: dict[int, list[MappedFix]] = field(default_factory=dict)

    def mapped(self, later: MergedPull) -> Mapped | None:
        message = self.landed.history.commit(later.merge_commit).message
        closed: dict[int, IssueText | None] = {}
        for number in closed_by(later, message, self.repository):
            if self.index.has(number):
                closed[number] = IssueText(text="", labels=(), is_pull=True)
            else:
                closed[number] = self.issues.issue(number)
        return mapped(later, message, closed, self.repository)

    def attempt(self, bug: Mapped) -> tuple[Candidate, ...]:
        """The last pull request that already fixed one of the same issues."""
        tried = [(fix.pull, issue) for issue in bug.issues for fix in self.fixes.get(issue, ())]
        if not tried:
            return ()
        pull, issue = max(tried, key=lambda item: self.landed.pull(item[0]).merged_at)
        return (Candidate(earlier=pull, kind="attempt", link=f"also fixes #{issue}"),)

    def candidate(self, later: MergedPull, bug: Mapped, links: tuple[ScannedLink, ...], cleared: frozenset[int]) -> Candidate | None:
        """The first of an earlier attempt, a pull request the fix's own text blames, one that text or an issue names,
        and the one that last wrote most of the replaced lines. A named one counts only when both change one function
        in a small way, since a text names others too and one issue can list many bugs."""
        named = tuple(item for item in of_kinds(links, NAMING) if shown_functions(self.landed, item, later) is not None)
        writer = self.linker.last_writer(later)
        wrote = tuple(item for item in of_kinds(links, ("lines",)) if item.earlier == writer)
        found = (*self.attempt(bug), *of_kinds(links, BLAMING), *named, *wrote)
        return next((item for item in found if item.earlier not in cleared), None)

    def stated(self, later: MergedPull, bug: Mapped, links: tuple[ScannedLink, ...], cleared: frozenset[int]) -> StatedFix | None:
        """The fix paired with its earlier change, or None when there is none to show. A test that shows which change
        broke the behaviour has the last word, and a change every deciding test passes right after is cleared of it."""
        if any(link.verdict in ("broke", "reverted") for link in links):
            return None
        candidate = self.candidate(later, bug, links, cleared)
        if candidate is None:
            return None
        edited = shown_functions(self.landed, candidate, later)
        if edited is None:
            return None
        return stated_fix(self.landed, later, bug, candidate, edited)

    def add(self, later: MergedPull, bug: Mapped, earlier: int | None, proven: bool) -> None:
        fix = MappedFix(pull=later.number, by=bug.by, evidence=bug.evidence, earlier=earlier, proven=proven)
        for key in bug.issues or (later.number,):
            self.fixes.setdefault(key, []).append(fix)

    def bugs(self) -> tuple[Bug, ...]:
        found: list[Bug] = []
        for key, fixes in self.fixes.items():
            issue: int | None = key
            if self.index.has(key):
                issue = None
            found.append(Bug(issue=issue, fixes=tuple(fixes)))
        return tuple(found)


def stated_fix(landed: Landed, later: MergedPull, bug: Mapped, candidate: Candidate, edited: Edited) -> StatedFix:
    return StatedFix(
        later=later.number,
        earlier=candidate.earlier,
        kind=candidate.kind,
        by=bug.by,
        issues=bug.issues,
        evidence=bug.evidence,
        link=candidate.link,
        functions=edited.later,
        earlier_functions=edited.earlier,
        later_commit=later.merge_commit,
        earlier_commit=landed.pull(candidate.earlier).merge_commit,
    )
