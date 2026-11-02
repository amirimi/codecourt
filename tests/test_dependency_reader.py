"""The background dependency read: which repositories it reads, what it reads from each, when it stops, and how its
results reach the snapshot. Requests go to an in-memory GitHub, so nothing here touches the network."""

import asyncio
import time
from datetime import datetime, timedelta, timezone

import httpx2

from app.dependency_reader import Reading, read_dependencies, reading_pending, recent_names

NOW = datetime(2026, 11, 3, tzinfo=timezone.utc)
FILES = {
    "service": {"pyproject.toml": '[project]\ndependencies = ["fastapi", "six"]\n', "uv.lock": "version = 1\n", "README.md": "#\n"},
    "cli": {"go.mod": "module x\nrequire github.com/gin-gonic/gin v1.9.1\n"},
    "huge": {"package.json": "{}"},
}


def github(statuses: dict[str, int] | None = None, sizes: dict[str, int] | None = None, seen: list[str] | None = None):
    def handle(request: httpx2.Request) -> httpx2.Response:
        path = request.url.path
        if seen is not None:
            seen.append(path)
        assert request.headers["authorization"] == "Bearer token-in-memory"
        parts = path.split("/")
        name = parts[3]
        forced = (statuses or {}).get(path)
        if forced is not None:
            return httpx2.Response(forced, headers={"Retry-After": "120"}, request=request)
        files = FILES.get(name)
        if files is None:
            return httpx2.Response(404, request=request)
        if len(parts) == 5:
            listing = [{"name": file, "type": "file", "size": (sizes or {}).get(file, len(text))} for file, text in files.items()]
            return httpx2.Response(200, json=listing + [{"name": "src", "type": "dir", "size": 0}], request=request)
        assert request.headers["accept"] == "application/vnd.github.raw"
        return httpx2.Response(200, text=files[parts[5]], request=request)

    return httpx2.AsyncClient(base_url="https://api.github.test", transport=httpx2.MockTransport(handle), headers={"Authorization": "Bearer token-in-memory"})


def reading(*names: str) -> Reading:
    return Reading(identity_id="identity", login="octo", fetched_at=NOW, repositories=names)


def read(client, names, seconds: float = 60):
    async def go():
        async with client:
            return await read_dependencies(client, reading(*names), time.monotonic() + seconds)

    return asyncio.run(go())


def test_only_repositories_pushed_within_two_years_are_read():
    rows = [
        {"name": "fresh", "pushed_at": "2026-10-01T10:00:00Z"},
        {"name": "stale", "pushed_at": "2024-10-01T10:00:00Z"},
        {"name": "unknown", "pushed_at": None},
    ]
    assert recent_names(rows, NOW) == ("fresh",)


def test_each_repository_yields_the_dependencies_its_root_files_name_and_lockfiles_are_never_fetched():
    seen: list[str] = []
    found = read(github(seen=seen), ["service", "cli", "missing"])
    assert found == {"service": frozenset({"fastapi", "six"}), "cli": frozenset({"gin"}), "missing": frozenset()}
    assert not any(path.endswith(("uv.lock", "README.md", "/src")) for path in seen)


def test_a_file_over_a_megabyte_is_skipped():
    seen: list[str] = []
    found = read(github(sizes={"package.json": 1_000_001}, seen=seen), ["huge"])
    assert found == {"huge": frozenset()}
    assert not any(path.endswith("package.json") for path in seen)


def test_a_rate_limit_that_outlasts_the_deadline_stops_the_read_and_keeps_what_it_already_had():
    found = read(github(statuses={"/repos/octo/cli/contents": 429}), ["service", "cli"], seconds=60)
    assert found.get("service") == frozenset({"fastapi", "six"})
    assert "cli" not in found


def test_a_read_is_pending_only_while_a_task_could_still_be_running():
    fetched = NOW - timedelta(seconds=10)
    assert reading_pending(fetched, None, NOW)
    assert not reading_pending(fetched, NOW, NOW)
    assert not reading_pending(NOW - timedelta(seconds=61), None, NOW)
    assert reading_pending(fetched, fetched - timedelta(days=1), NOW)


def test_the_token_never_reaches_a_log(caplog):
    caplog.set_level("DEBUG")
    read(github(), ["service", "cli"])
    assert "token-in-memory" not in caplog.text
