"""The Go modules a revision's tests build in: each test's nearest `go.mod`, the files provisioning reads, and the
revisions the image's one toolchain cannot run."""

from curator.domain.dependencies import Unresolved
from curator.domain.go_modules import GoModules, go_modules, module_directory

ROOT = "module example.com/m\n\ngo 1.21\n"
API = "module example.com/m/api\n\ngo 1.21.3\ntoolchain go1.22.0\n"


def test_a_test_belongs_to_the_nearest_module_above_it():
    assert module_directory("api/v3/x_test.go", ("", "api")) == "api"
    assert module_directory("apiary/x_test.go", ("", "api")) == ""
    assert module_directory("x_test.go", ("api",)) is None


def test_the_modules_of_the_tests_are_provisioned_with_every_module_file_beside_them():
    found = go_modules({"go.mod": ROOT, "go.sum": "a h1:x\n", "api/go.mod": API}, ("api/x_test.go",), "1.27.5")
    assert isinstance(found, GoModules)
    assert found.directories == ("api",)
    assert found.names == {"": "example.com/m", "api": "example.com/m/api"}
    assert set(found.files) == {"go.mod", "go.sum", "api/go.mod"}


def test_the_same_files_give_the_same_environment_and_a_changed_sum_another():
    first = go_modules({"go.mod": ROOT, "go.sum": "a h1:x\n"}, ("x_test.go",), "1.27.5")
    again = go_modules({"go.sum": "a h1:x\n", "go.mod": ROOT}, ("y_test.go",), "1.27.5")
    other = go_modules({"go.mod": ROOT, "go.sum": "a h1:y\n"}, ("x_test.go",), "1.27.5")
    assert isinstance(first, GoModules) and isinstance(again, GoModules) and isinstance(other, GoModules)
    assert first.id == again.id != other.id


def test_a_revision_without_a_module_is_unresolved():
    found = go_modules({}, ("x_test.go",), "1.27.5")
    assert isinstance(found, Unresolved) and "go.mod" in found.detail


def test_a_module_that_names_a_newer_go_than_the_image_is_unresolved():
    found = go_modules({"go.mod": ROOT.replace("1.21", "1.28")}, ("x_test.go",), "1.27.5")
    assert isinstance(found, Unresolved) and "1.28" in found.detail
    assert isinstance(go_modules({"go.mod": ROOT.replace("1.21", "1.27.5")}, ("x_test.go",), "1.27.5"), GoModules)
    assert isinstance(go_modules({"go.mod": ROOT.replace("1.21", "1.28rc1")}, ("x_test.go",), "1.27.5"), Unresolved)
