from pathlib import Path

import pytest

from curator.adapters.codecourt_case import case_limits
from curator.adapters.codecourt_contract import Checkout, open_checkout
from curator.adapters.codecourt_environment import CodeCourtEnvironment
from curator.adapters.package_data import policy_file, profile_file
from curator.adapters.store import FileStore
from curator.domain.contracts import SlotLimits
from curator.domain.families import REGISTRY
from curator.domain.policy import Policy, load_policy
from curator.domain.profile import Profile, load_profile
from tests.pinned import pinned_checkout


HERE = Path(__file__).parent
CURATOR = HERE.parent
PACKAGE = CURATOR / "curator"
GOLDEN = HERE / "golden"
REFERENCE = GOLDEN / "requests-4851"


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addini("codecourt", "The CodeCourt checkout the suite renders and checks cases against, relative to the rootdir.")
    parser.addoption("--codecourt", type=Path, default=None, help="The CodeCourt checkout, in place of the ini value.")


@pytest.fixture(scope="session")
def codecourt_main(pytestconfig: pytest.Config) -> Checkout:
    given = pytestconfig.getoption("codecourt")
    if given is None:
        given = pytestconfig.rootpath / str(pytestconfig.getini("codecourt"))
    return open_checkout(given)


@pytest.fixture(scope="session")
def codecourt(codecourt_main: Checkout, tmp_path_factory: pytest.TempPathFactory) -> Checkout:
    return pinned_checkout(codecourt_main, tmp_path_factory.mktemp("codecourt") / "checkout")


@pytest.fixture(scope="session")
def codecourt_python(codecourt: Checkout, tmp_path_factory: pytest.TempPathFactory) -> Path:
    return CodeCourtEnvironment(tmp_path_factory.getbasetemp() / "codecourt-environment").python(codecourt)


@pytest.fixture(scope="session")
def limits(codecourt: Checkout) -> SlotLimits:
    return case_limits(codecourt.contract)


@pytest.fixture(scope="session")
def policy() -> Policy:
    return load_policy(policy_file(), REGISTRY)


@pytest.fixture(scope="session")
def requests_profile() -> Profile:
    return load_profile(profile_file("psf-requests"))


@pytest.fixture(scope="session")
def golden_store() -> FileStore:
    return FileStore(REFERENCE)
