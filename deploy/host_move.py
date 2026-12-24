"""The move of every retired host to the public origin: where each old address goes, and the edge rules that send it.

The app never sees a request for a retired host. Cloudflare answers known addresses from a redirect list, blocks what
must not cross hosts, and has no route to the app for the rest. This module derives that list from the address registry
and from `host-move.yaml`, the record of what the old site served, so no destination is written by hand or taken from
a request.

    python -m deploy.host_move export   print the edge configuration as JSON
    python -m deploy.host_move check    request every old address through the live edge and report the wrong ones

Both need nothing but this checkout and its requirements. `check` sends public GET requests.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import yaml

from app.addresses import FIXED_MOVES, PRIVATE_PATHS, CasePage, JourneyPage, indexable_pages, move_of
from app.link_preview import preview_of
from app.practice import journey_moves


ORIGIN = "https://codecourt.org"
MANIFEST = Path(__file__).parent / "host-move.yaml"
RESOURCES = ("/robots.txt", "/sitemap.xml", "/llms.txt", "/favicon.ico", "/favicon.svg", "/apple-touch-icon.png")
SENSITIVE_PARAMETERS = ("code", "state", "token", "secret", "password", "credential", "session", "nonce")
LIST_NAME = "codecourt_host_move"
MOVED = 301
SECONDS = 20
CHECK_QUERY = "utm_source=x"
USER_AGENT = "codecourt-release-check/1"


class HostMoveError(RuntimeError):
    pass


@dataclass(frozen=True)
class Manifest:
    retired_hosts: tuple[str, ...]
    pages: tuple[str, ...]
    card_images: dict[str, str]


@cache
def manifest() -> Manifest:
    document = yaml.safe_load(MANIFEST.read_text())
    return Manifest(
        retired_hosts=tuple(document["retired_hosts"]),
        pages=tuple(document["pages"]),
        card_images=dict(document["card_images"]),
    )


def with_slash(path: str) -> tuple[str, ...]:
    if path == "/":
        return (path,)
    return (path, f"{path}/")


def page_moves() -> Iterator[tuple[str, str]]:
    """Every spelling of every address the site ever gave a page, with the page's one address."""
    for destination in (*indexable_pages(), *sorted(PRIVATE_PATHS)):
        yield from ((spelling, destination) for spelling in with_slash(destination))
    for retired, destination in FIXED_MOVES.items():
        yield from ((spelling, destination) for spelling in with_slash(retired))
    for page in indexable_pages().values():
        if isinstance(page, CasePage):
            former = f"/items/{page.case.key}"
            for retired in (former, f"{former}/reveal", f"{former}/carry"):
                yield from ((spelling, page.path) for spelling in with_slash(retired))
        if isinstance(page, JourneyPage):
            yield from ((spelling, page.path) for spelling in with_slash(f"/tracks/{page.journey.key}"))
    for retired, current in journey_moves().items():
        for former in (f"/journeys/{retired}", f"/tracks/{retired}"):
            yield from ((spelling, f"/journeys/{current}") for spelling in with_slash(former))


def image_moves(old: Manifest) -> Iterator[tuple[str, str]]:
    """Each old preview image goes to the image its page shows now."""
    for path, name in old.card_images.items():
        page = indexable_pages().get(move_of(path) or path)
        if page is None:
            raise HostMoveError(f"The image of {path} has no page to follow.")
        yield f"/og/{name}", f"/og/{preview_of(page).card.image_name}"


@cache
def moves() -> dict[str, str]:
    """Old path to final path, for a request on any retired host."""
    old = manifest()
    found = dict(page_moves())
    found.update((path, path) for path in RESOURCES)
    found.update(image_moves(old))
    lost = sorted(set(old.pages) - set(found))
    if lost:
        raise HostMoveError(f"{lost[0]} was public before the move and has no destination.")
    return found


def aliases() -> dict[str, str]:
    """The addresses that also move on the public host, where a plain HTTP request should still arrive in one hop."""
    return {source: destination for source, destination in page_moves() if source != destination}


def redirect_item(source: str, destination: str) -> dict[str, object]:
    return {
        "redirect": {
            "source_url": source,
            "target_url": f"{ORIGIN}{destination}",
            "status_code": MOVED,
            "preserve_query_string": True,
            "include_subdomains": False,
            "subpath_matching": False,
        }
    }


def redirect_items() -> list[dict[str, object]]:
    """The list's entries. A source without a scheme matches both HTTP and HTTPS."""
    public_host = urlsplit(ORIGIN).netloc
    retired = [redirect_item(f"{host}{path}", to) for host in manifest().retired_hosts for path, to in moves().items()]
    return [*retired, *(redirect_item(f"http://{public_host}{path}", to) for path, to in aliases().items())]


def quoted_set(values: Iterator[str] | tuple[str, ...]) -> str:
    return "{" + " ".join(f'"{value}"' for value in values) + "}"


def refusal_expression() -> str:
    """What a retired host refuses outright: a write, an API or sign-in address, and any query that may hold a credential.
    The parameter test is a substring test, so it also refuses a longer name that ends the same way."""
    hosts = quoted_set(manifest().retired_hosts)
    carried = " or ".join(f'lower(http.request.uri.query) contains "{name}="' for name in SENSITIVE_PARAMETERS)
    return (
        f'(http.host in {hosts}) and (not http.request.method in {{"GET" "HEAD"}} '
        f'or starts_with(http.request.uri.path, "/api/") or {carried})'
    )


def upgrade_expression() -> str:
    """A plain HTTP request for an address that does not move. The list handles the ones that do."""
    fixed = quoted_set((*FIXED_MOVES, *(f"/journeys/{retired}" for retired in journey_moves())))
    return (
        f'(http.host eq "{urlsplit(ORIGIN).netloc}") and not ssl and http.request.method in {{"GET" "HEAD"}} '
        f"and not http.request.uri.path in {fixed} "
        'and not starts_with(http.request.uri.path, "/items/") and not starts_with(http.request.uri.path, "/tracks/") '
        'and (http.request.uri.path eq "/" or not ends_with(http.request.uri.path, "/"))'
    )


def edge_configuration() -> dict[str, object]:
    """Everything the operator applies, in the order Cloudflare runs it."""
    return {
        "single_redirect": {
            "phase": "http_request_dynamic_redirect",
            "zone": urlsplit(ORIGIN).netloc,
            "expression": upgrade_expression(),
            "action": "redirect",
            "action_parameters": {
                "from_value": {
                    "status_code": MOVED,
                    "preserve_query_string": True,
                    "target_url": {"expression": f'concat("{ORIGIN}", http.request.uri.path)'},
                }
            },
        },
        "custom_rule": {
            "phase": "http_request_firewall_custom",
            "zones": "the zone of each retired host",
            "expression": refusal_expression(),
            "action": "block",
        },
        "bulk_redirect": {
            "phase": "http_request_redirect",
            "expression": f"http.request.full_uri in ${LIST_NAME}",
            "action": "redirect",
            "action_parameters": {"from_list": {"name": LIST_NAME, "key": "http.request.full_uri"}},
        },
        "tunnel": [{"hostname": host, "service": "http_status:404"} for host in manifest().retired_hosts],
        "list": {"name": LIST_NAME, "kind": "redirect", "items": redirect_items()},
    }


Fetch = Callable[[str, str], httpx.Response]


def misdirected(fetch: Fetch, host: str) -> list[str]:
    """What a retired host answers wrongly. Each address must move once, keep its query once, and land on a page."""
    wrong: list[str] = []
    for scheme in ("http", "https"):
        for path, destination in moves().items():
            source = f"{scheme}://{host}{path}?{CHECK_QUERY}"
            response = fetch("GET", source)
            location = response.headers.get("location")
            if response.status_code not in (301, 308) or location != f"{ORIGIN}{destination}?{CHECK_QUERY}":
                wrong.append(f"{source} answered {response.status_code} to {location}")
    for method, path in (("POST", "/api/auth/logout"), ("GET", "/api/health"), ("GET", "/api/auth/callback?code=x&state=y"), ("GET", "/?token=x"), ("GET", "/no-such-page")):
        response = fetch(method, f"https://{host}{path}")
        if response.status_code < 400:
            wrong.append(f"{method} {path} on {host} answered {response.status_code} and should be refused")
    return wrong


def unreachable(fetch: Fetch) -> list[str]:
    """Destinations that do not answer 200 themselves. A redirect here would be a second hop or a loop."""
    statuses = {destination: fetch("GET", f"{ORIGIN}{destination}").status_code for destination in sorted(set(moves().values()))}
    return [f"{ORIGIN}{destination} answered {status}" for destination, status in statuses.items() if status != 200]


def check(hosts: list[str]) -> int:
    with httpx.Client(timeout=SECONDS, follow_redirects=False, headers={"User-Agent": USER_AGENT}) as client:
        wrong = [*unreachable(client.request), *(line for host in hosts for line in misdirected(client.request, host))]
    for line in wrong:
        print(line, file=sys.stderr)
    if wrong:
        return 1
    print(f"{len(moves())} old addresses move once to {len(set(moves().values()))} live ones on {', '.join(hosts)}.")
    return 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Move the retired hosts to the public origin.")
    parser.add_argument("command", choices=("export", "check"))
    parser.add_argument("--host", action="append", help="A retired host to check. Every one by default.")
    arguments = parser.parse_args(argv)
    if arguments.command == "export":
        print(json.dumps(edge_configuration(), indent=2))
        return 0
    return check(arguments.host or list(manifest().retired_hosts))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
