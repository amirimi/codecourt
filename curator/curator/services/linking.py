"""The scan's links from a fix to the earlier pull requests that may have caused what it corrects (docs/curator.md,
"The scan"). Text comes first, then the pull requests that last wrote the lines the fix removes or rewrites, then the
last one to edit the same function, which answers for a fix that only adds lines and for lines a reformatting moved."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime

from curator.domain.code_shape import replaced_lines
from curator.domain.corrections import LINK_ORDER, Link, MergedPull, PullIndex, mentions
from curator.domain.profile import Source
from curator.domain.readers import reader_for
from curator.domain.scan import Dropped, ScannedLink
from curator.services.lineage import History, decoded
from curator.services.ports import GitObjects
from curator.services.search import Edit, Edits, Issues, blamed_in_issues, text_links

SOURCE_DIRECTORY = "src/"


def standing_name(function: str) -> str:
    """A function's name without a leading `src/`, so a move to a source layout leaves it the same function."""
    return function.removeprefix(SOURCE_DIRECTORY)


@dataclass(frozen=True)
class Landed:
    """The merged pull requests on the default branch since the window opened, oldest first."""

    pulls: tuple[MergedPull, ...]
    edits: Edits
    history: History
    by_commit: dict[str, MergedPull] = field(init=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "by_commit", {pull.merge_commit: pull for pull in self.pulls})

    def pull(self, number: int) -> MergedPull:
        return next(pull for pull in self.pulls if pull.number == number)

    def before(self, later: MergedPull) -> tuple[MergedPull, ...]:
        return tuple(pull for pull in self.pulls if pull.merged_at < later.merged_at)

    def functions(self, pull: MergedPull) -> dict[str, Edit]:
        return {standing_name(name): edit for name, edit in self.edits.of(pull.merge_commit).items()}

    def parent(self, pull: MergedPull) -> str:
        return self.history.commit(pull.merge_commit).parents[0]


@dataclass(frozen=True)
class Suspects:
    """The earlier pull requests a fix links to, strongest first and each once, and the links that name none."""

    links: tuple[Link, ...]
    dropped: tuple[ScannedLink, ...]


def fixed_functions(landed: Landed, pull: MergedPull) -> tuple[str, ...]:
    """The functions a pull request changes in a small way."""
    return tuple(name for name, edit in landed.functions(pull).items() if edit.small())


def function_history(landed: Landed, later: MergedPull) -> tuple[MergedPull, ...]:
    """The earlier pull requests that edited any function the fix changes in a small way, oldest first."""
    wanted = set(fixed_functions(landed, later))
    return tuple(pull for pull in landed.before(later) if wanted & landed.functions(pull).keys())


@dataclass
class Linker:
    git: GitObjects
    source: Source
    landed: Landed
    issues: Issues

    def index(self) -> PullIndex:
        return PullIndex(pulls=self.landed.pulls)

    def message(self, pull: MergedPull) -> str:
        return self.landed.history.commit(pull.merge_commit).message

    def by_text(self, later: MergedPull) -> tuple[Link, ...]:
        message = self.message(later)
        found = (*text_links(later, message, self.index(), self.source.repository), *blamed_in_issues(later, message, self.index(), self.issues, self.source.repository))
        earlier = {pull.number for pull in self.landed.before(later)}
        return tuple(link for link in found if link.earlier in earlier)

    def by_mention(self, later: MergedPull) -> tuple[Link, ...]:
        """The earlier pull requests the fix's text names without blaming them, when both change one function."""
        edited = self.landed.functions(later).keys()
        shared = {pull.number for pull in self.landed.before(later) if edited & self.landed.functions(pull).keys()}
        return tuple(link for link in mentions(later, self.message(later), self.index(), self.source.repository) if link.earlier in shared)

    def fixed_paths(self, later: MergedPull) -> tuple[str, ...]:
        return tuple(dict.fromkeys(edit.change.path for edit in self.landed.functions(later).values() if edit.small()))

    def replaced(self, later: MergedPull, path: str) -> tuple[int, ...]:
        before = decoded(self.git.blob(self.landed.parent(later), path)) or ""
        after = decoded(self.git.blob(later.merge_commit, path)) or ""
        return replaced_lines(before, after, reader_for(self.source.language).comment)

    def writers(self, later: MergedPull) -> Counter[str]:
        """How many of the lines the fix removes or rewrites each earlier commit last wrote."""
        found: Counter[str] = Counter()
        for path in self.fixed_paths(later):
            lines = self.replaced(later, path)
            if lines:
                blamed = self.git.blame(self.landed.parent(later), path)
                found.update(blamed[line - 1] for line in lines)
        return found

    def last_writer(self, later: MergedPull) -> int | None:
        """The pull request that last wrote most of the lines the fix replaces, or None when none does or the code is
        older than the window. Of two that wrote as many, a pull request comes before a commit outside one."""
        writers = self.writers(later)
        most = max(writers.values(), default=0)
        pulls = (self.landed.by_commit.get(commit) for commit in sorted(writers) if writers[commit] == most)
        return next((pull.number for pull in pulls if pull is not None), None)

    def dropped(self, later: MergedPull, commit: str, evidence: str, opened: datetime) -> ScannedLink:
        reason: Dropped = "outside_pull_requests"
        if self.landed.history.commit(commit).committed_at < opened:
            reason = "before_window"
        return ScannedLink(later=later.number, earlier=None, commit=commit, kind="lines", evidence=evidence, dropped=reason, verdict=None)

    def by_function(self, later: MergedPull) -> tuple[Link, ...]:
        """The last pull request to change, in a small way, a function the fix changes in one."""
        wanted = set(fixed_functions(self.landed, later))
        last = next((pull for pull in reversed(self.landed.before(later)) if wanted.intersection(fixed_functions(self.landed, pull))), None)
        if last is None:
            return ()
        shared = sorted(wanted.intersection(fixed_functions(self.landed, last)))
        return (Link(kind="function", earlier=last.number, later=later.number, evidence=f"last edited {', '.join(shared)}", issue=None),)

    def suspects(self, later: MergedPull, opened: datetime) -> Suspects:
        links = [*self.by_text(later), *self.by_mention(later)]
        dropped: list[ScannedLink] = []
        writers = self.writers(later)
        total = sum(writers.values())
        for commit, count in sorted(writers.items(), key=lambda item: (-item[1], item[0])):
            evidence = f"last wrote {count} of {total} replaced lines"
            earlier = self.landed.by_commit.get(commit)
            if earlier is None:
                dropped.append(self.dropped(later, commit, evidence, opened))
            else:
                links.append(Link(kind="lines", earlier=earlier.number, later=later.number, evidence=evidence, issue=None))
        links.extend(self.by_function(later))
        return Suspects(links=strongest(tuple(links)), dropped=tuple(dropped))


def strongest(links: tuple[Link, ...]) -> tuple[Link, ...]:
    """Each earlier pull request once, by its strongest kind of link, keeping the given order within a kind."""
    kept: dict[int, Link] = {}
    for link in sorted(links, key=lambda found: LINK_ORDER.index(found.kind)):
        kept.setdefault(link.earlier, link)
    return tuple(kept.values())
