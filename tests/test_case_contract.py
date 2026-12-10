import ast
import sys
from pathlib import Path

import pytest

from app import case_contract, case_sources, practice, search_copy
from app.practice import PracticeError, prose


CONTRACT = Path(case_contract.__file__)


def imported_modules(source: str) -> set[str]:
    found = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            found |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            assert node.module is not None
            found.add(node.module.split(".")[0])
    return found


def test_the_contract_imports_only_the_standard_library_so_another_interpreter_can_load_it_by_path():
    assert imported_modules(CONTRACT.read_text()) <= sys.stdlib_module_names | {"__future__"}


def test_the_loader_and_the_quote_check_count_by_the_contract_s_rules():
    assert practice.sentence_count is case_contract.sentence_count
    assert case_sources.quote_sentences is case_contract.quote_sentences
    assert case_sources.plain is case_contract.plain


def test_the_loader_refuses_prose_past_the_contract_s_sentence_limit():
    three = "One sentence. Two sentences. Three sentences."
    assert case_contract.sentence_count(three) == case_contract.MAX_SENTENCES + 1
    with pytest.raises(PracticeError, match="runs past two sentences"):
        prose({"echo": three}, "echo", case_contract.MAX_ECHO, "case/carry")


def test_the_contract_names_files_the_checkout_holds(pytestconfig: pytest.Config):
    root = pytestconfig.rootpath
    assert (root / case_contract.EVIDENCE_HARNESS).is_file()
    assert (root / case_contract.REQUIREMENTS).is_file()
    for module in (case_contract.CHECK_MODULE, case_contract.CARDS_MODULE):
        assert (root / Path(*module.split("."))).with_suffix(".py").is_file()
    assert (root / case_contract.FIXTURES / "journeys.yaml").is_file()
    assert (root / case_contract.JOURNEY_STATS).is_file()
    assert (root / case_contract.SEARCH_COPY).is_file()
    assert (root / case_contract.FRONTEND / case_contract.CARDS_RENDERER).is_file()
    for test in case_contract.DELIVERY_TESTS:
        assert (root / test.partition("::")[0]).is_file()


def test_search_copy_is_read_from_the_contract_s_file_and_held_to_its_limits(pytestconfig: pytest.Config):
    assert search_copy.SOURCE == pytestconfig.rootpath / case_contract.SEARCH_COPY
    assert search_copy.MAX_TITLE == case_contract.MAX_SEARCH_TITLE
    assert search_copy.MAX_DESCRIPTION == case_contract.MAX_SEARCH_DESCRIPTION


def test_a_delivery_commits_the_search_copy_and_checks_it_first():
    assert case_contract.SEARCH_COPY in case_contract.DELIVERED_PATHS
    assert "tests/test_search_copy.py" in case_contract.DELIVERY_TESTS
