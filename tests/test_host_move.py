import json
from pathlib import Path

import httpx
import pytest

from app.addresses import CasePage, Moved, address_of, indexable_pages
from app.link_preview import all_cards
from app.practice import journey_moves
from deploy.host_move import (
    ORIGIN,
    SENSITIVE_PARAMETERS,
    aliases,
    edge_configuration,
    manifest,
    misdirected,
    moves,
    redirect_items,
    unreachable,
)


PUBLIC = Path(__file__).parent.parent / "frontend" / "public"
OLD = "licode.agentfolio.cloud"
FIRST = next(page for page in indexable_pages().values() if isinstance(page, CasePage))


def test_every_page_the_old_site_served_keeps_its_address_or_joined_another_journey():
    assert OLD in manifest().retired_hosts
    assert len(manifest().pages) == len(set(manifest().pages)) > 50
    for path in manifest().pages:
        retired = path.removeprefix("/journeys/")
        if path.startswith("/journeys/") and retired in journey_moves():
            assert moves()[path] == f"/journeys/{journey_moves()[retired]}"
        else:
            assert moves()[path] == path
        assert moves()[path] in indexable_pages()


def test_every_old_preview_image_goes_to_the_image_its_page_shows_now():
    current = {f"/og/{card.image_name}" for card in all_cards()}
    for name in manifest().card_images.values():
        destination = moves()[f"/og/{name}"]
        assert destination in current and name not in destination
        assert (PUBLIC / destination.removeprefix("/")).is_file()


def test_a_destination_never_moves_again():
    for destination in set(moves().values()):
        assert not isinstance(address_of(destination), Moved)
        if not destination.startswith("/og/"):
            assert moves()[destination] == destination


@pytest.mark.parametrize(
    "path, expected",
    [
        ("/", "/"),
        ("/archive", "/journeys"),
        ("/index.html", "/"),
        ("/journeys/", "/journeys"),
        (f"/items/{FIRST.case.key}/reveal", FIRST.path),
        (f"/tracks/{FIRST.journey.key}", f"/journeys/{FIRST.journey.key}"),
        ("/history", "/history"),
        ("/robots.txt", "/robots.txt"),
        ("/llms.txt", "/llms.txt"),
    ],
)
def test_an_old_address_goes_straight_to_its_final_one(path, expected):
    assert moves()[path] == expected


@pytest.mark.parametrize("path", ["/nowhere", "/cases/no-such-case", "/api/health", "/api/auth/callback", "/insights/s.js", "/assets/index.js"])
def test_an_address_with_no_successor_is_left_to_a_404(path):
    assert path not in moves()


def test_the_list_names_only_the_public_origin_and_keeps_a_query_once():
    items = [item["redirect"] for item in redirect_items()]
    sources = [item["source_url"] for item in items]
    assert len(sources) == len(set(sources))
    for item in items:
        assert item["target_url"].startswith(f"{ORIGIN}/") and "?" not in item["target_url"]
        assert item["preserve_query_string"] is True and item["status_code"] == 301
        assert not item["include_subdomains"] and not item["subpath_matching"]
    assert f"{OLD}/archive" in sources
    assert "http://codecourt.org/archive" in sources
    assert not any(source.startswith("https://codecourt.org") for source in sources)


def test_the_plain_http_rule_leaves_every_moving_address_to_the_list():
    rule = edge_configuration()["single_redirect"]["expression"]
    for path in aliases():
        named = f'"{path}"' in rule
        assert named or path.startswith(("/items/", "/tracks/")) or path.endswith("/")


def test_writes_sign_in_and_credentials_are_refused_before_the_list():
    expression = edge_configuration()["custom_rule"]["expression"]
    assert 'not http.request.method in {"GET" "HEAD"}' in expression
    assert 'starts_with(http.request.uri.path, "/api/")' in expression
    assert all(f'contains "{name}="' in expression for name in SENSITIVE_PARAMETERS)


def test_the_retired_hosts_have_no_route_to_the_app():
    assert {entry["hostname"]: entry["service"] for entry in edge_configuration()["tunnel"]} == {
        host: "http_status:404" for host in manifest().retired_hosts
    }
    json.dumps(edge_configuration())


def edge(method: str, url: str) -> httpx.Response:
    """The configuration's behaviour, applied to one request."""
    asked = httpx.URL(url)
    if asked.host == "codecourt.org":
        return httpx.Response(200)
    query = asked.query.decode()
    if method not in ("GET", "HEAD") or asked.path.startswith("/api/") or any(f"{name}=" in query for name in SENSITIVE_PARAMETERS):
        return httpx.Response(403)
    listed = {item["redirect"]["source_url"]: item["redirect"]["target_url"] for item in redirect_items()}
    target = listed.get(f"{asked.host}{asked.path}")
    if target is None:
        return httpx.Response(404)
    return httpx.Response(301, headers={"location": f"{target}?{query}" if query else target})


def test_the_check_passes_the_configured_edge_and_catches_a_wrong_one():
    assert misdirected(edge, OLD) == []
    assert unreachable(edge) == []

    def everything_home(method: str, url: str) -> httpx.Response:
        return httpx.Response(301, headers={"location": f"{ORIGIN}/"})

    wrong = misdirected(everything_home, OLD)
    assert any("/archive" in line for line in wrong)
    assert any("POST" in line for line in wrong)
    assert unreachable(everything_home)
