"""The fields the collector reads from GitHub's REST and GraphQL payloads. Each model ignores fields it does not name
and refuses a payload missing one it does, so a change in GitHub's shape fails at the boundary."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, JsonValue


class Payload(BaseModel):
    model_config = ConfigDict(frozen=True, extra="ignore", populate_by_name=True)


class ApiUser(Payload):
    login: str
    type: str | None = None


class ApiRef(Payload):
    sha: str
    ref: str


class ApiLabel(Payload):
    name: str


class ApiPull(Payload):
    number: int
    node_id: str
    title: str
    body: str | None
    user: ApiUser | None
    created_at: datetime
    closed_at: datetime | None = None
    merged_at: datetime | None
    merge_commit_sha: str | None
    html_url: str
    head: ApiRef
    base: ApiRef
    labels: tuple[ApiLabel, ...] = ()


class ApiSha(Payload):
    sha: str


class ApiCommitDetail(Payload):
    message: str


class ApiCommit(Payload):
    sha: str
    html_url: str
    parents: tuple[ApiSha, ...]
    commit: ApiCommitDetail
    author: ApiUser | None


class ApiFile(Payload):
    filename: str
    status: str
    additions: int
    deletions: int
    previous_filename: str | None = None


class ApiReview(Payload):
    id: int
    node_id: str
    user: ApiUser | None
    body: str | None
    state: str
    submitted_at: datetime | None = None
    commit_id: str | None
    html_url: str
    author_association: str = "NONE"


class ApiReviewComment(Payload):
    id: int
    node_id: str
    user: ApiUser | None
    body: str
    created_at: datetime
    original_commit_id: str | None
    html_url: str
    path: str = ""
    line: int | None = None
    original_line: int | None = None
    side: str | None = None
    pull_request_review_id: int | None = None
    in_reply_to_id: int | None = None
    pull_request_url: str = ""
    author_association: str = "NONE"


class ApiIssueComment(Payload):
    id: int
    node_id: str
    user: ApiUser | None
    body: str | None
    created_at: datetime
    html_url: str
    performed_via_github_app: dict[str, JsonValue] | None = None
    issue_url: str = ""
    author_association: str = "NONE"


class ApiRename(Payload):
    before: str = Field(alias="from")
    after: str = Field(alias="to")


class ApiSourceRepository(Payload):
    full_name: str


class ApiSourceIssue(Payload):
    number: int
    pull_request: dict[str, JsonValue] | None = None
    repository: ApiSourceRepository | None = None


class ApiSource(Payload):
    type: str | None = None
    issue: ApiSourceIssue | None = None


class ApiTimelineEvent(Payload):
    event: str | None = None
    id: int | None = None
    node_id: str | None = None
    created_at: datetime | None = None
    submitted_at: datetime | None = None
    commit_id: str | None = None
    sha: str | None = None
    rename: ApiRename | None = None
    source: ApiSource | None = None
    actor: ApiUser | None = None
    user: ApiUser | None = None
    html_url: str | None = None


class ApiIssue(Payload):
    number: int
    node_id: str
    title: str
    body: str | None
    user: ApiUser | None
    created_at: datetime
    closed_at: datetime | None
    labels: tuple[ApiLabel, ...]
    pull_request: dict[str, JsonValue] | None = None
    html_url: str


class ApiAdvisory(Payload):
    ghsa_id: str
    cve_id: str | None
    html_url: str
    summary: str
    description: str | None
    published_at: datetime | None
    updated_at: datetime | None


class ApiNumbered(Payload):
    number: int


class ApiSearchPull(Payload):
    merged_at: datetime | None = None


class ApiSearchItem(Payload):
    number: int
    title: str
    body: str | None
    labels: tuple[ApiLabel, ...]
    user: ApiUser | None
    pull_request: ApiSearchPull | None = None


class ApiSearchPage(Payload):
    total_count: int
    incomplete_results: bool
    items: tuple[JsonValue, ...]


class GqlEdit(Payload):
    edited_at: datetime = Field(alias="editedAt")
    deleted_at: datetime | None = Field(alias="deletedAt", default=None)
    diff: str | None


class GqlEdits(Payload):
    total_count: int = Field(alias="totalCount")
    nodes: tuple[GqlEdit | None, ...]


class GqlEditedNode(Payload):
    id: str
    last_edited_at: datetime | None = Field(alias="lastEditedAt")
    includes_created_edit: bool = Field(alias="includesCreatedEdit")
    user_content_edits: GqlEdits | None = Field(alias="userContentEdits")


class GqlNodes(Payload):
    nodes: tuple[GqlEditedNode | None, ...]


class GqlNodesAnswer(Payload):
    data: GqlNodes | None
