"""The second tier's walk over a fake tier: a test its own environment cannot run is retried in the start's, and a
parent that differs only by its environment is a confound."""

from dataclasses import dataclass, field
from datetime import date

from curator.domain.contracts import Observation, Probe, ProbeOverlay
from curator.domain.dependencies import EnvironmentLock, EnvironmentSpec
from curator.services.tests_tier import SuiteHistory


PROBE = Probe(id="pt_1", tier="tests", target="tests/test_x.py::test_y", args=(), self_attrs={}, read="outcome", asserted=None, origin="test_diff", origin_ref=None, overlay=ProbeOverlay(revision="head", paths=("tests/test_x.py",)))


def lock(name: str) -> EnvironmentLock:
    return EnvironmentLock(id=name, spec=f"es_{name}", python="3.12.16", status="resolved", pins=(name,), dropped=(), detail="")


def spec(name: str) -> EnvironmentSpec:
    return EnvironmentSpec(id=f"es_{name}", python="3.12.16", requirements=("pytest",), exclude_newer=date(2024, 1, 1), project="pkg", source_root="")


def observation(revision: str, outcome: str, exception: str | None, environment: str) -> Observation:
    return Observation(id=f"ob_{revision}_{environment}", probe_id=PROBE.id, revision=revision, outcome=outcome, value=None, exception=exception, detail=None, lines=(), used={}, harness_sha256="h", image="i", environment=environment, repeats=2)


@dataclass
class FakeTier:
    """Commits by name with their environment, and what each commit gives in each environment."""

    environments: dict[str, str]
    results: dict[tuple[str, str], tuple[str, str | None]]
    runs: list[tuple[str, str]] = field(default_factory=list)

    def lock_at(self, revision: str) -> EnvironmentLock:
        return lock(self.environments[revision])

    def spec_at(self, revision: str) -> EnvironmentSpec:
        return spec(self.environments[revision])

    def run_in(self, probes: tuple[Probe, ...], revision: str, chosen: EnvironmentLock) -> tuple[Observation, ...]:
        self.runs.append((revision, chosen.id))
        outcome, exception = self.results[(revision, chosen.id)]
        return (observation(revision, outcome, exception, chosen.id),)

    def observe(self, probes: tuple[Probe, ...], revisions: tuple[str, ...]) -> tuple[Observation, ...]:
        return tuple(found for revision in revisions for found in self.run_in(probes, revision, self.lock_at(revision)))


def test_a_test_its_own_environment_cannot_import_runs_in_the_start_environment():
    tier = FakeTier(environments={"c2": "new", "c1": "old"}, results={("c1", "old"): ("errored", "ModuleNotFoundError"), ("c1", "new"): ("failed", "AssertionError")})
    history = SuiteHistory(probes=(PROBE,), tier=tier, start="c2")
    found = history.batch("c1")[PROBE.id]
    assert (found.outcome, found.environment) == ("failed", "new")


def test_a_parent_that_gives_the_commit_value_in_the_commit_environment_is_a_confound():
    tier = FakeTier(
        environments={"c2": "new", "c1": "old"},
        results={("c2", "new"): ("failed", "AssertionError"), ("c1", "old"): ("passed", None), ("c1", "new"): ("failed", "AssertionError")},
    )
    history = SuiteHistory(probes=(PROBE,), tier=tier, start="c2")
    assert history.confounded("c2", "c1", PROBE)
