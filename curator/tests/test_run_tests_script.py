"""The tier-2 entry point as the container runs it: the import path puts a `src` layout's packages first and the tree
root after them, and a session that stops before any test names the last line pytest printed."""

from __future__ import annotations

import importlib.util
from types import ModuleType

from tests.conftest import PACKAGE

SCRIPT = PACKAGE / "sandbox" / "tier2" / "run_tests.py"


def script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("run_tests", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_a_src_layout_imports_its_package_from_src_first_and_its_top_level_helpers_from_the_tree():
    run_tests = script()
    paths = run_tests.import_path({"source_root": "src"}).split(":")
    assert paths[:3] == ["/work/meta", "/work/tree/src", "/work/tree"]


def test_a_flat_layout_puts_the_tree_on_the_path_once():
    run_tests = script()
    paths = run_tests.import_path({"source_root": ""}).split(":")
    assert paths.count("/work/tree") == 1


def test_a_session_without_an_error_line_names_its_last_line():
    run_tests = script()
    output = "ImportError while loading conftest '/work/tree/test/conftest.py'.\ntest/conftest.py:9: in <module>\n    from dummyserver.server import x\n\n"
    assert run_tests.last_error(output) == ("SessionError", "from dummyserver.server import x")


def test_a_session_with_an_error_line_names_that_error():
    run_tests = script()
    assert run_tests.last_error("collecting\nE   ModuleNotFoundError: No module named 'trustme'\n") == ("ModuleNotFoundError", "No module named 'trustme'")


def test_pytest_ignores_a_mark_the_revision_does_not_register_from_the_version_that_names_the_warning():
    run_tests = script()
    assert run_tests.noise("4.5.0") == ("-W", "ignore::pytest.PytestUnknownMarkWarning")
    assert run_tests.noise("8.3.4") == ("-W", "ignore::pytest.PytestUnknownMarkWarning")
    assert run_tests.noise("4.4.2") == ()
    assert run_tests.noise("3.10.1") == ()


def test_a_file_that_cannot_be_collected_leaves_the_other_files_to_run():
    run_tests = script()
    command = run_tests.pytest_command(["tests/test_a.py::test_one", "tests/test_b.py::test_two", "tests/test_a.py::test_three"], "8.3.4")
    assert "--continue-on-collection-errors" in command
    assert command[-2:] == ["tests/test_a.py", "tests/test_b.py"]
