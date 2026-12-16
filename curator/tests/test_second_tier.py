"""The second tier runs one change's test files at a time, so tests rows from several changes run in one batch per
overlay at every revision."""

from dataclasses import dataclass, field
from datetime import date

from curator.domain.contracts import Observation, Probe, ProbeOverlay
from curator.domain.dependencies import EnvironmentLock, EnvironmentSpec
from curator.services.ports import PythonSetting, SuiteRun
from curator.services.tests_tier import PythonSettings, SecondTier


@dataclass
class Runner:
    runs: list[tuple[str, tuple[str, ...], tuple[str, ...]]] = field(default_factory=list)

    def run(self, run: SuiteRun) -> tuple[Observation, ...]:
        self.runs.append((run.revision, tuple(probe.id for probe in run.probes), tuple(sorted(run.overlay))))
        return ()


@dataclass
class Clock:
    seconds: float = 0.0

    def stopwatch(self) -> float:
        return 0.0

    def charge_tests(self, seconds: float) -> None:
        self.seconds += seconds


@dataclass
class Blobs:
    def blob(self, commit: str, path: str) -> bytes | None:
        return f"{commit}:{path}".encode()


def suite_probe(identifier: str, revision: str) -> Probe:
    overlay = ProbeOverlay(revision=revision, paths=(f"tests/test_{revision}.py",))
    return Probe(id=identifier, tier="tests", target=f"tests/test_{revision}.py::{identifier}", args=(), self_attrs={}, read="outcome", asserted=None, origin="test_diff", origin_ref=None, overlay=overlay)


def test_tests_rows_from_two_changes_run_in_one_batch_per_overlay_at_every_revision():
    spec = EnvironmentSpec(id="s", python="3.12", requirements=(), exclude_newer=date(2024, 1, 1), project=None, source_root="", plugins=())
    lock = EnvironmentLock(id="l", spec="s", python="3.12", status="resolved", pins=(), dropped=(), detail="")
    setting = PythonSetting(spec=spec, environment=lock)
    runner = Runner()
    tier = SecondTier(
        runner=runner, git=Blobs(), image="i", meter=Clock(),
        settings=PythonSettings(environments=None, git=Blobs(), profile=None, interpreters=(), meter=Clock(), found={"b": setting, "h": setting}),
    )
    tier.observe((suite_probe("a", "c1"), suite_probe("b", "c2"), suite_probe("c", "c1")), ("b", "h"))
    assert runner.runs == [
        ("b", ("a", "c"), ("tests/test_c1.py",)),
        ("h", ("a", "c"), ("tests/test_c1.py",)),
        ("b", ("b",), ("tests/test_c2.py",)),
        ("h", ("b",), ("tests/test_c2.py",)),
    ]
