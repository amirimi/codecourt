"""What the engineer's browser reports about one execution, and how LiCode reads and records it.

The page runs the script the server composed, in the pinned runtime, and submits the raw facts of that process:
its exit status, stdout and stderr, or that the wall clock or the runtime stopped it. The server checks the
script digest, the runtime and the observation's shape, then reads the facts with the rules the server runner
used, so a browser run and a native run of the same script record the same outcome. The server cannot establish
that the browser really ran the script, and every label says the observation was reported by the browser.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal, assert_never

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.cases.model import AuthoredCase
from app.check_script import SCRIPT_NAME, observation_document
from app.runtime import Environment, Runtime, browser_environment


LIMITS_PATH = Path(__file__).parent.parent / "frontend" / "runtime" / "limits.json"
BROWSER_LIMITS: dict[str, object] = json.loads(LIMITS_PATH.read_text())
WALL_CLOCK_SECONDS = int(BROWSER_LIMITS["wall_clock_seconds"])
OUTPUT_BYTES = int(BROWSER_LIMITS["output_bytes"])
DETAIL_CHARACTERS = 1_024
LEGACY_COMMAND = ("python3", "-I", SCRIPT_NAME)
LEGACY_LIMITS: dict[str, object] = {
    "wall_clock_seconds": 10.0,
    "cpu_seconds": 5,
    "memory_bytes": 512 * 1024 * 1024,
    "output_bytes": 65_536,
}

FailureKind = Literal["timeout", "exit_status", "invalid_output", "runtime_error", "interpreter_missing"]
RejectionCode = Literal["script_mismatch", "runtime_mismatch", "malformed_observation"]
Output = Annotated[str, Field(max_length=OUTPUT_BYTES)]


class Submitted(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Exited(Submitted):
    kind: Literal["exited"]
    exit_status: int
    stdout: Output
    stderr: Output


class TimedOut(Submitted):
    kind: Literal["timed_out"]


class Crashed(Submitted):
    kind: Literal["crashed"]
    detail: Annotated[str, Field(max_length=DETAIL_CHARACTERS)]


ExecutionResult = Annotated[Exited | TimedOut | Crashed, Field(discriminator="kind")]


class RuntimeReport(Submitted):
    name: Literal["pyodide"]
    version: Annotated[str, Field(max_length=40)]
    implementation: Annotated[str, Field(max_length=40)]
    python: Annotated[str, Field(max_length=40)]
    platform: Annotated[str, Field(max_length=40)]

    def runtime(self) -> Runtime:
        return Runtime(
            name=self.name,
            version=self.version,
            implementation=self.implementation,
            python=self.python,
            platform=self.platform,
        )


class Execution(Submitted):
    """Everything the page submits after its runtime executed one script."""

    script_sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
    runtime: RuntimeReport
    duration_ms: Annotated[int, Field(ge=0, le=600_000)]
    result: ExecutionResult


@dataclass(frozen=True)
class Completed:
    document: dict[str, object]
    exit_status: int
    stderr: str


@dataclass(frozen=True)
class Failure:
    kind: FailureKind
    detail: str
    exit_status: int | None
    stderr: str


Outcome = Completed | Failure


@dataclass(frozen=True)
class ServerExecution:
    """A run or reproduction the server executed itself, before checks moved to the browser."""

    command: tuple[str, ...]
    limits: dict[str, object]


@dataclass(frozen=True)
class BrowserExecution:
    runtime: Runtime
    script_sha256: str
    limits: dict[str, object]


Executed = ServerExecution | BrowserExecution


class ExecutionRejected(Exception):
    def __init__(self, code: RejectionCode, message: str, status: int) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


def reported(result: Exited | TimedOut | Crashed) -> Outcome:
    """An observation printed to stdout is a completed run whatever the exit status, which the caller reads."""
    match result:
        case Exited(exit_status=status, stdout=stdout, stderr=stderr):
            document = observation_document(stdout)
            if document is not None:
                return Completed(document=document, exit_status=status, stderr=stderr)
            if status != 0:
                return Failure(
                    "exit_status", f"The check exited with status {status} without printing an observation.", status, stderr
                )
            return Failure("invalid_output", "The check exited without printing an observation.", status, stderr)
        case TimedOut():
            return Failure("timeout", f"The check did not exit within {WALL_CLOCK_SECONDS} s and was stopped.", None, "")
        case Crashed(detail=detail):
            return Failure("runtime_error", f"Python stopped in your browser before the check finished: {detail}", None, "")
        case _:
            assert_never(result)


def with_clean_exit(outcome: Outcome) -> Outcome:
    """A check run must exit 0. Only a reproduction uses exit status 1 to report a changed observation."""
    match outcome:
        case Completed(exit_status=0) | Failure():
            return outcome
        case Completed(exit_status=status, stderr=stderr):
            return Failure("exit_status", f"The check printed an observation but exited with status {status}.", status, stderr)
        case _:
            assert_never(outcome)


def outcome_record(outcome: Outcome) -> dict[str, object]:
    match outcome:
        case Completed(document=document):
            return {"status": "completed", "document": document}
        case Failure(kind=kind, detail=detail, exit_status=exit_status, stderr=stderr):
            return {"status": "harness_failure", "kind": kind, "detail": detail, "exit_status": exit_status, "stderr": stderr}
        case _:
            assert_never(outcome)


class EnvironmentReport(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    implementation: str
    python: str
    platform: str


class VersionPair(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    proposed: dict[str, object]
    comparison: dict[str, object]


class Document(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    check: str
    environment: EnvironmentReport
    versions: VersionPair


def malformed(detail: str) -> ExecutionRejected:
    return ExecutionRejected(
        "malformed_observation",
        f"The observation your browser reported is malformed, so nothing was recorded. {detail}",
        422,
    )


def location(error: ValidationError) -> str:
    first = error.errors()[0]
    return ".".join(str(part) for part in first["loc"])


def validate_document(case: AuthoredCase, check: str, document: dict[str, object], environment: Environment) -> None:
    """A completed observation names this check, the pinned interpreter, and two versions in the case's shape."""
    try:
        envelope = Document.model_validate(document)
    except ValidationError as error:
        raise malformed(f"It does not fit at {location(error)}.") from error
    if envelope.check != check:
        raise malformed(f"It names the check {envelope.check}, and {check} was run.")
    if envelope.environment.model_dump() != environment.reported():
        raise malformed("It names an interpreter other than the pinned runtime.")
    for name, version in (("proposed", envelope.versions.proposed), ("comparison", envelope.versions.comparison)):
        try:
            case.logic.versions.validate_python(version)
        except ValidationError as error:
            raise malformed(f"The {name} version does not fit at {location(error)}.") from error


def admit_execution(
    case: AuthoredCase, check: str, execution: Execution, expected_sha256: str, environment: Environment
) -> Outcome:
    """Refuse a submission for another script or runtime, or with a malformed observation, before recording it."""
    if execution.script_sha256 != expected_sha256:
        raise ExecutionRejected(
            "script_mismatch",
            "Your browser ran a script other than the one LiCode composed for this code, so nothing was recorded.",
            409,
        )
    if browser_environment(execution.runtime.runtime()) != environment:
        raise ExecutionRejected(
            "runtime_mismatch",
            "Your browser ran a Python runtime other than the pinned one. Reload the page to get the current runtime.",
            409,
        )
    outcome = reported(execution.result)
    match outcome:
        case Completed(document=document):
            validate_document(case, check, document, environment)
        case Failure():
            pass
        case _:
            assert_never(outcome)
    return outcome


def browser_execution(execution: Execution) -> BrowserExecution:
    return BrowserExecution(
        runtime=execution.runtime.runtime(),
        script_sha256=execution.script_sha256,
        limits=dict(BROWSER_LIMITS),
    )


def executed_record(executed: BrowserExecution) -> dict[str, object]:
    return {
        "where": "browser",
        "runtime": executed.runtime.record(),
        "script_sha256": executed.script_sha256,
        "limits": executed.limits,
    }


def executed_from(payload: dict[str, object]) -> Executed:
    """Where a run or reproduction executed. Events written before browser execution name the server's command."""
    match payload:
        case {"execution": {"where": "browser", "runtime": dict() as runtime, "script_sha256": str() as digest, "limits": dict() as limits}}:
            return BrowserExecution(runtime=Runtime.from_record(runtime), script_sha256=digest, limits=limits)
        case {"command": list() as command, "limits": dict() as limits}:
            return ServerExecution(command=tuple(str(part) for part in command), limits=limits)
        case _:
            raise AssertionError(f"A run names no execution: {sorted(payload)}")


def reproduction_executed(payload: dict[str, object]) -> Executed:
    """Reproductions recorded before browser execution ran in the server runner with its fixed command and limits."""
    match payload:
        case {"execution": dict()}:
            return executed_from(payload)
        case _:
            return ServerExecution(command=LEGACY_COMMAND, limits=LEGACY_LIMITS)
