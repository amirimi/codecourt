"""Live checks of the source readers against GitHub. Deselected by default; `uv run pytest -m live` runs them with the
GitHub CLI signed in. They write to temporary stores and never to the golden files."""

import json
import subprocess
import time
from datetime import UTC, date, datetime, timedelta

import httpx
import pytest

from curator.adapters.github_graphql import GitHubGraphql
from curator.adapters.github_rest import GitHubRest
from curator.adapters.http import LiveHttp, utc_now
from curator.adapters.store import FileStore
from curator.domain.budget import Meter
from curator.services.discover import discover
from tests.conftest import GOLDEN


pytestmark = pytest.mark.live


def token() -> str:
    return subprocess.run(["gh", "auth", "token"], capture_output=True, text=True, check=True).stdout.strip()


def sleep_until(until: datetime) -> None:
    time.sleep(max(0.0, (until - datetime.now(UTC)).total_seconds()) + 1)


@pytest.fixture
def live_rest(tmp_path):
    store = FileStore(tmp_path)
    with httpx.Client(follow_redirects=False) as client:
        http = LiveHttp(store=store, client=client, clock=utc_now)
        yield GitHubRest(http=http, store=store, token=token(), clock=utc_now, wait=sleep_until, max_wait=timedelta(seconds=90)), store


def test_the_live_edit_state_of_issue_4850_matches_the_feasibility_capture(live_rest, policy):
    rest, _ = live_rest
    meter = Meter(limits=policy.budget, price=policy.price())
    states = GitHubGraphql(rest).edit_states(("MDU6SXNzdWUzNzQ4NjE4ODI=",), meter)
    state = states.states["MDU6SXNzdWUzNzQ4NjE4ODI="]
    captured = json.loads((GOLDEN / "feasibility" / "p1-user-content-edits.json").read_text())["data"]["repository"]["b"]
    assert state.last_edited_at == datetime(2018, 10, 29, 5, 18, 37, tzinfo=UTC)
    assert [edit.text for edit in state.edits] == [node["diff"] for node in captured["userContentEdits"]["nodes"]]


def test_live_discovery_finds_the_reference_fix_among_the_requests_seeds(live_rest, policy, requests_profile):
    rest, store = live_rest
    meter = Meter(limits=policy.budget.model_copy(update={"http_requests": 600}), price=policy.price())
    seeds = discover(requests_profile, date(2017, 1, 1), meter, rest, store)
    assert 4851 in {seed.pull for seed in seeds}
    assert len(seeds) >= 30
