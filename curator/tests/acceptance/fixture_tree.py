"""A scratch copy of a LiCode checkout's fixtures for the write tests, laid out as the checkout lays them out."""

from __future__ import annotations

import shutil
from pathlib import Path

from curator.adapters.licode_case import LicodeCase
from curator.adapters.licode_contract import Checkout
from curator.domain.profile import Profile
from curator.services.reference import without_cases

HAND_WRITTEN_PAIR = ("redirect-auth-root-uri", "redirect-auth-default-ports")


def scratch_tree(licode: Checkout, root: Path, removed: tuple[str, ...]) -> Path:
    """A copy of the fixtures at the contract's fixture path under `root`, with the named cases removed from their
    folders and tracks, and the harness at its contract path so a case's `evidence/check.py` finds it by walking up."""
    tree = root / licode.contract.fixtures
    shutil.copytree(licode.fixtures(), tree)
    without_cases(tree, removed)
    harness = root / licode.contract.evidence_harness
    harness.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(licode.harness(), harness)
    return tree


def adapter(licode: Checkout, profile: Profile, python: Path) -> LicodeCase:
    return LicodeCase(profile=profile, checkout=licode, python=python)
