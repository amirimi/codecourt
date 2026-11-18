"""The pull request that landed a commit is the one whose merge commit or head it is, not the lowest that holds it."""

from dataclasses import dataclass
from datetime import UTC, datetime

from curator.domain.contracts import ArtifactVersion, PullSnapshot, SourceResult
from curator.services.assemble import owning_pull


def snapshot(number: int, merge_commit: str, head: str, commits: tuple[str, ...], merged: bool) -> PullSnapshot:
    merged_at = None
    if merged:
        merged_at = datetime(2024, 1, 2, tzinfo=UTC)
    return PullSnapshot(
        repository="o/r", number=number, version=f"v{number}", title="t", body_version=None, author=None,
        created_at=datetime(2024, 1, 1, tzinfo=UTC), merged_at=merged_at, merge_commit=merge_commit, base_ref="main",
        head=head, commits=commits, commit_versions=(), files=(), reviews=(), review_comments=(), issue_comments=(),
        timeline=(), closes=(), references=(), complete={},
    )


@dataclass
class Pulls:
    pulls: dict[int, PullSnapshot]

    def commit_pulls(self, repository: str, sha: str) -> tuple[int, ...]:
        return tuple(self.pulls)

    def pull(self, repository: str, number: int) -> SourceResult:
        return SourceResult(status="complete", retry_at=None, versions=(), pull=self.pulls[number], issue=None, gaps=())

    def issue(self, repository: str, number: int) -> SourceResult:
        raise AssertionError("no issue is read")

    def text(self, version_id: str) -> str | None:
        return None

    def version(self, version_id: str) -> ArtifactVersion | None:
        return None

    def advisories(self, repository: str) -> SourceResult:
        raise AssertionError("no advisory is read")


def test_the_pull_whose_merge_commit_it_is_wins_over_a_lower_one_that_only_holds_it():
    sources = Pulls({3: snapshot(3, "m3", "h3", ("abc",), True), 7: snapshot(7, "abc", "h7", (), True)})
    assert owning_pull(sources, "o/r", "abc") == 7


def test_a_pull_that_holds_the_commit_is_taken_when_none_merged_it_and_an_unmerged_one_never():
    sources = Pulls({2: snapshot(2, "m2", "abc", (), False), 5: snapshot(5, "m5", "h5", ("abc",), True)})
    assert owning_pull(sources, "o/r", "abc") == 5
    assert owning_pull(Pulls({2: snapshot(2, "m2", "abc", (), False)}), "o/r", "abc") is None
