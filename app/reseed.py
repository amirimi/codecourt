"""Reload motifs, items and the seeded team from app/fixtures/items.yaml.

    python -m app.reseed
    python -m app.reseed --discard-activity

The first form migrates and reseeds, and refuses if anyone has saved activity, because removing an item would
remove their calls on it. The second also deletes every owner, account and credential, and is refused in
production so real activity is never wiped.
"""

from __future__ import annotations

import sys

from sqlalchemy import delete, func, select

from app.config import CONFIG
from app.db import Account, Carry, Investigation, InvestigationEvent, Item, Judgment, Motif, Owner, SessionLocal, engine
from app.migrate import migrate
from app.seed import seed_fixture


DISCARD_FLAG = "--discard-activity"


class ReseedRefused(RuntimeError):
    pass


def reseed(discard_activity: bool) -> None:
    migrate(engine)
    with SessionLocal() as db:
        owners = db.scalar(select(func.count()).select_from(Owner).where(Owner.cohort.is_(None))) or 0
        if discard_activity and CONFIG.environment == "production":
            raise ReseedRefused("Discarding activity is refused in production.")
        if owners and not discard_activity:
            raise ReseedRefused(
                f"{owners} guests or accounts have saved activity. Rerun with {DISCARD_FLAG} outside production "
                "to delete it, or leave the fixture as it is."
            )
        db.execute(delete(InvestigationEvent))
        db.execute(delete(Investigation))
        db.execute(delete(Carry))
        db.execute(delete(Judgment))
        db.execute(delete(Item))
        db.execute(delete(Motif))
        db.execute(delete(Owner))
        db.execute(delete(Account))
        db.commit()
        seed_fixture(db)


def main() -> None:
    discard = DISCARD_FLAG in sys.argv[1:]
    try:
        reseed(discard)
    except ReseedRefused as refused:
        print(f"licode-reseed: {refused}", file=sys.stderr)
        raise SystemExit(1) from refused
    print("licode-reseed: reloaded motifs, items and the seeded team from app/fixtures/items.yaml.")


if __name__ == "__main__":
    main()
