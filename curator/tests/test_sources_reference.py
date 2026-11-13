"""The reference episode's snapshots, built offline from the golden store's REST pages, GraphQL edit states and git
answers. The readers write their versions into a scratch copy, so the golden store is never changed."""

import shutil
from datetime import UTC, datetime

import pytest

from curator.adapters.git_objects import ReplayGit
from curator.adapters.http import ReplayHttp
from curator.adapters.store import FileStore
from curator.domain.availability import admitted, version_as_of
from tests.conftest import REFERENCE
from tests.sources_support import sources_over


def at(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(UTC)


@pytest.fixture(scope="module")
def reference(policy, requests_profile, tmp_path_factory):
    root = tmp_path_factory.mktemp("reference") / "store"
    shutil.copytree(REFERENCE, root)
    store = FileStore(root)
    sources = sources_over(ReplayHttp(store), store, ReplayGit(store, "psf/requests"), policy, requests_profile)
    return {
        "sources": sources,
        "store": store,
        "4851": sources.pull("psf/requests", 4851),
        "4718": sources.pull("psf/requests", 4718),
        "4850": sources.issue("psf/requests", 4850),
        "4716": sources.issue("psf/requests", 4716),
    }


def test_the_fix_has_its_head_merge_and_the_issue_its_body_names(reference):
    result = reference["4851"]
    assert result.status == "complete"
    assert result.gaps == ()
    pull = result.pull
    assert pull.head == "ea9436a5d6a5934a906e91202349aabf9af75d15"
    assert pull.merge_commit == "eaab47f033cae3bd443abb6707dfc30ae3482c36"
    assert pull.commits == ("ea9436a5d6a5934a906e91202349aabf9af75d15",)
    assert all(pull.complete.values())


def test_the_fix_names_issue_4850_and_the_introducing_pull_request_without_a_closing_keyword(reference):
    pull = reference["4851"].pull
    assert pull.closes == ()
    assert pull.references[:2] == (4850, 4718)


def test_the_introducing_pull_request_closes_4716_as_its_body_says(reference):
    result = reference["4718"]
    pull = result.pull
    assert pull.head == "857e9b7ac20c3accf4cc328f594aecb8b6a644a6"
    assert pull.merge_commit == "c45d7c49ea75133e52ab22a8e9e13173938e36ff"
    assert pull.commits == ("3331e2aecdbf575dd60abef4df79c52d78610a83", "857e9b7ac20c3accf4cc328f594aecb8b6a644a6")
    assert pull.closes == (4716,)
    assert result.status == "complete"


def test_reviews_name_the_force_pushed_commit_first_and_approve_the_head_at_its_recorded_time(reference):
    sources = reference["sources"]
    reviewed = [entry for entry in reference["4718"].pull.timeline if entry.event == "reviewed"]
    assert reviewed[0].commit == "f8b45f0271ecf084ce83c7b7f1d0e6558a0c20d4"
    assert reviewed[0].at == at("2018-06-28T18:09:25Z")
    assert (reviewed[-1].commit, reviewed[-1].at) == ("857e9b7ac20c3accf4cc328f594aecb8b6a644a6", at("2018-09-14T12:07:27Z"))
    reviews = [sources.version(review) for review in reference["4718"].pull.reviews]
    assert len(reviews) == 23
    assert reviews[-1].created_at == at("2018-09-14T12:07:27Z")
    assert reviews[-1].use == "quote"


def test_a_force_pushed_commit_is_available_at_the_first_event_that_named_it(reference):
    sources = reference["sources"]
    found = list(sources.store.versions("psf/requests", "commit", "f8b45f0271ecf084ce83c7b7f1d0e6558a0c20d4"))
    assert len(found) == 1
    assert found[0].availability_basis == "git_object_at_event"
    assert found[0].available_by == at("2018-06-28T18:08:00Z")


def test_the_head_and_its_parent_are_available_at_the_push_that_named_the_head(reference):
    sources = reference["sources"]
    head, parent = (sources.version(version) for version in reversed(reference["4718"].pull.commit_versions))
    assert head.available_by == at("2018-09-14T08:45:07Z")
    assert parent.available_by == at("2018-09-14T08:45:07Z")
    assert parent.availability_refs == head.availability_refs


def test_the_fix_head_is_available_at_its_approving_review(reference):
    sources = reference["sources"]
    head = sources.version(reference["4851"].pull.commit_versions[0])
    assert head.available_by == at("2018-10-29T12:48:17Z")
    assert head.use == "excerpt"
    assert head.license == "Apache-2.0"


def test_issue_4850_was_edited_at_05_18_37_and_both_texts_are_recovered(reference):
    sources = reference["sources"]
    issue = reference["4850"].issue
    bodies = list(sources.store.versions("psf/requests", "issue", "4850"))
    assert sorted(version.version_key for version in bodies) == ["edit:2018-10-29T05:18:11Z", "edit:2018-10-29T05:18:37Z"]
    current = sources.version(issue.body_version)
    assert current.version_key == "edit:2018-10-29T05:18:37Z"
    assert current.availability_basis == "edit_history"
    assert current.available_by == at("2018-10-29T05:18:37Z")
    assert "\r" not in sources.text(current.id)
    assert version_as_of(bodies, at("2018-10-29T05:18:20Z")).version_key == "edit:2018-10-29T05:18:11Z"


def test_issue_4716_was_never_edited_and_carries_its_bug_label(reference):
    sources = reference["sources"]
    issue = reference["4716"].issue
    body = sources.version(issue.body_version)
    assert issue.labels == ("Bug",)
    assert body.availability_basis == "never_edited"
    assert body.available_by == issue.created_at
    assert admitted(body, at("2018-09-14T12:08:05Z"))


def test_every_version_names_stored_text_with_its_hash(reference):
    store = reference["store"]
    for key in ("4851", "4718", "4850", "4716"):
        for version_id in reference[key].versions:
            version = reference["sources"].version(version_id)
            assert store.has_object(version.object_sha256)
            if version.text_sha256 is not None:
                assert store.has_object(version.text_sha256)
