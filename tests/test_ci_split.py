"""CI is split by subproduct: a change only under `curator/` runs the curator's suite and neither CodeCourt's job nor its
deploy, a change to the case contract runs both, and the production image leaves the curator out."""

import re
from pathlib import Path

import pytest
import yaml


WORKFLOWS = Path(".github") / "workflows"
EVENTS = ("pull_request", "push")


def pattern(glob: str) -> re.Pattern[str]:
    """GitHub's path filter glob: `**` crosses folders, `*` stays within one."""
    translated = re.escape(glob).replace(r"\*\*", ".*").replace(r"\*", "[^/]*")
    return re.compile(f"{translated}$")


def triggers(root: Path, name: str) -> dict:
    document = yaml.safe_load((root / WORKFLOWS / name).read_text())
    found = document.get("on", document.get(True))
    assert isinstance(found, dict), f"{name} names its events as a mapping"
    return found


def runs(event: dict, changed: tuple[str, ...]) -> bool:
    if "paths" in event:
        return any(pattern(glob).match(path) for glob in event["paths"] for path in changed)
    ignored = event.get("paths-ignore", [])
    return any(not any(pattern(glob).match(path) for glob in ignored) for path in changed)


@pytest.fixture
def root(pytestconfig: pytest.Config) -> Path:
    return pytestconfig.rootpath


@pytest.mark.parametrize("event", EVENTS)
def test_a_change_only_under_curator_runs_the_curator_suite_and_not_codecourt_s_job_or_deploy(root, event):
    changed = ("curator/curator/cli.py", "curator/tests/test_policy.py")
    assert not runs(triggers(root, "ci-cd.yml")[event], changed)
    assert runs(triggers(root, "curator.yml")[event], changed)


@pytest.mark.parametrize("event", EVENTS)
def test_a_change_to_the_case_contract_runs_both(root, event):
    changed = ("curator/curator/adapters/codecourt_contract.py", "app/case_contract.py")
    assert runs(triggers(root, "ci-cd.yml")[event], changed)
    assert runs(triggers(root, "curator.yml")[event], changed)


def test_a_delivery_runs_codecourt_s_job_because_its_cases_ship_in_the_app(root):
    changed = ("app/fixtures/cases/requests-4718-strip/case.yaml", "docs/journey-stats.sql")
    assert runs(triggers(root, "ci-cd.yml")["pull_request"], changed)


def test_the_production_image_leaves_the_curator_out(root):
    ignored = {line.strip().rstrip("/") for line in (root / ".dockerignore").read_text().splitlines()}
    assert "curator" in ignored
