"""What the composition tests share: the reference material for each cut, a meter on the policy budget, and a scripted
model that answers each stage from a queue."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field

from pydantic import BaseModel

from curator.domain.change_hunks import shown_change
from curator.domain.budget import Meter, no_time
from curator.domain.contracts import Observation, Probe, SlotLimits, Usage
from curator.domain.families import REGISTRY
from curator.domain.policy import Policy
from curator.services.briefs import Material
from curator.services.compose.session import Composer, load_prompts
from curator.services.ports import Answer, ModelRequest
from tests.reference_episode import CODECOURT_CAPACITY, Reference


TARGET = "codecourt_case"
ONE_CALL = Usage(requests=1, bytes=0, input_tokens=1000, output_tokens=200, seconds=0.0, sandbox_seconds=0.0, cost_usd=0.004)


def material(built: Reference, index: int) -> Material:
    family = list(REGISTRY.families.values())[index]
    record = built.episode.cuts[index]
    assert record.code is not None
    code = built.code[record.id]
    tests = {path: code.blob(path, record.code.reviewed) or "" for path in code.tests}
    hunks, bases = shown_change(code, record.code, built.excerpts[record.id])
    return Material(episode=built.episode, cut=record, family=family, excerpts=built.excerpts[record.id], texts=built.texts, tests=tests, project="Requests", hunks=hunks, bases=bases, anchors={})


def meter(policy: Policy) -> Meter:
    return Meter(limits=policy.budget, price=policy.price(), stopwatch=no_time)


@dataclass(frozen=True)
class NoPartials:
    """A partial version that returns nothing, for compositions that offer no narrower option."""

    def observe(self, probes: tuple[Probe, ...], revision: str, texts: dict[str, str], label: str) -> tuple[Observation, ...]:
        return ()


def composer(model: object, policy: Policy, limits: SlotLimits) -> Composer:
    return Composer(model=model, meter=meter(policy), limits=limits, target=TARGET, prompts=load_prompts(), policy=policy, capacity=CODECOURT_CAPACITY, partials=NoPartials())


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
