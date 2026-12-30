"""Bring the database to the schema this release needs, then stop. Run it before starting the app.

    python -m app.migrate

A database with an Alembic version upgrades to head. An empty database is created from the baseline and upgraded.
A database created by an earlier release, with CodeCourt's tables but no version, first gets the column alignments
those releases ran at start, is then compared with the frozen baseline, and is stamped at the baseline only if
nothing differs. Any difference stops the run with a report and changes nothing further. The `reporting` schema is then
rebuilt for the dashboards. A PostgreSQL advisory lock keeps two migrators from running at once.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path
from typing import Literal, assert_never

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config as AlembicConfig
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Connection, Engine, inspect, text
from sqlalchemy.exc import OperationalError

from app.db import engine
from app.migrations import baseline
from app.practice import journeys
from app.reporting import rebuild_reporting


ALEMBIC_INI = Path(__file__).resolve().parent.parent / "alembic.ini"
BASELINE_REVISION = "0001_baseline"
MIGRATION_LOCK = 734_104_119
DatabaseState = Literal["versioned", "empty", "unversioned"]


class BaselineMismatch(RuntimeError):
    pass


class DatabaseBehind(RuntimeError):
    pass


def alembic_config(connection: Connection | None) -> AlembicConfig:
    config = AlembicConfig(str(ALEMBIC_INI))
    if connection is not None:
        config.attributes["connection"] = connection
    return config


def head_revision() -> str:
    head = ScriptDirectory.from_config(alembic_config(None)).get_current_head()
    assert head is not None, "The migration scripts define a head revision."
    return head


def database_state(connection: Connection) -> DatabaseState:
    tables = set(inspect(connection).get_table_names())
    if "alembic_version" in tables:
        return "versioned"
    if tables.isdisjoint(baseline.TABLES):
        return "empty"
    return "unversioned"


def baseline_differences(connection: Connection) -> list[str]:
    def ours(_object: object, name: str | None, type_: str, _reflected: bool, _compare_to: object) -> bool:
        return not (type_ == "table" and name == "alembic_version")

    context = MigrationContext.configure(
        connection,
        opts={"compare_type": True, "include_object": ours},
    )
    return [repr(difference) for difference in compare_metadata(context, baseline.metadata)]


def establish_baseline(connection: Connection) -> None:
    for statement in baseline.LEGACY_ALIGNMENTS:
        connection.execute(text(statement))
    differences = baseline_differences(connection)
    if differences:
        connection.rollback()
        report = "\n".join(f"  {difference}" for difference in differences)
        raise BaselineMismatch(f"The existing schema differs from the baseline, so it was not stamped:\n{report}")
    command.stamp(alembic_config(connection), BASELINE_REVISION)
    connection.commit()


def wait_for(target: Engine, attempts: int = 30) -> None:
    for attempt in range(attempts):
        try:
            with target.connect() as connection:
                connection.execute(text("SELECT 1"))
            return
        except OperationalError:
            if attempt == attempts - 1:
                raise
            time.sleep(1)


def migrate(target: Engine) -> str:
    wait_for(target)
    with target.connect() as connection:
        connection.execute(text("SELECT pg_advisory_lock(:key)"), {"key": MIGRATION_LOCK})
        connection.commit()
        try:
            state = database_state(connection)
            match state:
                case "versioned" | "empty":
                    pass
                case "unversioned":
                    establish_baseline(connection)
                case _:
                    assert_never(state)
            command.upgrade(alembic_config(connection), "head")
            connection.commit()
            rebuild_reporting(connection, journeys())
            connection.commit()
            return MigrationContext.configure(connection).get_current_revision() or ""
        finally:
            connection.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": MIGRATION_LOCK})
            connection.commit()


def current_revision(target: Engine) -> str | None:
    with target.connect() as connection:
        return MigrationContext.configure(connection).get_current_revision()


def require_current(target: Engine) -> None:
    """Refuse to serve a database this release has not migrated."""
    wait_for(target)
    current = current_revision(target)
    head = head_revision()
    if current != head:
        raise DatabaseBehind(
            f"The database is at revision {current or 'none'} and this release needs {head}. "
            "Run `python -m app.migrate` before starting the app."
        )


def main() -> None:
    try:
        revision = migrate(engine)
    except BaselineMismatch as mismatch:
        print(f"codecourt-migrate: {mismatch}", file=sys.stderr)
        raise SystemExit(1) from mismatch
    print(f"codecourt-migrate: the database is at {revision}.")


if __name__ == "__main__":
    main()
