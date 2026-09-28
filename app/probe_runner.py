from __future__ import annotations

import json
import os
import pprint
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Literal


SCRIPT_NAME = "check.py"
ADMISSION_WAIT_SECONDS = 15.0
CONCURRENT_RUNS = 2

BOOTSTRAP = """import resource, runpy, sys
cpu, memory, output = (int(value) for value in sys.argv[2:5])
resource.setrlimit(resource.RLIMIT_CPU, (cpu, cpu))
resource.setrlimit(resource.RLIMIT_AS, (memory, memory))
resource.setrlimit(resource.RLIMIT_FSIZE, (output, output))
sys.argv = [sys.argv[1]]
runpy.run_path(sys.argv[0], run_name="__main__")
"""


@dataclass(frozen=True)
class RunnerLimits:
    wall_clock_seconds: float
    cpu_seconds: int
    memory_bytes: int
    output_bytes: int


DEFAULT_LIMITS = RunnerLimits(
    wall_clock_seconds=10.0,
    cpu_seconds=5,
    memory_bytes=512 * 1024 * 1024,
    output_bytes=65_536,
)

FailureKind = Literal["timeout", "exit_status", "invalid_output", "interpreter_missing"]


@dataclass(frozen=True)
class CompletedRun:
    document: dict[str, object]
    exit_status: int
    duration_ms: int
    stderr: str


@dataclass(frozen=True)
class HarnessFailure:
    kind: FailureKind
    detail: str
    exit_status: int | None
    duration_ms: int
    stderr: str


RunResult = CompletedRun | HarnessFailure


class RunnerBusy(Exception):
    pass


def compose_script(
    harness_source: str,
    sources: dict[str, str],
    check: str,
    recorded: dict[str, object] | None,
    regression_test: str,
) -> str:
    """The one script a run executes and an export hands over, differing only in RECORDED."""
    return "\n".join(
        (
            harness_source.rstrip("\n"),
            "",
            "",
            f"CHECK = {check!r}",
            f"SOURCES = {literal(sources)}",
            f"RECORDED = {literal(recorded)}",
            "",
            "",
            regression_test.rstrip("\n"),
            "",
            "",
            'if __name__ == "__main__":',
            "    sys.exit(main(SOURCES, CHECK, RECORDED))",
            "",
        )
    )


def literal(value: object) -> str:
    return pprint.pformat(value, width=100, sort_dicts=True)


def display_command(script_name: str) -> list[str]:
    return ["python3", "-I", script_name]


def tail(text: str, limit: int) -> str:
    return text[-limit:]


class ProbeRunner:
    """Executes one composed check script in a fresh interpreter under explicit limits."""

    def __init__(self, interpreter: str, limits: RunnerLimits, concurrency: int = CONCURRENT_RUNS) -> None:
        self.interpreter = interpreter
        self.limits = limits
        self.admission = threading.BoundedSemaphore(concurrency)

    def limits_record(self) -> dict[str, object]:
        return {
            "wall_clock_seconds": self.limits.wall_clock_seconds,
            "cpu_seconds": self.limits.cpu_seconds,
            "memory_bytes": self.limits.memory_bytes,
            "output_bytes": self.limits.output_bytes,
        }

    def run(self, script: str) -> RunResult:
        if not self.admission.acquire(timeout=ADMISSION_WAIT_SECONDS):
            raise RunnerBusy("Two checks are already running. Try again in a moment.")
        try:
            return self.execute(script)
        finally:
            self.admission.release()

    def argv(self) -> list[str]:
        return [
            self.interpreter,
            "-I",
            "-c",
            BOOTSTRAP,
            SCRIPT_NAME,
            str(self.limits.cpu_seconds),
            str(self.limits.memory_bytes),
            str(self.limits.output_bytes),
        ]

    def execute(self, script: str) -> RunResult:
        started = time.monotonic()
        with tempfile.TemporaryDirectory(prefix="licode-check-") as directory:
            Path(directory, SCRIPT_NAME).write_text(script)
            try:
                process = subprocess.run(
                    self.argv(),
                    cwd=directory,
                    env={"PATH": os.defpath},
                    capture_output=True,
                    text=True,
                    timeout=self.limits.wall_clock_seconds,
                )
            except FileNotFoundError:
                return HarnessFailure(
                    kind="interpreter_missing",
                    detail=f"The interpreter {self.interpreter} is not available.",
                    exit_status=None,
                    duration_ms=elapsed_ms(started),
                    stderr="",
                )
            except subprocess.TimeoutExpired as expired:
                return HarnessFailure(
                    kind="timeout",
                    detail=f"The check did not exit within {self.limits.wall_clock_seconds:g} s and was stopped.",
                    exit_status=None,
                    duration_ms=elapsed_ms(started),
                    stderr=tail(decoded(expired.stderr), self.limits.output_bytes),
                )
        return self.interpret(process, elapsed_ms(started))

    def interpret(self, process: subprocess.CompletedProcess[str], duration_ms: int) -> RunResult:
        """An observation printed to stdout is a completed run whatever the exit status, which the caller reads."""
        stderr = tail(process.stderr, self.limits.output_bytes)
        document = observation_document(process.stdout[: self.limits.output_bytes])
        if document is not None:
            return CompletedRun(
                document=document,
                exit_status=process.returncode,
                duration_ms=duration_ms,
                stderr=stderr,
            )
        if process.returncode != 0:
            return HarnessFailure(
                kind="exit_status",
                detail=f"The check exited with status {process.returncode} without printing an observation.",
                exit_status=process.returncode,
                duration_ms=duration_ms,
                stderr=stderr,
            )
        return HarnessFailure(
            kind="invalid_output",
            detail="The check exited without printing an observation.",
            exit_status=process.returncode,
            duration_ms=duration_ms,
            stderr=stderr,
        )


def observation_document(stdout: str) -> dict[str, object] | None:
    try:
        document = json.loads(stdout)
    except json.JSONDecodeError:
        return None
    if isinstance(document, dict) and isinstance(document.get("versions"), dict):
        return document
    return None


def decoded(output: str | bytes | None) -> str:
    if output is None:
        return ""
    if isinstance(output, bytes):
        return output.decode(errors="replace")
    return output


def elapsed_ms(started: float) -> int:
    return round((time.monotonic() - started) * 1000)
