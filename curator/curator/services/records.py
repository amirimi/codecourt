"""How each fetched item becomes an `ArtifactVersion`: its id, its normalised text stored as an object, its `use` and
licence from the policy's source class, and its availability under section 6."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from typing import assert_never

from pydantic import BaseModel, JsonValue

from curator.adapters.github_payloads import ApiTimelineEvent, ApiUser
from curator.adapters.github_rest import Collected, Item
from curator.domain.availability import EditState, closing_numbers, mentioned_numbers, normalise_text, text_versions
from curator.domain.contracts import (
    Agent,
    ArtifactVersion,
    AvailabilityBasis,
    Provider,
    TimelineEntry,
    TitleChange,
    VersionKind,
    sha256_text,
    version_id,
)
from curator.domain.policy import Policy, SourceClass
from curator.domain.profile import Profile
from curator.services.ports import Store


def source_class(kind: VersionKind) -> SourceClass:
    match kind:
        case "commit" | "blob" | "tag":
            return "repository_code"
        case "pull" | "issue" | "issue_comment" | "review" | "review_comment":
            return "discussion"
        case "advisory":
            return "advisory"
        case "timeline_event" | "document":
            return "other"
        case _:
            assert_never(kind)


def provider_of(kind: VersionKind) -> Provider:
    match kind:
        case "commit" | "blob" | "tag":
            return "git"
        case "document":
            return "web"
        case "pull" | "issue" | "issue_comment" | "review" | "review_comment" | "advisory" | "timeline_event":
            return "github"
        case _:
            assert_never(kind)


def agent_of(user: ApiUser | None, via_app: bool) -> Agent:
    """A bot account or an app acting for a user is a platform agent. Nothing else about a human is known."""
    if via_app or (user is not None and user.type == "Bot"):
        return "platform_agent"
    return "unknown"


def login(user: ApiUser | None) -> str | None:
    if user is None:
        return None
    return user.login


def canonical(value: JsonValue) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def parse[Model: BaseModel](model: type[Model], item: Item) -> Model:
    return model.model_validate(item.value)


@dataclass(frozen=True)
class Draft:
    """Everything about one version except what the recorder derives: its id, provider, text hash, use and licence."""

    kind: VersionKind
    native_id: str
    version_key: str
    url: str
    author: str | None
    agent: Agent
    object_sha256: str
    text: str | None
    created_at: datetime | None
    edited_at: datetime | None
    available_by: datetime | None
    basis: AvailabilityBasis
    refs: tuple[str, ...]
    complete: bool


@dataclass
class Recorder:
    """Records versions of one repository, storing each text as its own object so `text_sha256` names stored bytes."""

    store: Store
    policy: Policy
    profile: Profile
    fetched_at: datetime
    recorded: list[str] = field(default_factory=list)
    known: dict[str, ArtifactVersion] = field(default_factory=dict)

    def identify(self, kind: VersionKind, native_id: str, version_key: str) -> str:
        return version_id(provider_of(kind), self.profile.repository, kind, native_id, version_key)

    def licence(self, kind: VersionKind) -> str:
        named = source_class(kind)
        if named == "repository_code":
            return self.profile.license
        return named

    def record(self, draft: Draft) -> ArtifactVersion:
        text_sha256 = None
        if draft.text is not None:
            normalised = normalise_text(draft.text)
            text_sha256 = self.store.put_object(normalised.encode())
            assert text_sha256 == sha256_text(normalised)
        version = ArtifactVersion(
            id=self.identify(draft.kind, draft.native_id, draft.version_key),
            provider=provider_of(draft.kind),
            repository=self.profile.repository,
            kind=draft.kind,
            native_id=draft.native_id,
            version_key=draft.version_key,
            url=draft.url,
            author=draft.author,
            agent=draft.agent,
            object_sha256=draft.object_sha256,
            text_sha256=text_sha256,
            created_at=draft.created_at,
            edited_at=draft.edited_at,
            fetched_at=self.fetched_at,
            available_by=draft.available_by,
            availability_basis=draft.basis,
            availability_refs=draft.refs,
            complete=draft.complete,
            use=self.policy.use[source_class(draft.kind)],
            license=self.licence(draft.kind),
        )
        self.store.record_version(version)
        self.known[version.id] = version
        if version.id not in self.recorded:
            self.recorded.append(version.id)
        return version

    def since(self, start: int) -> tuple[str, ...]:
        return tuple(self.recorded[start:])


@dataclass(frozen=True)
class Body:
    """The versions of one pull request's or issue's body, and which of them is the current text."""

    current: ArtifactVersion
    versions: tuple[ArtifactVersion, ...]
    text: str

    def body_version(self) -> str | None:
        if not self.text:
            return None
        return self.current.id


@dataclass(frozen=True)
class BodySource:
    kind: VersionKind
    native_id: str
    url: str
    user: ApiUser | None
    body: str | None
    created_at: datetime
    object_sha256: str


def record_body(recorder: Recorder, source: BodySource, state: EditState | None) -> Body:
    """One version per recovered edit, or the current text alone, each with its availability."""
    text = normalise_text(source.body or "")
    recorded: list[ArtifactVersion] = []
    current: ArtifactVersion | None = None
    for found in text_versions(text, sha256_text(text), source.created_at, state):
        version = recorder.record(
            Draft(
                kind=source.kind,
                native_id=source.native_id,
                version_key=found.version_key,
                url=source.url,
                author=login(source.user),
                agent=agent_of(source.user, False),
                object_sha256=source.object_sha256,
                text=found.text,
                created_at=source.created_at,
                edited_at=found.edited_at,
                available_by=found.available_by,
                basis=found.basis,
                refs=(),
                complete=True,
            )
        )
        recorded.append(version)
        if found.current:
            current = version
    assert current is not None, f"{source.kind} {source.native_id} has no current version"
    return Body(current=current, versions=tuple(recorded), text=text)


@dataclass(frozen=True)
class CommentSource:
    kind: VersionKind
    native_id: str
    url: str
    user: ApiUser | None
    via_app: bool
    body: str | None
    created_at: datetime | None
    state: EditState | None


def comment_availability(text: str, source: CommentSource) -> tuple[datetime | None, datetime | None, AvailabilityBasis]:
    """When a comment's current text existed: at its creation when GraphQL says it was never edited, at its last
    recovered edit when that edit is the current text, and otherwise unknown."""
    if source.created_at is None:
        return None, None, "unknown"
    current = next(found for found in text_versions(text, sha256_text(text), source.created_at, source.state) if found.current)
    return current.edited_at, current.available_by, current.basis


def record_comment(recorder: Recorder, source: CommentSource, item: Item, complete: bool) -> ArtifactVersion:
    """A comment or review as its current text. A pull request's own thread is read with its edit state, so code may
    read a remark the cut admits. Any other comment has none and stays unknown."""
    text = normalise_text(source.body or "")
    edited_at, available_by, basis = comment_availability(text, source)
    return recorder.record(
        Draft(
            kind=source.kind,
            native_id=source.native_id,
            version_key=sha256_text(text),
            url=source.url,
            author=login(source.user),
            agent=agent_of(source.user, source.via_app),
            object_sha256=item.object_sha256,
            text=text,
            created_at=source.created_at,
            edited_at=edited_at,
            available_by=available_by,
            basis=basis,
            refs=(),
            complete=complete,
        )
    )


def timeline_native_id(event: ApiTimelineEvent, item: Item) -> str:
    name = event.event or "event"
    if event.id is not None:
        return f"{name}:{event.id}"
    if event.sha is not None:
        return f"{name}:{event.sha}"
    return f"{name}:{sha256_text(canonical(item.value))[:16]}"


def event_moment(event: ApiTimelineEvent) -> datetime | None:
    if event.created_at is not None:
        return event.created_at
    return event.submitted_at


def event_author(event: ApiTimelineEvent) -> ApiUser | None:
    if event.actor is not None:
        return event.actor
    return event.user


def record_timeline_event(recorder: Recorder, event: ApiTimelineEvent, item: Item, url: str, complete: bool) -> ArtifactVersion:
    """A timeline event is a fixed API record, available at its own time. A `committed` event states none."""
    moment = event_moment(event)
    basis: AvailabilityBasis = "unknown"
    if moment is not None:
        basis = "never_edited"
    author = event_author(event)
    return recorder.record(
        Draft(
            kind="timeline_event",
            native_id=timeline_native_id(event, item),
            version_key=sha256_text(canonical(item.value)),
            url=event.html_url or url,
            author=login(author),
            agent=agent_of(author, False),
            object_sha256=item.object_sha256,
            text=None,
            created_at=moment,
            edited_at=None,
            available_by=moment,
            basis=basis,
            refs=(),
            complete=complete,
        )
    )


def source_number(event: ApiTimelineEvent, repositories: tuple[str, ...]) -> tuple[int | None, bool | None]:
    """The issue or pull request of this repository that a `cross-referenced` or `connected` event comes from."""
    if event.source is None or event.source.issue is None:
        return None, None
    issue = event.source.issue
    if issue.repository is not None and issue.repository.full_name.lower() not in {name.lower() for name in repositories}:
        return None, None
    return issue.number, issue.pull_request is not None


def timeline_entry(version: ArtifactVersion, event: ApiTimelineEvent, repositories: tuple[str, ...]) -> TimelineEntry:
    number, is_pull = source_number(event, repositories)
    rename = None
    if event.rename is not None and event.created_at is not None:
        rename = TitleChange(at=event.created_at, before=event.rename.before, after=event.rename.after)
    commit = event.commit_id
    if commit is None:
        commit = event.sha
    return TimelineEntry(
        version=version.id,
        event=event.event or "",
        at=event_moment(event),
        commit=commit,
        source_number=number,
        source_is_pull=is_pull,
        rename=rename,
    )


@dataclass(frozen=True)
class Timeline:
    entries: tuple[TimelineEntry, ...]
    events: tuple[ApiTimelineEvent, ...]


def record_timeline(recorder: Recorder, collected: Collected, url: str, repositories: tuple[str, ...]) -> Timeline:
    entries: list[TimelineEntry] = []
    events: list[ApiTimelineEvent] = []
    for item in collected.items:
        event = parse(ApiTimelineEvent, item)
        version = record_timeline_event(recorder, event, item, url, collected.complete)
        entries.append(timeline_entry(version, event, repositories))
        events.append(event)
    return Timeline(entries=tuple(entries), events=tuple(events))


def ordered_union(groups: list[tuple[int, ...]], excluded: set[int]) -> tuple[int, ...]:
    found: list[int] = []
    for group in groups:
        for number in group:
            if number not in excluded and number not in found:
                found.append(number)
    return tuple(found)


def links(number: int, texts: list[str], timeline: Timeline, repositories: tuple[str, ...]) -> tuple[tuple[int, ...], tuple[int, ...]]:
    """The issues a pull request closes, by a closing keyword in its texts or a `connected` event, and every other
    issue or pull request its texts or a `cross-referenced` event name."""
    connected = tuple(entry.source_number for entry in timeline.entries if entry.event == "connected" and entry.source_number is not None)
    crossed = tuple(entry.source_number for entry in timeline.entries if entry.event == "cross-referenced" and entry.source_number is not None)
    closes = ordered_union([*(closing_numbers(text, repositories) for text in texts), connected], {number})
    references = ordered_union([*(mentioned_numbers(text, repositories) for text in texts), crossed], {number, *closes})
    return closes, references
