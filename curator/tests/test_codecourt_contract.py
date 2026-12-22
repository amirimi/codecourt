"""The boundary with CodeCourt: the curator reads a checkout only through its case contract, refuses a format it does not
support before any work, and counts and compares prose by the contract's own rules."""

from pathlib import Path

import pytest

from curator.adapters.codecourt_contract import SUPPORTED_FORMATS, ContractRefused, open_checkout
from curator.cli import main
from tests.conftest import PACKAGE

CONTAINER_SCRIPTS = {Path("sandbox") / "run_probes.py", Path("sandbox") / "tier2" / "run_tests.py"}


def checkout_with_format(root: Path, version: int) -> Path:
    (root / "app").mkdir(parents=True)
    (root / "app" / "case_contract.py").write_text(f"CASE_FORMAT = {version}\n")
    return root


def test_the_suite_s_checkout_publishes_a_supported_format(codecourt):
    assert codecourt.contract.format in SUPPORTED_FORMATS
    assert codecourt.harness().is_file()


def test_prose_is_counted_by_the_contract_s_rule(limits):
    assert limits.prose_sentences("One. Two.") == 2
    assert limits.prose_sentences("It calls `urlparse(url). Port` here.") == 1
    assert limits.prose_sentences("Version 2.20.1 shipped. it continued.") == 1
    assert limits.quote_sentences("It ends (e.g. here) and again. Then more.") == 3


def test_a_checkout_at_an_unsupported_format_is_refused_with_both_versions_named(tmp_path):
    with pytest.raises(ContractRefused, match=r"publishes case format 99, and this curator supports case format 1"):
        open_checkout(checkout_with_format(tmp_path, 99))


def test_a_directory_without_the_contract_is_refused(tmp_path):
    with pytest.raises(ContractRefused, match="holds no app/case_contract.py"):
        open_checkout(tmp_path)


def test_the_build_command_refuses_the_checkout_before_it_touches_the_store(tmp_path, capsys):
    codecourt = checkout_with_format(tmp_path / "codecourt", 99)
    store = tmp_path / "store"
    code = main(["--store", str(store), "build", "psf-requests", "a.py::f", "--tree", str(tmp_path / "tree"), "--codecourt", str(codecourt)])
    assert code == 2
    assert "case format 99" in capsys.readouterr().err
    assert not store.exists()


def test_no_curator_module_finds_a_path_from_its_own_location():
    for path in sorted(PACKAGE.rglob("*.py")):
        if path.relative_to(PACKAGE) in CONTAINER_SCRIPTS:
            continue
        for number, line in enumerate(path.read_text().splitlines(), start=1):
            if "__file__" in line or "REPOSITORY_ROOT" in line:
                pytest.fail(f"{path.relative_to(PACKAGE)}:{number} locates a path from its own file")
