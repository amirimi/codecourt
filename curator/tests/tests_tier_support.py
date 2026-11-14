"""Support for tests of the second tier: a harness that reaches nothing, so assemble falls back to the fix's own tests,
and the second tier answered from a store alone."""

from __future__ import annotations

from dataclasses import dataclass

from curator.adapters.tests_sandbox import RecordedEnvironments, RecordedTestRunner, runner_sha256
from curator.domain.contracts import Observation, short_id
from curator.domain.policy import Policy
from curator.services.ports import ProbeRun, Store
from curator.services.tests_tier import SuiteTools


@dataclass(frozen=True)
class SilentHarness:
    """A first tier that cannot run anything: every probe is `unharnessable` at every revision."""

    def observe(self, run: ProbeRun) -> tuple[Observation, ...]:
        return tuple(
            Observation(
                id=short_id("ob", probe.id, run.revision, "silent"),
                probe_id=probe.id,
                revision=run.revision,
                outcome="unharnessable",
                value=None,
                exception=None,
                detail="the first tier is switched off",
                lines=(),
                used={},
                harness_sha256="silent",
                image="silent",
                environment=None,
                repeats=2,
            )
            for probe in run.probes
        )


def replayed_suite(store: Store, policy: Policy) -> SuiteTools:
    image = policy.tests_sandbox.image
    return SuiteTools(
        runner=RecordedTestRunner(inner=None, store=store, run_id="replay", runner=runner_sha256(), image=image),
        environments=RecordedEnvironments(inner=None, store=store, run_id="replay", image=image),
    )
