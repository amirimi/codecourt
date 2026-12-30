"""Prepare Grafana before it starts, then stop. Compose runs it only with the `dashboards` profile.

    python -m app.grafana_setup

It creates or updates the `grafana_reader` role, which can select from the reporting views and the catalogue and
nothing else. It builds the visit views over Umami's tables, and copies the data source and dashboard files into the
volume Grafana mounts read-only. With `METRICS_DB_PASSWORD` it also creates the PostgreSQL exporter's role and adds the
system dashboards.
"""

from __future__ import annotations

import os
import re
import shutil
import sys
from collections.abc import Mapping
from pathlib import Path

from psycopg import sql
from sqlalchemy import Connection, create_engine, text

from app.db import engine
from app.reporting import CATALOGUE, SCHEMA, SCOPE, execute, view_names
from app.traffic import UMAMI, allow_reading, rebuild_traffic, umami_exists


READER = "grafana_reader"
READER_CONNECTIONS = 5
READER_TIMEOUT = "15s"
MONITOR = "metrics_reader"
MONITOR_CONNECTIONS = 3
SOURCE = Path(__file__).resolve().parent.parent / "deploy" / "grafana"
VOLUME = Path("/grafana")
REQUIRED = ("GRAFANA_DB_PASSWORD", "GRAFANA_OWNER_EMAIL")
PLAIN_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+")


def readable(connection: Connection) -> list[str]:
    return [*(name for name in view_names(connection) if name != SCOPE), *(table.name for table in CATALOGUE)]


def prepare_role(connection: Connection, name: str, password: str, connections: int) -> sql.Identifier:
    """Create the role if it is missing, and keep its password and limits in step with this release."""
    role = sql.Identifier(name)
    exists = connection.execute(text("SELECT 1 FROM pg_roles WHERE rolname = :role"), {"role": name}).scalar()
    if exists is None:
        execute(connection, sql.SQL("CREATE ROLE {}").format(role))
    execute(
        connection,
        sql.SQL("ALTER ROLE {} WITH LOGIN PASSWORD {} CONNECTION LIMIT {}").format(role, sql.Literal(password), sql.Literal(connections)),
    )
    execute(connection, sql.SQL("ALTER ROLE {} SET statement_timeout = {}").format(role, sql.Literal(READER_TIMEOUT)))
    execute(connection, sql.SQL("ALTER ROLE {} SET default_transaction_read_only = on").format(role))
    return role


def prepare_monitor(connection: Connection, password: str) -> None:
    """Let the PostgreSQL exporter read the server's statistics and no table. The caller commits."""
    role = prepare_role(connection, MONITOR, password, MONITOR_CONNECTIONS)
    execute(connection, sql.SQL("GRANT pg_monitor TO {}").format(role))


def prepare_reader(connection: Connection, password: str) -> None:
    """Give the reader its password, its limits and its grants. The caller commits."""
    role = prepare_role(connection, READER, password, READER_CONNECTIONS)
    execute(connection, sql.SQL("GRANT USAGE ON SCHEMA {} TO {}").format(sql.Identifier(SCHEMA), role))
    for name in readable(connection):
        execute(connection, sql.SQL("GRANT SELECT ON {} TO {}").format(sql.Identifier(SCHEMA, name), role))


def connect_umami(connection: Connection) -> None:
    """Build the visit views, over Umami's tables where this server has them. The caller commits."""
    present = umami_exists(connection)
    if present:
        umami_engine = create_engine(engine.url.set(database=UMAMI))
        with umami_engine.begin() as umami:
            allow_reading(umami)
        umami_engine.dispose()
    rebuild_traffic(connection, from_umami=present)


def publish(source: Path, volume: Path, with_system: bool) -> None:
    """Replace each folder of the volume with this release's, so a removed dashboard leaves Grafana too. The system
    dashboards join only where Prometheus runs, because their panels would fail without it."""
    for folder in ("provisioning", "dashboards"):
        target = volume / folder
        if target.exists():
            shutil.rmtree(target)
        shutil.copytree(source / folder, target)
        if with_system:
            shutil.copytree(source / "system" / folder, target, dirs_exist_ok=True)


def setting_problem(settings: Mapping[str, str]) -> str | None:
    """What would leave Grafana without its data or its owner. A quote in the email would change who the role
    expression admits, so only a plain address passes."""
    missing = [name for name in REQUIRED if not settings.get(name)]
    if missing:
        return f"set {', '.join(missing)} before starting the dashboards."
    if PLAIN_EMAIL.fullmatch(settings["GRAFANA_OWNER_EMAIL"]) is None:
        return "GRAFANA_OWNER_EMAIL is not a plain email address."
    return None


def main() -> int:
    problem = setting_problem(os.environ)
    if problem is not None:
        print(f"codecourt-grafana: {problem}", file=sys.stderr)
        return 1
    monitor_password = os.environ.get("METRICS_DB_PASSWORD", "")
    with engine.begin() as connection:
        connect_umami(connection)
        prepare_reader(connection, os.environ["GRAFANA_DB_PASSWORD"])
        if monitor_password:
            prepare_monitor(connection, monitor_password)
    publish(SOURCE, VOLUME, with_system=bool(monitor_password))
    print("codecourt-grafana: the reader and the dashboards are ready.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
