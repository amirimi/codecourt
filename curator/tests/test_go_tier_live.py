"""The Go tier in Docker: a test file that does not compile costs only its own rows, each test's covered lines are its
own, and a run has no network. Live, because it runs the Go image."""

from pathlib import Path

import pytest

from curator.adapters.go_sandbox import DockerGoRunner, DockerModules, go_runner_sha256
from curator.domain.contracts import Observation, Probe, ProbeOverlay
from curator.domain.go_modules import GoModules, go_modules
from curator.domain.table import cell_of
from curator.services.ports import SuiteRun

MODULE = "module example.com/m\n\ngo 1.21\n"
SERVER = """package server

import "strings"

func Clean(path string) string {
\tif path == "" {
\t\treturn "/"
\t}
\treturn strings.ToLower(path)
}
"""
BROKEN = b"""package server

import "testing"

func TestBroken(t *testing.T) {
\tif Missing() != 1 {
\t\tt.Fatal("no")
\t}
}
"""
SOUND = b"""package server

import (
\t"net"
\t"testing"
\t"time"
)

type s struct{}

func Test(t *testing.T) {
\tt.Run("Root", s{}.TestRoot)
\tt.Run("Wrong", s{}.TestWrong)
}

func (s) TestRoot(t *testing.T) {
\tif Clean("") != "/" {
\t\tt.Fatal("no root")
\t}
}

func (s) TestWrong(t *testing.T) {
\tif got := Clean("A"); got != "A" {
\t\tt.Fatalf("got %q", got)
\t}
}

func TestNetwork(t *testing.T) {
\tif _, err := net.DialTimeout("tcp", "1.1.1.1:53", 5*time.Second); err != nil {
\t\tt.Fatal(err)
\t}
}

func TestPanics(t *testing.T) {
\tpanic("boom")
}
"""


class ServerTree:
    def export(self, revision: str, directory: Path) -> None:
        (directory / "server").mkdir()
        (directory / "go.mod").write_text(MODULE)
        (directory / "server" / "server.go").write_text(SERVER)


def observed(tmp_path: Path, policy, overlay: dict[str, bytes], nodes: tuple[str, ...]) -> dict[str, Observation]:
    modules = go_modules({"go.mod": MODULE}, tuple(overlay), policy.go_sandbox.go)
    assert isinstance(modules, GoModules)
    downloads = DockerModules(image=policy.go_sandbox.image, home=tmp_path / "home", cache_bytes=policy.go_sandbox.cache_bytes)
    assert downloads.resolve(modules).status == "resolved"
    runner = DockerGoRunner(policy=policy.go_sandbox, modules=downloads, trees=ServerTree(), runner=go_runner_sha256())
    laid = ProbeOverlay(revision="head", paths=tuple(sorted(overlay)))
    probes = tuple(Probe(id=node.split("::")[1], tier="tests", target=node, args=(), self_attrs={}, read="outcome", asserted=None, origin="test_diff", origin_ref=None, overlay=laid) for node in nodes)
    return {found.probe_id: found for found in runner.run(SuiteRun(revision="head", overlay=dict(overlay), probes=probes, setting=modules))}


@pytest.mark.live
def test_a_failed_build_names_only_the_rows_of_the_file_that_does_not_compile(tmp_path, policy):
    overlay = {"server/broken_test.go": BROKEN, "server/sound_test.go": SOUND}
    found = observed(tmp_path, policy, overlay, ("server/broken_test.go::TestBroken", "server/sound_test.go::s.TestRoot"))
    assert {name: cell_of(item, 2, frozenset()) for name, item in found.items()} == {"TestBroken": "failed build", "s.TestRoot": None}
    assert "undefined: Missing" in (found["TestBroken"].detail or "")


@pytest.mark.live
def test_each_test_runs_alone_with_its_own_lines_and_no_network(tmp_path, policy):
    nodes = tuple(f"server/sound_test.go::{name}" for name in ("s.TestRoot", "s.TestWrong", "TestNetwork", "TestPanics"))
    found = observed(tmp_path, policy, {"server/sound_test.go": SOUND}, nodes)
    assert {name: (cell_of(item, 2, frozenset()), item.repeats) for name, item in found.items()} == {
        "s.TestRoot": ("passed", 2), "s.TestWrong": ('failed: got "a"', 2), "TestNetwork": ("failed: dial tcp 1.1.1.1:53: connect: network is unreachable", 2), "TestPanics": ("failed panic: boom", 2),
    }
    assert found["s.TestRoot"].used == {"server/server.go": ((6, 8),)}
    assert found["s.TestWrong"].used == {"server/server.go": ((6, 6), (9, 9))}
    assert (found["s.TestWrong"].detail, found["TestPanics"].detail) == ('got "a"', "boom")
