"""The trace plugin reads a file's path as text while a test runs, because a project's tests may refuse blocking calls."""

from __future__ import annotations

import importlib.util
import os
from types import ModuleType

import pytest

from tests.conftest import PACKAGE

SCRIPT = PACKAGE / "sandbox" / "tier2" / "curator_trace.py"


def script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("curator_trace", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def refuse(path: str) -> str:
    raise AssertionError(f"the tracer touched the file system for {path}")


def test_the_tracer_names_the_revision_s_files_without_touching_the_file_system(tmp_path, monkeypatch):
    tracer = script().Tracer(str(tmp_path), ["tests/test_x.py"])
    root = os.path.realpath(tmp_path)
    for name in ("realpath", "abspath"):
        monkeypatch.setattr(os.path, name, refuse)
    monkeypatch.setattr(os, "getcwd", lambda: refuse("the working directory"))
    assert tracer.relative(f"{root}/pkg/../pkg/mod.py") == "pkg/mod.py"
    assert tracer.relative("pkg/mod.py") == "pkg/mod.py"
    assert tracer.relative(f"{root}/tests/test_x.py") is None
    assert tracer.relative("/env/lib/other.py") is None
    assert tracer.relative("<string>") is None


@pytest.mark.parametrize("name", ["pkg/mod.py", "<frozen os>"])
def test_the_tracer_decides_each_file_once(tmp_path, name):
    tracer = script().Tracer(str(tmp_path), [])
    assert tracer.relative(name) == tracer.relative(name)
    assert list(tracer.decided) == [name]
