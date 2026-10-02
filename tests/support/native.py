"""Native CPython execution for tests, standing in for the engineer's browser.

The server executes nothing, so a test that needs an observation runs the composed script here, in a fresh
`python -I` process in a temporary directory, and reports it in the shape the browser reports. The fidelity
suite shows that Pyodide observes the same versions as native CPython for every script it covers.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from app.cases.model import sha256_text
from app.check_script import SCRIPT_NAME
from app.execution import OUTPUT_BYTES, WALL_CLOCK_SECONDS
from app.runtime import pinned_runtime


def execute(script: str) -> dict[str, object]:
    """The browser protocol's result for one script run natively: it exited, or the wall clock stopped it."""
    with tempfile.TemporaryDirectory(prefix="licode-native-") as directory:
        Path(directory, SCRIPT_NAME).write_text(script)
        try:
            process = subprocess.run(
                [sys.executable, "-I", SCRIPT_NAME],
                cwd=directory,
                env={"PATH": os.defpath},
                capture_output=True,
                text=True,
                timeout=WALL_CLOCK_SECONDS,
            )
        except subprocess.TimeoutExpired:
            return {"kind": "timed_out"}
    return {
        "kind": "exited",
        "exit_status": process.returncode,
        "stdout": process.stdout[:OUTPUT_BYTES],
        "stderr": process.stderr[-OUTPUT_BYTES:],
    }


def as_pinned_runtime(result: dict[str, object]) -> dict[str, object]:
    """Report a native observation with the pinned runtime's environment, as the browser's interpreter would."""
    if result["kind"] != "exited":
        return result
    try:
        document = json.loads(str(result["stdout"]))
    except json.JSONDecodeError:
        return result
    if not isinstance(document, dict):
        return result
    runtime = pinned_runtime()
    document["environment"] = {
        "implementation": runtime.implementation,
        "python": runtime.python,
        "platform": runtime.platform,
    }
    return {**result, "stdout": json.dumps(document, indent=2, sort_keys=True) + "\n"}


def execution(script: str) -> dict[str, object]:
    """Everything the page submits after a run, for this script executed natively."""
    started = time.monotonic()
    result = as_pinned_runtime(execute(script))
    return {
        "script_sha256": sha256_text(script),
        "runtime": pinned_runtime().record(),
        "duration_ms": round((time.monotonic() - started) * 1000),
        "result": result,
    }
