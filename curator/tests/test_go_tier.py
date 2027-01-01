"""The Go tier without Docker: each revision's modules, what a table cell holds for a build that failed, agreement
between runs of concurrent code, and replay from the store."""

from dataclasses import dataclass, field
from pathlib import Path

import pytest

from curator.adapters.go_sandbox import DockerGoRunner, DockerModules, RecordedModules, go_observations, go_run_key
from curator.adapters.codecourt_case import loader_language
from curator.adapters.store import FileStore
from curator.adapters.tests_sandbox import RecordedTestRunner, SuiteReport, SuiteResult
from curator.domain.budget import no_time
from curator.domain.claims import test_result_text as result_text
from curator.domain.contracts import Observation, Probe, ProbeOverlay
from curator.domain.go_modules import GoModules, ModuleLock, go_modules
from curator.domain.table import cell_of
from curator.services.ports import ReplayMiss, SuiteRun
from curator.services.tests_tier import GoSettings, SecondTier

NODE = "server/a_test.go::TestA"
MODULES = go_modules({"go.mod": "module example.com/m\n\ngo 1.21\n"}, ("server/a_test.go",), "1.27.5")
assert isinstance(MODULES, GoModules)


def probe(node: str = NODE) -> Probe:
    overlay = ProbeOverlay(revision="head", paths=("server/a_test.go",))
    return Probe(id=f"pt_{node}", tier="tests", target=node, args=(), self_attrs={}, read="outcome", asserted=None, origin="test_diff", origin_ref=None, overlay=overlay)


def run() -> SuiteRun[GoModules]:
    return SuiteRun(revision="base", overlay={"server/a_test.go": b"package server\n"}, probes=(probe(),), setting=MODULES)


def report(outcome: str, exception: str | None, detail: str | None, used: dict) -> SuiteReport:
    return SuiteReport(results=(SuiteResult(node=NODE, outcome=outcome, exception=exception, detail=detail, used=used),))


def observed(*reports: SuiteReport) -> Observation:
    return go_observations(reports, run(), "image", "runner")[0]


def test_runs_agree_on_their_outcome_and_keep_the_lines_all_of_them_covered():
    found = observed(
        report("failed", None, "took 3ms", {"server/s.go": ((1, 6),), "server/x.go": ((2, 2),)}),
        report("failed", None, "took 5ms", {"server/s.go": ((2, 3), (5, 9))}),
    )
    assert (found.repeats, found.detail, found.environment) == (2, "took 3ms", MODULES.id)
    assert found.used == {"server/s.go": ((2, 3), (5, 6))}


def test_a_test_that_passes_once_and_fails_once_agrees_with_nothing():
    found = observed(report("passed", None, None, {}), report("failed", None, "flaked", {}))
    assert found.repeats == 1
    assert cell_of(found, 2, frozenset()) is None


@pytest.mark.parametrize(("outcome", "exception", "cell"), [
    ("errored", "build", "failed build"),
    ("errored", "Skipped", None),
    ("harness_error", None, None),
    ("failed", None, "failed: detail"),
    ("failed", "panic", "failed panic: detail"),
    ("passed", None, "passed"),
    ("absent", None, "absent"),
])
def test_a_cell_names_a_failed_build_and_leaves_an_unbuilt_neighbour_unobserved(outcome, exception, cell):
    single = report(outcome, exception, "detail", {})
    assert cell_of(observed(single, single), 2, frozenset()) == cell


def test_a_go_failure_is_worded_without_an_exception():
    assert result_text(observed(report("failed", None, 'got "/"', {}))) == 'failed: got "/"'
    assert result_text(observed(report("failed", None, None, {}))) == "failed"
    assert result_text(observed(report("failed", "panic", "boom", {}))) == "failed with panic: boom"


def test_go_cases_are_named_go():
    assert (loader_language("go"), loader_language("python")) == ("Go", "Python")


@dataclass
class Repository:
    """One repository whose module files change between revisions."""

    files: dict[str, dict[str, str]]

    def paths(self, commit: str, prefix: str) -> tuple[str, ...]:
        assert prefix == "."
        return tuple(sorted(self.files[commit]))

    def blob(self, commit: str, path: str) -> bytes | None:
        text = self.files.get(commit, {}).get(path)
        if text is None:
            return None
        return text.encode()


@dataclass
class Downloads:
    asked: list[GoModules] = field(default_factory=list)
    status: str = "resolved"

    def resolve(self, modules: GoModules) -> ModuleLock:
        self.asked.append(modules)
        return ModuleLock(status=self.status, detail="no such host")


class Meter:
    stopwatch = staticmethod(no_time)

    def charge_tests(self, seconds: float) -> None:
        pass


class Runner:
    def __init__(self) -> None:
        self.settings: list[str] = []

    def run(self, run: SuiteRun[GoModules]) -> tuple[Observation, ...]:
        self.settings.append(run.setting.id)
        return ()


ROOT = "module example.com/m\n\ngo 1.21\n"
REPOSITORY = Repository({
    "old": {"main.go": "package main\n"},
    "base": {"go.mod": ROOT, "vendor/x/go.mod": "module x\n", "server/testdata/go.mod": "module y\n"},
    "head": {"go.mod": ROOT, "README.md": ""},
    "next": {"go.mod": ROOT.replace("1.21", "1.99")},
})


def tier(downloads: Downloads, runner: Runner) -> SecondTier[GoModules]:
    settings = GoSettings(downloads=downloads, git=REPOSITORY, go="1.27.5", meter=Meter())
    return SecondTier(runner=runner, settings=settings, git=REPOSITORY, image="image", meter=Meter())


def test_revisions_with_the_same_module_files_download_once():
    downloads, runner = Downloads(), Runner()
    tier(downloads, runner).observe((probe(),), ("base", "head"))
    assert [set(modules.files) for modules in downloads.asked] == [{"go.mod"}]
    assert len(runner.settings) == 2 and len(set(runner.settings)) == 1


def test_a_revision_the_toolchain_cannot_run_is_unobserved():
    runner = Runner()
    found = tier(Downloads(), runner).observe((probe(),), ("old", "next"))
    assert [observation.outcome for observation in found] == ["harness_error", "harness_error"]
    assert "no go.mod" in (found[0].detail or "") and "Go 1.99" in (found[1].detail or "")
    assert runner.settings == []


def test_modules_that_do_not_download_leave_the_revision_unobserved():
    found = tier(Downloads(status="unresolved"), Runner()).observe((probe(),), ("base",))
    assert found[0].outcome == "harness_error" and "no such host" in (found[0].detail or "")


def test_replay_refuses_what_it_never_recorded(tmp_path: Path):
    store = FileStore(tmp_path / "store")
    with pytest.raises(ReplayMiss):
        RecordedModules(inner=None, store=store, run_id="replay", image="image").resolve(MODULES)
    with pytest.raises(ReplayMiss):
        RecordedTestRunner(inner=None, store=store, run_id="replay", runner="runner", image="image", key_of=go_run_key).run(run())


class ServerTree:
    def export(self, revision: str, directory: Path) -> None:
        (directory / "go.mod").write_text(ROOT)


def test_a_run_lays_the_tests_over_the_tree_and_asks_for_each_by_its_module(tmp_path: Path, policy):
    modules = DockerModules(image="image", home=tmp_path / "home", cache_bytes=1)
    runner = DockerGoRunner(policy=policy.go_sandbox, modules=modules, trees=ServerTree(), runner="runner")
    runner.prepare(run(), tmp_path)
    assert (tmp_path / "tree" / "server" / "a_test.go").read_bytes() == b"package server\n"
    request = (tmp_path / "request.json").read_text()
    assert f'"directories": {{"{NODE}": ""}}' in request and '"names": {"": "example.com/m"}' in request
    for action in ("compile", "run"):
        command = " ".join(runner.command(tmp_path, "name", action))
        assert "--network none" in command and "/modules:ro" in command and "--user nobody" in command


def test_the_container_that_runs_tests_never_sees_the_kept_build_cache(tmp_path: Path, policy):
    runner = DockerGoRunner(policy=policy.go_sandbox, modules=DockerModules(image="image", home=tmp_path, cache_bytes=1), trees=ServerTree(), runner="runner")
    assert "destination=/cache" in " ".join(runner.command(tmp_path, "name", "compile"))
    assert "/cache" not in " ".join(runner.command(tmp_path, "name", "run"))


def test_a_full_module_cache_is_emptied_before_the_next_download(tmp_path: Path):
    modules = DockerModules(image="image", home=tmp_path, cache_bytes=4)
    modules.make_room()
    (modules.cache / "kept").write_text("1234")
    modules.marker(MODULES).touch()
    modules.make_room()
    assert (modules.cache / "kept").exists() and modules.marker(MODULES).exists()
    (modules.cache / "more").write_text("5")
    modules.make_room()
    assert not any(modules.cache.iterdir()) and not modules.marker(MODULES).exists()
