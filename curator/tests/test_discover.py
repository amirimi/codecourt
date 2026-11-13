from datetime import date

import pytest

from curator.adapters.github_rest import API, dated_query, search_url
from curator.adapters.store import FileStore, read_lines
from curator.domain.budget import Meter
from curator.domain.contracts import Seed
from curator.services.discover import DiscoveryStopped, discover
from tests.sources_support import FakeHttp, reply, rest_over


REPO = f"{API}/repos/psf/requests"
START = date(2017, 1, 1)
TODAY = date(2026, 11, 13)
CODE_AND_TESTS = [{"filename": "src/requests/sessions.py", "status": "modified", "additions": 4, "deletions": 1}, {"filename": "tests/test_requests.py", "status": "modified", "additions": 9, "deletions": 0}]
TWO_FILES_AND_TESTS = [*CODE_AND_TESTS, {"filename": "src/requests/utils.py", "status": "modified", "additions": 1, "deletions": 1}]
DOCS_ONLY = [{"filename": "docs/index.rst", "status": "modified", "additions": 1, "deletions": 1}]
CODE_ONLY = [{"filename": "src/requests/models.py", "status": "modified", "additions": 1, "deletions": 1}]


def pull_item(number, title, body, merged_at, labels=()):
    return {"number": number, "title": title, "body": body, "labels": [{"name": label} for label in labels], "user": {"login": "someone"}, "pull_request": {"merged_at": merged_at}}


def search(items):
    return reply(200, {"total_count": len(items), "incomplete_results": False, "items": items})


PULLS = [
    pull_item(1, "Fix typo in the docs", None, "2020-01-01T00:00:00Z"),
    pull_item(2, "Strip auth on a default port", "Closes #50.", "2020-02-01T00:00:00Z"),
    pull_item(3, "Fix a regression in redirect handling", "", "2020-03-01T00:00:00Z"),
    pull_item(4, "Add a session hook", "Closes #60.", "2020-04-01T00:00:00Z"),
    pull_item(5, "Refactor adapters", "This fixes a bug in pooling.", "2020-05-01T00:00:00Z"),
    pull_item(6, "Add a feature", "Nothing to see.", "2020-06-01T00:00:00Z"),
    pull_item(7, "Fix model encoding", None, "2020-07-01T00:00:00Z"),
    pull_item(8, "Handle a broken proxy header", None, "2020-08-01T00:00:00Z"),
]


def replies():
    return {
        REPO: [reply(200, {"full_name": "psf/requests"})],
        search_url(dated_query('repo:psf/requests is:issue label:"Bug","Regression"', "closed", START, TODAY)): [search([{"number": 50, "title": "x", "body": None, "labels": [], "user": None}])],
        search_url(dated_query("repo:psf/requests is:pr is:merged", "merged", START, TODAY)): [search(PULLS)],
        f"{REPO}/issues/60": [reply(200, {"number": 60, "node_id": "I_60", "title": "Session hooks are broken after a redirect", "body": None, "user": None, "created_at": "2020-03-01T00:00:00Z", "closed_at": None, "labels": [], "html_url": "https://github.com/psf/requests/issues/60"})],
        f"{REPO}/pulls/1/files?per_page=100": [reply(200, DOCS_ONLY)],
        f"{REPO}/pulls/2/files?per_page=100": [reply(200, CODE_AND_TESTS)],
        f"{REPO}/pulls/3/files?per_page=100": [reply(200, TWO_FILES_AND_TESTS)],
        f"{REPO}/pulls/4/files?per_page=100": [reply(200, CODE_AND_TESTS)],
        f"{REPO}/pulls/5/files?per_page=100": [reply(200, CODE_AND_TESTS)],
        f"{REPO}/pulls/7/files?per_page=100": [reply(200, CODE_ONLY)],
        f"{REPO}/pulls/8/files?per_page=100": [reply(200, CODE_AND_TESTS)],
    }


@pytest.fixture
def meter(policy):
    return Meter(limits=policy.budget, price=policy.price())


def run(tmp_path, meter, requests_profile, answers):
    store = FileStore(tmp_path)
    http = FakeHttp(store, answers)
    return discover(requests_profile, date(2010, 1, 1), meter, rest_over(http, store), store), http, store


def test_corrections_that_change_package_code_and_tests_become_seeds_in_priority_order(tmp_path, meter, requests_profile):
    seeds, _, _ = run(tmp_path, meter, requests_profile, replies())
    assert [seed.pull for seed in seeds] == [2, 3, 8, 5, 4]
    assert [seed.priority for seed in seeds] == [4.5, pytest.approx(3 + 1 / 3), 2.5, 1.5, 1.5]
    assert {seed.profile for seed in seeds} == {"psf-requests"}
    assert all(seed.state == "new" for seed in seeds)


def test_a_pull_request_with_no_correction_signal_costs_no_request(tmp_path, meter, requests_profile):
    _, http, _ = run(tmp_path, meter, requests_profile, replies())
    assert f"{REPO}/pulls/6/files?per_page=100" not in http.urls()


def test_seeds_are_appended_to_the_journal_once(tmp_path, meter, requests_profile, policy):
    seeds, _, store = run(tmp_path, meter, requests_profile, replies())
    run(tmp_path, Meter(limits=policy.budget, price=policy.price()), requests_profile, replies())
    journal = [Seed.model_validate_json(line) for line in read_lines(store.root / "seeds.jsonl")]
    assert sorted(seed.pull for seed in journal) == sorted(seed.pull for seed in seeds)


def test_the_meter_bounds_how_many_candidates_are_checked(tmp_path, requests_profile, policy):
    meter = Meter(limits=policy.budget.model_copy(update={"http_requests": 4}), price=policy.price())
    seeds, http, _ = run(tmp_path, meter, requests_profile, replies())
    assert [seed.pull for seed in seeds] == [2]
    assert len(http.sent) == 4


def test_a_search_github_refuses_stops_discovery_instead_of_finding_nothing(tmp_path, meter, requests_profile):
    answers = replies()
    answers[search_url(dated_query('repo:psf/requests is:issue label:"Bug","Regression"', "closed", START, TODAY))] = [reply(422, {"message": "Validation Failed"})]
    with pytest.raises(DiscoveryStopped):
        run(tmp_path, meter, requests_profile, answers)
