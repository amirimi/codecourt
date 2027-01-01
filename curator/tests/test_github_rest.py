from datetime import date, datetime, timedelta

import httpx
import pytest

from curator.adapters.github_rest import API, COMMIT_CAP, FILE_CAP, GitHubRest, dated_query, search_url
from curator.adapters.http import TRANSPORT_ATTEMPTS, TRANSPORT_PAUSE_SECONDS, LiveHttp, ReplayHttp, conditional_key
from curator.adapters.store import FileStore
from curator.domain.budget import BudgetExhausted, Meter, no_time
from curator.services.fetch import GitHubPullTexts, SourceDeferred
from tests.sources_support import NOW, FakeHttp, Reply, reply, rest_over


FILES = f"{API}/repos/psf/requests/pulls/1/files"
COMMITS = f"{API}/repos/psf/requests/pulls/1/commits"


@pytest.fixture
def meter(policy):
    return Meter(limits=policy.budget, price=policy.price(), stopwatch=no_time)


def page_of(start, count):
    return [{"n": number} for number in range(start, start + count)]


def test_a_collection_is_paged_to_its_end_following_each_next_link_as_given(tmp_path, meter):
    store = FileStore(tmp_path)
    second = f"{FILES}?per_page=100&page=2&cursor=Y3Vyc29y"
    third = f"{API}/repositories/1362490/pulls/1/files?per_page=100&page=3"
    http = FakeHttp(store, {
        f"{FILES}?per_page=100": [reply(200, page_of(0, 100), {"Link": f'<{second}>; rel="next", <{third}>; rel="last"'})],
        second: [reply(200, page_of(100, 100), {"Link": f'<{third}>; rel="next"'})],
        third: [reply(200, page_of(200, 7))],
    })
    found = rest_over(http, store).collection(FILES, FILE_CAP, meter)
    assert found.status == "ok"
    assert found.complete
    assert [item.value["n"] for item in found.items] == list(range(207))
    assert http.urls() == [f"{FILES}?per_page=100", second, third]
    assert meter.requests == 3


def test_a_commit_list_stops_at_250_and_is_marked_partial(tmp_path, meter):
    store = FileStore(tmp_path)
    pages = {f"{COMMITS}?per_page=100&page={number}": [reply(200, page_of(number * 100, 100), {"Link": f'<{COMMITS}?per_page=100&page={number + 1}>; rel="next"'})] for number in (2, 3)}
    pages[f"{COMMITS}?per_page=100"] = [reply(200, page_of(0, 100), {"Link": f'<{COMMITS}?per_page=100&page=2>; rel="next"'})]
    http = FakeHttp(store, pages)
    found = rest_over(http, store).collection(COMMITS, COMMIT_CAP, meter)
    assert found.status == "ok"
    assert not found.complete
    assert len(found.items) == COMMIT_CAP
    assert len(http.sent) == 3


def test_a_stored_etag_is_revalidated_and_a_304_reuses_the_stored_body(tmp_path, meter):
    store = FileStore(tmp_path)
    url = f"{API}/repos/psf/requests/pulls/1"
    http = FakeHttp(store, {url: [reply(200, {"number": 1}, {"ETag": '"abc"'}), reply(304, None, {"ETag": '"abc"'})]})
    rest = rest_over(http, store)
    first = rest.get(url, meter)
    second = rest.get(url, meter)
    assert "If-None-Match" not in http.sent[0][1]
    assert http.sent[1][1]["If-None-Match"] == '"abc"'
    assert second.item.value == {"number": 1}
    assert second.item.object_sha256 == first.item.object_sha256
    assert store.response("GET", url, None).status == 200
    assert store.response("GET", url, conditional_key('"abc"')).status == 304


def test_live_http_records_a_304_without_losing_the_200_it_revalidated(tmp_path):
    store = FileStore(tmp_path)
    url = "https://api.github.com/repos/psf/requests/pulls/1"

    def answer(request: httpx.Request) -> httpx.Response:
        if request.headers.get("if-none-match") == '"abc"':
            return httpx.Response(304, headers={"etag": '"abc"'})
        return httpx.Response(200, json={"number": 1}, headers={"etag": '"abc"'})

    with httpx.Client(transport=httpx.MockTransport(answer)) as client:
        live = LiveHttp(store=store, client=client, clock=lambda: NOW, pause=lambda seconds: None)
        live.get(url, {})
        revalidated = live.get(url, {"If-None-Match": '"abc"'})
    assert revalidated.status == 304
    assert store.response("GET", url, None).status == 200
    assert FileStore(tmp_path).response("GET", url, None).status == 200
    assert FileStore(tmp_path).response("GET", url, conditional_key('"abc"')).status == 304


def test_a_403_at_the_rate_limit_stores_the_reset_and_sends_nothing_until_then(tmp_path, meter):
    store = FileStore(tmp_path)
    url = f"{API}/repos/psf/requests/pulls/1"
    reset = int((NOW + timedelta(minutes=20)).timestamp())
    http = FakeHttp(store, {url: [reply(403, {"message": "API rate limit exceeded"}, {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": str(reset)})]})
    rest = rest_over(http, store)
    first = rest.get(url, meter)
    assert first.status == "retry_at"
    assert first.retry_at == NOW + timedelta(minutes=20)
    assert rest.not_before["core"] == first.retry_at
    again = rest.get(url, meter)
    assert again.status == "retry_at"
    assert len(http.sent) == 1
    assert store.response("GET", url, None) is None


def test_a_429_with_retry_after_stores_its_time(tmp_path, meter):
    store = FileStore(tmp_path)
    url = f"{API}/repos/psf/requests/issues/2"
    http = FakeHttp(store, {url: [reply(429, {"message": "slow down"}, {"Retry-After": "90"})]})
    found = rest_over(http, store).get(url, meter)
    assert found.status == "retry_at"
    assert found.retry_at == NOW + timedelta(seconds=90)


def test_a_wait_within_the_limit_is_waited_out_and_the_request_retried(tmp_path, meter):
    store = FileStore(tmp_path)
    url = f"{API}/repos/psf/requests/issues/2"
    http = FakeHttp(store, {url: [reply(429, {}, {"Retry-After": "5"}), reply(200, {"number": 2})]})
    waited = []
    rest = rest_over(http, store, max_wait=timedelta(seconds=10))
    rest.wait = waited.append
    found = rest.get(url, meter)
    assert found.status == "ok"
    assert waited == [NOW + timedelta(seconds=5)]
    assert meter.requests == 2


def test_a_403_without_a_rate_limit_is_forbidden(tmp_path, meter):
    store = FileStore(tmp_path)
    url = f"{API}/repos/psf/requests/issues/3"
    http = FakeHttp(store, {url: [reply(403, {"message": "Repository access blocked"})]})
    assert rest_over(http, store).get(url, meter).status == "forbidden"


def test_a_search_reaching_1000_is_split_by_date(tmp_path, meter):
    store = FileStore(tmp_path)
    base = "repo:psf/requests is:pr is:merged"
    whole = dated_query(base, "merged", date(2020, 1, 1), date(2020, 1, 4))
    early = dated_query(base, "merged", date(2020, 1, 1), date(2020, 1, 2))
    late = dated_query(base, "merged", date(2020, 1, 3), date(2020, 1, 4))
    http = FakeHttp(store, {
        search_url(whole): [reply(200, {"total_count": 1000, "incomplete_results": False, "items": [{"number": 0}]})],
        search_url(early): [reply(200, {"total_count": 2, "incomplete_results": False, "items": [{"number": 1}, {"number": 2}]})],
        search_url(late): [reply(200, {"total_count": 1, "incomplete_results": False, "items": [{"number": 3}]})],
    })
    found = rest_over(http, store).search_dated(base, "merged", date(2020, 1, 1), date(2020, 1, 4), meter)
    assert found.complete
    assert [item.value["number"] for item in found.items] == [1, 2, 3]


def test_a_search_reporting_incomplete_results_on_a_single_day_is_partial(tmp_path, meter):
    store = FileStore(tmp_path)
    base = "repo:psf/requests is:pr is:merged"
    day = dated_query(base, "merged", date(2020, 1, 1), date(2020, 1, 1))
    http = FakeHttp(store, {search_url(day): [reply(200, {"total_count": 3, "incomplete_results": True, "items": [{"number": 1}]})]})
    found = rest_over(http, store).search_dated(base, "merged", date(2020, 1, 1), date(2020, 1, 1), meter)
    assert not found.complete
    assert [item.value["number"] for item in found.items] == [1]


def test_a_meter_that_refuses_pauses_the_request(tmp_path, policy):
    store = FileStore(tmp_path)
    url = f"{API}/repos/psf/requests/pulls/1"
    meter = Meter(limits=policy.budget.model_copy(update={"http_requests": 0}), price=policy.price(), stopwatch=no_time)
    http = FakeHttp(store, {url: [reply(200, {"number": 1})]})
    with pytest.raises(BudgetExhausted):
        rest_over(http, store).get(url, meter)


def test_a_renamed_repository_is_followed_through_github_redirect_within_the_api(tmp_path, meter):
    store = FileStore(tmp_path)
    old = f"{API}/repos/encode/starlette"
    moved = f"{API}/repositories/138597372"
    http = FakeHttp(store, {old: [reply(301, {"message": "Moved Permanently"}, {"Location": moved})], moved: [reply(200, {"full_name": "Kludex/starlette"})]})
    found = rest_over(http, store).get(old, meter)
    assert found.item.value == {"full_name": "Kludex/starlette"}
    assert http.urls() == [old, moved]


def test_a_redirect_off_the_api_host_is_not_followed(tmp_path, meter):
    store = FileStore(tmp_path)
    url = f"{API}/repos/psf/requests"
    http = FakeHttp(store, {url: [reply(302, {}, {"Location": "https://example.com/"})]})
    assert rest_over(http, store).get(url, meter).status == "unsupported"
    assert len(http.sent) == 1


def test_a_dropped_connection_is_sent_again_after_a_pause(tmp_path):
    url = f"{API}/repos/psf/requests/pulls/1"
    attempts: list[str] = []
    pauses: list[float] = []

    def answer(request: httpx.Request) -> httpx.Response:
        attempts.append(str(request.url))
        if len(attempts) == 1:
            raise httpx.ReadTimeout("the read operation timed out", request=request)
        return httpx.Response(200, json={"number": 1})

    with httpx.Client(transport=httpx.MockTransport(answer)) as client:
        found = LiveHttp(store=FileStore(tmp_path), client=client, clock=lambda: NOW, pause=pauses.append).get(url, {})
    assert found.status == 200
    assert (len(attempts), pauses) == (2, [TRANSPORT_PAUSE_SECONDS])


def test_a_connection_that_keeps_dropping_stops_after_its_last_attempt(tmp_path):
    url = f"{API}/repos/psf/requests/pulls/1"
    pauses: list[float] = []

    def answer(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("the connection was reset", request=request)

    with httpx.Client(transport=httpx.MockTransport(answer)) as client:
        live = LiveHttp(store=FileStore(tmp_path), client=client, clock=lambda: NOW, pause=pauses.append)
        with pytest.raises(httpx.ConnectError):
            live.get(url, {})
    assert len(pauses) == TRANSPORT_ATTEMPTS - 1


LISTED = f"{API}/repos/grpc/grpc-go/pulls/comments?sort=created&direction=asc&since=2020-01-01T00:00:00Z"


def large_list(size: int, last: Reply) -> dict[str, list[Reply]]:
    following = f"{LISTED}&per_page={size}&page=2"
    return {f"{LISTED}&per_page={size}": [reply(200, [], {"Link": f'<{following}>; rel="next"'})], following: [last] * 3}


def texts(http, store, meter) -> GitHubPullTexts:
    return GitHubPullTexts(rest=rest_over(http, store), repository="grpc/grpc-go", meter=meter)


def test_a_list_github_cannot_serve_is_read_again_in_smaller_pages_and_replays_without_waiting(tmp_path, meter):
    store = FileStore(tmp_path)
    live = FakeHttp(store, {**large_list(100, reply(502, {})), **large_list(50, reply(200, []))})
    waits: list[datetime] = []
    patient = GitHubRest(http=live, store=store, token="token", clock=lambda: NOW, wait=waits.append, max_wait=timedelta(minutes=5))
    assert GitHubPullTexts(rest=patient, repository="grpc/grpc-go", meter=meter).line_comments(date(2020, 1, 1)) == ()
    assert waits == [NOW + timedelta(minutes=1)] * 3
    assert live.urls()[-1] == f"{LISTED}&per_page=50&page=2"

    def never(until: datetime) -> None:
        pytest.fail(f"a replay waited until {until}")

    later = GitHubRest(http=ReplayHttp(store), store=store, token="replay", clock=lambda: NOW + timedelta(days=1), wait=never, max_wait=timedelta(minutes=5))
    assert GitHubPullTexts(rest=later, repository="grpc/grpc-go", meter=meter).line_comments(date(2020, 1, 1)) == ()


def test_a_list_github_asks_to_wait_for_is_not_read_in_smaller_pages(tmp_path, meter):
    store = FileStore(tmp_path)
    http = FakeHttp(store, large_list(100, reply(429, {})))
    with pytest.raises(SourceDeferred):
        texts(http, store, meter).line_comments(date(2020, 1, 1))
    assert not any("per_page=50" in url for url in http.urls())
