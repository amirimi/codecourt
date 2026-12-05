"""Pull requests and issues read into snapshots, every item a recorded version.

A pull request is read in this order: the pull request, its six collections, the edit state of its body, then the
commits that reviews, review comments, pushes and the merge name but the commit list does not hold, each read from
git by hash and recorded as a gap when git cannot give it. Discussion is recorded before commits, because a commit's
availability cites the review, comment or timeline event that names it."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import assert_never

from curator.adapters.github_graphql import GitHubGraphql
from curator.adapters.github_payloads import ApiCommit, ApiFile, ApiIssue, ApiIssueComment, ApiPull, ApiReview, ApiReviewComment
from curator.adapters.github_rest import API, COMMIT_CAP, FILE_CAP, UNCAPPED, Collected, GitHubRest, Item, RestStatus
from curator.domain.availability import CommitEvent, CommitMoment, EditState, commit_availability
from curator.domain.budget import Meter
from curator.domain.contracts import ArtifactVersion, AvailabilityBasis, IssueSnapshot, PullFile, PullSnapshot, SourceResult, SourceStatus
from curator.domain.profile import Profile
from curator.services.ports import CommitInfo, GitObjects
from curator.services.records import (
    Body,
    BodySource,
    CommentSource,
    Draft,
    Recorder,
    Timeline,
    links,
    login,
    parse,
    record_body,
    record_comment,
    record_timeline,
)


PULL_COLLECTIONS = ("commits", "files", "reviews", "review_comments", "issue_comments", "timeline")
ISSUE_COLLECTIONS = ("comments", "timeline")


def result_status(status: RestStatus) -> SourceStatus:
    match status:
        case "ok":
            return "complete"
        case "not_found" | "forbidden" | "unsupported" | "retry_at":
            return status
        case _:
            assert_never(status)


def stopped(status: RestStatus, retry_at: datetime | None, versions: tuple[str, ...], detail: str) -> SourceResult:
    return SourceResult(status=result_status(status), retry_at=retry_at, versions=versions, pull=None, issue=None, gaps=(detail,))


def finished(complete: dict[str, bool], gaps: tuple[str, ...]) -> SourceStatus:
    if gaps or not all(complete.values()):
        return "partial"
    return "complete"


@dataclass
class Collector:
    """The adapters and the recorder one profile's reads share."""

    rest: GitHubRest
    graphql: GitHubGraphql
    git: GitObjects
    meter: Meter
    profile: Profile
    recorder: Recorder

    def url(self, path: str) -> str:
        return f"{API}/repos/{self.profile.repository}/{path}"

    def repositories(self) -> tuple[str, ...]:
        return (self.profile.repository, *self.profile.previous_names)

    def collections(self, paths: dict[str, str], caps: dict[str, int]) -> dict[str, Collected]:
        """Each collection in order, stopping at the first that is not answered."""
        found: dict[str, Collected] = {}
        for name, path in paths.items():
            collected = self.rest.collection(self.url(path), caps.get(name, UNCAPPED), self.meter)
            found[name] = collected
            if collected.status != "ok":
                break
        return found

    def edit_state(self, node_id: str) -> tuple[EditState | None, SourceResult | None]:
        states, deferred = self.edit_states((node_id,))
        return states.get(node_id), deferred

    def edit_states(self, node_ids: tuple[str, ...]) -> tuple[dict[str, EditState], SourceResult | None]:
        states = self.graphql.edit_states(node_ids, self.meter)
        if states.status == "retry_at":
            return {}, stopped("retry_at", states.retry_at, (), states.detail)
        return states.states, None


def first_failure(collected: dict[str, Collected], recorded: tuple[str, ...]) -> SourceResult | None:
    for name, found in collected.items():
        if found.status != "ok":
            return stopped(found.status, found.retry_at, recorded, f"{name}: {found.detail}")
    return None


def pull_file(found: ApiFile) -> PullFile:
    return PullFile(path=found.filename, status=found.status, additions=found.additions, deletions=found.deletions, previous_path=found.previous_filename)


@dataclass
class CommitGraph:
    """The commits of one pull request and those its events name, each recorded with the earliest event that names
    it or a descendant of it."""

    collector: Collector
    listed: Collected
    events: tuple[CommitEvent, ...]

    def commit_url(self, sha: str) -> str:
        return f"https://github.com/{self.collector.profile.repository}/commit/{sha}"

    def outside(self, parents: dict[str, tuple[str, ...]]) -> tuple[dict[str, CommitInfo], tuple[str, ...]]:
        """Named commits the list does not hold, read from git by hash. One git cannot give is a gap."""
        found: dict[str, CommitInfo] = {}
        gaps: list[str] = []
        for event in self.events:
            sha = event.commit
            if sha in parents or sha in found or f"commit:{sha}" in gaps:
                continue
            info = self.collector.git.commit(sha)
            if info is None:
                gaps.append(f"commit:{sha}")
                continue
            found[sha] = info
        return found, tuple(gaps)

    def record(self) -> tuple[tuple[str, ...], tuple[str, ...]]:
        commits = tuple(parse(ApiCommit, item) for item in self.listed.items)
        parents = {commit.sha: tuple(parent.sha for parent in commit.parents) for commit in commits}
        found, gaps = self.outside(parents)
        for sha, info in found.items():
            parents[sha] = info.parents
        moments = commit_availability(parents, self.events)
        listed = tuple(
            self.record_listed(commit, item, moments.get(commit.sha)).id for commit, item in zip(commits, self.listed.items, strict=True)
        )
        for sha, info in found.items():
            self.record_outside(info, moments.get(sha))
        return listed, gaps

    def draft(self, sha: str, message: str, author: str | None, object_sha256: str, moment: CommitMoment | None, complete: bool) -> Draft:
        available_by = None
        refs: tuple[str, ...] = ()
        basis: AvailabilityBasis = "unknown"
        if moment is not None:
            available_by = moment.at
            refs = moment.refs
            basis = "git_object_at_event"
        return Draft(
            kind="commit",
            native_id=sha,
            version_key=sha,
            url=self.commit_url(sha),
            author=author,
            agent="unknown",
            object_sha256=object_sha256,
            text=message,
            created_at=None,
            edited_at=None,
            available_by=available_by,
            basis=basis,
            refs=refs,
            complete=complete,
        )

    def record_listed(self, commit: ApiCommit, item: Item, moment: CommitMoment | None) -> ArtifactVersion:
        draft = self.draft(commit.sha, commit.commit.message, login(commit.author), item.object_sha256, moment, self.listed.complete)
        return self.collector.recorder.record(draft)

    def record_outside(self, info: CommitInfo, moment: CommitMoment | None) -> ArtifactVersion:
        message_object = self.collector.recorder.store.put_object(info.message.encode())
        return self.collector.recorder.record(self.draft(info.sha, info.message, None, message_object, moment, True))


@dataclass
class PullReader:
    collector: Collector
    number: int

    def read(self) -> SourceResult:
        collector = self.collector
        start = len(collector.recorder.recorded)
        fetched = collector.rest.get(collector.url(f"pulls/{self.number}"), collector.meter)
        if fetched.status != "ok" or fetched.item is None:
            return stopped(fetched.status, fetched.retry_at, (), fetched.detail)
        pull = parse(ApiPull, fetched.item)
        collected = collector.collections(self.paths(), {"commits": COMMIT_CAP, "files": FILE_CAP})
        failure = first_failure(collected, collector.recorder.since(start))
        if failure is not None:
            return failure
        states, deferred = collector.edit_states((pull.node_id, *thread_nodes(collected)))
        if deferred is not None:
            return deferred
        return self.snapshot(pull, fetched.item, collected, states, start)

    def paths(self) -> dict[str, str]:
        return {
            "commits": f"pulls/{self.number}/commits",
            "files": f"pulls/{self.number}/files",
            "reviews": f"pulls/{self.number}/reviews",
            "review_comments": f"pulls/{self.number}/comments",
            "issue_comments": f"issues/{self.number}/comments",
            "timeline": f"issues/{self.number}/timeline",
        }

    def snapshot(self, pull: ApiPull, item: Item, collected: dict[str, Collected], states: dict[str, EditState], start: int) -> SourceResult:
        collector = self.collector
        recorder = collector.recorder
        repositories = collector.repositories()
        source = BodySource(kind="pull", native_id=str(self.number), url=pull.html_url, user=pull.user, body=pull.body, created_at=pull.created_at, object_sha256=item.object_sha256)
        body = record_body(recorder, source, states.get(pull.node_id))
        timeline = record_timeline(recorder, collected["timeline"], pull.html_url, repositories)
        reviews, review_events = self.reviews(collected["reviews"], states)
        comments, comment_events = self.review_comments(collected["review_comments"], states)
        issue_comments = record_issue_comments(recorder, collected["issue_comments"], states)
        events = (*review_events, *comment_events, *self.timeline_events(timeline, pull, body))
        commit_versions, gaps = CommitGraph(collector, collected["commits"], events).record()
        gaps = (*gaps, *self.head_gap())
        commits = tuple(parse(ApiCommit, entry) for entry in collected["commits"].items)
        closes, references = links(self.number, [body.text, *(commit.commit.message for commit in commits)], timeline, repositories)
        complete = {name: collected[name].complete for name in PULL_COLLECTIONS}
        snapshot = PullSnapshot(
            repository=collector.profile.repository,
            number=self.number,
            version=body.current.id,
            title=pull.title,
            body_version=body.body_version(),
            author=login(pull.user),
            created_at=pull.created_at,
            merged_at=pull.merged_at,
            merge_commit=pull.merge_commit_sha,
            base_ref=pull.base.ref,
            head=pull.head.sha,
            commits=tuple(commit.sha for commit in commits),
            commit_versions=commit_versions,
            files=tuple(pull_file(parse(ApiFile, entry)) for entry in collected["files"].items),
            reviews=reviews,
            review_comments=comments,
            issue_comments=issue_comments,
            timeline=timeline.entries,
            closes=closes,
            references=references,
            complete=complete,
        )
        return SourceResult(status=finished(complete, gaps), retry_at=None, versions=recorder.since(start), pull=snapshot, issue=None, gaps=gaps)

    def head_gap(self) -> tuple[str, ...]:
        """`refs/pull/<n>/head` is fetched into the clone, so the head's blobs can be read later."""
        if self.collector.git.pull_head(self.number) is None:
            return (f"pull_head:{self.number}",)
        return ()

    def reviews(self, collected: Collected, states: dict[str, EditState]) -> tuple[tuple[str, ...], tuple[CommitEvent, ...]]:
        versions: list[str] = []
        events: list[CommitEvent] = []
        for item in collected.items:
            review = parse(ApiReview, item)
            source = CommentSource(kind="review", native_id=str(review.id), url=review.html_url, user=review.user, via_app=False, body=review.body, created_at=review.submitted_at, state=states.get(review.node_id))
            version = record_comment(self.collector.recorder, source, item, collected.complete)
            versions.append(version.id)
            if review.commit_id is not None and review.submitted_at is not None:
                events.append(CommitEvent(commit=review.commit_id, at=review.submitted_at, ref=version.id))
        return tuple(versions), tuple(events)

    def review_comments(self, collected: Collected, states: dict[str, EditState]) -> tuple[tuple[str, ...], tuple[CommitEvent, ...]]:
        versions: list[str] = []
        events: list[CommitEvent] = []
        for item in collected.items:
            comment = parse(ApiReviewComment, item)
            source = CommentSource(kind="review_comment", native_id=str(comment.id), url=comment.html_url, user=comment.user, via_app=False, body=comment.body, created_at=comment.created_at, state=states.get(comment.node_id))
            version = record_comment(self.collector.recorder, source, item, collected.complete)
            versions.append(version.id)
            if comment.original_commit_id is not None:
                events.append(CommitEvent(commit=comment.original_commit_id, at=comment.created_at, ref=version.id))
        return tuple(versions), tuple(events)

    def timeline_events(self, timeline: Timeline, pull: ApiPull, body: Body) -> tuple[CommitEvent, ...]:
        """Pushes and the merge name commits at a moment. A `committed` event states no moment of its own. When the
        timeline holds no merge, the pull request's own `merged_at` names the merge and the head."""
        events: list[CommitEvent] = []
        merged = False
        for entry, event in zip(timeline.entries, timeline.events, strict=True):
            if entry.at is None or entry.commit is None:
                continue
            if event.event == "head_ref_force_pushed":
                events.append(CommitEvent(commit=entry.commit, at=entry.at, ref=entry.version))
            if event.event == "merged":
                merged = True
                events.append(CommitEvent(commit=entry.commit, at=entry.at, ref=entry.version))
                events.append(CommitEvent(commit=pull.head.sha, at=entry.at, ref=entry.version))
        if not merged and pull.merged_at is not None and pull.merge_commit_sha is not None:
            events.append(CommitEvent(commit=pull.merge_commit_sha, at=pull.merged_at, ref=body.current.id))
            events.append(CommitEvent(commit=pull.head.sha, at=pull.merged_at, ref=body.current.id))
        return tuple(events)


def thread_nodes(collected: dict[str, Collected]) -> tuple[str, ...]:
    """The node id of every review, review comment and comment on a pull request, whose edit states are read with its
    body's."""
    found = [parse(ApiReview, item).node_id for item in collected["reviews"].items]
    found += [parse(ApiReviewComment, item).node_id for item in collected["review_comments"].items]
    found += [parse(ApiIssueComment, item).node_id for item in collected["issue_comments"].items]
    return tuple(found)


def record_issue_comments(recorder: Recorder, collected: Collected, states: dict[str, EditState]) -> tuple[str, ...]:
    versions: list[str] = []
    for item in collected.items:
        comment = parse(ApiIssueComment, item)
        source = CommentSource(
            kind="issue_comment",
            native_id=str(comment.id),
            url=comment.html_url,
            user=comment.user,
            via_app=comment.performed_via_github_app is not None,
            body=comment.body,
            created_at=comment.created_at,
            state=states.get(comment.node_id),
        )
        versions.append(record_comment(recorder, source, item, collected.complete).id)
    return tuple(versions)


@dataclass
class IssueReader:
    collector: Collector
    number: int

    def read(self) -> SourceResult:
        collector = self.collector
        start = len(collector.recorder.recorded)
        fetched = collector.rest.get(collector.url(f"issues/{self.number}"), collector.meter)
        if fetched.status != "ok" or fetched.item is None:
            return stopped(fetched.status, fetched.retry_at, (), fetched.detail)
        issue = parse(ApiIssue, fetched.item)
        paths = {"comments": f"issues/{self.number}/comments", "timeline": f"issues/{self.number}/timeline"}
        collected = collector.collections(paths, {})
        failure = first_failure(collected, collector.recorder.since(start))
        if failure is not None:
            return failure
        state, deferred = collector.edit_state(issue.node_id)
        if deferred is not None:
            return deferred
        return self.snapshot(issue, fetched.item, collected, state, start)

    def snapshot(self, issue: ApiIssue, item: Item, collected: dict[str, Collected], state: EditState | None, start: int) -> SourceResult:
        collector = self.collector
        recorder = collector.recorder
        source = BodySource(kind="issue", native_id=str(self.number), url=issue.html_url, user=issue.user, body=issue.body, created_at=issue.created_at, object_sha256=item.object_sha256)
        body = record_body(recorder, source, state)
        timeline = record_timeline(recorder, collected["timeline"], issue.html_url, collector.repositories())
        comments = record_issue_comments(recorder, collected["comments"], {})
        complete = {name: collected[name].complete for name in ISSUE_COLLECTIONS}
        snapshot = IssueSnapshot(
            repository=collector.profile.repository,
            number=self.number,
            version=body.current.id,
            title=issue.title,
            body_version=body.body_version(),
            author=login(issue.user),
            created_at=issue.created_at,
            closed_at=issue.closed_at,
            labels=tuple(label.name for label in issue.labels),
            is_pull=issue.pull_request is not None,
            comments=comments,
            timeline=timeline.entries,
            complete=complete,
        )
        return SourceResult(status=finished(complete, ()), retry_at=None, versions=recorder.since(start), pull=None, issue=snapshot, gaps=())
