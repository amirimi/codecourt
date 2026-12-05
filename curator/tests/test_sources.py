from datetime import UTC, datetime, timedelta

from curator.adapters.github_rest import API, GRAPHQL
from curator.adapters.http import fetch_document
from curator.adapters.store import FileStore
from curator.domain.availability import admitted
from curator.domain.contracts import SourceRequest
from curator.services.fetch import fetch
from tests.sources_support import NOW, FakeGit, FakeHttp, commit_info, reply, sources_over


REPO = f"{API}/repos/psf/requests"
CREATED = datetime(2020, 3, 1, 9, 0, tzinfo=UTC)
BOUNDARY = datetime(2020, 3, 5, 12, 0, tzinfo=UTC)
HEAD = "a" * 40
BASE = "b" * 40
MERGE = "c" * 40
LOST = "d" * 40


def stamp(moment):
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def pull_json(number, body, title="Keep credentials on redirect"):
    return {
        "number": number,
        "node_id": f"PR_{number}",
        "title": title,
        "body": body,
        "user": {"login": "author", "type": "User"},
        "created_at": stamp(CREATED),
        "merged_at": stamp(BOUNDARY),
        "merge_commit_sha": MERGE,
        "html_url": f"https://github.com/psf/requests/pull/{number}",
        "head": {"sha": HEAD, "ref": "fix"},
        "base": {"sha": BASE, "ref": "main"},
    }


def commit_json(sha, parents, message):
    return {"sha": sha, "html_url": f"https://github.com/psf/requests/commit/{sha}", "parents": [{"sha": parent} for parent in parents], "commit": {"message": message}, "author": {"login": "author"}}


def review_json(review_id, commit, at):
    return {"id": review_id, "node_id": f"PRR_{review_id}", "user": {"login": "reviewer"}, "body": "Looks right.", "state": "APPROVED", "submitted_at": stamp(at), "commit_id": commit, "html_url": f"https://github.com/psf/requests/pull/1#pullrequestreview-{review_id}"}


def edits(node_id, last_edited_at, history):
    return {
        "data": {
            "nodes": [
                {
                    "id": node_id,
                    "lastEditedAt": last_edited_at,
                    "includesCreatedEdit": bool(history),
                    "userContentEdits": {"totalCount": len(history), "nodes": [{"editedAt": at, "deletedAt": None, "diff": text} for at, text in history]},
                }
            ]
        }
    }


def review_comment_json(comment_id, body, at):
    return {"id": comment_id, "node_id": f"PRRC_{comment_id}", "user": {"login": "reviewer"}, "body": body, "created_at": stamp(at), "original_commit_id": HEAD, "html_url": f"https://github.com/psf/requests/pull/1#discussion_r{comment_id}"}


def pull_replies(number, body, reviews=(), timeline=(), edit_state=None, title="Keep credentials on redirect", review_comments=()):
    if edit_state is None:
        edit_state = edits(f"PR_{number}", None, [])
    return {
        f"{REPO}/pulls/{number}": [reply(200, pull_json(number, body, title))],
        f"{REPO}/pulls/{number}/commits?per_page=100": [reply(200, [commit_json(HEAD, (BASE,), "Keep credentials\r\n\r\nFixes #7.")])],
        f"{REPO}/pulls/{number}/files?per_page=100": [reply(200, [{"filename": "src/requests/sessions.py", "status": "modified", "additions": 3, "deletions": 1}])],
        f"{REPO}/pulls/{number}/reviews?per_page=100": [reply(200, list(reviews))],
        f"{REPO}/pulls/{number}/comments?per_page=100": [reply(200, list(review_comments))],
        f"{REPO}/issues/{number}/comments?per_page=100": [reply(200, [])],
        f"{REPO}/issues/{number}/timeline?per_page=100": [reply(200, list(timeline))],
        GRAPHQL: [reply(200, edit_state)],
    }


def reader(tmp_path, replies, policy, profile, known=None):
    store = FileStore(tmp_path)
    git = FakeGit(known=known or {MERGE: commit_info(MERGE, (BASE, HEAD), "Merge pull request #1")}, heads={1: HEAD})
    http = FakeHttp(store, replies)
    return sources_over(http, store, git, policy, profile), http


def test_a_commit_a_review_names_that_git_cannot_give_is_a_gap(tmp_path, policy, requests_profile):
    replies = pull_replies(1, "Closes #7", reviews=[review_json(10, LOST, CREATED + timedelta(hours=1)), review_json(11, HEAD, CREATED + timedelta(days=1))])
    sources, _ = reader(tmp_path, replies, policy, requests_profile)
    result = sources.pull("psf/requests", 1)
    assert result.gaps == (f"commit:{LOST}",)
    assert result.status == "partial"
    head = sources.version(result.pull.commit_versions[0])
    assert head.available_by == CREATED + timedelta(days=1)
    assert head.availability_basis == "git_object_at_event"
    assert sources.text(head.id) == "Keep credentials\n\nFixes #7."


def test_closing_keywords_in_the_body_and_commit_messages_give_closes_and_other_mentions_references(tmp_path, policy, requests_profile):
    timeline = [{"event": "cross-referenced", "created_at": stamp(CREATED), "source": {"type": "issue", "issue": {"number": 9, "repository": {"full_name": "psf/requests"}}}}]
    replies = pull_replies(1, "Resolves requests/requests#5 and builds on #6. See https://github.com/psf/requests/issues/8 and other/repo#4.", timeline=timeline)
    sources, _ = reader(tmp_path, replies, policy, requests_profile)
    pull = sources.pull("psf/requests", 1).pull
    assert pull.closes == (5, 7)
    assert pull.references == (6, 8, 9)


def test_a_body_edited_after_the_boundary_without_history_is_unknown_and_excluded(tmp_path, policy, requests_profile):
    edited = edits("PR_1", stamp(BOUNDARY + timedelta(days=2)), [])
    sources, _ = reader(tmp_path, pull_replies(1, "Fixes #7", edit_state=edited), policy, requests_profile)
    body = sources.version(sources.pull("psf/requests", 1).pull.body_version)
    assert body.availability_basis == "unknown"
    assert body.available_by is None
    assert body.edited_at == BOUNDARY + timedelta(days=2)
    assert not admitted(body, BOUNDARY)


def test_the_same_body_unedited_is_admitted_at_its_creation_time(tmp_path, policy, requests_profile):
    sources, _ = reader(tmp_path, pull_replies(1, "Fixes #7"), policy, requests_profile)
    body = sources.version(sources.pull("psf/requests", 1).pull.body_version)
    assert body.availability_basis == "never_edited"
    assert body.available_by == CREATED
    assert admitted(body, BOUNDARY)


def test_a_body_edited_with_history_keeps_each_text_at_its_edit_time(tmp_path, policy, requests_profile):
    later = BOUNDARY + timedelta(days=2)
    history = [(stamp(later), "Fixes #7, now with hindsight"), (stamp(CREATED), "Fixes #7")]
    sources, _ = reader(tmp_path, pull_replies(1, "Fixes #7, now with hindsight", edit_state=edits("PR_1", stamp(later), history)), policy, requests_profile)
    result = sources.pull("psf/requests", 1)
    current = sources.version(result.pull.body_version)
    assert current.version_key == f"edit:{stamp(later)}"
    assert not admitted(current, BOUNDARY)
    original = [sources.version(version) for version in result.versions if sources.version(version).version_key == f"edit:{stamp(CREATED)}"]
    assert len(original) == 1
    assert admitted(original[0], BOUNDARY)
    assert sources.text(original[0].id) == "Fixes #7"


def test_a_renamed_title_resolves_to_its_text_as_of_the_boundary(tmp_path, policy, requests_profile):
    timeline = [
        {"event": "renamed", "id": 1, "created_at": stamp(CREATED + timedelta(hours=1)), "rename": {"from": "WIP auth", "to": "Strip auth on redirect"}},
        {"event": "renamed", "id": 2, "created_at": stamp(BOUNDARY + timedelta(days=1)), "rename": {"from": "Strip auth on redirect", "to": "Fix default port regression"}},
    ]
    sources, _ = reader(tmp_path, pull_replies(1, "", timeline=timeline, title="Fix default port regression"), policy, requests_profile)
    pull = sources.pull("psf/requests", 1).pull
    assert pull.title_at(BOUNDARY) == "Strip auth on redirect"
    assert pull.title_at(CREATED) == "WIP auth"
    assert pull.body_version is None


def test_a_rate_limited_pull_gives_retry_at_with_the_reset_time(tmp_path, policy, requests_profile):
    reset = NOW + timedelta(minutes=30)
    replies = {f"{REPO}/pulls/1": [reply(403, {}, {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": str(int(reset.timestamp()))})]}
    sources, _ = reader(tmp_path, replies, policy, requests_profile)
    result = fetch(SourceRequest(repository="psf/requests", kind="pull", number=1, ref=None), sources)
    assert result.status == "retry_at"
    assert result.retry_at == reset


def test_a_missing_pull_request_is_not_found(tmp_path, policy, requests_profile):
    sources, _ = reader(tmp_path, {f"{REPO}/pulls/1": [reply(404, {"message": "Not Found"})]}, policy, requests_profile)
    assert sources.pull("psf/requests", 1).status == "not_found"


def public(host):
    return {"docs.python.org": ("151.101.0.223",), "peps.python.org": ("10.0.0.5",), "www.rfc-editor.org": ("169.254.169.254",)}.get(host, ())


def test_a_redirect_to_a_private_address_is_refused_before_it_is_requested(tmp_path):
    store = FileStore(tmp_path)
    start = "https://docs.python.org/3/library/urllib.parse.html"
    http = FakeHttp(store, {start: [reply(301, None, {"Location": "https://peps.python.org/pep-0008/"})]})
    answer = fetch_document(http, start, ("docs.python.org", "peps.python.org"), public, lambda size: None)
    assert answer.status == "address_refused"
    assert http.urls() == [start]


def test_a_link_local_host_and_a_host_off_the_allowlist_are_refused(tmp_path):
    store = FileStore(tmp_path)
    http = FakeHttp(store, {})
    hosts = ("docs.python.org", "www.rfc-editor.org")
    assert fetch_document(http, "https://www.rfc-editor.org/rfc/rfc7235", hosts, public, lambda size: None).status == "address_refused"
    assert fetch_document(http, "https://evil.example/", hosts, public, lambda size: None).status == "host_refused"
    assert fetch_document(http, "http://docs.python.org/3/", hosts, public, lambda size: None).status == "host_refused"
    assert http.sent == []


def test_a_document_keeps_at_most_256_kb_of_text_and_sends_no_credential(tmp_path, policy, requests_profile):
    start = "https://docs.python.org/3/"
    store = FileStore(tmp_path)
    http = FakeHttp(store, {start: [reply(200, "x" * 300_000, {"Content-Type": "text/html"})]})
    sources = sources_over(http, store, FakeGit(known={}, heads={}), policy, requests_profile)
    sources.resolve = public
    result = fetch(SourceRequest(repository="psf/requests", kind="document", number=None, ref=start), sources)
    assert result.status == "partial"
    version = sources.version(result.versions[0])
    assert len(sources.text(version.id)) == 256 * 1024
    assert version.availability_basis == "unknown"
    assert version.use == "metadata_only"
    assert "Authorization" not in http.sent[0][1]


def test_a_review_comment_never_edited_is_admitted_at_its_creation_and_one_edited_without_history_is_unknown(tmp_path, policy, requests_profile):
    written = CREATED + timedelta(hours=2)
    comments = [review_comment_json(20, "We should check the port here.", written), review_comment_json(21, "Could you add a test?", written)]
    state = {"data": {"nodes": [
        {"id": "PR_1", "lastEditedAt": None, "includesCreatedEdit": False, "userContentEdits": {"totalCount": 0, "nodes": []}},
        {"id": "PRRC_20", "lastEditedAt": None, "includesCreatedEdit": False, "userContentEdits": {"totalCount": 0, "nodes": []}},
        {"id": "PRRC_21", "lastEditedAt": stamp(BOUNDARY + timedelta(days=1)), "includesCreatedEdit": False, "userContentEdits": {"totalCount": 0, "nodes": []}},
    ]}}
    sources, _ = reader(tmp_path, pull_replies(1, "Fixes #7", edit_state=state, review_comments=comments), policy, requests_profile)
    pull = sources.pull("psf/requests", 1).pull
    unedited, edited = (sources.version(version_id) for version_id in pull.review_comments)
    assert (unedited.availability_basis, unedited.available_by) == ("never_edited", written)
    assert admitted(unedited, BOUNDARY)
    assert edited.availability_basis == "unknown" and not admitted(edited, BOUNDARY)
