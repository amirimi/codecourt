from pathlib import Path

import yaml
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session
from unidiff.errors import UnidiffParseError

from app.db import Item
from app.diffview import build_files


FIXTURE_PATH = Path(__file__).parent / "fixtures" / "items.yaml"
EXPECTED_CONTEXTS = {"caller", "test", "issue", "history"}
MINIMUM_DIFF_LINES = 40
MAXIMUM_DIFF_LINES = 80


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
        validate_changed_files(item)
        context_keys = {card["key"] for card in item["context_cards"]}
        if context_keys != EXPECTED_CONTEXTS:
            raise RuntimeError(f"{item['slug']} must expose caller, test, issue, and history context.")
        if item["tier"] not in {"VERBATIM", "EXCERPTED"}:
            raise RuntimeError(f"Invalid tier on {item['slug']}.")

    return items


def validate_changed_files(item: dict) -> None:
    files = item["files"]
    slug = item["slug"]

    if not files:
        raise RuntimeError(f"{slug} must name at least one changed file.")
    paths = [changed_file["path"] for changed_file in files]
    if len(set(paths)) != len(paths):
        raise RuntimeError(f"{slug} lists the same path more than once.")

    line_count = sum(len(changed_file["diff"].splitlines()) for changed_file in files)
    if not MINIMUM_DIFF_LINES <= line_count <= MAXIMUM_DIFF_LINES:
        raise RuntimeError(
            f"{slug} has {line_count} diff lines across {len(files)} files; "
            f"expected {MINIMUM_DIFF_LINES}–{MAXIMUM_DIFF_LINES}."
        )

    try:
        build_files(files)
    except (UnidiffParseError, ValueError) as error:
        raise RuntimeError(f"{slug} has a diff the review page cannot render: {error}") from error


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
