"""A run's record: what one command was asked, what it spent, and what became of every candidate. The store keeps one
per command that spends or delivers, so `curator status` reads a run back after the terminal is gone and `curator
replay` rebuilds it."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from curator.domain.contracts import Frozen, ModelRoute, Usage

RunCommand = Literal["build", "run", "replay", "record reference", "deliver"]
RunMode = Literal["live", "replay", "live_model"]
TraceStage = Literal["table", "seed", "build", "written"]
FailureKind = Literal["refused", "truncated", "schema_broken", "timed_out", "connection_lost", "unavailable", "unreadable"]


class CandidateRecord(Frozen):
    """One behaviour change a build considered, or one challenge a delivery considered, and what became of it."""

    function: str | None
    subject: str
    outcome: str
    reason: str


class CitationRecord(Frozen):
    """A stored version and the span of it a slot points at: lines of a blob, or character offsets into a text."""

    version: str
    start: int
    end: int


class SlotRecord(Frozen):
    """One slot by its place and name, such as `option:accept.detail` or `<beat>.text`: its rendered text, how many
    sentence entries it holds, and the claims and citations it rests on, each sorted so order never counts."""

    name: str
    text: str
    sentences: int
    claims: tuple[str, ...]
    citations: tuple[CitationRecord, ...]


class OptionRecord(Frozen):
    """An option by its role, with the hunks a narrower option keeps, sorted."""

    role: str
    hunks: tuple[int, ...]


class DecisionRecord(Frozen):
    cut: str
    options: tuple[OptionRecord, ...]


class BeatRecord(Frozen):
    """A beat by its id in the family's skeleton, which code fixes before the model answers."""

    id: str
    phase: str
    event: str | None


class GateRecord(Frozen):
    id: str
    passed: bool


class ReviewRecord(Frozen):
    rule: str
    verdict: str


class JourneyRecord(Frozen):
    """One family's journey of one seed: written, or the reason and stage it stopped at, with the editorial flags it
    raised. `stopped` is the stop's code, such as `budget_paused`, apart from its detail. A journey that reached a plan also keeps every element a later build is matched by, and its slot texts."""

    seed: str
    family: str
    outcome: Literal["written", "stopped"]
    reason: str
    stopped: str | None
    stage: str | None
    flags: tuple[str, ...]
    decisions: tuple[DecisionRecord, ...]
    beats: tuple[BeatRecord, ...]
    slots: tuple[SlotRecord, ...]
    gates: tuple[GateRecord, ...]
    templated: tuple[str, ...]
    review: tuple[ReviewRecord, ...]


class ModelCall(Frozen):
    """One request sent to the live model: its stage, the block its cached prefix holds and that prefix's SHA-256, when
    it was sent, the route it went by, and what it cost with its cache figures and provider. `answered` is false for a
    request that failed after it was sent, and `failure` names how. Its usage is what the reply reported, or the
    request's reservation when it reported none. A request recorded before routes went by OpenRouter, and a failure
    recorded before failures were named has no kind and no cost."""

    stage: str
    block: str
    prefix_sha256: str
    started_at: datetime
    answered: bool
    usage: Usage
    route: ModelRoute = "openrouter"
    failure: FailureKind | None = None


class CaseRecord(Frozen):
    """A case the run wrote, by the SHA-256 of each of its files, with the slots its bundle templated and the editorial
    flags it raised. Both are empty in a record written before they were kept."""

    key: str
    files: dict[str, str]
    templated: tuple[str, ...] = ()
    flags: tuple[str, ...] = ()


class FunctionTrace(Frozen):
    """Where one function a build tabled ended: at its table with no behaviour change, at the seed when no change was
    built, at a build that stopped, or written. `code` is the stop's code and `reason` its full text, and `cases` are
    the challenges it wrote."""

    function: str
    stage: TraceStage
    code: str
    reason: str
    cost_usd: float
    cases: tuple[str, ...]


class RunManifest(Frozen):
    """`tree` is the store object listing the fixture tree as it stood before the run, so a replay starts from the same
    tree. `clock` is the time a replay read, so replaying a replay reads it again. `mode` says what answered: everything
    live, everything from the store, or the live model over a store that answered everything else. `requests` holds
    every request the run sent to the live model, in order, and is empty for a replay. `traces` holds where each tabled
function ended, and is empty in a record written before stage paths were kept. `closed` holds the tracks CodeCourt had
published when the run began, which a replay places cases by. It is empty in a record written before tracks closed,
when no track was."""

    id: str
    command: RunCommand
    profile: str | None
    functions: tuple[str, ...]
    mode: RunMode
    replays: str | None
    started_at: datetime
    clock: datetime | None
    policy_sha256: str
    prompts_sha256: str
    model: str
    cap_usd: float
    spent_usd: float
    case_format: int
    tree: str
    candidates: tuple[CandidateRecord, ...]
    journeys: tuple[JourneyRecord, ...]
    cases: tuple[CaseRecord, ...]
    requests: tuple[ModelCall, ...]
    traces: tuple[FunctionTrace, ...] = ()
    closed: tuple[str, ...] = ()
