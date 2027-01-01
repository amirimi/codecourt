"""The Go tier's test entry point without Docker: which function runs a suite's methods, what a failed build says about
each test file, how a run's output reads, and which lines its coverage profile names."""

import importlib.util
from pathlib import Path
from types import ModuleType

import pytest

from tests.conftest import PACKAGE

SCRIPT = PACKAGE / "sandbox" / "go" / "run_tests.py"
NAMES = {"": "example.com/m", "api": "example.com/m/api"}


@pytest.fixture(scope="module")
def runner() -> ModuleType:
    spec = importlib.util.spec_from_file_location("go_run_tests", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_a_function_is_selected_by_its_own_name(runner, tmp_path: Path):
    assert runner.selector(str(tmp_path), "x_test.go", "TestClean") == ("^TestClean$", "TestClean")


def test_a_method_runs_through_the_function_that_hands_its_type_to_a_runner(runner, tmp_path: Path):
    (tmp_path / "main_test.go").write_text("package p_test\n\nfunc TestExternal(t *testing.T) {\n\tgrpctest.RunSubTests(t, s{})\n}\n")
    (tmp_path / "suite_test.go").write_text("package p\n\nfunc TestOther(t *testing.T) {\n\tother(t)\n}\n\nfunc Test(t *testing.T) {\n\tgrpctest.RunSubTests(t, s{})\n}\n")
    (tmp_path / "x_test.go").write_text("package p\n\nfunc (s) TestClean(t *testing.T) {}\n")
    assert runner.selector(str(tmp_path), "x_test.go", "s.TestClean") == ("^Test$/^(Test)?Clean$", "Test/(Test)?Clean")


def test_a_method_no_function_runs_has_no_selector(runner, tmp_path: Path):
    (tmp_path / "x_test.go").write_text("package p\n\nfunc (s) TestClean(t *testing.T) {}\n")
    assert runner.selector(str(tmp_path), "x_test.go", "s.TestClean") is None


def test_a_file_that_names_a_missing_symbol_fails_the_build_and_the_other_files_go_unobserved(runner):
    output = "# example.com/m/server [example.com/m/server.test]\nserver/a_test.go:5:31: undefined: Missing\n"
    broken = runner.build_errors(output, "")
    assert broken == {"server/a_test.go": ["undefined: Missing"]}
    assert runner.build_failure("server/a_test.go::TestA", broken, output, NAMES) == ("errored", "build", "undefined: Missing")
    outcome, exception, detail = runner.build_failure("server/b_test.go::TestB", broken, output, NAMES)
    assert (outcome, exception) == ("harness_error", None) and "undefined: Missing" in detail


def test_a_missing_package_of_the_project_fails_the_build_and_a_missing_dependency_goes_unobserved(runner):
    line = "server/a_test.go:3:20: cannot find module providing package {}: module lookup disabled by GOPROXY=off\n"
    own, foreign = line.format("example.com/m/new"), line.format("github.com/x/y")
    node = "server/a_test.go::TestA"
    assert runner.build_failure(node, runner.build_errors(own, ""), own, NAMES)[:2] == ("errored", "build")
    assert runner.build_failure(node, runner.build_errors(foreign, ""), foreign, NAMES)[:2] == ("harness_error", None)


def test_a_test_moved_between_files_is_no_failed_build(runner):
    output = "server/a_test.go:5:6: TestA redeclared in this block\n\tserver/b_test.go:9:6: other declaration of TestA\n"
    assert runner.build_failure("server/a_test.go::TestA", runner.build_errors(output, ""), output, NAMES)[:2] == ("harness_error", None)


def test_error_paths_are_read_from_the_module_they_were_built_in(runner):
    assert list(runner.build_errors("./x_test.go:1:1: undefined: X\n", "api")) == ["api/x_test.go"]


@pytest.mark.parametrize(("code", "output", "expected"), [
    (0, "=== RUN   TestA\n--- PASS: TestA (0.00s)\nPASS\n", ("passed", None, None)),
    (1, "=== RUN   TestA\n    a_test.go:4: first\n    a_test.go:7: got \"/\"\n--- FAIL: TestA (0.00s)\nFAIL\n", ("failed", None, 'got "/"')),
    (1, "=== RUN   TestA\n    a_test.go:4: \n        \tError Trace:\ta_test.go:4\n        \tError:      \tNot equal: \n--- FAIL: TestA (0.00s)\n", ("failed", None, "Not equal:")),
    (2, "=== RUN   TestA\n--- FAIL: TestA (0.00s)\npanic: boom [recovered]\n\tpanic: boom\n", ("failed", "panic", "boom")),
    (2, "=== RUN   TestA\nfatal error: all goroutines are asleep - deadlock!\n", ("failed", "fatal error", "all goroutines are asleep - deadlock!")),
    (2, "=== RUN   TestA\npanic: test timed out after 1m0s\n", ("timeout", None, "test timed out after 1m0s")),
    (0, "=== RUN   TestA\n    a_test.go:4: no\n--- SKIP: TestA (0.00s)\nPASS\n", ("errored", "Skipped", "no")),
    (0, "testing: warning: no tests to run\nPASS\n", ("absent", None, None)),
])
def test_a_run_s_output_gives_its_outcome(runner, code, output, expected):
    assert runner.outcome_of(code, output, "TestA") == expected


def test_a_suite_method_reads_its_own_subtest(runner):
    output = "=== RUN   Test\n=== RUN   Test/Clean\n    x_test.go:8: no\n--- PASS: Test (0.00s)\n    --- SKIP: Test/Clean (0.00s)\nPASS\n"
    assert runner.outcome_of(0, output, "Test/(Test)?Clean") == ("errored", "Skipped", "no")
    assert runner.outcome_of(0, "=== RUN   Test\n--- PASS: Test (0.00s)\nPASS\n", "Test/(Test)?Clean")[0] == "absent"


def test_coverage_names_the_code_lines_of_every_module_by_path(runner, tmp_path: Path):
    (tmp_path / "server").mkdir()
    (tmp_path / "api").mkdir()
    (tmp_path / "server" / "server.go").write_text("package server\n\nfunc Clean(p string) string {\n\tif p == \"\" {\n\t\t// root\n\n\t\treturn \"/\"\n\t}\n\treturn p\n}\n")
    (tmp_path / "api" / "api.go").write_text("package api\n\nfunc V() int { return 1 }\n")
    profile = "mode: set\nexample.com/m/server/server.go:3.29,4.13 1 1\nexample.com/m/server/server.go:4.13,8.3 1 1\nexample.com/m/server/server.go:9.2,9.10 1 0\nexample.com/m/api/api.go:3.14,3.26 1 1\nexample.com/other/o.go:1.1,2.2 1 1\n"
    assert runner.covered(profile, NAMES, set(NAMES), str(tmp_path)) == {"server/server.go": [[3, 4], [7, 8]], "api/api.go": [[3, 3]]}


def test_coverage_leaves_out_a_module_built_from_its_published_version(runner, tmp_path: Path):
    (tmp_path / "server").mkdir()
    (tmp_path / "server" / "server.go").write_text("package server\n")
    (tmp_path / "api").mkdir()
    (tmp_path / "api" / "api.go").write_text("package api\n\nfunc V() int { return 1 }\n")
    profile = "mode: set\nexample.com/m/server/server.go:90.1,91.2 1 1\nexample.com/m/api/api.go:3.14,3.26 1 1\n"
    assert runner.covered(profile, NAMES, {"api"}, str(tmp_path)) == {"api/api.go": [[3, 3]]}


def test_a_module_is_built_from_the_tree_only_when_it_is_replaced_by_its_directory(runner):
    published = {"Module": {"Path": "example.com/m/api"}, "Replace": None}
    beside = {"Module": {"Path": "example.com/m/api"}, "Replace": [{"Old": {"Path": "example.com/m"}, "New": {"Path": "../"}}]}
    another = {"Replace": [{"Old": {"Path": "example.com/m"}, "New": {"Path": "example.com/fork", "Version": "v1.0.0"}}]}
    assert runner.replaced(published, "api", NAMES) == {"api"}
    assert runner.replaced(beside, "api", NAMES) == {"", "api"}
    assert runner.replaced(another, "api", NAMES) == {"api"}
    assert runner.replaced({}, "", NAMES) == {""}


def test_a_package_is_named_from_its_module_and_either_may_be_the_root(runner):
    assert runner.package_argument("", "") == "./."
    assert runner.package_argument("server", "") == "./server"
    assert runner.package_argument("api/v3", "api") == "./v3"
