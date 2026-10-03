from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

import yaml
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session
from unidiff.errors import UnidiffParseError

from app.db import Item, Judgment, Motif, Owner
from app.filtering import TOPIC_TAXONOMY
from app.patches import validate_paths
from app.payloads import ORDINALS
from app.review import DECISIONS


FIXTURE_PATH = Path(__file__).parent / "fixtures" / "items.yaml"
CLASSIFICATIONS = {"defect", "clean", "rejected", "unresolved"}
INTRODUCTION_LIMITS = {"question": 120, "situation": 400, "area": 40, "background": 160}
HIT_WEIGHTS = {"likely", "subtle"}
COHORT_EPOCH = datetime(2026, 2, 2, 9, 0, tzinfo=timezone.utc)


def load_fixture() -> dict:
    fixture = yaml.safe_load(FIXTURE_PATH.read_text())
    motifs = fixture["motifs"]
    items = fixture["items"]
    team = fixture["team"]

    validate_motifs(motifs)
    validate_items(items, {motif["key"] for motif in motifs})
    validate_start_here(fixture["start_here"], items)
    validate_team(team, {item["slug"] for item in items})
    return fixture


def validate_motifs(motifs: list[dict]) -> None:
    if not motifs:
        raise RuntimeError("The fixture must define at least one motif.")
    keys = [motif["key"] for motif in motifs]
    if len(keys) != len(set(keys)):
        raise RuntimeError("Motif keys must be unique.")
    for motif in motifs:
        if not motif["command"].strip():
            raise RuntimeError(f"Motif {motif['key']} must carry a starting command.")
        if not motif["hits"]:
            raise RuntimeError(f"Motif {motif['key']} must describe what a hit looks like.")
        for hit in motif["hits"]:
            if hit["weight"] not in HIT_WEIGHTS:
                raise RuntimeError(f"Motif {motif['key']} has an unknown hit weight.")


def validate_items(items: list[dict], motif_keys: set[str]) -> None:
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
        validate_findings(item)
        if item["motif_key"] not in motif_keys:
            raise RuntimeError(f"{item['slug']} names an unknown motif.")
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
        if "introduction" in item:
            validate_introduction(item["slug"], item["introduction"])
        if item.get("provenance_placeholder"):
            raise RuntimeError(f"{item['slug']} must use working provenance, not a placeholder.")
        for link in ("commit_url", "outcome_url"):
            if not item[link].startswith("https://"):
                raise RuntimeError(f"{item['slug']} has an invalid {link}.")


def validate_introduction(slug: str, introduction: dict) -> None:
    if set(introduction) != set(INTRODUCTION_LIMITS):
        raise RuntimeError(f"{slug} needs exactly {sorted(INTRODUCTION_LIMITS)} in its introduction.")
    for field, limit in INTRODUCTION_LIMITS.items():
        value = introduction[field]
        if not isinstance(value, str) or not value.strip() or len(value) > limit:
            raise RuntimeError(f"{slug} needs an introduction {field} of 1 to {limit} characters.")


def validate_start_here(picks: list[dict], items: list[dict]) -> None:
    """One recommended first case per language, each an existing case written in that language."""
    if not picks:
        raise RuntimeError("The fixture must recommend at least one case to start with.")
    languages = {item["slug"]: item["language"] for item in items}
    seen: set[str] = set()
    for pick in picks:
        slug = pick["item"]
        language = pick["language"]
        if slug not in languages:
            raise RuntimeError(f"The {language} start case names an unknown case, {slug}.")
        if languages[slug] != language:
            raise RuntimeError(f"The {language} start case {slug} is written in {languages[slug]}.")
        if language in seen:
            raise RuntimeError(f"{language} is recommended more than once.")
        if not pick["reason"].strip():
            raise RuntimeError(f"The {language} start case needs a reason to try it.")
        seen.add(language)


def validate_findings(item: dict) -> None:
    slug = item["slug"]
    findings = item["findings"]
    if not findings:
        raise RuntimeError(f"{slug} must carry at least one machine finding.")
    keys = [finding["key"] for finding in findings]
    if len(keys) != len(set(keys)):
        raise RuntimeError(f"{slug} repeats a finding key.")
    if len(findings) > len(ORDINALS):
        raise RuntimeError(f"{slug} carries more findings than the reveal can name in order.")
    if not item["silence"].strip():
        raise RuntimeError(f"{slug} must name one thing the tool did not flag.")

    diagnosis = item["diagnosis"]
    named = diagnosis["finding"]
    if named is not None and named not in keys:
        raise RuntimeError(f"{slug} diagnoses a finding it does not carry.")
    for decision in DECISIONS:
        branch = diagnosis[decision]
        if not branch["held"].strip() or not branch["missed"].strip():
            raise RuntimeError(f"{slug} is missing a diagnosis for {decision}.")


def validate_team(team: dict, slugs: set[str]) -> None:
    engineer_count = team["engineer_count"]
    if engineer_count < 2:
        raise RuntimeError("A team needs more than one engineer to be a team.")
    covered = {call["item"] for call in team["calls"]}
    if covered != slugs:
        raise RuntimeError("Every fixture item needs one team call row.")
    for call in team["calls"]:
        decisions = call["decisions"]
        if len(decisions) != engineer_count:
            raise RuntimeError(f"{call['item']} needs one decision per engineer.")
        unknown = set(decisions) - set(DECISIONS)
        if unknown:
            raise RuntimeError(f"{call['item']} has unknown decisions: {sorted(unknown)}.")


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


def upsert(db: Session, model, values: dict, index_elements: list) -> None:
    statement = insert(model).values(**values)
    columns = [column.name for column in model.__table__.columns]
    keys = {element.name for element in index_elements}
    db.execute(
        statement.on_conflict_do_update(
            index_elements=index_elements,
            set_={
                name: getattr(statement.excluded, name)
                for name in columns
                if name not in keys and name in values
            },
        )
    )


def seed_motifs(db: Session, motifs: list[dict]) -> None:
    for sort_order, motif in enumerate(motifs, start=1):
        upsert(db, Motif, {**motif, "sort_order": sort_order}, [Motif.key])


def seed_items(db: Session, items: list[dict], picks: list[dict]) -> None:
    ranks = {pick["item"]: (rank, pick["reason"]) for rank, pick in enumerate(picks, start=1)}
    for item in items:
        rank, reason = ranks.get(item["slug"], (None, None))
        values = {
            **item,
            "introduction": item.get("introduction"),
            "start_here_rank": rank,
            "start_here_reason": reason,
        }
        upsert(db, Item, values, [Item.id])


def cohort_owner_id(cohort: str, index: int) -> str:
    return str(uuid5(NAMESPACE_URL, f"licode://cohort/{cohort}/engineer/{index}"))


def seed_team(db: Session, team: dict) -> None:
    """Write the cohort as real owners and judgments so every team figure is a query.

    Cohort owners never receive a credential, and authentication refuses any that claims one, so nobody can act
    as a seeded engineer even though their ids are derivable from this fixture.
    """
    cohort = team["cohort"]
    owner_ids = [cohort_owner_id(cohort, index) for index in range(team["engineer_count"])]
    for index, owner_id in enumerate(owner_ids):
        created_at = COHORT_EPOCH + timedelta(days=index)
        upsert(
            db,
            Owner,
            {
                "id": owner_id,
                "created_at": created_at,
                "last_seen_at": created_at,
                "direct_dependencies": [],
                "matched_packages": [],
                "manifest_prompt_dismissed": True,
                "resume_path": "/",
                "shortcut_hint_seen": True,
                "cohort": cohort,
            },
            [Owner.id],
        )

    item_ids = dict(db.execute(select(Item.slug, Item.id)).all())
    for day, call in enumerate(team["calls"]):
        item_id = item_ids[call["item"]]
        for index, decision in enumerate(call["decisions"]):
            owner_id = owner_ids[index]
            upsert(
                db,
                Judgment,
                {
                    "id": str(uuid5(NAMESPACE_URL, f"licode://cohort/{owner_id}/{call['item']}")),
                    "session_id": owner_id,
                    "item_id": item_id,
                    "decision": decision,
                    "reason": None,
                    "confidence": None,
                    "findings_read": True,
                    "time_to_judgment_ms": 0,
                    "opened_contexts": [],
                    "selected_lines": [],
                    "created_at": COHORT_EPOCH + timedelta(days=day, minutes=index * 7),
                },
                [Judgment.id],
            )


def seed_fixture(db: Session) -> None:
    fixture = load_fixture()
    seed_motifs(db, fixture["motifs"])
    seed_items(db, fixture["items"], fixture["start_here"])
    db.flush()
    seed_team(db, fixture["team"])
    db.commit()

    item_count = db.scalar(select(func.count()).select_from(Item))
    if item_count != len(fixture["items"]):
        raise RuntimeError(
            "Database contains items outside the fixture; run the documented fixture reseed command."
        )
