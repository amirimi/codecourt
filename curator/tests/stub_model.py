"""A stand-in for the live model that answers each request with the reply a frozen store recorded for it, so a build
over a store without replies runs offline and asks the model exactly what a live build would."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from pydantic import BaseModel

from curator.adapters.model import Exchange, StoredReply, request_key
from curator.adapters.store import FileStore
from curator.services.ports import ModelRequest, ReplayMiss

Edit = Callable[[str, str], str]


def unchanged(stage: str, raw: str) -> str:
    return raw


@dataclass
class FrozenReplies:
    """`edit` rewrites a reply's raw JSON by stage before it is returned, so a test can make one build differ."""

    source: FileStore
    model_policy_sha256: str
    model_id: str
    edit: Edit = unchanged
    asked: list[str] = field(default_factory=list)

    def exchange(self, request: ModelRequest, output: type[BaseModel]) -> Exchange:
        key = request_key(request, output, self.model_policy_sha256, self.model_id)
        found = self.source.find_job(key)
        if found is None:
            raise ReplayMiss(f"the frozen store holds no {request.stage} reply under job {key}")
        stored = StoredReply.model_validate_json(found)
        self.asked.append(request.stage)
        return Exchange(raw=self.edit(request.stage, stored.raw), usage=stored.usage)
