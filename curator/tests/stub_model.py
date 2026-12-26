"""A stand-in for the live model that answers from a frozen store's recorded replies, so a build over a store without
replies runs offline. It answers a request by its job key when the frozen store holds it, which is every request an
unedited build makes. Once an edited reply changes what a later request is asked, it answers with the first of the
stage's recorded replies it has not yet given, so a repair round gets the repair the recording made."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import ClassVar

from pydantic import BaseModel

from curator.adapters.model import Exchange, StoredReply, request_key
from curator.adapters.store import FileStore, is_model_reply
from curator.domain.contracts import ModelRoute
from curator.services.ports import ModelRequest

Edit = Callable[[str, str], str]


def unchanged(stage: str, raw: str) -> str:
    return raw


def stage_replies(store: FileStore) -> dict[str, list[tuple[str, StoredReply]]]:
    """Each stage's recorded replies with their job keys, by job file name."""
    found: dict[str, list[tuple[str, StoredReply]]] = {}
    for path in sorted((store.root / "runs").glob("*/jobs/*.json"), key=lambda path: path.name):
        if is_model_reply(path):
            reply = StoredReply.model_validate_json(path.read_text())
            found.setdefault(reply.stage, []).append((path.stem, reply))
    return found


@dataclass
class FrozenReplies:
    """`edit` rewrites a reply's raw JSON by stage before it is returned, so a test can make one build differ.
    `asked` holds each request's stage and whether its job key or its stage answered it, and `requests` each request
    as it was sent."""

    source: FileStore
    model_policy_sha256: str
    model_id: str
    edit: Edit = unchanged
    asked: list[tuple[str, str]] = field(default_factory=list)
    requests: list[ModelRequest] = field(default_factory=list)
    given: set[str] = field(default_factory=set)
    route: ClassVar[ModelRoute] = "claude-code"

    def exchange(self, request: ModelRequest, output: type[BaseModel]) -> Exchange:
        key = request_key(request, output, self.model_policy_sha256, self.model_id)
        found = self.source.find_job(key)
        answered = "key"
        if found is None:
            answered = "stage"
            recorded = stage_replies(self.source)[request.stage]
            key, stored = next(((job, reply) for job, reply in recorded if job not in self.given), recorded[-1])
        else:
            stored = StoredReply.model_validate_json(found)
        self.given.add(key)
        self.asked.append((request.stage, answered))
        self.requests.append(request)
        return Exchange(raw=self.edit(request.stage, stored.raw), usage=stored.usage)
