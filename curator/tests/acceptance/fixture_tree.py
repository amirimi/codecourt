"""A scratch copy of a CodeCourt checkout's fixtures for the write tests, laid out as the checkout lays them out."""

from __future__ import annotations

import shutil
from pathlib import Path

from curator.adapters.codecourt_case import CodeCourtCase
from curator.adapters.codecourt_contract import Checkout
from curator.domain.profile import Profile
from curator.services.reference import without_cases

HAND_WRITTEN_PAIR = ("redirect-auth-root-uri", "redirect-auth-default-ports")


def scratch_tree(codecourt: Checkout, root: Path, removed: tuple[str, ...]) -> Path:
    """A copy of the fixtures at the contract's fixture path under `root`, with the named cases removed from their
    folders and tracks, and the harness at its contract path so a case's `evidence/check.py` finds it by walking up."""
    tree = root / codecourt.contract.fixtures
    shutil.copytree(codecourt.fixtures(), tree)
    without_cases(tree, removed)
    harness = root / codecourt.contract.evidence_harness
    harness.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(codecourt.harness(), harness)
    return tree


def adapter(codecourt: Checkout, profile: Profile, python: Path) -> CodeCourtCase:
    return CodeCourtCase(profile=profile, checkout=codecourt, python=python)
