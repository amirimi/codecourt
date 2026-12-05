"""Git over a full clone: asking whether a commit is present never reaches the network, even in a clone that an older
filtered fetch left partial, and a fetch whose connection hangs is tried again and then reported as failed."""

import socket
import subprocess
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from curator.adapters.git_objects import LiveGit, fetch
from curator.adapters.http import TRANSPORT_ATTEMPTS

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


@pytest.fixture
def silent() -> Iterator[tuple[str, list[socket.socket]]]:
    """A remote that accepts every connection and never answers."""
    listener = socket.create_server(("127.0.0.1", 0))
    accepted: list[socket.socket] = []

    def accept() -> None:
        while True:
            try:
                accepted.append(listener.accept()[0])
            except OSError:
                return

    threading.Thread(target=accept, daemon=True).start()
    yield f"http://127.0.0.1:{listener.getsockname()[1]}/repository.git", accepted
    listener.close()


def test_a_fetch_that_hangs_is_tried_again_and_then_reported_as_failed(tmp_path, silent):
    url, accepted = silent
    assert not fetch(partial_clone(tmp_path, url), ["origin", MISSING], 1.0)
    assert len(accepted) == TRANSPORT_ATTEMPTS
