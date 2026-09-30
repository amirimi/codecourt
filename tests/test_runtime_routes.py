import hashlib

import httpx
import pytest

from app.runtime import frame_policy, pinned_runtime, runtime_files
from app.runtime_routes import RUNTIME_DIST
from tests.support.browser import BASE_URL


VERSION = pinned_runtime().version


@pytest.fixture(scope="module")
def client():
    with httpx.Client(base_url=BASE_URL, timeout=30) as session:
        yield session


def test_the_runner_frame_is_sandboxed_uncached_and_allows_only_its_own_script(client):
    response = client.get("/runtime/frame.html")
    assert response.status_code == 200
    script = (RUNTIME_DIST / "frame.js").read_text()
    assert response.headers["content-security-policy"] == frame_policy(script)
    assert response.headers["content-security-policy"].startswith("sandbox allow-scripts; default-src 'none';")
    assert response.headers["cache-control"] == "no-store"
    assert "set-cookie" not in response.headers
    assert f"<script>{script}</script>" in response.text


@pytest.mark.parametrize("name", sorted(runtime_files()))
def test_each_runtime_file_is_the_pinned_one_cached_immutably_and_compressed_on_request(client, name):
    expected = runtime_files()[name]
    compressed = client.get(f"/runtime/pyodide/{VERSION}/{name}", headers={"Accept-Encoding": "gzip"})
    assert compressed.status_code == 200
    assert compressed.headers["content-encoding"] == "gzip"
    assert compressed.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert compressed.headers["vary"] == "Accept-Encoding"
    assert "set-cookie" not in compressed.headers
    assert hashlib.sha256(compressed.content).hexdigest() == expected.sha256

    raw = client.get(f"/runtime/pyodide/{VERSION}/{name}", headers={"Accept-Encoding": "identity"})
    assert "content-encoding" not in raw.headers
    assert len(raw.content) == expected.bytes
    assert hashlib.sha256(raw.content).hexdigest() == expected.sha256


@pytest.mark.parametrize(
    "path",
    [
        "/runtime/pyodide/314.0.6/pyodide.js",
        f"/runtime/pyodide/{VERSION}/pyodide.mjs",
        f"/runtime/pyodide/{VERSION}/pyodide.js.gz",
        "/runtime/frame.js",
        "/runtime/",
    ],
)
def test_nothing_else_under_the_runtime_path_is_served(client, path):
    assert client.get(path).status_code == 404
