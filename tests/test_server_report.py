import json
from pathlib import Path

import pytest

from deploy.host.server_report import (
    FAILURES_BEFORE_ALERT,
    INSPECT,
    MEGABYTE,
    Container,
    Host,
    Room,
    Usage,
    figures,
    monitor_address,
    parse_containers,
    problems,
    read_room,
    read_usage,
    refusal,
    report,
    room_figures,
    write,
)


UNITS = Path(__file__).parent.parent / "deploy" / "host"
WELL = Host(disk_used=0.58, memory_available=4307 * MEGABYTE)


def container(name: str = "codecourt-app-1", status: str = "running", health: str = "healthy", limit: int = 1024 * MEGABYTE) -> Container:
    return Container(
        id="a" * 64,
        name=name,
        project="codecourt",
        image="codecourt:b7ff366",
        status=status,
        health=health,
        restarts=2,
        started_at="2026-12-30T22:16:08.123456789Z",
        memory_limit=limit,
    )


def test_docker_s_answer_becomes_containers_and_a_missing_project_is_named():
    line = {
        "id": "b" * 64,
        "name": "/ssserver",
        "project": "",
        "image": "ss:1",
        "status": "running",
        "health": "none",
        "restarts": 0,
        "started_at": "2026-12-01T00:00:00Z",
        "memory_limit": 0,
    }
    (found,) = parse_containers(json.dumps(line) + "\n")
    assert (found.name, found.project, found.memory_limit) == ("ssserver", "other", 0)


def test_only_a_container_that_went_away_may_be_missing_from_docker_s_answer():
    gone = "Error response from daemon: No such container: two\n"
    broken = 'template parsing error: map has no entry for key "Health"'
    assert refusal("") is None
    assert refusal(gone) is None
    assert refusal(f"{gone}\n{broken}\n") == broken


def test_a_container_without_a_health_check_is_not_an_error_to_docker():
    """`.State.Health` fails on Docker 29.1 when the container has no health check. `index` answers with nothing."""
    assert 'index .State "Health"' in INSPECT and ".State.Health" not in INSPECT


def test_docker_is_never_asked_for_an_environment_a_command_or_every_label():
    for hidden in (".Config.Env", ".Config.Cmd", ".Args", ".Path", "json .Config.Labels", "json .Config}}", "json .}}"):
        assert hidden not in INSPECT


def test_usage_leaves_out_the_file_cache_the_kernel_can_drop(tmp_path):
    group = tmp_path / f"docker-{'a' * 64}.scope"
    group.mkdir()
    (group / "memory.current").write_text("900\n")
    (group / "memory.stat").write_text("anon 500\ninactive_file 300\n")
    (group / "cpu.stat").write_text("usage_usec 2500000\nuser_usec 1\n")
    assert read_usage(tmp_path, "a" * 64) == Usage(memory=600, cpu_seconds=2.5)


def test_a_container_between_restarts_has_no_usage(tmp_path):
    assert read_usage(tmp_path, "a" * 64) is None


def test_figures_carry_each_container_with_its_project_limit_and_start():
    text = figures([(container(), Usage(memory=600, cpu_seconds=2.5))])
    labels = 'project="codecourt",name="codecourt-app-1"'
    assert f"container_memory_bytes{{{labels}}} 600\n" in text
    assert f"container_memory_limit_bytes{{{labels}}} {1024 * MEGABYTE}\n" in text
    assert f"container_cpu_seconds_total{{{labels}}} 2.5\n" in text
    assert f"container_restarts{{{labels}}} 2\n" in text
    assert f"container_healthy{{{labels}}} 1\n" in text
    assert f'container_started_timestamp_seconds{{{labels},image="codecourt:b7ff366"}} 1798668968.123456\n' in text
    assert text.count("# TYPE container_memory_bytes gauge\n") == 1
    assert text.count("# TYPE container_cpu_seconds_total counter\n") == 1


def test_a_figure_that_does_not_exist_is_left_out():
    text = figures([(container(status="restarting", limit=0), None)])
    assert "container_memory_bytes{" not in text
    assert "container_memory_limit_bytes{" not in text
    assert "container_healthy{" in text and "} 0\n" in text


def test_a_quote_in_a_name_cannot_start_another_label():
    text = figures([(container(name='x",project="codecourt'), None)])
    assert r'name="x\",project=\"codecourt"' in text


def test_writing_replaces_the_file_whole_and_leaves_nothing_the_exporter_would_read_twice(tmp_path):
    target = tmp_path / "containers.prom"
    target.write_text("old")
    write(target, "new\n")
    assert target.read_text() == "new\n"
    assert [path.name for path in tmp_path.iterdir()] == ["containers.prom"]
    assert target.stat().st_mode & 0o777 == 0o644


def test_a_server_within_its_limits_has_no_problem():
    assert problems(WELL, [container(), container(health="none"), container(health="starting")]) == []


@pytest.mark.parametrize(
    ("host", "found", "expected"),
    [
        (Host(0.86, WELL.memory_available), container(), "the disk is 86% full"),
        (Host(WELL.disk_used, 499 * MEGABYTE), container(), "499 MB of memory is available"),
        (WELL, container(health="unhealthy"), "codecourt-app-1 is unhealthy"),
        (WELL, container(status="restarting"), "codecourt-app-1 is restarting"),
    ],
)
def test_a_crossed_limit_is_named(host, found, expected):
    assert problems(host, [found]) == [expected]


def test_the_monitor_s_address_comes_from_the_dsn():
    assert monitor_address("https://abc123@o1.ingest.de.sentry.io/42") == "https://o1.ingest.de.sentry.io/api/42/cron/codecourt-server/abc123/"


@pytest.mark.parametrize("dsn", ["", "http://abc@o1.ingest.de.sentry.io/42", "https://o1.ingest.de.sentry.io/42", "https://abc@o1.ingest.de.sentry.io/"])
def test_an_unusable_dsn_is_refused(dsn):
    with pytest.raises(ValueError):
        monitor_address(dsn)


@pytest.mark.parametrize(("found", "status"), [([], "ok"), (["the disk is 86% full"], "error")])
def test_the_report_carries_its_own_alert_rule(found, status):
    sent = report(found)
    assert sent["status"] == status
    assert sent["monitor_config"]["schedule"] == {"type": "crontab", "value": "* * * * *"}
    assert sent["monitor_config"]["failure_issue_threshold"] == FAILURES_BEFORE_ALERT == 5
    assert sent["monitor_config"]["recovery_threshold"] == 1


def test_the_unit_holds_no_capability_and_can_write_only_its_own_folder():
    service = (UNITS / "codecourt-server-report.service").read_text()
    for line in ("Type=oneshot", "CapabilityBoundingSet=", "ProtectSystem=strict", "NoNewPrivileges=yes", "StateDirectory=codecourt-figures"):
        assert line in service.splitlines()
    assert "OnCalendar=*-*-* *:*:00" in (UNITS / "codecourt-server-report.timer").read_text().splitlines()


def test_docker_reads_its_settings_from_a_folder_the_unit_can_open():
    service = (UNITS / "codecourt-server-report.service").read_text().splitlines()
    assert "ProtectHome=yes" in service
    assert "Environment=DOCKER_CONFIG=/var/lib/codecourt-figures/docker" in service


def curator_group(groups: Path) -> None:
    group = groups / "user-10013.slice"
    group.mkdir()
    (group / "memory.current").write_text("900\n")
    (group / "memory.stat").write_text("anon 500\ninactive_file 300\n")
    (group / "memory.max").write_text("2560\n")


def test_the_curator_s_disk_counts_what_it_takes_and_not_its_full_size(tmp_path):
    curator_group(tmp_path)
    disk = tmp_path / "disk.img"
    with disk.open("wb") as file:
        file.write(b"x" * 4096)
        file.truncate(MEGABYTE)
    found = read_room(tmp_path, 10013, disk)
    assert found is not None
    assert (found.memory, found.memory_limit, found.disk_limit) == (600, 2560, MEGABYTE)
    assert 4096 <= found.disk < MEGABYTE


def test_a_server_without_the_curator_has_no_room_to_report(tmp_path):
    assert read_room(tmp_path, 10013, tmp_path / "disk.img") is None


def test_the_sample_the_curator_dashboard_is_tested_on_holds_the_room_this_report_writes():
    sample = (Path(__file__).parent / "data" / "curator.prom").read_text()
    assert sample.endswith(room_figures(Room(memory=900 * MEGABYTE, memory_limit=2560 * MEGABYTE, disk=7000 * MEGABYTE, disk_limit=26 * 1024 * MEGABYTE)))
