"""Git over a full clone: asking whether a commit is present never reaches the network, even in a clone that an older
filtered fetch left partial, and a fetch whose connection hangs is tried again and then reported as failed."""

import socket
import subprocess
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from curator.adapters.git_objects import GitFailed, LiveGit, RecordingGit, ReplayGit, fetch
from curator.adapters.http import TRANSPORT_ATTEMPTS
from curator.adapters.store import FileStore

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


def test_a_pull_head_whose_fetch_hangs_is_unknown_even_with_an_older_ref(tmp_path, silent, monkeypatch):
    url, _ = silent
    clone = partial_clone(tmp_path, url)
    subprocess.run(["git", "-C", str(clone), "update-ref", "refs/remotes/origin/pull/7", empty_commit(clone)], check=True)
    monkeypatch.setattr("curator.adapters.git_objects.FETCH_SECONDS", 1.0)
    assert LiveGit(clone).pull_head(7) is None


def empty_commit(clone: Path) -> str:
    tree = subprocess.run(["git", "-C", str(clone), "hash-object", "-t", "tree", "-w", "--stdin"], input=b"", capture_output=True, check=True).stdout.decode().strip()
    environment = {"GIT_AUTHOR_NAME": "a", "GIT_AUTHOR_EMAIL": "a@example.com", "GIT_COMMITTER_NAME": "a", "GIT_COMMITTER_EMAIL": "a@example.com"}
    return subprocess.run(["git", "-C", str(clone), "commit-tree", tree, "-m", "older head"], capture_output=True, check=True, env=environment).stdout.decode().strip()


def linked_clone(root: Path) -> tuple[Path, str]:
    work = root / "work"
    (work / "docs").mkdir(parents=True)
    (work / "docs" / "release-notes.md").write_text("## 0.43.0\n\n* Emit `http.disconnect` (#2829)\n")
    (work / "CHANGELOG.md").symlink_to("docs/release-notes.md")
    (work / "LOOP.md").symlink_to("LOOP.md")
    subprocess.run(["git", "-C", str(work), "init", "--quiet"], check=True)
    subprocess.run(["git", "-C", str(work), "add", "."], check=True)
    subprocess.run(["git", "-C", str(work), "-c", "user.name=t", "-c", "user.email=t@example.org", "commit", "--quiet", "-m", "notes"], check=True)
    head = subprocess.run(["git", "-C", str(work), "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()
    return work / ".git", head


def test_a_symlinked_file_reads_as_the_file_it_points_to(tmp_path):
    clone, head = linked_clone(tmp_path)
    assert LiveGit(clone).blob(head, "CHANGELOG.md") == b"## 0.43.0\n\n* Emit `http.disconnect` (#2829)\n"


def test_a_symlink_that_never_reaches_a_file_reads_as_absent(tmp_path):
    clone, head = linked_clone(tmp_path)
    assert LiveGit(clone).blob(head, "LOOP.md") is None
    assert LiveGit(clone).blob(head, "MISSING.md") is None


def committed(work: Path, text: str) -> str:
    (work / "mod.py").write_text(text)
    subprocess.run(["git", "-C", str(work), "add", "."], check=True)
    subprocess.run(["git", "-C", str(work), "-c", "user.name=t", "-c", "user.email=t@example.org", "commit", "--quiet", "-m", "change"], check=True)
    return subprocess.run(["git", "-C", str(work), "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()


def test_blame_names_the_commit_that_last_wrote_each_line_and_looks_past_a_change_of_spacing(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    subprocess.run(["git", "-C", str(work), "init", "--quiet"], check=True)
    first = committed(work, "a = 1\nb = 2\n")
    second = committed(work, "a = 1\nb = 3\n")
    spaced = committed(work, "a  =  1\nb = 3\n")
    store = FileStore(tmp_path / "store")
    recording = RecordingGit(live=LiveGit(work / ".git"), store=store, repository="example/pkg")
    assert recording.blame(spaced, "mod.py") == (first, second)
    assert ReplayGit(store, "example/pkg").blame(spaced, "mod.py") == (first, second)


def one_commit(root: Path, files: dict[str, str]) -> tuple[Path, str]:
    work = root / "work"
    work.mkdir()
    for name, text in files.items():
        (work / name).parent.mkdir(parents=True, exist_ok=True)
        (work / name).write_text(text)
    identity = ("-c", "user.name=ada", "-c", "user.email=ada@example.org")
    for arguments in (("init", "--quiet"), ("add", "."), (*identity, "commit", "--quiet", "-m", "one")):
        subprocess.run(["git", "-C", str(work), *arguments], check=True)
    sha = subprocess.run(["git", "-C", str(work), "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()
    return work, sha


def test_a_listed_file_whose_bytes_cannot_be_read_is_a_failure_and_is_never_recorded_as_absent(tmp_path):
    work, sha = one_commit(tmp_path, {"mod.py": "one\n"})
    blob = subprocess.run(["git", "-C", str(work), "rev-parse", f"{sha}:mod.py"], check=True, capture_output=True, text=True).stdout.strip()
    (work / ".git" / "objects" / blob[:2] / blob[2:]).unlink()
    store = FileStore(tmp_path / "store")
    with pytest.raises(GitFailed):
        RecordingGit(live=LiveGit(work), store=store, repository="ada/mod").blob(sha, "mod.py")
    assert store.git_answer("ada/mod", "blob", (sha, "mod.py")) is None


def test_a_folder_and_a_path_the_commit_lacks_read_as_absent(tmp_path):
    work, sha = one_commit(tmp_path, {"pkg/mod.py": "one\n"})
    assert LiveGit(work).blob(sha, "pkg") is None
    assert LiveGit(work).blob(sha, "gone.py") is None
