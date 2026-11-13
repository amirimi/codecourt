"""GitHub's GraphQL API for the one thing REST does not give: the edit state of a body or comment. Each recovered
edit's full text is in its `diff` field, as feasibility probe P1 recorded.

Requests go through `GitHubRest.post`, so they share its rate limiting, its meter and its recording. The query text
is fixed and the node ids are sorted, so the same question always sends the same bytes and replays."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime

from pydantic import ValidationError

from curator.adapters.github_payloads import GqlEditedNode, GqlNodesAnswer
from curator.adapters.github_rest import GRAPHQL, GitHubRest, RestStatus
from curator.domain.availability import EditState, RecoveredEdit
from curator.domain.budget import Meter


EDITS_PER_NODE = 100
NODES_PER_REQUEST = 50
EDIT_STATE_QUERY = (
    "query($ids:[ID!]!){nodes(ids:$ids){... on Comment{id lastEditedAt includesCreatedEdit "
    f"userContentEdits(first:{EDITS_PER_NODE}){{totalCount nodes{{editedAt deletedAt diff}}}}}}}}}}"
)


@dataclass(frozen=True)
class EditStates:
    status: RestStatus
    states: dict[str, EditState]
    retry_at: datetime | None
    detail: str


def edit_state(node: GqlEditedNode) -> EditState:
    edits: list[RecoveredEdit] = []
    total = 0
    if node.user_content_edits is not None:
        total = node.user_content_edits.total_count
        for entry in node.user_content_edits.nodes:
            if entry is None:
                continue
            text = entry.diff
            if entry.deleted_at is not None:
                text = None
            edits.append(RecoveredEdit(edited_at=entry.edited_at, text=text))
    return EditState(last_edited_at=node.last_edited_at, includes_created_edit=node.includes_created_edit, edits=tuple(edits), total=total)


def request_body(node_ids: tuple[str, ...]) -> bytes:
    return json.dumps({"query": EDIT_STATE_QUERY, "variables": {"ids": list(node_ids)}}, separators=(",", ":"), sort_keys=True).encode()


@dataclass
class GitHubGraphql:
    rest: GitHubRest

    def edit_states(self, node_ids: tuple[str, ...], meter: Meter) -> EditStates:
        """The edit state of each node GitHub knows. A node it does not return has no entry."""
        states: dict[str, EditState] = {}
        ordered = tuple(sorted(set(node_ids)))
        for start in range(0, len(ordered), NODES_PER_REQUEST):
            batch = ordered[start:start + NODES_PER_REQUEST]
            found = self.rest.post(GRAPHQL, request_body(batch), meter)
            if found.status != "ok" or found.item is None:
                return EditStates(status=found.status, states=states, retry_at=found.retry_at, detail=found.detail)
            try:
                answer = GqlNodesAnswer.model_validate(found.item.value)
            except ValidationError as invalid:
                return EditStates(status="unsupported", states=states, retry_at=None, detail=str(invalid))
            if answer.data is not None:
                for node in answer.data.nodes:
                    if node is not None:
                        states[node.id] = edit_state(node)
        return EditStates(status="ok", states=states, retry_at=None, detail="")
