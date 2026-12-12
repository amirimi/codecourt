"""The collect zone as later stages see it: `GitHubSources` implements the SourceReader port for one repository
profile, and `fetch` answers one `SourceRequest` through it.

Every item read becomes an `ArtifactVersion` in the store before anything reads it. Every request, retries included,
is charged to the episode's meter, and a meter that refuses raises `BudgetExhausted`, which is never read as complete."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import assert_never

from curator.adapters.github_graphql import GitHubGraphql
from curator.adapters.github_payloads import ApiAdvisory, ApiIssue, ApiNumbered, ApiPull
from curator.adapters.github_rest import API, UNCAPPED, GitHubRest, Item
from curator.adapters.http import DocumentAnswer, fetch_document
from curator.domain.availability import normalise_text
from curator.domain.budget import Meter
from curator.domain.contracts import ArtifactVersion, AvailabilityBasis, SourceRequest, SourceResult, SourceStatus, sha256_text
from curator.domain.corrections import MergedPull
from curator.domain.policy import Policy
from curator.domain.profile import Profile
from curator.services.ports import GitObjects, Store
from curator.services.records import Draft, Recorder, parse
from curator.services.snapshots import Collector, IssueReader, PullReader, stopped


class SourceDeferred(RuntimeError):
    """GitHub asked for a wait longer than the reader may spend. `retry_at` is when to try again."""

    def __init__(self, message: str, retry_at: datetime | None) -> None:
        super().__init__(message)
        self.retry_at = retry_at


class PullsUnread(RuntimeError):
    """GitHub answered a repository's pull request list with something other than the list."""


def document_status(answer: DocumentAnswer) -> SourceStatus:
    match answer.status:
        case "host_refused" | "address_refused":
            return "forbidden"
        case "not_found":
            return "not_found"
        case "unsupported" | "too_many_redirects" | "fetched":
            return "unsupported"
        case _:
            assert_never(answer.status)


def advisory_availability(advisory: ApiAdvisory) -> tuple[datetime | None, AvailabilityBasis]:
    """An advisory never updated after it was published is available at publication. Otherwise its time is unknown."""
    if advisory.published_at is None:
        return None, "unknown"
    if advisory.updated_at is not None and advisory.updated_at > advisory.published_at:
        return None, "unknown"
    return advisory.published_at, "never_edited"


@dataclass
class GitHubSources:
    """The SourceReader of one repository profile."""

    rest: GitHubRest
    graphql: GitHubGraphql
    git: GitObjects
    store: Store
    meter: Meter
    policy: Policy
    profile: Profile
    clock: Callable[[], datetime]
    resolve: Callable[[str], tuple[str, ...]]
    recorder: Recorder | None = None

    def recording(self) -> Recorder:
        if self.recorder is None:
            self.recorder = Recorder(store=self.store, policy=self.policy, profile=self.profile, fetched_at=self.clock())
        return self.recorder

    def collector(self) -> Collector:
        return Collector(rest=self.rest, graphql=self.graphql, git=self.git, meter=self.meter, profile=self.profile, recorder=self.recording())

    def check_repository(self, repository: str) -> None:
        assert repository == self.profile.repository, f"this reader serves {self.profile.repository}, not {repository}"

    def pull(self, repository: str, number: int) -> SourceResult:
        self.check_repository(repository)
        return PullReader(self.collector(), number).read()

    def issue(self, repository: str, number: int) -> SourceResult:
        self.check_repository(repository)
        return IssueReader(self.collector(), number).read()

    def version(self, version_id: str) -> ArtifactVersion | None:
        known = self.recording().known.get(version_id)
        if known is not None:
            return known
        for version in self.store.versions(self.profile.repository, None, None):
            if version.id == version_id:
                return version
        return None

    def text(self, version_id: str) -> str | None:
        version = self.version(version_id)
        if version is None or version.text_sha256 is None:
            return None
        return self.store.get_object(version.text_sha256).decode()

    def commit_pulls(self, repository: str, sha: str) -> tuple[int, ...]:
        """The pull requests GitHub says contain a commit. A wait GitHub asks for raises `SourceDeferred`."""
        self.check_repository(repository)
        found = self.rest.collection(f"{API}/repos/{repository}/commits/{sha}/pulls", UNCAPPED, self.meter)
        if found.status == "retry_at":
            raise SourceDeferred(found.detail, found.retry_at)
        if found.status != "ok":
            return ()
        return tuple(parse(ApiNumbered, item).number for item in found.items)

    def advisories(self, repository: str) -> SourceResult:
        self.check_repository(repository)
        found = self.rest.collection(f"{API}/repos/{repository}/security-advisories", UNCAPPED, self.meter)
        if found.status != "ok":
            return stopped(found.status, found.retry_at, (), found.detail)
        recorder = self.recording()
        versions = tuple(self.record_advisory(recorder, parse(ApiAdvisory, item), item, found.complete).id for item in found.items)
        status: SourceStatus = "complete"
        if not found.complete:
            status = "partial"
        return SourceResult(status=status, retry_at=None, versions=versions, pull=None, issue=None, gaps=())

    def record_advisory(self, recorder: Recorder, advisory: ApiAdvisory, item: Item, complete: bool) -> ArtifactVersion:
        text = normalise_text(f"{advisory.summary}\n\n{advisory.description or ''}")
        available_by, basis = advisory_availability(advisory)
        return recorder.record(
            Draft(
                kind="advisory",
                native_id=advisory.ghsa_id,
                version_key=sha256_text(text),
                url=advisory.html_url,
                author=None,
                agent="unknown",
                object_sha256=item.object_sha256,
                text=text,
                created_at=advisory.published_at,
                edited_at=advisory.updated_at,
                available_by=available_by,
                basis=basis,
                refs=(),
                complete=complete,
            )
        )

    def charge(self, size: int) -> None:
        self.meter.charge_request(size)

    def document(self, url: str) -> SourceResult:
        """An external document. It is always after-call evidence, so its availability is never proven."""
        answer = fetch_document(self.rest.http, url, self.policy.document_hosts, self.resolve, self.charge)
        if answer.status != "fetched" or answer.text is None or answer.response is None:
            return SourceResult(status=document_status(answer), retry_at=None, versions=(), pull=None, issue=None, gaps=(answer.detail,))
        text = normalise_text(answer.text)
        version = self.recording().record(
            Draft(
                kind="document",
                native_id=answer.url,
                version_key=sha256_text(text),
                url=url,
                author=None,
                agent="unknown",
                object_sha256=answer.response.recorded.object_sha256,
                text=text,
                created_at=None,
                edited_at=None,
                available_by=None,
                basis="unknown",
                refs=(),
                complete=answer.complete,
            )
        )
        status: SourceStatus = "complete"
        if not answer.complete:
            status = "partial"
        return SourceResult(status=status, retry_at=None, versions=(version.id,), pull=None, issue=None, gaps=())


def fetch(request: SourceRequest, sources: GitHubSources) -> SourceResult:
    """Answer one request through the profile's reader, which holds the store and the episode's meter."""
    match request.kind:
        case "pull":
            assert request.number is not None, "a pull request is fetched by number"
            return sources.pull(request.repository, request.number)
        case "issue":
            assert request.number is not None, "an issue is fetched by number"
            return sources.issue(request.repository, request.number)
        case "advisories":
            return sources.advisories(request.repository)
        case "commit_pulls":
            return SourceResult(
                status="unsupported",
                retry_at=None,
                versions=(),
                pull=None,
                issue=None,
                gaps=("a SourceResult has no field for pull request numbers; SourceReader.commit_pulls answers this",),
            )
        case "document":
            assert request.ref is not None, "a document is fetched by its URL"
            return sources.document(request.ref)
        case _:
            assert_never(request.kind)


def merged_pull(pull: ApiPull) -> MergedPull | None:
    if pull.merged_at is None or pull.merge_commit_sha is None:
        return None
    return MergedPull(number=pull.number, title=pull.title, body=pull.body or "", merged_at=pull.merged_at, merge_commit=pull.merge_commit_sha, head=pull.head.sha)


@dataclass
class GitHubPullTexts:
    """A repository's merged pull requests and its issues' text, as `curator search` reads them. The list is paged
    oldest first, so a page's contents stay put and a later search revalidates it by its ETag."""

    rest: GitHubRest
    repository: str
    meter: Meter

    def merged_pulls(self) -> tuple[MergedPull, ...]:
        found = self.rest.collection(f"{API}/repos/{self.repository}/pulls?state=closed&sort=created&direction=asc", UNCAPPED, self.meter)
        if found.status == "retry_at":
            raise SourceDeferred(found.detail, found.retry_at)
        if found.status != "ok":
            raise PullsUnread(found.detail)
        pulls = (merged_pull(parse(ApiPull, item)) for item in found.items)
        return tuple(pull for pull in pulls if pull is not None)

    def issue_text(self, number: int) -> str | None:
        """The issue's title and body, or None when GitHub has no such issue."""
        found = self.rest.get(f"{API}/repos/{self.repository}/issues/{number}", self.meter)
        if found.status == "retry_at":
            raise SourceDeferred(found.detail, found.retry_at)
        if found.status != "ok" or found.item is None:
            return None
        issue = parse(ApiIssue, found.item)
        return f"{issue.title}\n{issue.body or ''}"
