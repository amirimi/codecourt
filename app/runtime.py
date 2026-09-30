"""The Python runtime checks execute in, and the interpreters earlier runs reported.

Checks run in the engineer's browser, in the Pyodide release pinned by `frontend/runtime/pyodide.json`. The
frontend build copies and verifies the files that manifest names, and this module reads the same manifest, so
the server and the page agree on one runtime. Runs recorded before browser execution ran natively on the
server, and their environment records carry no runtime.
"""

from __future__ import annotations

import base64
import hashlib
import json
from dataclasses import dataclass
from functools import cache
from pathlib import Path


MANIFEST_PATH = Path(__file__).parent.parent / "frontend" / "runtime" / "pyodide.json"
NATIVE_RUNTIME = "native"
FRAME_SCRIPT_END = "</script"


@dataclass(frozen=True)
class Runtime:
    name: str
    version: str
    implementation: str
    python: str
    platform: str

    @property
    def label(self) -> str:
        return f"Pyodide {self.version} ({self.implementation} {self.python})"

    def record(self) -> dict[str, str]:
        return {
            "name": self.name,
            "version": self.version,
            "implementation": self.implementation,
            "python": self.python,
            "platform": self.platform,
        }

    @classmethod
    def from_record(cls, record: dict[str, object]) -> Runtime:
        return cls(
            name=str(record["name"]),
            version=str(record["version"]),
            implementation=str(record["implementation"]),
            python=str(record["python"]),
            platform=str(record["platform"]),
        )


@dataclass(frozen=True)
class RuntimeFile:
    sha256: str
    bytes: int


@dataclass(frozen=True)
class Environment:
    """The interpreter a run's observation came from, and the runtime that hosted it."""

    implementation: str
    python: str
    platform: str
    runtime: str

    @property
    def native(self) -> bool:
        return self.runtime == NATIVE_RUNTIME

    @property
    def label(self) -> str:
        if self.native:
            return f"{self.implementation} {self.python}"
        return f"{self.runtime} ({self.implementation} {self.python})"

    @property
    def place(self) -> str:
        if self.native:
            return "on the LiCode server"
        return "in your browser"

    def reported(self) -> dict[str, str]:
        """The three fields a check script prints about the interpreter that ran it."""
        return {"implementation": self.implementation, "python": self.python, "platform": self.platform}

    def record(self) -> dict[str, str]:
        return {**self.reported(), "runtime": self.runtime}

    @classmethod
    def from_record(cls, record: dict[str, str]) -> Environment:
        return cls(
            implementation=record["implementation"],
            python=record["python"],
            platform=record["platform"],
            runtime=record.get("runtime", NATIVE_RUNTIME),
        )


def browser_environment(runtime: Runtime) -> Environment:
    return Environment(
        implementation=runtime.implementation,
        python=runtime.python,
        platform=runtime.platform,
        runtime=f"Pyodide {runtime.version}",
    )


@cache
def manifest() -> dict[str, object]:
    document = json.loads(MANIFEST_PATH.read_text())
    assert isinstance(document, dict), "The runtime manifest is one JSON object."
    return document


def pinned_runtime() -> Runtime:
    return Runtime.from_record(manifest())


def pinned_environment() -> Environment:
    return browser_environment(pinned_runtime())


def runtime_files() -> dict[str, RuntimeFile]:
    files = manifest()["files"]
    assert isinstance(files, dict), "The runtime manifest names its files."
    return {name: RuntimeFile(sha256=str(entry["sha256"]), bytes=int(entry["bytes"])) for name, entry in files.items()}


def frame_document(script: str) -> str:
    """The sandboxed runner page: one inline script and nothing else."""
    assert FRAME_SCRIPT_END not in script, "The frame script cannot close its own tag."
    return f'<!doctype html><meta charset="utf-8"><title>LiCode runner</title><script>{script}</script>\n'


def frame_policy(script: str) -> str:
    """An opaque origin that runs exactly the frame script, blob Workers and WebAssembly, and reaches no network."""
    digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    return (
        "sandbox allow-scripts; default-src 'none'; "
        f"script-src 'sha256-{digest}' blob: 'wasm-unsafe-eval'; worker-src blob:; connect-src blob:; "
        "base-uri 'none'; form-action 'none'; frame-ancestors 'self'"
    )
