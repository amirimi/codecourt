"""Where the recorded upstream blobs live, and which blobs the acceptance tests read."""

from __future__ import annotations

import yaml

from tests.conftest import CURATOR, GOLDEN

REPOSITORY_ROOT = CURATOR.parent
BLOBS_STORE = GOLDEN / "requests-fixture-blobs"
CASES = REPOSITORY_ROOT / "app" / "fixtures" / "cases"
REPOSITORY = "psf/requests"
REQUESTS_CASES = ("netrc-hostname-lookup", "redirect-auth-root-uri", "redirect-auth-default-ports", "shared-ssl-context")

BEFORE_4718 = "dd754d13de250a6af8a68a6a83a8b4419fd429c6"
HEAD_4718 = "857e9b7ac20c3accf4cc328f594aecb8b6a644a6"
BASE_4851 = "7c812e919b3cd3267c2159be96ad63fff3dd1260"
HEAD_4851 = "ea9436a5d6a5934a906e91202349aabf9af75d15"
TAG_2_20_0 = "bd840450c0d1e9db3bf62382c15d96378cc3a056"
TAG_2_20_1 = "6cfbe1aedd56f8c2f9ff8b968efe65b22669795b"
SESSIONS = "requests/sessions.py"
UTILS = "requests/utils.py"
COMPAT = "requests/compat.py"
HISTORY = "HISTORY.md"
TESTS = "tests/test_requests.py"

PAIR_BLOBS: tuple[tuple[str, str], ...] = (
    *((commit, SESSIONS) for commit in (BEFORE_4718, HEAD_4718, BASE_4851, HEAD_4851)),
    *((commit, UTILS) for commit in (BEFORE_4718, HEAD_4718, BASE_4851, HEAD_4851)),
    *((commit, COMPAT) for commit in (BEFORE_4718, HEAD_4718, BASE_4851, HEAD_4851)),
    (TAG_2_20_0, HISTORY),
    (TAG_2_20_1, HISTORY),
    (HEAD_4718, TESTS),
)


def case_record(case: str) -> dict:
    return yaml.safe_load((CASES / case / "case.yaml").read_text())


def case_blobs(case: str) -> tuple[tuple[str, str], ...]:
    """Each changed file of a hand-written case at the base and reviewed revisions its record names."""
    document = case_record(case)
    record = document["record"]
    return tuple(
        (commit, entry["path"]) for entry in document["files"] for commit in (record["base"], record["reviewed"])
    )
