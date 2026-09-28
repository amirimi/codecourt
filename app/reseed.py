from sqlalchemy import delete

from app.db import (
    BrowserSession,
    Carry,
    Investigation,
    InvestigationEvent,
    Item,
    Judgment,
    Motif,
    SessionLocal,
    create_schema_with_retry,
)
from app.seed import seed_fixture


def reseed() -> None:
    create_schema_with_retry()
    with SessionLocal() as db:
        db.execute(delete(InvestigationEvent))
        db.execute(delete(Investigation))
        db.execute(delete(Carry))
        db.execute(delete(Judgment))
        db.execute(delete(Item))
        db.execute(delete(Motif))
        db.execute(delete(BrowserSession))
        db.commit()
        seed_fixture(db)


if __name__ == "__main__":
    reseed()
    print(
        "Reloaded motifs, items and the seeded team from app/fixtures/items.yaml, "
        "and cleared review sessions and investigations."
    )
