import json
from pathlib import Path

import httpx
import pytest

from app.addresses import CasePage, indexable_pages
from app.crawl_files import robots, sitemap
from app.link_preview import preview_tags
from app.search_pages import indexable_head, search_page
from deploy.index_notify import (
    ATTEMPTS,
    ENDPOINT,
    KEY,
    ORIGIN,
    NotifyError,
    compare,
    fingerprint,
    notify,
    read_state,
    release_pages,
)


RELEASE = "a" * 40
STALE = "0" * 64
CASE = next(page for page in indexable_pages().values() if isinstance(page, CasePage))
PUBLIC = Path(__file__).parent.parent / "frontend" / "public"


class Edge:
    """The live site and IndexNow, answered from memory. Every request is kept."""

    def __init__(self, release: str = RELEASE, answers: tuple[int, ...] = (200,)) -> None:
        self.release = release
        self.answers = list(answers)
        self.sent: list[dict] = []
        self.asked: list[str] = []
        self.waits: list[float] = []
        self.replaced: dict[str, httpx.Response] = {}

    def request(self, method: str, url: str, json: dict | None = None) -> httpx.Response:
        if url == ENDPOINT:
            assert method == "POST" and json is not None
            self.sent.append(json)
            status = self.answers[0]
            if len(self.answers) > 1:
                self.answers.pop(0)
            return httpx.Response(status)
        assert method == "GET"
        path = url.removeprefix(ORIGIN)
        self.asked.append(path)
        return self.replaced.get(path) or self.page(path)

    def page(self, path: str) -> httpx.Response:
        if path == "/api/health":
            return httpx.Response(200, json={"status": "ok", "release": self.release})
        if path == "/robots.txt":
            return httpx.Response(200, text=robots(ORIGIN))
        if path == "/sitemap.xml":
            return httpx.Response(200, text=sitemap(ORIGIN))
        if path == f"/{KEY}.txt":
            return httpx.Response(200, text=KEY)
        page = indexable_pages().get(path)
        if page is None:
            return httpx.Response(404)
        found = search_page(path)
        head = f"{indexable_head(page, ORIGIN)}{preview_tags(page, ORIGIN)}"
        shell = '<script type="module" src="/assets/index-8f3a.js"></script><meta name="codecourt-release" content="x">'
        return httpx.Response(200, text=f'<html><head>{shell}{head}</head><body><div id="root"></div>{found.visible}{found.gated}</body></html>')

    @property
    def urls(self) -> list[str]:
        return [url for body in self.sent for url in body["urlList"]]


def run(state: Path, edge: Edge, release: str = RELEASE) -> None:
    notify(state, release, edge.request, edge.waits.append)


def kept(state: Path, changes: dict[str, str | None]) -> Path:
    """A manifest of this release with some pages stale, added or, when None, missing."""
    pages = {**release_pages(), **changes}
    state.write_text(json.dumps({"origin": ORIGIN, "release": "b" * 40, "pages": {path: value for path, value in pages.items() if value}}))
    return state


@pytest.fixture
def state(tmp_path) -> Path:
    return tmp_path / "manifest.json"


def test_the_first_run_records_a_baseline_and_sends_nothing(state, capsys):
    edge = Edge()
    run(state, edge)
    assert edge.sent == []
    assert read_state(state) == release_pages()
    assert "baseline" in capsys.readouterr().out


@pytest.mark.parametrize("text", ["not json", "[]", '{"origin": "https://elsewhere.test", "pages": {"/": "0"}}', '{"origin": "https://codecourt.org", "pages": {"/api/me": "%s"}}' % STALE])
def test_a_manifest_it_did_not_write_is_a_lost_one(state, text):
    state.write_text(text)
    edge = Edge()
    run(state, edge)
    assert edge.sent == []


def test_an_edited_an_added_and_a_removed_page_are_sent_once(state):
    kept(state, {CASE.path: STALE, "/about": None, "/cases/withdrawn": STALE})
    edge = Edge()
    run(state, edge)
    assert sorted(edge.urls) == sorted(f"{ORIGIN}{path}" for path in (CASE.path, "/about", "/cases/withdrawn"))
    body, = edge.sent
    assert (body["host"], body["key"], body["keyLocation"]) == ("codecourt.org", KEY, f"{ORIGIN}/{KEY}.txt")
    again = Edge()
    run(state, again)
    assert again.sent == []


def test_a_moved_page_is_sent_only_once_its_move_answers(state):
    kept(state, {"/archive": STALE})
    edge = Edge()
    with pytest.raises(NotifyError, match="/archive"):
        run(state, edge)
    assert edge.sent == []
    edge.replaced["/archive"] = httpx.Response(301, headers={"location": "/journeys"})
    run(state, edge)
    assert edge.urls == [f"{ORIGIN}/archive"]


def test_a_removed_page_that_still_answers_stops_the_run(state):
    kept(state, {"/cases/withdrawn": STALE})
    edge = Edge()
    edge.replaced["/cases/withdrawn"] = httpx.Response(200, text="still here")
    with pytest.raises(NotifyError, match="withdrawn"):
        run(state, edge)
    assert edge.sent == []


def test_an_unchanged_release_sends_nothing(state):
    kept(state, {})
    edge = Edge(release="c" * 40)
    run(state, edge, release="c" * 40)
    assert edge.sent == []
    assert json.loads(state.read_text())["release"] == "c" * 40


def test_a_site_serving_another_release_stops_the_run(state):
    kept(state, {CASE.path: STALE})
    edge = Edge(release="d" * 40)
    with pytest.raises(NotifyError, match="release"):
        run(state, edge)
    assert edge.sent == [] and read_state(state)[CASE.path] == STALE


CHALLENGE = "<html><body>Checking your browser</body></html>"


def test_a_page_the_edge_serves_differently_is_withheld_and_the_others_are_sent(state):
    kept(state, {CASE.path: STALE, "/about": STALE})
    edge = Edge()
    edge.replaced[CASE.path] = httpx.Response(200, text=CHALLENGE)
    with pytest.raises(NotifyError, match=f"{CASE.path} is not live"):
        run(state, edge)
    assert edge.urls == [f"{ORIGIN}/about"]
    assert read_state(state) == {**release_pages(), CASE.path: STALE}
    recovered = Edge()
    run(state, recovered)
    assert recovered.urls == [f"{ORIGIN}{CASE.path}"]


def test_an_unchanged_page_the_edge_serves_differently_is_reported(state):
    kept(state, {})
    edge = Edge()
    edge.replaced["/contact"] = httpx.Response(200, text=CHALLENGE)
    with pytest.raises(NotifyError, match="/contact is not live"):
        run(state, edge)
    assert edge.sent == [] and read_state(state) == release_pages()


def test_a_baseline_leaves_out_a_page_the_edge_serves_differently(state):
    edge = Edge()
    edge.replaced["/contact"] = httpx.Response(200, text=CHALLENGE)
    with pytest.raises(NotifyError, match="/contact"):
        run(state, edge)
    assert edge.sent == [] and set(release_pages()) - set(read_state(state)) == {"/contact"}


@pytest.mark.parametrize("path", ["/robots.txt", "/sitemap.xml", f"/{KEY}.txt"])
def test_a_wrong_public_file_stops_the_run(state, path):
    kept(state, {CASE.path: STALE})
    edge = Edge()
    edge.replaced[path] = httpx.Response(200, text='<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"/>')
    with pytest.raises(NotifyError):
        run(state, edge)
    assert edge.sent == []


def test_a_busy_endpoint_is_tried_again_with_longer_waits(state):
    kept(state, {CASE.path: STALE})
    edge = Edge(answers=(429, 503, 202))
    run(state, edge)
    assert len(edge.sent) == 3
    assert edge.waits == [5.0, 10.0]
    assert read_state(state) == release_pages()


def test_an_unsent_change_waits_for_the_next_run(state):
    kept(state, {CASE.path: STALE})
    failing = Edge(answers=(500,))
    with pytest.raises(NotifyError, match="unavailable"):
        run(state, failing)
    assert len(failing.sent) == ATTEMPTS
    assert read_state(state)[CASE.path] == STALE
    recovered = Edge()
    run(state, recovered)
    assert recovered.urls == [f"{ORIGIN}{CASE.path}"]


def test_a_refused_submission_is_not_retried(state):
    kept(state, {CASE.path: STALE})
    edge = Edge(answers=(403,))
    with pytest.raises(NotifyError, match="403"):
        run(state, edge)
    assert len(edge.sent) == 1 and edge.waits == []


def test_a_rollback_sends_the_pages_it_changed_back():
    newer = {**release_pages(), CASE.path: STALE}
    assert compare(release_pages(), newer).present == (CASE.path,)
    assert compare(newer, release_pages()).present == (CASE.path,)


def test_only_public_addresses_are_ever_compared():
    assert set(release_pages()) == set(indexable_pages())
    assert all("?" not in path and "#" not in path and not path.startswith("/api") for path in release_pages())


def test_a_fingerprint_follows_the_words_and_ignores_the_build():
    first = '<head><title>T</title><script src="/assets/a.js"></script></head><header>Nav</header><main><p class="x">One  two</p></main>'
    rebuilt = '<head><title>T</title><script src="/assets/b.js"></script></head><header>New nav</header><main><p>One two</p></main>'
    assert fingerprint(first) == fingerprint(rebuilt)
    assert fingerprint(first) != fingerprint(first.replace("two", "three"))


def test_the_key_file_is_published_with_the_site():
    assert (PUBLIC / f"{KEY}.txt").read_text() == KEY
