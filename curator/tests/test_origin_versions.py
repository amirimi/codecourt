"""A test row's origin is its test file at the change whose tests the table laid over a revision, so the episode holds
that blob and an observation claim citing the test's lines resolves (S1, S2)."""

from dataclasses import dataclass

from datetime import UTC, datetime

from curator.adapters.store import FileStore
from curator.domain.contracts import ProbeOverlay
from curator.domain.proposal import ChangedTest
from curator.services.build import Pipeline, origin_versions
from curator.services.tests_tier import probe_for_test
from tests.reference_episode import reference

MOMENT = datetime(2026, 11, 20, tzinfo=UTC)

TEST_FILE = b"def test_strip():\n    assert strip('a') == 'a'\n"


@dataclass
class RepositoryFiles:
    def blob(self, commit: str, path: str) -> bytes | None:
        if (commit, path) == ("c2", "tests/test_mod.py"):
            return TEST_FILE
        return None


def test_each_test_row_s_origin_blob_joins_the_episode_once(tmp_path, policy, requests_profile):
    overlay = ProbeOverlay(revision="c2", paths=("tests/test_mod.py",))
    probe = probe_for_test(ChangedTest(node="tests/test_mod.py::test_strip", start=1, end=2, added=True), requests_profile.repository, "c2", TEST_FILE, overlay)
    episode = reference().episode
    episode = episode.model_copy(update={"probes": (*episode.probes, probe)})
    pipeline = Pipeline(store=FileStore(tmp_path), sources=None, git=RepositoryFiles(), sandbox=None, suite=None, model=None, adapter=None, registry=None, policy=policy, profile=requests_profile, catalogue=tuple, closed=frozenset(), clock=lambda: MOMENT)
    held = origin_versions(pipeline, episode)
    assert probe.origin_ref is not None
    added = [version for version in held.versions if version.id == probe.origin_ref.version_id]
    assert len(added) == 1 and added[0].native_id == "tests/test_mod.py@c2"
    assert origin_versions(pipeline, held).versions == held.versions
