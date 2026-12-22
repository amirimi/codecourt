"""The reference build: `should_strip_auth` in psf/requests, whose table gives pull request 4718 a consequence in pull
request 4851. It is built into a copy of CodeCourt's fixtures without the two hand-written redirect cases, which would
otherwise drop it under K1. `curator record reference` records it live, and the offline suite replays it."""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path

import yaml

from curator.services.write import case_folder, shown_lines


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


def without_cases(tree: Path, removed: tuple[str, ...]) -> None:
    """Remove cases from a fixture tree's folders and tracks. A track that loses a case keeps only the `service`
    entries its remaining cases still show, so the loader accepts it."""
    for key in removed:
        shutil.rmtree(tree / "cases" / key)
    for path in sorted((tree / "journeys").glob("*.yaml")):
        document = yaml.safe_load(path.read_text())
        kept = [key for key in document["cases"] if key not in removed]
        if kept == document["cases"]:
            continue
        shown = {line for key in kept for line in shown_lines(case_folder(tree, key))}
        document["cases"] = kept
        document["service"] = [part for part in document["service"] if part["signature"] in shown]
        path.write_text(yaml.safe_dump(document, sort_keys=False, allow_unicode=True, width=120))


def reference_tree(fixtures: Path, tree: Path) -> Path:
    """A fresh copy of `fixtures` at `tree`, without the reference's removed cases in its folders or its track."""
    if tree.exists():
        shutil.rmtree(tree)
    shutil.copytree(fixtures, tree)
    without_cases(tree, REFERENCE.removed)
    return tree
