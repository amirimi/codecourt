"""Probe P4's measure on the reference fix, offline: the fix's own tests give probes the harness reaches, four of them
discriminating."""

import shutil

from curator.adapters.git_objects import ReplayGit
from curator.adapters.http import ReplayHttp
from curator.adapters.sandbox import RecordedSandbox, harness_sha256
from curator.adapters.store import FileStore
from curator.cli import HARNESS
from curator.services.feasibility import REACHED, reach, summary_lines
from tests.conftest import GOLDEN
from tests.reference import SEED
from tests.sources_support import sources_over


def test_the_reference_fix_is_reached_with_four_discriminating_probes(tmp_path, policy, requests_profile):
    store = FileStore(tmp_path / "store")
    shutil.copytree(GOLDEN / "reference-build", store.root)
    git = ReplayGit(store, requests_profile.repository)
    sources = sources_over(ReplayHttp(store), store, git, policy, requests_profile)
    sandbox = RecordedSandbox(inner=None, store=store, run_id="test", harness=harness_sha256(HARNESS))
    found = reach(SEED, sources, git, sandbox, None, requests_profile, policy)
    assert (found.outcome, found.probes, found.discriminating) == (REACHED, 12, 4)
    assert summary_lines([found])[0] == "fixes 1, reached 1, with a discriminating probe 1"
