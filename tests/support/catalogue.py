"""The hand-written catalogue apart from what the curator delivered.

A curated case is a case folder that holds `evidence/bundle.json`, which only the curator writes. A curated journey is
one whose every case is curated. Tests that pin the hand-written catalogue compare against it with curated cases,
journeys and the topics only curated journeys carry left out, and check curated content by invariant instead. A test
that edits the catalogue works on a copy without the curated evidence bundles, which the app never reads and which the
app container's small `/tmp` cannot hold once per test."""

from __future__ import annotations

import shutil
from pathlib import Path

import yaml

from app.practice import FIXTURES


def curated_cases() -> frozenset[str]:
    return frozenset(path.parent.parent.name for path in (FIXTURES / "cases").glob("*/evidence/bundle.json"))


def journey_documents() -> list[dict]:
    order = yaml.safe_load((FIXTURES / "journeys.yaml").read_text())["journeys"]
    return [yaml.safe_load((FIXTURES / "journeys" / f"{key}.yaml").read_text()) for key in order]


def curated_journeys() -> tuple[str, ...]:
    """Curated journeys in the order `journeys.yaml` lists them."""
    curated = curated_cases()
    return tuple(document["key"] for document in journey_documents() if document["cases"] and set(document["cases"]) <= curated)


def curated_only_topics() -> frozenset[str]:
    """Topics that only curated journeys carry, which onboarding offers beside the hand-written ones."""
    curated = set(curated_journeys())
    documents = journey_documents()
    theirs = {topic for document in documents if document["key"] in curated for topic in document.get("topics", [])}
    hand = {topic for document in documents if document["key"] not in curated for topic in document.get("topics", [])}
    return frozenset(theirs - hand)


def hand_written(keys: list[str], left_out: frozenset[str]) -> list[str]:
    return [key for key in keys if key not in left_out]


def copy_catalogue(root: Path) -> Path:
    """The fixtures the app loads, copied under `root`, without any case's `evidence/bundle.json`."""
    for name in ("cases", "journeys"):
        shutil.copytree(FIXTURES / name, root / name, ignore=shutil.ignore_patterns("bundle.json"))
    for name in ("journeys.yaml", "topic_aliases.json", "topic_aliases_extra.yaml"):
        shutil.copy(FIXTURES / name, root / name)
    return root
