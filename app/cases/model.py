from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal, Union

import yaml
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from app.source_policy import SourcePolicy


ClaimStatus = Literal["supported", "contradicted", "unresolved"]
RequirementRelation = Literal["meets", "differs", "no_bearing"]
Observation = dict[str, object]


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def tree_identity(files: dict[str, str]) -> str:
    """One identity for a reviewed tree, derived from every file's path and content."""
    manifest = {path: sha256_text(content) for path, content in sorted(files.items())}
    return sha256_text(json.dumps(manifest, sort_keys=True))


class VersionModel(BaseModel):
    """One version's observation exactly as a harness prints it, with no coercion and no extra fields."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)


class IncompleteVersion(VersionModel):
    status: Literal["incomplete"]
    reason: str


class ErroredVersion(VersionModel):
    status: Literal["error"]
    error: str


def version_schema(observed: object) -> TypeAdapter[object]:
    """Every shape one version may take: observed as the case defines it, cut off by its bound, or unable to run."""
    return TypeAdapter(Annotated[Union[observed, IncompleteVersion, ErroredVersion], Field(discriminator="status")])


@dataclass(frozen=True)
class Reading:
    """What one observed proposed version says about a case's claim, before generic failure handling."""

    status: ClaimStatus
    reason: str
    requirement: RequirementRelation


@dataclass(frozen=True)
class CaseLogic:
    """Everything that differs between cases once a run has produced an observation."""

    policy: SourcePolicy
    interpret: Callable[[str, Observation], Reading]
    compared_fields: tuple[str, ...]
    rows: Callable[[Observation], list[tuple[str, str]]]
    trace: Callable[[Observation], list[str]]
    regression_test: Callable[[str, dict[str, str]], str]
    versions: TypeAdapter[object]


@dataclass(frozen=True)
class CodeView:
    key: str
    label: str
    path: str
    language: str
    source: str
    in_tree: bool


@dataclass(frozen=True)
class CheckDefinition:
    key: str
    label: str
    exercises: str
    settles: bool


@dataclass(frozen=True)
class PredictionOption:
    """One answer to the case question. `expects` names the claim status a settling run would show if it held."""

    key: str
    label: str
    uncertain: bool
    expects: ClaimStatus | None


@dataclass(frozen=True)
class AuthoredCase:
    key: str
    title: str
    challenge: str
    repository: str
    provenance_label: str
    provenance_note: str
    purpose: str
    language: str
    reviewed_path: str
    function: str
    question: str
    claim: str
    assumption: str
    scope: str
    requirement: dict[str, str]
    comparison_label: str
    comparison_short: str
    predictions: tuple[PredictionOption, ...]
    checks: tuple[CheckDefinition, ...]
    views: tuple[CodeView, ...]
    limitations: tuple[str, ...]
    base_source: str
    proposed_source: str
    harness_source: str
    logic: CaseLogic

    @property
    def fixture_identity(self) -> str:
        return sha256_text(self.harness_source)

    def check(self, key: str) -> CheckDefinition:
        return next(check for check in self.checks if check.key == key)

    def has_check(self, key: str) -> bool:
        return any(check.key == key for check in self.checks)

    def prediction(self, key: str) -> PredictionOption:
        return next(option for option in self.predictions if option.key == key)

    def has_prediction(self, key: str) -> bool:
        return any(option.key == key for option in self.predictions)

    def tree(self, reviewed_source: str) -> dict[str, str]:
        files = {view.path: view.source for view in self.views if view.in_tree}
        return {self.reviewed_path: reviewed_source, **files}

    def snapshot_identity(self, reviewed_source: str) -> str:
        return tree_identity(self.tree(reviewed_source))

    @property
    def comparison_identity(self) -> str:
        return self.snapshot_identity(self.base_source)

    def regression_test(self, check: str) -> str:
        return self.logic.regression_test(check, self.requirement)


def load_authored_case(directory: Path, logic: CaseLogic) -> AuthoredCase:
    document = yaml.safe_load((directory / "case.yaml").read_text())
    predictions = tuple(
        PredictionOption(
            key=option["key"],
            label=option["label"],
            uncertain=option.get("uncertain", False),
            expects=option.get("expects"),
        )
        for option in document["predictions"]
    )
    if any(option.uncertain == (option.expects is not None) for option in predictions):
        raise RuntimeError(f"{document['key']} must say what each certain expectation expects, and only those.")
    if sum(option.uncertain for option in predictions) != 1:
        raise RuntimeError(f"{document['key']} must offer exactly one way to say it cannot tell yet.")
    checks = tuple(CheckDefinition(**check) for check in document["checks"])
    if not any(check.settles for check in checks) or all(check.settles for check in checks):
        raise RuntimeError(f"{document['key']} needs a check that can settle the claim and one that cannot.")
    views = tuple(
        CodeView(
            key=view["key"],
            label=view["label"],
            path=view["path"],
            language=view["language"],
            source=(directory / view["file"]).read_text(),
            in_tree=view.get("in_tree", False),
        )
        for view in document["views"]
    )
    return AuthoredCase(
        key=document["key"],
        title=document["title"],
        challenge=document["challenge"],
        repository=document["repository"],
        provenance_label=document["provenance_label"],
        provenance_note=document["provenance_note"],
        purpose=document["purpose"],
        language=document["language"],
        reviewed_path=document["reviewed_path"],
        function=document["function"],
        question=document["question"],
        claim=document["claim"],
        assumption=document["assumption"],
        scope=document["scope"],
        requirement=document["requirement"],
        comparison_label=document["comparison_label"],
        comparison_short=document["comparison_short"],
        predictions=predictions,
        checks=checks,
        views=views,
        limitations=tuple(document["limitations"]),
        base_source=(directory / "base.py").read_text(),
        proposed_source=(directory / "proposed.py").read_text(),
        harness_source=(directory / "probe.py").read_text(),
        logic=logic,
    )
