#!/usr/bin/env python3
"""Write each container's figures for Grafana, then tell Sentry whether the server is within its limits.

A systemd timer runs this once a minute as root on the server. It asks Docker which containers run, reads their memory
and CPU from the kernel's control groups, and replaces one text file that `node-exporter` reads. No container needs
Docker's socket for that, which would give it root on the server. The file holds names and numbers only.

    codecourt-server-report --output /var/lib/codecourt-figures/containers.prom

Sentry's monitor is created by the first report. It alerts after five bad or missing reports in a row, so a silent
server alerts too. Without `CODECOURT_API_DSN` nothing is reported and the file is still written. It uses the standard
library alone, because the server has no other packages.
"""

from __future__ import annotations

import argparse
import json
import os
import pwd
import shutil
import subprocess
import sys
import urllib.request
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit


MEGABYTE = 1024 * 1024
DISK_LIMIT = 0.85
MEMORY_LIMIT = 500 * MEGABYTE
FAILURES_BEFORE_ALERT = 5
MONITOR = "codecourt-server"
SECONDS = 15
GONE = "No such container"
CONTROL_GROUPS = Path("/sys/fs/cgroup/system.slice")
MEMORY_FIGURES = Path("/proc/meminfo")
USER_GROUPS = Path("/sys/fs/cgroup/user.slice")
CURATOR = "curator"
CURATOR_DISK = Path("/var/lib/curator-disk.img")
BLOCK = 512
INSPECT = (
    '{"id":{{json .Id}},"name":{{json .Name}},"project":{{json (index .Config.Labels "com.docker.compose.project")}},'
    '"image":{{json .Config.Image}},"status":{{json .State.Status}},'
    '"health":{{with index .State "Health"}}{{json .Status}}{{else}}"none"{{end}},'
    '"restarts":{{json .RestartCount}},"started_at":{{json .State.StartedAt}},"memory_limit":{{json .HostConfig.Memory}}}'
)


@dataclass(frozen=True)
class Container:
    id: str
    name: str
    project: str
    image: str
    status: str
    health: str
    restarts: int
    started_at: str
    memory_limit: int

    @property
    def healthy(self) -> bool:
        return self.status == "running" and self.health != "unhealthy"


@dataclass(frozen=True)
class Usage:
    memory: int
    cpu_seconds: float


@dataclass(frozen=True)
class Host:
    disk_used: float
    memory_available: int


@dataclass(frozen=True)
class Room:
    memory: int
    memory_limit: int
    disk: int
    disk_limit: int


def parse_containers(answer: str) -> list[Container]:
    found = [json.loads(line) for line in answer.splitlines() if line]
    return [Container(**{**one, "name": one["name"].removeprefix("/"), "project": one["project"] or "other"}) for one in found]


def refusal(errors: str) -> str | None:
    """Docker's first complaint that isn't about a container that went away."""
    return next((line for line in errors.splitlines() if line.strip() and GONE not in line), None)


def running_containers() -> list[Container]:
    """Every running or restarting container. One that goes between the two commands is left out, and any other
    refusal stops the run, because a container missing from the figures would pass for one that isn't there."""
    listed = subprocess.run(["docker", "ps", "--quiet", "--no-trunc"], check=True, capture_output=True, text=True, timeout=SECONDS)
    ids = listed.stdout.split()
    if not ids:
        return []
    inspected = subprocess.run(["docker", "inspect", "--type", "container", "--format", INSPECT, *ids], capture_output=True, text=True, timeout=SECONDS)
    refused = refusal(inspected.stderr)
    if refused is not None:
        raise RuntimeError(f"docker inspect failed: {refused}")
    return parse_containers(inspected.stdout)


def named_figures(path: Path) -> dict[str, int]:
    """A kernel file of `name value` lines, such as `memory.stat` or `/proc/meminfo`."""
    lines = [line.replace(":", " ").split() for line in path.read_text().splitlines()]
    return {line[0]: int(line[1]) for line in lines}


def read_usage(groups: Path, container_id: str) -> Usage | None:
    """Memory as `docker stats` counts it, without file cache the kernel can drop. None while nothing runs."""
    group = groups / f"docker-{container_id}.scope"
    try:
        current = int((group / "memory.current").read_text())
        cache = named_figures(group / "memory.stat")["inactive_file"]
        cpu = named_figures(group / "cpu.stat")["usage_usec"]
    except OSError:
        return None
    return Usage(memory=max(current - cache, 0), cpu_seconds=cpu / 1_000_000)


def read_room(groups: Path, account: int, disk: Path) -> Room | None:
    """What the curator's user holds of its memory and its disk. None on a server it is not installed on."""
    group = groups / f"user-{account}.slice"
    try:
        current = int((group / "memory.current").read_text())
        cache = named_figures(group / "memory.stat")["inactive_file"]
        limit = int((group / "memory.max").read_text())
        file = disk.stat()
    except OSError:
        return None
    return Room(memory=max(current - cache, 0), memory_limit=limit, disk=file.st_blocks * BLOCK, disk_limit=file.st_size)


def curator_account() -> int | None:
    try:
        return pwd.getpwnam(CURATOR).pw_uid
    except KeyError:
        return None


def room_figures(room: Room) -> str:
    return "".join(
        (
            metric("curator_room_bytes", "gauge", "Memory and disk the curator's user holds.", (('room="Memory"', room.memory), ('room="Disk"', room.disk))),
            metric("curator_room_limit_bytes", "gauge", "The most it may hold of each.", (('room="Memory"', room.memory_limit), ('room="Disk"', room.disk_limit))),
        )
    )


def read_host() -> Host:
    disk = shutil.disk_usage("/")
    return Host(disk_used=disk.used / (disk.used + disk.free), memory_available=named_figures(MEMORY_FIGURES)["MemAvailable"] * 1024)


def quoted(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
    return f'"{escaped}"'


def metric(name: str, kind: str, about: str, samples: Iterable[tuple[str, float]]) -> str:
    lines = [f"# HELP {name} {about}", f"# TYPE {name} {kind}", *(f"{name}{{{labels}}} {value}" for labels, value in samples)]
    return "\n".join(lines) + "\n"


def figures(found: Sequence[tuple[Container, Usage | None]]) -> str:
    named = [(f"project={quoted(one.project)},name={quoted(one.name)}", one, usage) for one, usage in found]
    used = [(labels, usage) for labels, _, usage in named if usage is not None]
    return "".join(
        (
            metric("container_memory_bytes", "gauge", "Memory in use without droppable file cache.", ((labels, usage.memory) for labels, usage in used)),
            metric("container_cpu_seconds_total", "counter", "CPU time used since the start.", ((labels, usage.cpu_seconds) for labels, usage in used)),
            metric(
                "container_memory_limit_bytes",
                "gauge",
                "The memory limit, for a container that has one.",
                ((labels, one.memory_limit) for labels, one, _ in named if one.memory_limit > 0),
            ),
            metric("container_restarts", "gauge", "Restarts since the container was created.", ((labels, one.restarts) for labels, one, _ in named)),
            metric("container_healthy", "gauge", "1 while it runs and its health check passes.", ((labels, int(one.healthy)) for labels, one, _ in named)),
            metric(
                "container_started_timestamp_seconds",
                "gauge",
                "When it last started.",
                ((f"{labels},image={quoted(one.image)}", datetime.fromisoformat(one.started_at).timestamp()) for labels, one, _ in named),
            ),
        )
    )


def write(target: Path, text: str) -> None:
    """Replace the file in one step, under a name the exporter ignores until then."""
    unfinished = target.with_suffix(".unfinished")
    unfinished.write_text(text)
    unfinished.chmod(0o644)
    os.replace(unfinished, target)


def problems(host: Host, containers: Iterable[Container]) -> list[str]:
    found = []
    if host.disk_used > DISK_LIMIT:
        found.append(f"the disk is {host.disk_used:.0%} full")
    if host.memory_available < MEMORY_LIMIT:
        found.append(f"{host.memory_available // MEGABYTE} MB of memory is available")
    for one in containers:
        if one.health == "unhealthy":
            found.append(f"{one.name} is unhealthy")
        elif one.status == "restarting":
            found.append(f"{one.name} is restarting")
    return found


def monitor_address(dsn: str) -> str:
    parts = urlsplit(dsn)
    project = parts.path.strip("/")
    if parts.scheme != "https" or not parts.username or not parts.hostname or not project.isdigit():
        raise ValueError("CODECOURT_API_DSN is not a Sentry DSN.")
    return f"https://{parts.hostname}/api/{project}/cron/{MONITOR}/{parts.username}/"


def report(found: Sequence[str]) -> dict:
    status = "ok"
    if found:
        status = "error"
    return {
        "status": status,
        "monitor_config": {
            "schedule": {"type": "crontab", "value": "* * * * *"},
            "checkin_margin": 1,
            "max_runtime": 1,
            "timezone": "UTC",
            "failure_issue_threshold": FAILURES_BEFORE_ALERT,
            "recovery_threshold": 1,
        },
    }


def send(address: str, body: dict) -> None:
    request = urllib.request.Request(address, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=SECONDS):
        pass


def main() -> int:
    parser = argparse.ArgumentParser(description="Write container figures and report the server's state to Sentry.")
    parser.add_argument("--output", type=Path, required=True)
    output = parser.parse_args().output
    containers = running_containers()
    text = figures([(one, read_usage(CONTROL_GROUPS, one.id)) for one in containers])
    account = curator_account()
    if account is not None:
        room = read_room(USER_GROUPS, account, CURATOR_DISK)
        if room is not None:
            text += room_figures(room)
    write(output, text)
    found = problems(read_host(), containers)
    for problem in found:
        print(f"codecourt-server-report: {problem}", file=sys.stderr)
    dsn = os.environ.get("CODECOURT_API_DSN", "")
    if dsn:
        send(monitor_address(dsn), report(found))
    return 0


if __name__ == "__main__":
    sys.exit(main())
