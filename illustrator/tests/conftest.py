import json
from pathlib import Path

import pytest

from illustrator.adapters.repository import Repository, repository_root
from illustrator.domain.plan import Plan


HERE = Path(__file__).parent


@pytest.fixture(scope="session")
def repository() -> Repository:
    return Repository(repository_root(HERE))


def recorded_plan(name: str) -> Plan:
    return Plan.model_validate(json.loads((HERE / "plans" / f"{name}.json").read_text()))


@pytest.fixture
def shared_plan() -> Plan:
    return recorded_plan("shared-ssl-context")
