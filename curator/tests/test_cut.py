"""The reference cuts and excerpts of section 15, the admitted view, C3, and distilling under a tight capacity."""

from datetime import UTC, datetime

from curator.domain.contracts import ArtifactVersion
from curator.domain.cut import admitted_view, reviewed_revision
from curator.domain.distil import compared_revisions, distil
from curator.domain.elision import is_elided_from
from curator.domain.outcome import Abstain
from tests.reference_episode import BASE_4851, DD754, HEAD_4718, HEAD_4851, CODECOURT_CAPACITY, reference


def test_the_reference_cuts_compare_the_revisions_section_15_names():
    first, second = reference().episode.cuts
    assert first.code is not None and second.code is not None
    assert (first.code.reviewed, first.code.base, first.code.teaching_base) == (HEAD_4718, DD754, DD754)
    assert (second.code.reviewed, second.code.base, second.code.teaching_base) == (HEAD_4851, BASE_4851, BASE_4851)
    assert first.prerequisite is None and second.prerequisite == first.id
    assert first.boundary == datetime(2018, 9, 14, 12, 8, 5, tzinfo=UTC)
    assert first.subject_title == "Strip Authorization header whenever root URL changes"


def test_an_edited_body_with_no_history_is_excluded_and_the_rest_is_admitted_by_the_boundary():
    built = reference()
    first, second = built.episode.cuts
    issue_4716 = next(version for version in built.episode.versions if version.kind == "issue" and version.native_id == "4716")
    assert first.excluded == ((issue_4716.id, "availability unknown"),)
    for record in (first, second):
        for version_id in record.admitted:
            version = built.episode.version(version_id)
            assert version is not None and version.available_by is not None and version.available_by <= record.boundary
    natives = {built.episode.version(version_id).native_id for version_id in second.admitted}
    assert {"4850", "4718", f"requests/utils.py@{BASE_4851}"} <= natives


def members(cut_id: str) -> dict[str, tuple[str, ...]]:
    return {excerpt.path: excerpt.members for excerpt in reference().excerpts[cut_id].changes()}


def test_the_shown_members_are_those_section_15_lists():
    first, second = reference().episode.cuts
    assert members(first.id) == {"requests/sessions.py": ("SessionRedirectMixin.rebuild_auth", "SessionRedirectMixin.should_strip_auth")}
    assert members(second.id) == {
        "requests/sessions.py": ("SessionRedirectMixin.should_strip_auth", "from .utils"),
        "requests/utils.py": ("DEFAULT_PORTS",),
    }


def test_every_excerpt_is_elided_from_its_upstream_blob_and_the_module_docstring_is_gone():
    built = reference()
    for record in built.episode.cuts:
        for excerpt in built.excerpts[record.id].excerpts:
            for excerpt_side in (excerpt.before, excerpt.after):
                if excerpt_side is None:
                    continue
                text = built.texts[excerpt_side.sha256]
                upstream = built.code[record.id].blob(excerpt.path, excerpt_side.revision)
                assert upstream is not None and is_elided_from(text, upstream)
                assert '"""\nrequests.session' not in text


def test_views_hold_the_caller_and_the_tests_that_name_a_changed_member():
    first, second = reference().episode.cuts
    first_views = {excerpt.view: excerpt.members for excerpt in reference().excerpts[first.id].views()}
    second_views = {excerpt.view: excerpt.members for excerpt in reference().excerpts[second.id].views()}
    assert set(first_views) == {"tests"}
    assert second_views["caller"] == ("SessionRedirectMixin.rebuild_auth",)
    assert "TestRequests.test_should_strip_auth_default_port" in second_views["tests"]
    assert all("should_strip_auth" in name for name in second_views["tests"])


def test_a_capacity_too_small_for_the_executed_members_stops_with_over_capacity():
    built = reference()
    first = built.first()
    tight = CODECOURT_CAPACITY.model_copy(update={"changed_lines": 5})
    stopped = distil(built.episode, first, tight, built.code[first.id], compared_revisions(first, built.episode.cuts))
    assert isinstance(stopped, Abstain) and stopped.reason == "over_capacity"
    assert stopped.detail.startswith("the executed members alone pass the adapter's capacity: the excerpts change ")
    assert stopped.detail.endswith(" lines, past 5")


def test_an_excerpt_past_the_line_limit_is_named_with_its_length():
    built = reference()
    first = built.first()
    short = CODECOURT_CAPACITY.model_copy(update={"excerpt_lines": 3})
    stopped = distil(built.episode, first, short, built.code[first.id], compared_revisions(first, built.episode.cuts))
    assert isinstance(stopped, Abstain) and stopped.reason == "over_capacity"
    assert stopped.detail.startswith("the executed members alone pass the adapter's capacity: requests/sessions.py at ")
    assert stopped.detail.endswith(" lines, past 3")


def test_an_unexecuted_changed_member_is_left_out_and_named_before_the_candidate_stops():
    built = reference()
    first = built.first()
    narrower = CODECOURT_CAPACITY.model_copy(update={"changed_lines": 18})
    distilled = distil(built.episode, first, narrower, built.code[first.id], compared_revisions(first, built.episode.cuts))
    assert not isinstance(distilled, Abstain)
    change = distilled.changes()[0]
    assert change.left_out == ("SessionRedirectMixin.rebuild_auth",)
    assert change.members == ("SessionRedirectMixin.should_strip_auth",)


def version(identifier: str, available: datetime | None, basis: str) -> ArtifactVersion:
    return ArtifactVersion(
        id=identifier, provider="github", repository="o/r", kind="issue", native_id="1", version_key="k", url="https://x",
        author=None, agent="none", object_sha256="0" * 64, text_sha256=None, created_at=None, edited_at=None,
        fetched_at=datetime(2026, 1, 1, tzinfo=UTC), available_by=available, availability_basis=basis,
        availability_refs=(), complete=True, use="quote", license=None,
    )


def test_the_admitted_view_reads_availability_and_never_admits_an_unknown_basis_or_a_withheld_version():
    boundary = datetime(2020, 1, 1, tzinfo=UTC)
    admitted, excluded = admitted_view(
        (
            version("av_a", datetime(2019, 1, 1, tzinfo=UTC), "never_edited"),
            version("av_b", datetime(2020, 1, 1, tzinfo=UTC), "edit_history"),
            version("av_c", datetime(2020, 1, 2, tzinfo=UTC), "never_edited"),
            version("av_d", datetime(2019, 1, 1, tzinfo=UTC), "unknown"),
            version("av_e", datetime(2020, 1, 1, tzinfo=UTC), "never_edited"),
        ),
        boundary,
        ("av_e",),
    )
    assert admitted == ("av_a", "av_b")
    assert dict(excluded) == {
        "av_c": "available only from 2020-01-02T00:00:00+00:00",
        "av_d": "availability unknown",
        "av_e": "part of the review the decision turns on",
    }


def test_the_reviewed_revision_is_the_merge_second_parent_or_the_pull_head():
    assert reviewed_revision(("a", "b"), "h") == "b"
    assert reviewed_revision(("a",), "h") == "h"
