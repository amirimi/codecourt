"""The held seed's selection: a judgement a reader can test in its pull request, a later change or 90 days that ran on
it, and a catalogue that holds fewer held challenges than corrected ones across every repository."""

from datetime import UTC, datetime, timedelta

from curator.domain.contracts import ArtifactVersion, PullSnapshot
from curator.domain.lineage import FunctionChange
from curator.domain.selection import Remark, judgement, outlived, room_for_held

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


def test_held_challenges_stop_once_the_catalogue_holds_seven():
    six = ("merged",) * 6
    assert room_for_held(())
    assert room_for_held(six)
    assert not room_for_held((*six, "merged"))


def test_only_merged_cases_count_toward_the_held_ceiling():
    assert room_for_held(("merged",) * 6 + ("merged_then_fixed", "merged_then_reverted", "closed_by_maintainer", "superseded", "abandoned"))


def test_a_change_at_the_newest_column_has_not_outlived_anything_until_90_days_pass():
    clock = MERGED + timedelta(days=91)
    assert outlived("b", ("a", "b", "c"), MERGED, MERGED)
    assert not outlived("c", ("a", "b", "c"), MERGED, MERGED + timedelta(days=89))
    assert outlived("c", ("a", "b", "c"), MERGED, clock)
