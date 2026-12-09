from pathlib import Path

import pytest

from curator.adapters.licode_case import case_limits
from curator.adapters.licode_contract import Checkout, open_checkout
from curator.adapters.licode_environment import LicodeEnvironment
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
    parser.addini("licode", "The LiCode checkout the suite renders and checks cases against, relative to the rootdir.")
    parser.addoption("--licode", type=Path, default=None, help="The LiCode checkout, in place of the ini value.")


@pytest.fixture(scope="session")
def licode_main(pytestconfig: pytest.Config) -> Checkout:
    given = pytestconfig.getoption("licode")
    if given is None:
        given = pytestconfig.rootpath / str(pytestconfig.getini("licode"))
    return open_checkout(given)


@pytest.fixture(scope="session")
def licode(licode_main: Checkout, tmp_path_factory: pytest.TempPathFactory) -> Checkout:
    return pinned_checkout(licode_main, tmp_path_factory.mktemp("licode") / "checkout")


@pytest.fixture(scope="session")
def licode_python(licode: Checkout, tmp_path_factory: pytest.TempPathFactory) -> Path:
    return LicodeEnvironment(tmp_path_factory.getbasetemp() / "licode-environment").python(licode)


@pytest.fixture(scope="session")
def limits(licode: Checkout) -> SlotLimits:
    return case_limits(licode.contract)


@pytest.fixture(scope="session")
def policy() -> Policy:
    return load_policy(policy_file(), REGISTRY)


@pytest.fixture(scope="session")
def requests_profile() -> Profile:
    return load_profile(profile_file("psf-requests"))


@pytest.fixture(scope="session")
def golden_store() -> FileStore:
    return FileStore(REFERENCE)
