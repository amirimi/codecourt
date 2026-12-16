"""The provisioning entry point: wheels only, with the source builds the policy names at their exact versions."""

from __future__ import annotations

import importlib.util
import subprocess
from pathlib import Path
from types import ModuleType

from tests.conftest import PACKAGE

SCRIPT = PACKAGE / "sandbox" / "tier2" / "provision.py"
BUILDS = ["forbiddenfruit==0.1.4"]


def script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("provision", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class RecordedUv:
    """Stands in for uv: keeps every command with the constraints it was given, and writes one pin when compiling."""

    def __init__(self) -> None:
        self.commands: list[list[str]] = []
        self.constraints: list[str] = []

    def __call__(self, command, stdout=None, stderr=None, timeout=None, check=False):
        self.commands.append(command)
        if "--constraints" in command:
            self.constraints.append(Path(command[command.index("--constraints") + 1]).read_text())
        if "--output-file" in command:
            Path(command[command.index("--output-file") + 1]).write_text("pytest==8.0.0\n")
        return subprocess.CompletedProcess(command, 0, b"/opt/python/bin/python\n", b"")


def test_without_source_builds_only_wheels_install():
    assert script().build_options([]) == ["--only-binary", ":all:"]


def test_a_source_build_is_allowed_by_name_and_every_other_package_stays_wheel_only():
    assert script().build_options(BUILDS) == ["--only-binary", ":all:", "--no-binary", "forbiddenfruit"]


def test_resolution_holds_a_source_build_to_its_version_and_admits_the_whole_of_the_last_day(monkeypatch):
    provision = script()
    uv = RecordedUv()
    monkeypatch.setattr(provision.subprocess, "run", uv)
    found = provision.resolve({"python": "3.12.16", "requirements": ["pytest"], "exclude_newer": "2024-09-30", "source_builds": BUILDS})
    command = uv.commands[-1]
    assert found["pins"] == ["pytest==8.0.0"]
    assert command[command.index("--exclude-newer") + 1] == "2024-10-01T00:00:00Z"
    assert command[command.index("--no-binary") + 1] == "forbiddenfruit"
    assert uv.constraints == ["forbiddenfruit==0.1.4\n"]


def test_installation_holds_a_source_build_to_its_version(monkeypatch):
    provision = script()
    uv = RecordedUv()
    monkeypatch.setattr(provision.subprocess, "run", uv)
    found = provision.install({"python": "3.12.16", "pins": ["forbiddenfruit==0.1.4"], "source_builds": BUILDS})
    assert found["status"] == "ready"
    assert "--no-deps" in uv.commands[-1]
    assert uv.constraints == ["forbiddenfruit==0.1.4\n"]
