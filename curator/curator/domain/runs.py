"""A run's record: what one command was asked, what it spent, and what became of every candidate. The store keeps one
per command that spends or delivers, so `curator status` reads a run back after the terminal is gone and `curator
replay` rebuilds it."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from curator.domain.contracts import Frozen

RunCommand = Literal["build", "run", "replay", "record reference", "deliver"]


class CandidateRecord(Frozen):
    """One behaviour change a build considered, or one challenge a delivery considered, and what became of it."""

    function: str | None
    subject: str
    outcome: str
    reason: str


class JourneyRecord(Frozen):
    """One family's journey of one seed: written, or the reason it stopped, with the editorial flags it raised."""

    seed: str
    family: str
    outcome: Literal["written", "stopped"]
    reason: str
    flags: tuple[str, ...]


class CaseRecord(Frozen):
    """A case the run wrote, by the SHA-256 of each of its files."""

    key: str
    files: dict[str, str]


class RunManifest(Frozen):
    """`tree` is the store object listing the fixture tree as it stood before the run, so a replay starts from the same
    tree. `clock` is the time a replay read, so replaying a replay reads it again."""

    id: str
    command: RunCommand
    profile: str | None
    functions: tuple[str, ...]
    live: bool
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
