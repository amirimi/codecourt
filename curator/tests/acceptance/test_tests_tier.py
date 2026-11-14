"""The second tier's done-when for the reference episode, offline: with the first tier switched off, the fix's own
test fails at its base and passes at its head, and the walk names the same introducing pull request as the harness.
The runs replay from `tests/golden/requests-4851-tests`, recorded by `tests/golden/record_tests_tier.py`."""

import shutil

import pytest

from curator.adapters.git_objects import ReplayGit
from curator.adapters.http import ReplayHttp
from curator.adapters.store import FileStore
from curator.domain.contracts import Episode
from tests.conftest import GOLDEN
from tests.golden.record_tests_tier import TARGET, assembled
from tests.tests_tier_support import replayed_suite


FIX_BASE = "7c812e919b3cd3267c2159be96ad63fff3dd1260"
FIX_HEAD = "ea9436a5d6a5934a906e91202349aabf9af75d15"
NEW_TEST = "tests/test_requests.py::TestRequests::test_should_strip_auth_default_port"


@pytest.fixture(scope="module")
def episode(tmp_path_factory, policy, requests_profile) -> Episode:
    store = FileStore(tmp_path_factory.mktemp("tests-tier") / "store")
    shutil.copytree(GOLDEN / TARGET, store.root)
    return assembled(store, ReplayHttp(store), ReplayGit(store, requests_profile.repository), replayed_suite(store, policy), policy, requests_profile, "replay")


def test_every_probe_is_a_test_of_the_fix_laid_over_each_revision(episode):
    assert {probe.tier for probe in episode.probes} == {"tests"}
    assert all(probe.overlay is not None and probe.overlay.revision == FIX_HEAD for probe in episode.probes)
    assert NEW_TEST in {probe.target for probe in episode.probes}


def test_the_new_test_fails_at_the_base_and_passes_at_the_head_in_two_runs(episode):
    probe = next(probe for probe in episode.probes if probe.target == NEW_TEST)
    found = {item.revision: item for item in episode.observations if item.probe_id == probe.id}
    assert (found[FIX_BASE].outcome, found[FIX_BASE].exception, found[FIX_BASE].repeats) == ("failed", "AssertionError", 2)
    assert (found[FIX_HEAD].outcome, found[FIX_HEAD].repeats) == ("passed", 2)
    assert found[FIX_BASE].environment is not None
    assert "requests/sessions.py" in found[FIX_BASE].used


def test_the_walk_names_the_same_introducing_pull_request_as_the_harness(episode):
    attribution = episode.attribution
    assert attribution is not None
    assert (attribution.result, attribution.commit[:8], attribution.pull) == ("regressed", "857e9b7a", 4718)
