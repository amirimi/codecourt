from pathlib import Path

import yaml
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session
from unidiff.errors import UnidiffParseError

from app.db import Item
from app.filtering import TOPIC_TAXONOMY
from app.patches import validate_paths


FIXTURE_PATH = Path(__file__).parent / "fixtures" / "items.yaml"
CLASSIFICATIONS = {"defect", "clean", "rejected", "unresolved"}


def load_items() -> list[dict]:
    fixture = yaml.safe_load(FIXTURE_PATH.read_text())
    items = fixture["items"]

    if not items:
        raise RuntimeError("The fixture must contain at least one review item.")
    for key in ("id", "slug", "sort_order"):
        values = [item[key] for item in items]
        if len(values) != len(set(values)):
            raise RuntimeError(f"Fixture values for {key} must be unique.")

    clean_share = sum(item["classification"] == "clean" for item in items) / len(items)
    if not 0.3 <= clean_share <= 0.5:
        raise RuntimeError("Roughly 40% of fixture items must be clean counterparts.")

    for item in items:
        validate_changed_files(item)
        if not isinstance(item["motif"], str) or not item["motif"].strip():
            raise RuntimeError(f"{item['slug']} must have exactly one non-empty motif.")
        context_keys = [card["key"] for card in item["context_cards"]]
        if not context_keys or len(context_keys) != len(set(context_keys)):
            raise RuntimeError(f"{item['slug']} must expose uniquely keyed context cards.")
        topics = item["topics"]
        if not topics or len(topics) != len(set(topics)):
            raise RuntimeError(f"{item['slug']} must have one or more unique topics.")
        unknown_topics = set(topics) - set(TOPIC_TAXONOMY)
        if unknown_topics:
            raise RuntimeError(f"{item['slug']} has unknown topics: {sorted(unknown_topics)}.")
        if item["tier"] not in {"VERBATIM", "EXCERPTED"}:
            raise RuntimeError(f"Invalid tier on {item['slug']}.")
        if item["difficulty_tier"] not in {1, 2, 3}:
            raise RuntimeError(f"Invalid difficulty tier on {item['slug']}.")
        if item["classification"] not in CLASSIFICATIONS:
            raise RuntimeError(f"Invalid classification on {item['slug']}.")
        if item.get("provenance_placeholder"):
            raise RuntimeError(f"{item['slug']} must use working provenance, not a placeholder.")
        for link in ("commit_url", "outcome_url"):
            if not item[link].startswith("https://"):
                raise RuntimeError(f"{item['slug']} has an invalid {link}.")

    return items


def validate_changed_files(item: dict) -> None:
    files = item["files"]
    slug = item["slug"]

    if not files:
        raise RuntimeError(f"{slug} must name at least one changed file.")
    paths = [changed_file["path"] for changed_file in files]
    if len(set(paths)) != len(paths):
        raise RuntimeError(f"{slug} lists the same path more than once.")

    try:
        validate_paths(files)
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
    if item_count != len(items):
        raise RuntimeError(
            "Database contains items outside the fixture; run the documented fixture reseed command."
        )
