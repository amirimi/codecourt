"""Prepare Grafana before it starts, then stop. Compose runs it only with the `dashboards` profile.

    python -m app.grafana_setup

It creates or updates the `grafana_reader` role, which can select from the reporting views and the catalogue and
nothing else, and copies the data source and dashboard files into the volume Grafana mounts read-only.
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

from psycopg import sql
from sqlalchemy import Connection, text

from app.db import engine
from app.reporting import CATALOGUE, SCHEMA, SCOPE, view_names


READER = "grafana_reader"
READER_CONNECTIONS = 5
READER_TIMEOUT = "15s"
SOURCE = Path(__file__).resolve().parent.parent / "deploy" / "grafana"
VOLUME = Path("/grafana")


def execute(connection: Connection, statement: sql.Composed) -> None:
    connection.exec_driver_sql(statement.as_string(None))


def readable(connection: Connection) -> list[str]:
    return [*(name for name in view_names(connection) if name != SCOPE), *(table.name for table in CATALOGUE)]


def prepare_reader(connection: Connection, password: str) -> None:
    """Give the reader its password, its limits and its grants. The caller commits."""
    role = sql.Identifier(READER)
    exists = connection.execute(text("SELECT 1 FROM pg_roles WHERE rolname = :role"), {"role": READER}).scalar()
    if exists is None:
        execute(connection, sql.SQL("CREATE ROLE {}").format(role))
    execute(
        connection,
        sql.SQL("ALTER ROLE {} WITH LOGIN PASSWORD {} CONNECTION LIMIT {}").format(role, sql.Literal(password), sql.Literal(READER_CONNECTIONS)),
    )
    execute(connection, sql.SQL("ALTER ROLE {} SET statement_timeout = {}").format(role, sql.Literal(READER_TIMEOUT)))
    execute(connection, sql.SQL("ALTER ROLE {} SET default_transaction_read_only = on").format(role))
    execute(connection, sql.SQL("GRANT USAGE ON SCHEMA {} TO {}").format(sql.Identifier(SCHEMA), role))
    for name in readable(connection):
        execute(connection, sql.SQL("GRANT SELECT ON {} TO {}").format(sql.Identifier(SCHEMA, name), role))


def publish(source: Path, volume: Path) -> None:
    """Replace each folder of the volume with this release's, so a removed dashboard leaves Grafana too."""
    for folder in ("provisioning", "dashboards"):
        target = volume / folder
        if target.exists():
            shutil.rmtree(target)
        shutil.copytree(source / folder, target)


def main() -> int:
    password = os.environ.get("GRAFANA_DB_PASSWORD")
    if not password:
        print("codecourt-grafana: GRAFANA_DB_PASSWORD is not set.", file=sys.stderr)
        return 1
    if not os.environ.get("GRAFANA_ADMIN_PASSWORD"):
        print("codecourt-grafana: GRAFANA_ADMIN_PASSWORD is not set.", file=sys.stderr)
        return 1
    with engine.begin() as connection:
        prepare_reader(connection, password)
    publish(SOURCE, VOLUME)
    print("codecourt-grafana: the reader and the dashboards are ready.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
