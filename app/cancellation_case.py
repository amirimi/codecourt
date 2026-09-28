from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Literal, assert_never

import yaml


CASE_DIR = Path(__file__).parent / "fixtures" / "cancellation"
CASE_KEY = "inference-request-cancellation"

CheckKey = Literal["normal", "cancel"]
Expectation = Literal["cancelled", "keeps_running", "unsure"]
VersionKey = Literal["proposed", "comparison"]

CHECK_KEYS: tuple[CheckKey, ...] = ("normal", "cancel")
EXPECTATIONS: tuple[Expectation, ...] = ("cancelled", "keeps_running", "unsure")
CALLER_PATH = "service/handler.py"


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def tree_identity(files: dict[str, str]) -> str:
    """One identity for a reviewed tree, derived from every file's path and content."""
    manifest = {path: sha256_text(content) for path, content in sorted(files.items())}
    return sha256_text(json.dumps(manifest, sort_keys=True))


@dataclass(frozen=True)
class CodeView:
    key: str
    label: str
    path: str
    language: str
    source: str


@dataclass(frozen=True)
class CheckDefinition:
    key: CheckKey
    label: str
    exercises: str


@dataclass(frozen=True)
class CancellationCase:
    key: str
    title: str
    repository: str
    provenance_label: str
    provenance_note: str
    purpose: str
    language: str
    motif_key: str
    reviewed_path: str
    function: str
    question: str
    claim: str
    ownership: str
    requirement: dict[str, str]
    comparison_label: str
    predictions: dict[Expectation, str]
    checks: tuple[CheckDefinition, ...]
    views: tuple[CodeView, ...]
    limitations: tuple[str, ...]
    base_source: str
    proposed_source: str
    caller_source: str
    harness_source: str

    @property
    def fixture_identity(self) -> str:
        return sha256_text(self.harness_source)

    def check(self, key: CheckKey) -> CheckDefinition:
        return next(check for check in self.checks if check.key == key)

    def tree(self, reviewed_source: str) -> dict[str, str]:
        return {self.reviewed_path: reviewed_source, CALLER_PATH: self.caller_source}

    def snapshot_identity(self, reviewed_source: str) -> str:
        return tree_identity(self.tree(reviewed_source))

    @property
    def comparison_identity(self) -> str:
        return self.snapshot_identity(self.base_source)

    def regression_test(self, check: CheckKey) -> str:
        match check:
            case "normal":
                return '''def test_request_returns_the_worker_answer():
    """Normal completion: the request returns what its worker produced."""
    result = asyncio.run(observe_version(SOURCES["proposed"], "normal"))
    assert result["status"] == "observed"
    assert result["value"] == "answer"
'''
            case "cancel":
                return f'''def test_cancelled_request_cancels_its_owned_worker():
    """{self.requirement["id"]}: {self.requirement["text"]}"""
    result = asyncio.run(observe_version(SOURCES["proposed"], "cancel"))
    assert result["status"] == "observed"
    assert result["request"] == "cancelled"
    assert result["worker_at_request_end"] == "cancelled"
'''
            case _:
                assert_never(check)


def read_fixture(name: str) -> str:
    return (CASE_DIR / name).read_text()


@cache
def load_case() -> CancellationCase:
    document = yaml.safe_load(read_fixture("case.yaml"))
    checks = tuple(CheckDefinition(**check) for check in document["checks"])
    if tuple(check.key for check in checks) != CHECK_KEYS:
        raise RuntimeError("The cancellation case must define exactly the normal and cancel checks.")
    predictions = {prediction["key"]: prediction["label"] for prediction in document["predictions"]}
    if tuple(predictions) != EXPECTATIONS:
        raise RuntimeError("The cancellation case must define exactly the three expectations.")
    views = tuple(
        CodeView(
            key=view["key"],
            label=view["label"],
            path=view["path"],
            language=view["language"],
            source=read_fixture(view["file"]),
        )
        for view in document["views"]
    )
    return CancellationCase(
        key=document["key"],
        title=document["title"],
        repository=document["repository"],
        provenance_label=document["provenance_label"],
        provenance_note=document["provenance_note"],
        purpose=document["purpose"],
        language=document["language"],
        motif_key=document["motif_key"],
        reviewed_path=document["reviewed_path"],
        function=document["function"],
        question=document["question"],
        claim=document["claim"],
        ownership=document["ownership"],
        requirement=document["requirement"],
        comparison_label=document["comparison_label"],
        predictions=predictions,
        checks=checks,
        views=views,
        limitations=tuple(document["limitations"]),
        base_source=read_fixture("base.py"),
        proposed_source=read_fixture("proposed.py"),
        caller_source=read_fixture("handler.py"),
        harness_source=read_fixture("probe.py"),
    )
