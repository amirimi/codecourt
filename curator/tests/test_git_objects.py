"""Git over a full clone: asking whether a commit is present never reaches the network, even in a clone that an older
filtered fetch left partial."""

import subprocess
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from curator.adapters.git_objects import LiveGit

MISSING = "b544c40f96e594668fc60aec0e130f627bcebc96"


class Recorder(BaseHTTPRequestHandler):
    paths: list[str] = []

    def do_GET(self) -> None:
        Recorder.paths.append(self.path)
        self.send_response(404)
        self.end_headers()

    def log_message(self, format: str, *values: object) -> None:
        return None


@pytest.fixture
def remote() -> Iterator[str]:
    Recorder.paths = []
    server = HTTPServer(("127.0.0.1", 0), Recorder)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}/repository.git"
    server.shutdown()


def partial_clone(root: Path, url: str) -> Path:
    clone = root / "clone.git"
    subprocess.run(["git", "init", "--quiet", "--bare", str(clone)], check=True)
    for key, value in (("remote.origin.url", url), ("remote.origin.promisor", "true"), ("remote.origin.partialclonefilter", "blob:none")):
        subprocess.run(["git", "-C", str(clone), "config", key, value], check=True)
    return clone


def test_a_missing_commit_in_a_partial_clone_is_absent_without_a_request(tmp_path, remote):
    assert not LiveGit(partial_clone(tmp_path, remote)).present(MISSING)
    assert Recorder.paths == []
