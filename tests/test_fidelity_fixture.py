import json

from app.cases import find_case
from app.execution import validate_document
from app.runtime import pinned_environment
from tests.fidelity import FIXTURE_PATH, entries


def test_the_fidelity_fixture_is_what_native_cpython_observes_now():
    assert json.loads(FIXTURE_PATH.read_text()) == entries(), "Regenerate it with python -m tests.fidelity."


def test_every_native_observation_in_the_fixture_fits_its_cases_schema():
    environment = pinned_environment()
    for entry in json.loads(FIXTURE_PATH.read_text()):
        case = find_case(entry["case"])
        assert case is not None
        if entry["native"]["kind"] != "completed":
            continue
        document = {"check": entry["check"], "environment": environment.reported(), "versions": entry["native"]["versions"]}
        validate_document(case, entry["check"], document, environment)
