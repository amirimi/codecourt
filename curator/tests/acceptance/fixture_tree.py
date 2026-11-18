"""A scratch copy of LiCode's fixtures for the write tests, and LiCode's own interpreter to check it with."""

from __future__ import annotations

import shutil
from pathlib import Path

import yaml

from curator.adapters.licode_case import LicodeCase
from curator.domain.profile import Profile
from tests.golden.blobs import REPOSITORY_ROOT

HAND_WRITTEN_PAIR = ("redirect-auth-root-uri", "redirect-auth-default-ports")
FIXTURES = REPOSITORY_ROOT / "app" / "fixtures"
HARNESS = REPOSITORY_ROOT / "app" / "evidence_harness.py"
VENV_PYTHON = Path(".venv") / "bin" / "python"


def app_python() -> Path | None:
    """LiCode's interpreter: the nearest `.venv/bin/python` at or above the repository root."""
    for folder in (REPOSITORY_ROOT, *REPOSITORY_ROOT.parents):
        candidate = folder / VENV_PYTHON
        if candidate.is_file():
            return candidate
    return None


def scratch_tree(root: Path, removed: tuple[str, ...]) -> Path:
    """A copy of the fixtures at `<root>/app/fixtures`, with the named cases removed from their folders and tracks, and
    the harness beside it so a case's `evidence/check.py` finds it by walking up."""
    tree = root / "app" / "fixtures"
    shutil.copytree(FIXTURES, tree)
    for key in removed:
        shutil.rmtree(tree / "cases" / key)
    for path in (tree / "journeys").glob("*.yaml"):
        document = yaml.safe_load(path.read_text())
        kept = [key for key in document["cases"] if key not in removed]
        if kept != document["cases"]:
            document["cases"] = kept
            path.write_text(yaml.safe_dump(document, sort_keys=False, allow_unicode=True, width=120))
    if HARNESS.is_file():
        shutil.copy(HARNESS, root / "app" / "evidence_harness.py")
    return tree


def adapter(profile: Profile, python: Path) -> LicodeCase:
    return LicodeCase(profile=profile, repository_root=REPOSITORY_ROOT, python=python)
