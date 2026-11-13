from datetime import UTC, datetime, timedelta

from curator.domain.availability import (
    CommitEvent,
    EditState,
    RecoveredEdit,
    closing_numbers,
    commit_availability,
    mentioned_numbers,
    text_versions,
)


T0 = datetime(2018, 6, 28, 18, 0, tzinfo=UTC)
NAMES = ("psf/requests", "requests/requests", "kennethreitz/requests")


def test_closing_keywords_count_only_this_repository_under_any_of_its_names():
    text = "Fixes #1, closes kennethreitz/requests#2 and resolved: https://github.com/requests/requests/issues/3. Fixes other/repo#4. Fixed in #5"
    assert closing_numbers(text, NAMES) == (1, 2, 3)


def test_a_mention_needs_no_keyword_and_ignores_anchors_inside_urls():
    text = "See #10 and https://github.com/psf/requests/pull/11, not https://example.com/page#12 or abc#13."
    assert mentioned_numbers(text, NAMES) == (10, 11)


def test_an_ancestor_is_available_by_its_descendant_event_at_the_latest():
    parents = {"c3": ("c2",), "c2": ("c1",), "c1": ("base",)}
    events = [CommitEvent(commit="c3", at=T0 + timedelta(days=2), ref="push"), CommitEvent(commit="c1", at=T0 + timedelta(days=3), ref="review")]
    moments = commit_availability(parents, events)
    assert moments["c1"].at == T0 + timedelta(days=2)
    assert moments["c1"].refs == ("push",)
    assert moments["base"].at == T0 + timedelta(days=2)
    assert "c4" not in moments


def test_an_unedited_text_is_available_at_creation_and_a_text_without_edit_state_is_unknown():
    unedited = text_versions("body\r\n", "k", T0, EditState(last_edited_at=None, includes_created_edit=False, edits=(), total=0))
    assert [(version.basis, version.available_by, version.text) for version in unedited] == [("never_edited", T0, "body\n")]
    assert text_versions("body", "k", T0, None)[0].basis == "unknown"


def test_an_edit_whose_history_was_deleted_leaves_the_current_text_unknown():
    later = T0 + timedelta(days=1)
    state = EditState(last_edited_at=later, includes_created_edit=True, edits=(RecoveredEdit(edited_at=later, text=None), RecoveredEdit(edited_at=T0, text="first")), total=2)
    versions = text_versions("second", "k", T0, state)
    assert [(version.version_key, version.basis, version.current) for version in versions] == [
        ("edit:2018-06-28T18:00:00Z", "edit_history", False),
        ("k", "unknown", True),
    ]
