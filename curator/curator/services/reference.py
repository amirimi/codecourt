"""The reference build: `should_strip_auth` in psf/requests, whose table gives pull request 4718 a consequence in pull
request 4851. It is built into a copy of LiCode's fixtures without the two hand-written redirect cases, which would
otherwise drop it under K1. `curator record reference` records it live, and the offline suite replays it."""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path

import yaml


@dataclass(frozen=True)
class ReferenceBuild:
    profile: str
    function: str
    removed: tuple[str, ...]
    track: str


REFERENCE = ReferenceBuild(
    profile="psf-requests",
    function="src/requests/sessions.py::SessionRedirectMixin.should_strip_auth",
    removed=("redirect-auth-root-uri", "redirect-auth-default-ports"),
    track="requests-credentials",
)


def reference_tree(fixtures: Path, tree: Path) -> Path:
    """A fresh copy of `fixtures` at `tree`, without the reference's removed cases in its folders or its track."""
    if tree.exists():
        shutil.rmtree(tree)
    shutil.copytree(fixtures, tree)
    for key in REFERENCE.removed:
        shutil.rmtree(tree / "cases" / key)
    track = tree / "journeys" / f"{REFERENCE.track}.yaml"
    document = yaml.safe_load(track.read_text())
    document["cases"] = [key for key in document["cases"] if key not in REFERENCE.removed]
    track.write_text(yaml.safe_dump(document, sort_keys=False, allow_unicode=True, width=120))
    return tree
