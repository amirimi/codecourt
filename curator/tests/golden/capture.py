"""Records the live GitHub responses one episode needs into a golden store, following every `Link: next` page as the
server gives it. Run from `curator/` with the GitHub CLI signed in. The offline suite replays these and never
rewrites them.

    uv run python -m tests.golden.capture requests-4851
"""

from __future__ import annotations

import re
import subprocess
import sys
import time
from pathlib import Path

import httpx

from curator.adapters.http import LiveHttp, utc_now
from curator.adapters.store import FileStore


API = "https://api.github.com"
HERE = Path(__file__).parent
NEXT = re.compile(r'<([^>]+)>;\s*rel="next"')
PULL_COLLECTIONS = ("pulls/{n}/commits", "pulls/{n}/files", "pulls/{n}/reviews", "pulls/{n}/comments", "issues/{n}/comments", "issues/{n}/timeline")
ISSUE_COLLECTIONS = ("issues/{n}/comments", "issues/{n}/timeline")
EPISODES = {
    "requests-4851": {
        "repository": "psf/requests",
        "pulls": (4851, 4718),
        "issues": (4850, 4716),
        "commits": ("857e9b7ac20c3accf4cc328f594aecb8b6a644a6", "3331e2aecdbf575dd60abef4df79c52d78610a83"),
    },
}


def token() -> str:
    return subprocess.run(["gh", "auth", "token"], capture_output=True, text=True, check=True).stdout.strip()


def headers(secret: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {secret}", "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}


def paged(http: LiveHttp, url: str, secret: str) -> int:
    pages = 0
    next_url: str | None = url
    while next_url is not None:
        response = http.get(next_url, headers(secret))
        assert response.status == 200, f"{next_url} answered {response.status}"
        pages += 1
        found = NEXT.search(response.headers.get("link", ""))
        next_url = None
        if found is not None:
            next_url = found.group(1)
    return pages


def collection_url(repository: str, template: str, number: int) -> str:
    return f"{API}/repos/{repository}/{template.format(n=number)}?per_page=100"


def capture(name: str) -> None:
    episode = EPISODES[name]
    repository = str(episode["repository"])
    store = FileStore(HERE / name)
    secret = token()
    with httpx.Client(follow_redirects=False) as client:
        http = LiveHttp(store=store, client=client, clock=utc_now, pause=time.sleep)
        for number in episode["pulls"]:
            paged(http, f"{API}/repos/{repository}/pulls/{number}", secret)
            for template in PULL_COLLECTIONS:
                paged(http, collection_url(repository, template, number), secret)
        for number in episode["issues"]:
            paged(http, f"{API}/repos/{repository}/issues/{number}", secret)
            for template in ISSUE_COLLECTIONS:
                paged(http, collection_url(repository, template, number), secret)
        for sha in episode["commits"]:
            paged(http, f"{API}/repos/{repository}/commits/{sha}/pulls?per_page=100", secret)
        paged(http, f"{API}/repos/{repository}/security-advisories?per_page=100", secret)


if __name__ == "__main__":
    capture(sys.argv[1])
