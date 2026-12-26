"""What every stage of `plan` shares: the prompts, the composer's adapters, the session one cut is composed in, the
options code decided, and the records each stage hands to the next.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import TypeVar

from pydantic import BaseModel

from curator.domain.budget import BudgetExhausted, Meter
from curator.domain.contracts import (
    Capacity,
    EvidenceRef,
    Finding,
    Frozen,
    InputManifest,
    Option,
    Sentence,
    SlotLimits,
    Usage,
    sha256_text,
)
from curator.domain.drafts import FrameAnswer, RevealAnswer
from curator.domain.offers import Remark
from curator.domain.outcome import Abstain
from curator.domain.plan import Skeleton
from curator.domain.policy import Policy
from curator.domain.rules import rule_ids
from curator.services.briefs import Brief, Located, Material
from curator.services.charging import failed_usage, reserved_tokens
from curator.services.ports import Model, ModelOutputInvalid, ModelRefused, ModelRequest, Partials
from curator.services.rulebook import prompt
from curator.services.slots import Refusals


STAGE_SECONDS = 240.0


ENTRY_SLOTS = ("topic", "area", "situation", "context")
REVEAL_RULES = rule_ids("second_review")
REVEAL_FIELDS = ("tab", "title", "text", "aside")
REPAIR_ROUNDS = 2
REPAIRED_STAGES = ("frame", "reveal")


Answer = TypeVar("Answer", bound=BaseModel)


class Prompts(Frozen):
    frame: str
    review_blind: str
    reveal: str
    review_reveal: str


def load_prompts() -> Prompts:
    return Prompts(frame=prompt("frame"), review_blind=prompt("review_blind"), reveal=prompt("reveal"), review_reveal=prompt("review_reveal"))


@dataclass(frozen=True)
class Composer:
    model: Model
    meter: Meter
    limits: SlotLimits
    target: str
    prompts: Prompts
    policy: Policy
    capacity: Capacity
    partials: Partials


class Decided(Frozen):
    """What code decided the decision offers: its roles in the family's order, the hunks a narrower option keeps, and
    the participant's sentence a request quotes."""

    roles: tuple[str, ...]
    hunks: tuple[int, ...]
    request: Remark | None


class Stopped(RuntimeError):
    def __init__(self, abstain: Abstain) -> None:
        super().__init__(abstain.detail)
        self.abstain = abstain


@dataclass
class Session:
    """What one plan's composition has spent and recorded so far."""

    composer: Composer
    material: Material
    decided: Decided
    usages: list[Usage] = field(default_factory=list)
    manifests: list[InputManifest] = field(default_factory=list)
    attempts: int = 0

    def ask(self, stage: str, system: str, brief: Brief, tail: str, output: type[Answer], max_tokens: int) -> Answer:
        cached = stage in REPAIRED_STAGES
        request = ModelRequest(stage=stage, system=system, content=brief.content, tail=tail, cached=cached, block=self.block(stage, cached), max_tokens=max_tokens, seconds=STAGE_SECONDS)
        try:
            self.composer.meter.reserve_model(*reserved_tokens(request))
        except BudgetExhausted as spent:
            raise Stopped(Abstain(reason="budget_paused", stage=stage, detail=str(spent))) from spent
        self.manifests.append(InputManifest(stage=stage, cut=self.material.cut.id, versions=brief.versions, excerpts=brief.excerpts, rulebook_sha256=sha256_text(system)))
        try:
            answer, usage = self.composer.model.ask(request, output)
        except ModelRefused as refused:
            self.charge(failed_usage(self.composer.meter.price, request, refused))
            raise Stopped(Abstain(reason="model_refused", stage=stage, detail=str(refused))) from refused
        except ModelOutputInvalid as invalid:
            self.charge(failed_usage(self.composer.meter.price, request, invalid))
            raise
        self.charge(usage)
        return answer

    def charge(self, usage: Usage) -> None:
        self.composer.meter.charge_model(usage)
        self.usages.append(usage)

    def block(self, stage: str, cached: bool) -> str:
        """What the request's cached prefix holds: the stage's rules alone, or with the brief of this plan's cut and
        family, which every repair round of the stage sends again."""
        if not cached:
            return stage
        return f"{stage} {self.material.cut.id} {self.material.family.key}"

    def usage(self) -> Usage:
        return Usage(
            requests=sum(usage.requests for usage in self.usages),
            bytes=sum(usage.bytes for usage in self.usages),
            input_tokens=sum(usage.input_tokens for usage in self.usages),
            output_tokens=sum(usage.output_tokens for usage in self.usages),
            seconds=round(sum(usage.seconds for usage in self.usages), 3),
            sandbox_seconds=0.0,
            cost_usd=round(sum(usage.cost_usd for usage in self.usages), 6),
            cache_read_tokens=sum(usage.cache_read_tokens for usage in self.usages),
            cache_write_tokens=sum(usage.cache_write_tokens for usage in self.usages),
        )


class Framed(Frozen):
    answer: FrameAnswer
    entry: dict[str, tuple[Sentence, ...]]
    options: tuple[Option, ...]
    findings: tuple[Finding, ...]


class Revealed(Frozen):
    prose: dict[str, dict[str, tuple[Sentence, ...]]]
    quotes: dict[str, EvidenceRef]
    cites: dict[str, tuple[EvidenceRef, ...]]
    responses: dict[str, tuple[Sentence, ...]]
    payoff: tuple[Sentence, ...]
    findings: tuple[Finding, ...]
    templated: tuple[str, ...]


def answer_texts(answer: FrameAnswer, skeleton: Skeleton) -> dict[str, str]:
    texts = {"topic": answer.topic, "area": answer.area, "situation": answer.situation, "context": answer.context}
    for role in skeleton.roles:
        option = next((option for option in answer.options if option.role == role), None)
        if option is not None:
            texts[f"{role}.label"] = option.label
            texts[f"{role}.detail"] = option.detail
    return texts


@dataclass(frozen=True)
class FrameRound:
    """One frame round: the answer, what refuses it, and the blind review's findings."""

    answer: FrameAnswer | None
    refusals: Refusals
    findings: tuple[Finding, ...] = ()


class Written(Frozen):
    prose: dict[str, dict[str, tuple[Sentence, ...]]]
    quotes: dict[str, EvidenceRef]
    cites: dict[str, tuple[EvidenceRef, ...]]
    responses: dict[str, tuple[Sentence, ...]]
    payoff: tuple[Sentence, ...]
    located: tuple[Located, ...]


def entry_slot(entry: Located) -> str:
    """The slot a reviewed sentence sits in, from its place: `R1 text`, `accept response` or `payoff`."""
    if entry.where == "payoff":
        return "payoff"
    owner, field = entry.where.rsplit(" ", 1)
    return f"{owner}.{field}"


@dataclass(frozen=True)
class RevealRound:
    """One reveal round: the answer, what refuses it, and what it wrote."""

    answer: RevealAnswer | None
    refusals: Refusals
    written: Written | None = None
    findings: tuple[Finding, ...] = ()
    rule_slots: dict[str, frozenset[str]] = field(default_factory=dict)
    reviewed: Written | None = None

    def carrying(self, prior: RevealRound) -> RevealRound:
        """This round, with the last review a round reached when this one reached none."""
        if self.reviewed is not None:
            return self
        return replace(self, findings=prior.findings, rule_slots=prior.rule_slots, reviewed=prior.reviewed)
