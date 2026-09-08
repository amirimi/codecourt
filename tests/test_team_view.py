import os
import time
from uuid import uuid4

import httpx
import psycopg


BASE_URL = "http://127.0.0.1:8000"
COOKIE = "licode_session"


def database_url() -> str:
    return os.environ["DATABASE_URL"].replace("postgresql+psycopg://", "postgresql://")


def wait_for_team(client: httpx.Client) -> dict:
    deadline = time.monotonic() + 10
    while True:
        try:
            response = client.get("/api/team")
            response.raise_for_status()
            return response.json()
        except httpx.ConnectError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.1)


def cohort_rows() -> list[tuple[str, str, bool]]:
    with psycopg.connect(database_url()) as connection:
        return connection.execute(
            "SELECT j.decision, i.classification, i.findings::text LIKE '%\"names_outcome\": true%' "
            "FROM judgments j "
            "JOIN items i ON i.id = j.item_id "
            "JOIN sessions s ON s.id = j.session_id "
            "WHERE s.cohort IS NOT NULL"
        ).fetchall()


def test_every_team_figure_reconciles_with_the_seeded_rows():
    session_id = str(uuid4())
    client = httpx.Client(base_url=BASE_URL, cookies={COOKIE: session_id}, timeout=10)

    try:
        team = wait_for_team(client)
        rows = cohort_rows()

        assert team["call_count"] == len(rows)
        assert team["engineer_count"] > 1
        assert team["call_count"] % team["engineer_count"] == 0

        problems = [row for row in rows if row[1] in {"defect", "rejected"}]
        coverage = team["coverage"]
        assert coverage["problem_calls"] == len(problems)
        assert (
            coverage["both"] + coverage["tool_only"] + coverage["humans_only"] + coverage["neither"]
            == len(problems)
        )
        assert coverage["both"] == sum(
            decision == "request_changes" and by_tool for decision, _, by_tool in problems
        )
        assert coverage["neither"] == sum(
            decision != "request_changes" and not by_tool for decision, _, by_tool in problems
        )

        clean = [row for row in rows if row[1] == "clean"]
        assert team["clean_precision"]["clean_calls"] == len(clean)
        assert team["clean_precision"]["blocked"] == sum(
            decision == "request_changes" for decision, _, _ in clean
        )
        assert team["clean_precision"]["rate"] == round(
            100 * team["clean_precision"]["blocked"] / len(clean)
        )

        assert sum(row["observations"] for row in team["motifs"]) == len(problems)
        for row in team["motifs"]:
            assert row["engineers_missing"] <= row["engineer_count"]
    finally:
        client.close()
        with psycopg.connect(database_url()) as connection:
            connection.execute("DELETE FROM sessions WHERE id = %s", (session_id,))


def test_the_team_view_names_nobody():
    session_id = str(uuid4())
    client = httpx.Client(base_url=BASE_URL, cookies={COOKIE: session_id}, timeout=10)

    try:
        payload = wait_for_team(client)
        serialized = str(payload)
        with psycopg.connect(database_url()) as connection:
            cohort_sessions = connection.execute(
                "SELECT id FROM sessions WHERE cohort IS NOT NULL"
            ).fetchall()
        assert cohort_sessions
        for (identifier,) in cohort_sessions:
            assert identifier not in serialized
    finally:
        client.close()
        with psycopg.connect(database_url()) as connection:
            connection.execute("DELETE FROM sessions WHERE id = %s", (session_id,))
