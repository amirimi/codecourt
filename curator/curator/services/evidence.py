"""What a repository's archive holds about its pieces: each pull request's words, what people wrote on it, and the files
it changed (docs/curator.md, "The archive"). It is read from the archive alone, with no clone and no network."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from curator.domain.bugs import HIDDEN
from curator.domain.conversation import ClosedPull, Comment, LineComment, by_maintainer
from curator.domain.corrections import IssueText
from curator.domain.profile import Source
from curator.domain.scan import Bug
from curator.services.lineage import decoded, is_test_path
from curator.services.ports import GitObjects
from curator.services.search import package_path
from curator.services.stocking import Conversations


@dataclass(frozen=True)
class FileChange:
    """One changed file's text on each side. None means the file did not exist there."""

    path: str
    before: str | None
    after: str | None


@dataclass(frozen=True)
class Changed:
    """What one pull request changed. `others` holds no code the curator reads, such as documentation."""

    package: tuple[FileChange, ...]
    tests: tuple[FileChange, ...]
    others: tuple[str, ...]


@dataclass(frozen=True)
class Evidence:
    """`head` is the commit the scan read the default branch at."""

    source: Source
    head: str
    pulls: Mapping[int, ClosedPull]
    discussion: Mapping[int, tuple[Comment, ...]]
    remarks: Mapping[int, tuple[LineComment, ...]]
    bugs: tuple[Bug, ...]
    texts: Conversations
    git: GitObjects

    def before(self, commit: str) -> str:
        """What a commit that landed is compared with."""
        info = self.git.commit(commit)
        assert info is not None and info.parents, f"{commit} landed on a branch that already had a commit"
        return info.parents[0]

    def landed(self, commit: str) -> Changed:
        return self.changed(self.before(commit), commit)

    def proposed(self, commit: str) -> Changed:
        """A pull request that never landed, compared with the point where it left the default branch."""
        base = self.git.merge_base(commit, self.head)
        assert base is not None, f"{commit} shares no history with {self.head}"
        return self.changed(base, commit)

    def changed(self, base: str, commit: str) -> Changed:
        paths = self.git.changed_paths(commit, base)
        package = tuple(path for path in paths if package_path(path, self.source))
        tests = tuple(path for path in paths if is_test_path(path, self.source))
        return Changed(
            package=tuple(self.between(base, commit, path) for path in package),
            tests=tuple(self.between(base, commit, path) for path in tests),
            others=tuple(path for path in paths if path not in package and path not in tests),
        )

    def between(self, earlier: str, later: str, path: str) -> FileChange:
        return FileChange(path=path, before=decoded(self.git.blob(earlier, path)), after=decoded(self.git.blob(later, path)))

    def as_reviewed(self, commit: str, merge: str, path: str) -> FileChange:
        """One file of a commit under review, compared with where its branch began, or with what the merge landed on when
        the branch itself was merged and began nowhere else."""
        own = next((file for file in self.proposed(commit).package if file.path == path), None)
        if own is not None:
            return own
        return self.between(self.before(merge), commit, path)

    def merge(self, number: int) -> str:
        merged = self.pulls[number].merged
        assert merged is not None, f"a review piece comes from a pull request that merged, and {number} did not"
        return merged.merge_commit

    def comments(self, number: int) -> tuple[Comment, ...]:
        """Everything people wrote on a pull request, oldest first. Its reviews were read only when no maintainer
        answered any other way, so they are asked for only then."""
        pull = self.pulls[number]
        written = (*self.discussion.get(number, ()), *(remark.comment for remark in self.remarks.get(number, ())))
        if pull.merged is None and not any(by_maintainer(comment, pull) for comment in written):
            written = (*written, *self.texts.reviews(number))
        return tuple(sorted((comment for comment in written if not comment.bot), key=lambda comment: (comment.written_at, comment.id)))

    def thread(self, number: int, urls: tuple[str, ...]) -> tuple[Comment, ...]:
        """The line comments at the given addresses, in the order the piece names them."""
        written = {remark.comment.url: remark.comment for remark in self.remarks.get(number, ())}
        return tuple(written[url] for url in urls)

    def issues(self, number: int) -> tuple[IssueText, ...]:
        """The issues a fix closes, as the scan mapped them."""
        named = (bug.issue for bug in self.bugs if bug.issue is not None and any(fix.pull == number for fix in bug.fixes))
        return tuple(issue for issue in (self.texts.issue(name) for name in named) if issue is not None)


def visible(text: str) -> str:
    """A text as GitHub shows it, without the hidden comments its template left."""
    return HIDDEN.sub("", text.replace("\r\n", "\n")).strip()
