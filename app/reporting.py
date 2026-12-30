"""The `reporting` schema: the views and catalogue tables the owner's dashboards read.

A migration run drops the views first, so they never hold back a column change. After the migrations,
`rebuild_reporting` creates them again from `app/reporting.sql` and loads the catalogue from the fixtures.
`reporting.excluded_accounts` is the one table that keeps its rows, because the owner fills it by hand.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from sqlalchemy import Column, Connection, Integer, MetaData, String, Table, Text, insert, inspect
from sqlalchemy.dialects.postgresql import ARRAY

from app.practice import Case, Journey


VIEWS = Path(__file__).parent / "reporting.sql"
SCHEMA = "reporting"
SCOPE = "scope"
NO_HISTORY = "No recorded history"

metadata = MetaData(schema=SCHEMA)
excluded_accounts = Table("excluded_accounts", metadata, Column("account_id", String(36), primary_key=True))
catalogue_journeys = Table(
    "catalogue_journeys",
    metadata,
    Column("journey_key", Text, primary_key=True),
    Column("position", Integer, nullable=False),
    Column("title", Text, nullable=False),
    Column("language", Text, nullable=False),
    Column("topics", ARRAY(Text), nullable=False),
)
catalogue_cases = Table(
    "catalogue_cases",
    metadata,
    Column("case_key", Text, primary_key=True),
    Column("journey_key", Text, nullable=False),
    Column("position", Integer, nullable=False),
    Column("title", Text, nullable=False),
    Column("repository", Text, nullable=False),
    Column("language", Text, nullable=False),
    Column("outcome", Text, nullable=False),
)
CATALOGUE = (catalogue_journeys, catalogue_cases)


def view_names(connection: Connection) -> list[str]:
    return inspect(connection).get_view_names(schema=SCHEMA)


def drop_views(connection: Connection) -> None:
    for name in view_names(connection):
        connection.exec_driver_sql(f'DROP VIEW IF EXISTS {SCHEMA}."{name}" CASCADE')


def run_script(connection: Connection, script: str) -> None:
    """Run several statements as one script, which the driver accepts only without parameters."""
    with connection.connection.cursor() as cursor:
        cursor.execute(script)


def outcome_of(case: Case) -> str:
    if case.record is None:
        return NO_HISTORY
    return case.record.outcome_label


def journey_rows(journeys: Sequence[Journey]) -> list[dict[str, object]]:
    return [
        {"journey_key": journey.key, "position": position, "title": journey.title, "language": journey.language, "topics": list(journey.topics)}
        for position, journey in enumerate(journeys, start=1)
    ]


def case_rows(journeys: Sequence[Journey]) -> list[dict[str, object]]:
    return [
        {
            "case_key": case.key,
            "journey_key": journey.key,
            "position": position,
            "title": case.title,
            "repository": case.repository,
            "language": case.language,
            "outcome": outcome_of(case),
        }
        for journey in journeys
        for position, case in enumerate(journey.cases, start=1)
    ]


def rebuild_reporting(connection: Connection, journeys: Sequence[Journey]) -> None:
    """Bring the schema to this release's views and catalogue. The caller commits."""
    assert journeys, "The catalogue holds at least one journey."
    connection.exec_driver_sql(f"CREATE SCHEMA IF NOT EXISTS {SCHEMA}")
    drop_views(connection)
    excluded_accounts.create(connection, checkfirst=True)
    metadata.drop_all(connection, tables=CATALOGUE)
    metadata.create_all(connection, tables=CATALOGUE)
    connection.execute(insert(catalogue_journeys), journey_rows(journeys))
    connection.execute(insert(catalogue_cases), case_rows(journeys))
    run_script(connection, VIEWS.read_text())
