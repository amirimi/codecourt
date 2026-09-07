from sqlalchemy import delete

from app.db import BrowserSession, Item, Judgment, SessionLocal, create_schema_with_retry
from app.seed import seed_items


def reseed() -> None:
    create_schema_with_retry()
    with SessionLocal() as db:
        db.execute(delete(Judgment))
        db.execute(delete(Item))
        db.execute(delete(BrowserSession))
        db.commit()
        seed_items(db)


if __name__ == "__main__":
    reseed()
    print("Reloaded items from app/fixtures/items.yaml and cleared review sessions.")
