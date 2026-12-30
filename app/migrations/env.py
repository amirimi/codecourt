from alembic import context
from sqlalchemy import Connection

from app.db import Base, engine
from app.reporting import drop_views


def run(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=Base.metadata, compare_type=True)
    with context.begin_transaction():
        drop_views(connection)
        context.run_migrations()


def run_migrations_online() -> None:
    shared = context.config.attributes.get("connection")
    if shared is not None:
        run(shared)
        return
    with engine.connect() as connection:
        run(connection)


if context.is_offline_mode():
    raise RuntimeError("CodeCourt migrations run online against the configured database.")
run_migrations_online()
