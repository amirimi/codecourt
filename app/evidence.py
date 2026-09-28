from __future__ import annotations

import platform
import sys
from dataclasses import dataclass
from typing import assert_never

from app.cases.model import AuthoredCase, ClaimStatus, RequirementRelation
from app.probe_runner import CompletedRun, FailureKind, HarnessFailure, RunResult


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


def versions_differ(case: AuthoredCase, versions: dict[str, dict[str, object]]) -> bool | None:
    proposed = versions["proposed"]
    comparison = versions["comparison"]
    if proposed.get("status") != "observed" or comparison.get("status") != "observed":
        return None
    return any(proposed.get(field) != comparison.get(field) for field in case.logic.compared_fields)


def interpret(case: AuthoredCase, check: str, outcome: RunOutcome) -> Interpretation:
    """Relate one run to the case's claim. Failures are unresolved for every case. The case reads the rest."""
    match outcome:
        case Failed(detail=detail):
            return unresolved(f"The harness failed before observing anything. {detail}", None)
        case Observed(versions=versions):
            differ = versions_differ(case, versions)
            proposed = versions["proposed"]
            match proposed.get("status"):
                case "incomplete":
                    return unresolved(
                        f"The proposed version {proposed['reason']}. Nothing was observed about the question.", differ
                    )
                case "error":
                    return unresolved(f"The harness could not run the proposed version: {proposed['error']}.", differ)
            reading = case.logic.interpret(check, proposed)
            return Interpretation(
                status=reading.status,
                reason=reading.reason,
                versions_differ=differ,
                requirement=reading.requirement,
            )
        case _:
            assert_never(outcome)


def stale_reasons(identity: RunIdentity, current: RunIdentity, subject: str) -> tuple[str, ...]:
    """Why a run or call no longer speaks for the current snapshot, harness and interpreter, if it does not."""
    reasons: list[str] = []
    if identity.snapshot != current.snapshot:
        reasons.append(f"The code under review changed after this {subject}.")
    if identity.comparison != current.comparison:
        reasons.append(f"The comparison version changed after this {subject}.")
    if identity.fixture != current.fixture:
        reasons.append(f"The check harness changed after this {subject}.")
    if identity.environment != current.environment:
        reasons.append(
            "The environment changed. "
            f"This {subject} used {identity.environment.label}, and the runner now uses {current.environment.label}."
        )
    return tuple(reasons)
