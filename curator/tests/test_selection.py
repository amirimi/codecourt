"""The held seed's selection: a judgement a reader can test in its pull request, and a catalogue that holds no more held
challenges from one repository than fixed or reverted ones."""

from datetime import UTC, datetime, timedelta

from curator.domain.contracts import ArtifactVersion, PullSnapshot
from curator.domain.families import HELD, LINEAGE
from curator.domain.lineage import FunctionChange
from curator.domain.selection import Remark, judgement, outlived, tally

MERGED = datetime(2024, 3, 1, tzinfo=UTC)


def pull() -> PullSnapshot:
    return PullSnapshot(
        repository="o/r", number=7, version="av_pull", title="T", body_version=None, author="author", created_at=MERGED - timedelta(days=3),
        merged_at=MERGED, merge_commit="m", base_ref="main", head="h", commits=("c",), commit_versions=(), files=(), reviews=(), review_comments=(),
        issue_comments=(), timeline=(), closes=(), references=(), complete={},
    )


def remark(kind: str, author: str | None, at: datetime, text: str, agent: str = "unknown") -> Remark:
    version = ArtifactVersion.model_validate({
        "id": f"av_{kind}_{author}", "provider": "github", "repository": "o/r", "kind": kind, "native_id": "1", "version_key": "k", "url": "u",
        "author": author, "agent": agent, "object_sha256": "0" * 64, "text_sha256": None, "created_at": at, "edited_at": None, "fetched_at": MERGED,
        "available_by": at, "availability_basis": "never_edited", "availability_refs": (), "complete": True, "use": "quote", "license": None,
    })
    return Remark(version=version, text=text)


def change(assertion_changed: bool) -> FunctionChange:
    return FunctionChange(sha="c", path="p.py", kind="changed", committed_at=MERGED, subject="s", tested=True, assertion_changed=assertion_changed, reverts=None, is_revert=False)


def test_a_participant_remark_before_the_merge_or_a_rewritten_assertion_is_a_judgement():
    before = MERGED - timedelta(hours=1)
    assert judgement(pull(), (remark("review_comment", "reviewer", before, "Why not keep the old tag?"),), None) == "a participant's review comment before the merge"
    assert judgement(pull(), (), change(True)) == "its tests rewrite an existing assertion"


def test_the_author_a_bot_an_empty_review_and_a_remark_after_the_merge_are_no_judgement():
    before = MERGED - timedelta(hours=1)
    refused = (
        remark("issue_comment", "author", before, "Rebased."),
        remark("issue_comment", "codecov", before, "Coverage 98%.", "platform_agent"),
        remark("review", "reviewer", before, "  "),
        remark("review_comment", "reviewer", MERGED + timedelta(days=1), "Nice."),
    )
    assert judgement(pull(), refused, change(False)) is None


def test_held_challenges_wait_until_a_repository_has_more_fixed_or_reverted_ones():
    assert not tally(()).room_for_held()
    assert tally((LINEAGE,)).room_for_held()
    assert not tally((LINEAGE, HELD)).room_for_held()
    assert tally((LINEAGE, HELD, LINEAGE)).room_for_held()


def test_a_change_at_the_newest_column_has_not_outlived_anything():
    assert outlived("b", ("a", "b", "c"))
    assert not outlived("c", ("a", "b", "c"))
