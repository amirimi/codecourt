from pathlib import Path

import pytest

from curator.adapters.store import FileStore
from curator.domain.families import REGISTRY
from curator.domain.policy import Policy, load_policy
from curator.domain.profile import Profile, load_profile


HERE = Path(__file__).parent
CURATOR = HERE.parent
GOLDEN = HERE / "golden"
REFERENCE = GOLDEN / "requests-4851"


@pytest.fixture(scope="session")
def policy() -> Policy:
    return load_policy(CURATOR / "policy.yaml", REGISTRY)


@pytest.fixture(scope="session")
def requests_profile() -> Profile:
    return load_profile(CURATOR / "profiles" / "psf-requests.yaml")


@pytest.fixture(scope="session")
def golden_store() -> FileStore:
    return FileStore(REFERENCE)
