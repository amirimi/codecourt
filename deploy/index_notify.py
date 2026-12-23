"""Tell IndexNow which public pages a release changed, and nothing else.

After the public health check passes, the release job runs this once with the manifest the last successful run kept.
Each page has a fingerprint of what a reader or a search engine gets from it, so a new bundle, a release id or a moved
tag changes nothing. Every public page is read on the live site first. The pages whose fingerprint differs from the
manifest, and the ones that appeared or went, are then sent, except any the live site does not serve as written. The
manifest records only what was acknowledged, so an address that was not sent is found again by the next release. With no usable manifest the run records a baseline, sends nothing and says so.

    python -m deploy.index_notify --state <manifest file> --release <commit id>

The process exits 1 when an operator has to look: a live page that is not this release's, or a refused submission.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit
from xml.etree import ElementTree

import httpx

from app.addresses import indexable_pages, move_of
from app.crawl_files import robots
from app.link_preview import preview_tags
from app.search_pages import indexable_head, search_page


ORIGIN = "https://codecourt.org"
KEY = "b952d416b26051b991b474645d74d0f7"
ENDPOINT = "https://api.indexnow.org/indexnow"
USER_AGENT = "codecourt-release-check/1"
BATCH = 10_000
ATTEMPTS = 4
FIRST_WAIT = 5.0
SECONDS = 20
CHROME = frozenset({"header", "footer", "script", "style"})
VOID = frozenset({"meta", "link", "br", "img", "input", "hr"})
CONTENT_META = frozenset({"description", "og:title", "og:description"})
FINGERPRINT = re.compile(r"^[0-9a-f]{64}$")
WHITESPACE = re.compile(r"\s+")
ACCEPTED = frozenset({200, 202})
GONE = frozenset({404, 410})
MOVED = frozenset({301, 308})


class NotifyError(RuntimeError):
    """Something an operator has to look at. The release itself stays up."""


@dataclass
class Substance(HTMLParser):
    """What a page says: its title, description, text and links, without the header and footer every page shares."""

    said: list[str] = field(default_factory=list)
    open_tags: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        super().__init__(convert_charrefs=True)

    @property
    def shared(self) -> bool:
        return any(tag in CHROME for tag in self.open_tags)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {name: value or "" for name, value in attrs}
        if tag == "meta":
            name = values.get("name") or values.get("property") or ""
            if name in CONTENT_META:
                self.said.append(f"{name}={values.get('content', '')}")
        if tag == "a" and not self.shared:
            self.said.append(f"href={values.get('href', '')}")
        if tag not in VOID:
            self.open_tags.append(tag)

    def handle_endtag(self, tag: str) -> None:
        while self.open_tags and self.open_tags.pop() != tag:
            pass

    def handle_data(self, data: str) -> None:
        text = WHITESPACE.sub(" ", data).strip()
        if text and not self.shared:
            self.said.append(text)


def fingerprint(html: str) -> str:
    page = Substance()
    page.feed(html)
    page.close()
    return hashlib.sha256("\n".join(page.said).encode()).hexdigest()


def release_pages() -> dict[str, str]:
    """The fingerprint of every public page as this release writes it."""
    found = {}
    for path, page in indexable_pages().items():
        written = search_page(path)
        head = f"{indexable_head(page, ORIGIN)}{preview_tags(page, ORIGIN)}"
        found[path] = fingerprint(f"<html><head>{head}</head><body>{written.visible}{written.gated}</body></html>")
    return found


def read_state(file: Path) -> dict[str, str] | None:
    """The pages the last acknowledged run recorded, or None when there is no manifest this module could have written."""
    if not file.is_file():
        return None
    try:
        document = json.loads(file.read_text())
    except json.JSONDecodeError:
        return None
    if not isinstance(document, dict) or document.get("origin") != ORIGIN or not isinstance(document.get("pages"), dict):
        return None
    pages = document["pages"]
    sound = all(
        isinstance(path, str) and is_public_path(path) and isinstance(value, str) and FINGERPRINT.match(value)
        for path, value in pages.items()
    )
    if not pages or not sound:
        return None
    return dict(pages)


def write_state(file: Path, release: str, pages: dict[str, str]) -> None:
    file.write_text(json.dumps({"origin": ORIGIN, "release": release, "pages": pages}, indent=2, sort_keys=True) + "\n")


def is_public_path(path: str) -> bool:
    parts = urlsplit(path)
    return path.startswith("/") and not path.startswith(("//", "/api/")) and not parts.query and not parts.fragment


@dataclass(frozen=True)
class Change:
    """The addresses a release changed. `present` answer 200 now, and `retired` were public and no longer are."""

    present: tuple[str, ...]
    retired: tuple[str, ...]

    @property
    def paths(self) -> tuple[str, ...]:
        return (*self.present, *self.retired)


def compare(previous: dict[str, str], current: dict[str, str]) -> Change:
    return Change(
        present=tuple(sorted(path for path, value in current.items() if previous.get(path) != value)),
        retired=tuple(sorted(set(previous) - set(current))),
    )


Send = Callable[..., httpx.Response]


def expect(condition: bool, message: str) -> None:
    if not condition:
        raise NotifyError(message)


def verify_site(send: Send, release: str, current: dict[str, str]) -> None:
    """The live site is this release, invites crawlers, lists exactly these pages, and publishes the key."""
    health = send("GET", f"{ORIGIN}/api/health")
    expect(health.status_code == 200 and health.json().get("release") == release, f"The live site does not serve release {release}.")
    found = send("GET", f"{ORIGIN}/robots.txt")
    expect(found.status_code == 200 and found.text == robots(ORIGIN), "The live robots.txt is not the one this release writes.")
    listing = send("GET", f"{ORIGIN}/sitemap.xml")
    expect(listing.status_code == 200, "The live sitemap does not answer.")
    listed = {node.text for node in ElementTree.fromstring(listing.content).iter("{http://www.sitemaps.org/schemas/sitemap/0.9}loc")}
    expect(listed == {f"{ORIGIN}{path}" for path in current}, "The live sitemap does not list this release's pages.")
    key = send("GET", f"{ORIGIN}/{KEY}.txt")
    expect(key.status_code == 200 and key.text.strip() == KEY, "The IndexNow key file is not public.")


def present_problem(send: Send, path: str, written: str) -> str | None:
    answer = send("GET", f"{ORIGIN}{path}")
    if answer.status_code == 200 and fingerprint(answer.text) == written:
        return None
    return f"{path} is not live as this release writes it."


def retired_problem(send: Send, path: str) -> str | None:
    answer = send("GET", f"{ORIGIN}{path}")
    destination = move_of(path)
    if destination is None:
        if answer.status_code in GONE:
            return None
        return f"{path} was removed and still answers {answer.status_code}."
    if answer.status_code in MOVED and answer.headers.get("location") in (destination, f"{ORIGIN}{destination}"):
        return None
    return f"{path} should move to {destination} and answers {answer.status_code}."


def live_problems(send: Send, current: dict[str, str], retired: tuple[str, ...]) -> dict[str, str]:
    """What is wrong with each public or retired address the live site does not answer as this release intends."""
    found = {path: present_problem(send, path, written) for path, written in current.items()}
    found.update({path: retired_problem(send, path) for path in retired})
    return {path: problem for path, problem in found.items() if problem is not None}


def refuse_problems(problems: dict[str, str]) -> None:
    expect(not problems, " ".join([*problems.values(), "None of these was sent."]))


def submitted(send: Send, wait: Callable[[float], None], paths: tuple[str, ...]) -> bool:
    """Whether IndexNow took one batch. A busy or failing endpoint is tried again a few times, and a refusal is final."""
    body = {
        "host": urlsplit(ORIGIN).netloc,
        "key": KEY,
        "keyLocation": f"{ORIGIN}/{KEY}.txt",
        "urlList": [f"{ORIGIN}{path}" for path in paths],
    }
    for attempt in range(ATTEMPTS):
        if attempt > 0:
            wait(FIRST_WAIT * 2 ** (attempt - 1))
        try:
            status = send("POST", ENDPOINT, json=body).status_code
        except httpx.TransportError as failed:
            print(f"IndexNow could not be reached: {type(failed).__name__}.")
            continue
        print(f"IndexNow answered {status} for {len(paths)} addresses.")
        if status in ACCEPTED:
            return True
        if status != 429 and status < 500:
            raise NotifyError(f"IndexNow refused the submission with {status}. Check the key and the addresses.")
    return False


def batches(paths: tuple[str, ...]) -> Iterable[tuple[str, ...]]:
    return (paths[start : start + BATCH] for start in range(0, len(paths), BATCH))


def acknowledged(previous: dict[str, str], current: dict[str, str], sent: Iterable[str]) -> dict[str, str]:
    """The manifest after some paths were sent. A path that was not keeps its earlier entry, or its absence."""
    pages = dict(previous)
    for path in sent:
        if path in current:
            pages[path] = current[path]
        else:
            pages.pop(path, None)
    return pages


def notify(state: Path, release: str, send: Send, wait: Callable[[float], None]) -> None:
    current = release_pages()
    previous = read_state(state)
    verify_site(send, release, current)
    if previous is None:
        problems = live_problems(send, current, ())
        sound = {path: written for path, written in current.items() if path not in problems}
        write_state(state, release, sound)
        print(f"No earlier manifest was found, so {len(sound)} pages were recorded as a baseline and none was sent.")
        refuse_problems(problems)
        return
    change = compare(previous, current)
    print(f"{len(change.present)} pages are new or changed and {len(change.retired)} are retired.")
    problems = live_problems(send, current, change.retired)
    ready = tuple(path for path in change.paths if path not in problems)
    known = previous
    write_state(state, release, known)
    for batch in batches(ready):
        if not submitted(send, wait, batch):
            raise NotifyError("IndexNow stayed unavailable. The unsent addresses go out with the next release.")
        known = acknowledged(known, current, batch)
        write_state(state, release, known)
    refuse_problems(problems)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Send IndexNow the public pages a release changed.")
    parser.add_argument("--state", type=Path, required=True, help="The manifest file, read and rewritten in place.")
    parser.add_argument("--release", required=True, help="The commit id the live site should be serving.")
    arguments = parser.parse_args(argv)
    try:
        with httpx.Client(timeout=SECONDS, follow_redirects=False, headers={"User-Agent": USER_AGENT}) as client:
            notify(arguments.state, arguments.release, client.request, time.sleep)
    except (NotifyError, httpx.HTTPError) as problem:
        print(f"index_notify: {problem}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
