"""Every upstream repository whose code a case copies has a row in the notices and its licence text beside them."""

import re
from pathlib import Path

import yaml

from app.practice import FIXTURES

ROOT = Path(__file__).parent.parent
NOTICES = ROOT / "THIRD_PARTY_NOTICES.md"
LICENSES = ROOT / "licenses"
WRITTEN_FOR_CODECOURT = "example/"
ROW = re.compile(r"^\| `(?P<repository>[^`]+)` \| (?P<spdx>[^|]+?) \|", re.MULTILINE)


def noticed_repositories() -> dict[str, str]:
    return {match["repository"]: match["spdx"] for match in ROW.finditer(NOTICES.read_text())}


def copied_repositories() -> frozenset[str]:
    repositories = (yaml.safe_load(path.read_text())["repository"] for path in (FIXTURES / "cases").glob("*/case.yaml"))
    return frozenset(repository for repository in repositories if not repository.startswith(WRITTEN_FOR_CODECOURT))


def licence_folder(repository: str) -> Path:
    return LICENSES / repository.replace("/", "-").lower()


def test_every_upstream_a_case_copies_has_a_notice_row():
    missing = sorted(copied_repositories() - noticed_repositories().keys())
    assert missing == []


def test_every_noticed_repository_ships_its_licence_text():
    without_text = sorted(repository for repository in noticed_repositories() if not (licence_folder(repository) / "LICENSE").is_file())
    assert without_text == []


def test_the_project_itself_is_licensed():
    assert (ROOT / "LICENSE").read_text().startswith("MIT License")
