"""The dashboards' panels, and their queries with Grafana's placeholders filled in as Grafana would."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path


DASHBOARDS = Path(__file__).parent.parent.parent / "deploy" / "grafana" / "dashboards"
TIME_FILTER = re.compile(r"\$__timeFilter\(([a-z_.]+)\)")
VARIABLE = re.compile(r"\$\{([a-z]+)\}")


@dataclass(frozen=True)
class Panel:
    board: str
    title: str
    datasource: str
    query: str
    target: dict


def boards() -> dict[str, dict]:
    return {path.stem: json.loads(path.read_text()) for path in sorted(DASHBOARDS.glob("*.json"))}


def with_variables(query: str, board: dict) -> str:
    chosen = {variable["name"]: variable["current"]["value"] for variable in board["templating"]["list"]}
    return VARIABLE.sub(lambda match: chosen[match.group(1)], query)


def panels() -> list[Panel]:
    return [
        Panel(name, panel["title"], panel["datasource"]["uid"], with_variables(panel["targets"][0]["rawSql"], board), panel["targets"][0])
        for name, board in boards().items()
        for panel in board["panels"]
    ]


def over(query: str, starts: datetime, ends: datetime) -> str:
    first, last = f"'{starts.isoformat()}'", f"'{ends.isoformat()}'"
    filtered = TIME_FILTER.sub(rf"\1 BETWEEN {first} AND {last}", query)
    return filtered.replace("$__timeFrom()", first).replace("$__timeTo()", last)
