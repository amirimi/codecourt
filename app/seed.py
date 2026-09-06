from pathlib import Path

import yaml
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.db import Item


FIXTURE_PATH = Path(__file__).parent / "fixtures" / "items.yaml"
EXPECTED_CONTEXTS = {"caller", "test", "issue", "history"}


def load_items() -> list[dict]:
    fixture = yaml.safe_load(FIXTURE_PATH.read_text())
    items = fixture["items"]

    if len(items) != 8:
        raise RuntimeError("The prototype must contain exactly eight fixture items.")
    if [item["classification"] for item in items].count("defect") != 3:
        raise RuntimeError("Fixtures must contain exactly three defect items.")
    if [item["classification"] for item in items].count("clean") != 3:
        raise RuntimeError("Fixtures must contain exactly three clean items.")
    if [item["classification"] for item in items].count("rejected") != 2:
        raise RuntimeError("Fixtures must contain exactly two rejected items.")

    for item in items:
        line_count = len(item["diff"].splitlines())
        if not 40 <= line_count <= 80:
            raise RuntimeError(f"{item['slug']} has {line_count} diff lines; expected 40–80.")
        context_keys = {card["key"] for card in item["context_cards"]}
        if context_keys != EXPECTED_CONTEXTS:
            raise RuntimeError(f"{item['slug']} must expose caller, test, issue, and history context.")
        if item["tier"] not in {"VERBATIM", "EXCERPTED"}:
            raise RuntimeError(f"Invalid tier on {item['slug']}.")

    return items


def seed_items(db: Session) -> None:
    items = load_items()
    columns = [column.name for column in Item.__table__.columns]

    for values in items:
        statement = insert(Item).values(**values)
        statement = statement.on_conflict_do_update(
            index_elements=[Item.id],
            set_={name: getattr(statement.excluded, name) for name in columns if name != "id"},
        )
        db.execute(statement)
    db.commit()

    item_count = db.scalar(select(func.count()).select_from(Item))
    if item_count != 8:
        raise RuntimeError("Database contains items outside the eight-item fixture; reset it with docker compose down -v.")
