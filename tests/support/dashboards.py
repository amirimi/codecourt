"""The dashboards' panels, and their queries with Grafana's placeholders filled in as Grafana would."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from app.practice import journeys


DASHBOARDS = Path(__file__).parent.parent.parent / "deploy" / "grafana" / "dashboards"
SYSTEM = DASHBOARDS.parent / "system" / "dashboards"
TIME_FILTER = re.compile(r"\$__timeFilter\(([a-z_.]+)\)")
VARIABLE = re.compile(r"\$\{([a-z]+)\}")


@dataclass(frozen=True)
class Panel:
    board: str
    title: str
    datasource: str
    query: str
    target: dict


def boards(folder: Path = DASHBOARDS) -> dict[str, dict]:
    return {path.stem: json.loads(path.read_text()) for path in sorted(folder.glob("*.json"))}


def drawn(board: dict) -> list[dict]:
    """A dashboard's panels, those inside a collapsed row included and the rows themselves left out."""
    within = [panel for row in board["panels"] if row["type"] == "row" for panel in row["panels"]]
    return [panel for panel in (*board["panels"], *within) if panel["type"] != "row"]


def with_variables(query: str, board: dict, case_key: str) -> str:
    """Fill in a list variable with its first choice, and the case picker with this case."""
    chosen = {"case": case_key}
    chosen |= {variable["name"]: variable["current"]["value"] for variable in board["templating"]["list"] if variable["type"] == "custom"}
    return VARIABLE.sub(lambda match: chosen[match.group(1)], query)


def panels(case_key: str = journeys()[0].cases[0].key) -> list[Panel]:
    return [
        Panel(name, panel["title"], panel["datasource"]["uid"], with_variables(panel["targets"][0]["rawSql"], board, case_key), panel["targets"][0])
        for name, board in boards().items()
        for panel in board["panels"]
    ]


def over(query: str, starts: datetime, ends: datetime) -> str:
    first, last = f"'{starts.isoformat()}'", f"'{ends.isoformat()}'"
    filtered = TIME_FILTER.sub(rf"\1 BETWEEN {first} AND {last}", query)
    return filtered.replace("$__timeFrom()", first).replace("$__timeTo()", last)
