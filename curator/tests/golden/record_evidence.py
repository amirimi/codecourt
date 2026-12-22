"""Records the git answers and sandbox batches the reference evidence needs into the golden store, appending only.
Run from `curator/` with a blobless clone of psf/requests and Docker:

    uv run python -m tests.golden.record_evidence /path/to/clones/requests /path/to/codecourt

Git answers come from the clone through RecordingGit, and every batch runs in the sandbox image built from this
CodeCourt checkout, twice, through RecordedSandbox. The offline suite replays both and never rewrites them."""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

from curator.adapters.git_objects import LiveGit, RecordingGit
from curator.adapters.codecourt_contract import open_checkout
from curator.adapters.package_data import policy_file, profile_file
from curator.adapters.sandbox import RecordedSandbox
from curator.adapters.store import FileStore
from curator.domain.families import REGISTRY
from curator.domain.policy import load_policy
from curator.domain.profile import load_profile
from tests.conftest import REFERENCE
from tests.evidence_support import built_image, docker_sandbox
from tests.reference import REPOSITORY, RUN_ID, harness, run_reference


def record(clone: Path, codecourt: Path) -> None:
    checkout = open_checkout(codecourt)
    policy = load_policy(policy_file(), REGISTRY)
    profile = load_profile(profile_file("psf-requests"))
    golden = FileStore(REFERENCE)
    git = RecordingGit(live=LiveGit(clone), store=golden, repository=REPOSITORY)
    sandbox = RecordedSandbox(inner=docker_sandbox(policy.sandbox, built_image(checkout.root)), store=golden, run_id=RUN_ID, harness=harness(checkout))
    with tempfile.TemporaryDirectory() as scratch:
        reference = run_reference(REFERENCE, Path(scratch), git, sandbox, profile, policy, checkout)
    print(f"episode: {type(reference.episode).__name__}")
    print(f"rebuild_auth attribution: {reference.rebuild_attribution.result} at {reference.rebuild_attribution.commit}")


if __name__ == "__main__":
    record(Path(sys.argv[1]), Path(sys.argv[2]))
