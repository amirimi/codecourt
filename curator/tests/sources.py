"""A test-only SourceReader over golden REST captures through ReplayHttp, with the least parsing the evidence stages
need. Worker A's GitHubSources replaces it; nothing outside tests imports it."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime

from pydantic import JsonValue

from curator.adapters.http import ReplayHttp
from curator.domain.contracts import (
    ArtifactVersion,
    IssueSnapshot,
    PullFile,
    PullSnapshot,
    SourceResult,
    TimelineEntry,
    TitleChange,
    VersionKind,
    sha256_text,
    version_id,
)
from curator.services.ports import ReplayMiss


API = "https://api.github.com/repos"
CLOSING = re.compile(r"(?i)\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s*:?\s+#(\d+)")


def moment(value: JsonValue) -> datetime | None:
    if not isinstance(value, str):
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def record(value: JsonValue) -> dict[str, JsonValue]:
    assert isinstance(value, dict)
    return value


def records(value: JsonValue) -> list[dict[str, JsonValue]]:
    assert isinstance(value, list)
    return [record(item) for item in value]


def login(item: dict[str, JsonValue]) -> str | None:
    user = item.get("user")
    if isinstance(user, dict) and isinstance(user.get("login"), str):
        return str(user["login"])
    return None


def nested(item: dict[str, JsonValue], first: str, second: str) -> JsonValue:
    inner = item.get(first)
    if isinstance(inner, dict):
        return inner.get(second)
    return None


def optional_text(value: JsonValue) -> str | None:
    if isinstance(value, str) and value:
        return value
    return None


def source_number(source: JsonValue) -> int | None:
    if isinstance(source, dict) and isinstance(source.get("number"), int):
        return int(str(source["number"]))
    return None


def source_is_pull(source: JsonValue) -> bool | None:
    if not isinstance(source, dict):
        return None
    return source.get("pull_request") is not None


def title_change(rename: JsonValue, at: datetime | None) -> TitleChange | None:
    if not isinstance(rename, dict) or at is None:
        return None
    return TitleChange(at=at, before=str(rename["from"]), after=str(rename["to"]))


def body_version(version: str, text: str | None) -> str | None:
    if text is None:
        return None
    return version


@dataclass
class FakeSources:
    http: ReplayHttp
    texts: dict[str, str] = field(default_factory=dict)
    known: dict[str, ArtifactVersion] = field(default_factory=dict)

    def get(self, url: str) -> JsonValue | None:
        try:
            response = self.http.get(url, {})
        except ReplayMiss:
            return None
        if response.status != 200:
            return None
        loaded: JsonValue = json.loads(response.body)
        return loaded

    def remember(self, repository: str, kind: VersionKind, native_id: str, url: str, item: dict[str, JsonValue], text: str | None, fetched: datetime) -> str:
        body = text or ""
        identifier = version_id("github", repository, kind, native_id, sha256_text(body))
        created = moment(item.get("created_at") or item.get("submitted_at"))
        edited = moment(item.get("updated_at"))
        self.known[identifier] = ArtifactVersion(
            id=identifier,
            provider="github",
            repository=repository,
            kind=kind,
            native_id=native_id,
            version_key=sha256_text(body),
            url=url,
            author=login(item),
            agent="none",
            object_sha256=sha256_text(json.dumps(item, sort_keys=True)),
            text_sha256=sha256_text(body),
            created_at=created,
            edited_at=edited,
            fetched_at=fetched,
            available_by=created,
            availability_basis="never_edited",
            availability_refs=(),
            complete=True,
            use="quote",
            license=None,
        )
        if text is not None:
            self.texts[identifier] = text
        return identifier

    def fetched_at(self, url: str) -> datetime:
        return self.http.get(url, {}).recorded.fetched_at

    def comments(self, repository: str, number: int, kind: VersionKind, path: str) -> tuple[str, ...]:
        url = f"{API}/{repository}/{path.format(n=number)}?per_page=100"
        loaded = self.get(url)
        if loaded is None:
            return ()
        fetched = self.fetched_at(url)
        found = []
        for item in records(loaded):
            body = item.get("body")
            text = optional_text(body)
            found.append(self.remember(repository, kind, str(item.get("id")), str(item.get("html_url")), item, text, fetched))
        return tuple(found)

    def timeline(self, repository: str, number: int) -> tuple[TimelineEntry, ...]:
        url = f"{API}/{repository}/issues/{number}/timeline?per_page=100"
        loaded = self.get(url)
        if loaded is None:
            return ()
        entries = []
        for index, item in enumerate(records(loaded)):
            source = nested(item, "source", "issue")
            rename = item.get("rename")
            at = moment(item.get("created_at") or item.get("submitted_at") or nested(item, "committer", "date"))
            entries.append(
                TimelineEntry(
                    version=version_id("github", repository, "timeline_event", f"{number}/{index}", str(item.get("event"))),
                    event=str(item.get("event")),
                    at=at,
                    commit=optional_text(item.get("commit_id") or item.get("sha")),
                    source_number=source_number(source),
                    source_is_pull=source_is_pull(source),
                    rename=title_change(rename, at),
                )
            )
        return tuple(entries)

    def pull(self, repository: str, number: int) -> SourceResult:
        url = f"{API}/{repository}/pulls/{number}"
        loaded = self.get(url)
        if loaded is None:
            return SourceResult(status="not_found", retry_at=None, versions=(), pull=None, issue=None, gaps=(url,))
        item = record(loaded)
        fetched = self.fetched_at(url)
        body = optional_text(item.get("body"))
        pull_version = self.remember(repository, "pull", str(number), str(item["html_url"]), item, body, fetched)
        commits_url = f"{API}/{repository}/pulls/{number}/commits?per_page=100"
        commits = records(self.get(commits_url) or [])
        files = records(self.get(f"{API}/{repository}/pulls/{number}/files?per_page=100") or [])
        messages = [str(nested(commit, "commit", "message") or "") for commit in commits]
        timeline = self.timeline(repository, number)
        closes = {int(found) for text in [body or "", *messages] for found in CLOSING.findall(text)}
        closes |= {entry.source_number for entry in timeline if entry.event == "connected" and entry.source_number is not None}
        references = tuple(sorted({entry.source_number for entry in timeline if entry.event == "cross-referenced" and entry.source_number is not None}))
        snapshot = PullSnapshot(
            repository=repository,
            number=number,
            version=pull_version,
            title=str(item["title"]),
            body_version=body_version(pull_version, body),
            author=login(item),
            created_at=moment(item["created_at"]) or fetched,
            merged_at=moment(item.get("merged_at")),
            merge_commit=optional_text(item.get("merge_commit_sha")),
            base_ref=str(nested(item, "base", "ref")),
            head=str(nested(item, "head", "sha")),
            commits=tuple(str(commit["sha"]) for commit in commits),
            commit_versions=(),
            files=tuple(PullFile(path=str(entry["filename"]), status=str(entry["status"]), additions=int(str(entry["additions"])), deletions=int(str(entry["deletions"])), previous_path=None) for entry in files),
            reviews=(),
            review_comments=(),
            issue_comments=self.comments(repository, number, "issue_comment", "issues/{n}/comments"),
            timeline=timeline,
            closes=tuple(sorted(closes)),
            references=references,
            complete={"commits": True, "files": True},
        )
        return SourceResult(status="complete", retry_at=None, versions=(pull_version,), pull=snapshot, issue=None, gaps=())

    def issue(self, repository: str, number: int) -> SourceResult:
        url = f"{API}/{repository}/issues/{number}"
        loaded = self.get(url)
        if loaded is None:
            return SourceResult(status="not_found", retry_at=None, versions=(), pull=None, issue=None, gaps=(url,))
        item = record(loaded)
        body = item.get("body")
        text = optional_text(body)
        issue_version = self.remember(repository, "issue", str(number), str(item["html_url"]), item, text, self.fetched_at(url))
        labels = tuple(str(label["name"]) for label in records(item.get("labels") or []))
        snapshot = IssueSnapshot(
            repository=repository,
            number=number,
            version=issue_version,
            title=str(item["title"]),
            body_version=body_version(issue_version, text),
            author=login(item),
            created_at=moment(item["created_at"]) or self.fetched_at(url),
            closed_at=moment(item.get("closed_at")),
            labels=labels,
            is_pull=item.get("pull_request") is not None,
            comments=self.comments(repository, number, "issue_comment", "issues/{n}/comments"),
            timeline=self.timeline(repository, number),
            complete={"comments": True, "timeline": True},
        )
        return SourceResult(status="complete", retry_at=None, versions=(issue_version,), pull=None, issue=snapshot, gaps=())

    def text(self, version_id: str) -> str | None:
        return self.texts.get(version_id)

    def version(self, version_id: str) -> ArtifactVersion | None:
        return self.known.get(version_id)

    def commit_pulls(self, repository: str, sha: str) -> tuple[int, ...]:
        loaded = self.get(f"{API}/{repository}/commits/{sha}/pulls?per_page=100")
        if loaded is None:
            return ()
        return tuple(int(str(item["number"])) for item in records(loaded))

    def advisories(self, repository: str) -> SourceResult:
        url = f"{API}/{repository}/security-advisories?per_page=100"
        loaded = self.get(url)
        if loaded is None:
            return SourceResult(status="not_found", retry_at=None, versions=(), pull=None, issue=None, gaps=(url,))
        fetched = self.fetched_at(url)
        found = []
        for item in records(loaded):
            text = f"{item.get('summary')}\n\n{item.get('description')}"
            found.append(self.remember(repository, "advisory", str(item.get("ghsa_id")), str(item.get("html_url")), item, text, fetched))
        return SourceResult(status="complete", retry_at=None, versions=tuple(found), pull=None, issue=None, gaps=())
