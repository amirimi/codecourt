from __future__ import annotations

import platform
import sys
from dataclasses import dataclass
from typing import Literal, assert_never

from app.cancellation_case import CheckKey
from app.probe_runner import CompletedRun, FailureKind, HarnessFailure, RunResult


ClaimStatus = Literal["supported", "contradicted", "unresolved"]
RequirementRelation = Literal["meets", "differs", "no_bearing"]
COMPARED_FIELDS = ("request", "value", "error", "worker_at_request_end", "worker")


@dataclass(frozen=True)
class Environment:
    implementation: str
    python: str
    platform: str

    @property
    def label(self) -> str:
        return f"{self.implementation} {self.python}"

    def record(self) -> dict[str, str]:
        return {"implementation": self.implementation, "python": self.python, "platform": self.platform}

    @classmethod
    def from_record(cls, record: dict[str, str]) -> Environment:
        return cls(implementation=record["implementation"], python=record["python"], platform=record["platform"])


def current_environment() -> Environment:
    return Environment(
        implementation=platform.python_implementation(),
        python=platform.python_version(),
        platform=sys.platform,
    )


@dataclass(frozen=True)
class RunIdentity:
    """Everything a run's meaning depends on: the reviewed tree, its comparison, the harness and the interpreter."""

    snapshot: str
    comparison: str
    fixture: str
    environment: Environment

    def record(self) -> dict[str, object]:
        return {
            "snapshot": self.snapshot,
            "comparison": self.comparison,
            "fixture": self.fixture,
            "environment": self.environment.record(),
        }

    @classmethod
    def from_record(cls, record: dict[str, object]) -> RunIdentity:
        environment = record["environment"]
        assert isinstance(environment, dict)
        return cls(
            snapshot=str(record["snapshot"]),
            comparison=str(record["comparison"]),
            fixture=str(record["fixture"]),
            environment=Environment.from_record(environment),
        )


@dataclass(frozen=True)
class Observed:
    versions: dict[str, dict[str, object]]


@dataclass(frozen=True)
class Failed:
    kind: FailureKind
    detail: str
    exit_status: int | None
    stderr: str


RunOutcome = Observed | Failed


def outcome_record(result: RunResult) -> dict[str, object]:
    match result:
        case CompletedRun(document=document):
            return {"status": "completed", "document": document}
        case HarnessFailure(kind=kind, detail=detail, exit_status=exit_status, stderr=stderr):
            return {
                "status": "harness_failure",
                "kind": kind,
                "detail": detail,
                "exit_status": exit_status,
                "stderr": stderr,
            }
        case _:
            assert_never(result)


def outcome_from_record(record: dict[str, object]) -> RunOutcome:
    match record:
        case {"status": "completed", "document": {"versions": dict() as versions}}:
            return Observed(versions=versions)
        case {"status": "harness_failure", "kind": kind, "detail": str() as detail}:
            exit_status = record["exit_status"]
            assert exit_status is None or isinstance(exit_status, int)
            return Failed(kind=kind, detail=detail, exit_status=exit_status, stderr=str(record["stderr"]))
        case _:
            raise AssertionError(f"Unrecognised run outcome record: {record!r}")


@dataclass(frozen=True)
class Interpretation:
    status: ClaimStatus
    reason: str
    versions_differ: bool | None
    requirement: RequirementRelation

    def record(self) -> dict[str, object]:
        return {
            "status": self.status,
            "reason": self.reason,
            "versions_differ": self.versions_differ,
            "requirement": self.requirement,
        }


def unresolved(reason: str, versions_differ: bool | None) -> Interpretation:
    return Interpretation(status="unresolved", reason=reason, versions_differ=versions_differ, requirement="no_bearing")


def versions_differ(versions: dict[str, dict[str, object]]) -> bool | None:
    proposed = versions["proposed"]
    comparison = versions["comparison"]
    if proposed.get("status") != "observed" or comparison.get("status") != "observed":
        return None
    return any(proposed.get(field) != comparison.get(field) for field in COMPARED_FIELDS)


def interpret(check: CheckKey, outcome: RunOutcome) -> Interpretation:
    """Relate one run to the claim. Only a completed cancellation of the proposed request can settle it."""
    match outcome:
        case Failed(detail=detail):
            return unresolved(f"The harness failed before observing anything. {detail}", None)
        case Observed(versions=versions):
            return interpret_observation(check, versions["proposed"], versions_differ(versions))
        case _:
            assert_never(outcome)


def interpret_observation(check: CheckKey, proposed: dict[str, object], differ: bool | None) -> Interpretation:
    match proposed.get("status"):
        case "incomplete":
            return unresolved(
                f"The proposed version {proposed['reason']}. Nothing was observed about its worker.", differ
            )
        case "error":
            return unresolved(f"The harness could not run the proposed version: {proposed['error']}.", differ)
    if proposed.get("request") == "raised":
        return unresolved(
            f"The proposed request raised {proposed['error']} before cancellation could be observed.", differ
        )
    match check:
        case "normal":
            return unresolved("This check never cancels the request, so it cannot settle the question.", differ)
        case "cancel":
            if proposed.get("request") != "cancelled":
                return unresolved("The request finished before it could be cancelled.", differ)
            state = proposed.get("worker_at_request_end")
            if state == "cancelled":
                return Interpretation(
                    status="supported",
                    reason="The worker was cancelled before the request finished.",
                    versions_differ=differ,
                    requirement="meets",
                )
            return Interpretation(
                status="contradicted",
                reason=f"When the request finished, its worker was {state}.",
                versions_differ=differ,
                requirement="differs",
            )
        case _:
            assert_never(check)


def stale_reasons(identity: RunIdentity, current: RunIdentity) -> tuple[str, ...]:
    """Why a run no longer speaks for the current snapshot, harness and interpreter, if it does not."""
    reasons: list[str] = []
    if identity.snapshot != current.snapshot:
        reasons.append("The code under review changed after this run.")
    if identity.comparison != current.comparison:
        reasons.append("The comparison version changed after this run.")
    if identity.fixture != current.fixture:
        reasons.append("The check harness changed after this run.")
    if identity.environment != current.environment:
        reasons.append(
            "The environment changed. "
            f"This ran on {identity.environment.label}, and the runner now uses {current.environment.label}."
        )
    return tuple(reasons)
