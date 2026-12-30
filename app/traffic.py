"""Umami's visits inside the `reporting` schema.

Umami keeps its own database on the same PostgreSQL server. Views there would hold back its migrations, so CodeCourt's
database reads two of its tables through foreign tables and builds its views on those. The connection between the two
databases uses `umami_reader`, a role with no password that can read only the columns listed here. Without an Umami
database the same tables exist empty, so every panel answers with nothing.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from psycopg import sql
from sqlalchemy import Connection, text

from app.reporting import SCHEMA, execute, run_script


VIEWS = Path(__file__).parent / "traffic.sql"
UMAMI = "umami"
UMAMI_READER = "umami_reader"
SOCKET = "/var/run/postgresql"
COLUMNS: Mapping[str, Mapping[str, str]] = {
    "website_event": {
        "session_id": "uuid",
        "visit_id": "uuid",
        "created_at": "timestamptz",
        "event_type": "integer",
        "event_name": "text",
        "url_path": "text",
        "referrer_domain": "text",
        "utm_source": "text",
        "utm_medium": "text",
        "utm_campaign": "text",
    },
    "session": {
        "session_id": "uuid",
        "os": "text",
        "screen": "text",
        "device": "text",
        "browser": "text",
        "country": "text",
    },
}


def local_name(table: str) -> sql.Identifier:
    return sql.Identifier(SCHEMA, f"umami_{table}")


def column_list(table: str) -> sql.Composed:
    return sql.SQL(", ").join(sql.SQL("{} {}").format(sql.Identifier(name), sql.SQL(kind)) for name, kind in COLUMNS[table].items())


def umami_exists(connection: Connection) -> bool:
    return connection.execute(text("SELECT 1 FROM pg_database WHERE datname = :name"), {"name": UMAMI}).scalar() is not None


def allow_reading(umami: Connection) -> None:
    """Run in Umami's database. Let the reader see the listed columns and nothing else. The caller commits."""
    role = sql.Identifier(UMAMI_READER)
    exists = umami.execute(text("SELECT 1 FROM pg_roles WHERE rolname = :role"), {"role": UMAMI_READER}).scalar()
    if exists is None:
        execute(umami, sql.SQL("CREATE ROLE {} LOGIN").format(role))
    for table, columns in COLUMNS.items():
        execute(umami, sql.SQL("REVOKE ALL ON {} FROM {}").format(sql.Identifier(table), role))
        names = sql.SQL(", ").join(sql.Identifier(name) for name in columns)
        execute(umami, sql.SQL("GRANT SELECT ({}) ON {} TO {}").format(names, sql.Identifier(table), role))


def drop_sources(connection: Connection) -> None:
    """Remove the last run's tables, whichever kind they were, with the views on them."""
    for table in COLUMNS:
        kind = connection.execute(text("SELECT relkind FROM pg_class WHERE oid = to_regclass(:name)"), {"name": f"{SCHEMA}.umami_{table}"}).scalar()
        match kind:
            case "f":
                execute(connection, sql.SQL("DROP FOREIGN TABLE {} CASCADE").format(local_name(table)))
            case "r":
                execute(connection, sql.SQL("DROP TABLE {} CASCADE").format(local_name(table)))
            case _:
                assert kind is None, f"umami_{table} is a table or a foreign table, never {kind}."


def create_foreign_tables(connection: Connection) -> None:
    server = sql.Identifier(UMAMI)
    connection.exec_driver_sql("CREATE EXTENSION IF NOT EXISTS postgres_fdw")
    execute(connection, sql.SQL("DROP SERVER IF EXISTS {} CASCADE").format(server))
    execute(
        connection,
        sql.SQL("CREATE SERVER {} FOREIGN DATA WRAPPER postgres_fdw OPTIONS (host {}, dbname {})").format(server, sql.Literal(SOCKET), sql.Literal(UMAMI)),
    )
    execute(connection, sql.SQL("CREATE USER MAPPING FOR CURRENT_USER SERVER {} OPTIONS (user {})").format(server, sql.Literal(UMAMI_READER)))
    for table in COLUMNS:
        execute(
            connection,
            sql.SQL("CREATE FOREIGN TABLE {} ({}) SERVER {} OPTIONS (schema_name 'public', table_name {})").format(
                local_name(table), column_list(table), server, sql.Literal(table)
            ),
        )


def create_empty_tables(connection: Connection) -> None:
    for table in COLUMNS:
        execute(connection, sql.SQL("CREATE TABLE {} ({})").format(local_name(table), column_list(table)))


def rebuild_traffic(connection: Connection, from_umami: bool) -> None:
    """Build the visit views over Umami's tables, or over empty ones. The caller commits."""
    drop_sources(connection)
    if from_umami:
        create_foreign_tables(connection)
    else:
        create_empty_tables(connection)
    run_script(connection, VIEWS.read_text())
