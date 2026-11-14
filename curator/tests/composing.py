"""What the composition tests share: the reference material for each cut, the slot limits of `licode_case` as section 9
declares them, a meter on the policy budget, and a scripted model that answers each stage from a queue."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field

from pydantic import BaseModel

from curator.domain.budget import Meter
from curator.domain.contracts import SlotLimit, SlotLimits, Usage
from curator.domain.families import REGISTRY
from curator.domain.policy import Policy
from curator.services.briefs import Material
from curator.services.compose import Composer, load_prompts
from curator.services.ports import Answer, ModelRequest
from tests.reference_episode import LICODE_CAPACITY, Reference


LIMITS = SlotLimits(slots={
    "situation": SlotLimit(characters=120, sentences=2),
    "label": SlotLimit(characters=40, sentences=2),
    "detail": SlotLimit(characters=90, sentences=2),
    "response": SlotLimit(characters=200, sentences=2),
    "tab": SlotLimit(characters=32, sentences=2),
    "title": SlotLimit(characters=60, sentences=2),
    "text": SlotLimit(characters=320, sentences=2),
    "aside": SlotLimit(characters=240, sentences=2),
    "quote": SlotLimit(characters=320, sentences=2),
    "payoff": SlotLimit(characters=200, sentences=2),
})
TARGET = "licode_case"
ONE_CALL = Usage(requests=1, bytes=0, input_tokens=1000, output_tokens=200, seconds=0.0, sandbox_seconds=0.0, cost_usd=0.004)


def material(built: Reference, index: int) -> Material:
    family = list(REGISTRY.families.values())[index]
    record = built.episode.cuts[index]
    assert record.code is not None
    code = built.code[record.id]
    tests = {path: code.blob(path, record.code.reviewed) or "" for path in code.tests}
    return Material(episode=built.episode, cut=record, family=family, excerpts=built.excerpts[record.id], texts=built.texts, tests=tests, project="Requests")


def meter(policy: Policy) -> Meter:
    return Meter(limits=policy.budget, price=policy.price())


def composer(model: object, policy: Policy) -> Composer:
    return Composer(model=model, meter=meter(policy), limits=LIMITS, target=TARGET, prompts=load_prompts(), policy=policy, capacity=LICODE_CAPACITY)


@dataclass
class ScriptedModel:
    """Answers each stage with the next reply queued for it, and keeps every request it was sent."""

    replies: dict[str, deque[BaseModel]]
    requests: list[ModelRequest] = field(default_factory=list)

    def ask(self, request: ModelRequest, output: type[Answer]) -> tuple[Answer, Usage]:
        self.requests.append(request)
        reply = self.replies[request.stage].popleft()
        return output.model_validate(reply.model_dump()), ONE_CALL


def scripted(replies: dict[str, list[BaseModel]]) -> ScriptedModel:
    return ScriptedModel(replies={stage: deque(queue) for stage, queue in replies.items()})
