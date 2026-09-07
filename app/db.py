from __future__ import annotations

import os
import time
from collections.abc import Generator
from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    create_engine,
    text,
)
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship, sessionmaker


DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+psycopg://licode:licode@database:5432/licode",
)

engine = create_engine(DATABASE_URL)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


class Item(Base):
    __tablename__ = "items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    slug: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, unique=True, nullable=False)
    repository: Mapped[str] = mapped_column(String(160), nullable=False)
    package_names: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    version_context: Mapped[str | None] = mapped_column(String(120))
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    purpose: Mapped[str] = mapped_column(Text, nullable=False)
    language: Mapped[str] = mapped_column(String(20), nullable=False)
    topics: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    tier: Mapped[str] = mapped_column(String(20), nullable=False)
    difficulty_tier: Mapped[int] = mapped_column(Integer, nullable=False)
    classification: Mapped[str] = mapped_column(String(20), nullable=False)
    outcome: Mapped[str] = mapped_column(Text, nullable=False)
    motif: Mapped[str] = mapped_column(String(160), nullable=False)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    commit_url: Mapped[str] = mapped_column(Text, nullable=False)
    provenance_label: Mapped[str] = mapped_column(String(160), nullable=False)
    provenance_placeholder: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    outcome_url: Mapped[str] = mapped_column(Text, nullable=False)
    outcome_link_label: Mapped[str] = mapped_column(String(160), nullable=False)
    comparison_note: Mapped[str] = mapped_column(Text, nullable=False)
    files: Mapped[list[dict[str, str]]] = mapped_column(JSON, nullable=False)
    context_cards: Mapped[list[dict[str, object]]] = mapped_column(JSON, nullable=False)
    argument_for: Mapped[str | None] = mapped_column(Text)
    argument_against: Mapped[str | None] = mapped_column(Text)
    featured: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    judgments: Mapped[list[Judgment]] = relationship(back_populates="item")


class BrowserSession(Base):
    __tablename__ = "sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    direct_dependencies: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    matched_packages: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    manifest_prompt_dismissed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    resume_path: Mapped[str] = mapped_column(Text, default="/weekly", nullable=False)
    shortcut_hint_seen: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    judgments: Mapped[list[Judgment]] = relationship(
        back_populates="session",
        cascade="all, delete-orphan",
    )


class Judgment(Base):
    __tablename__ = "judgments"
    __table_args__ = (UniqueConstraint("session_id", "item_id", name="one_judgment_per_session_item"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    session_id: Mapped[str] = mapped_column(
        ForeignKey("sessions.id", ondelete="CASCADE"),
        nullable=False,
    )
    item_id: Mapped[int] = mapped_column(ForeignKey("items.id"), nullable=False)
    decision: Mapped[str] = mapped_column(String(24), nullable=False)
    reason: Mapped[str | None] = mapped_column(Text)
    confidence: Mapped[int | None] = mapped_column(Integer)
    time_to_judgment_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    opened_contexts: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    selected_lines: Mapped[list[dict[str, object]]] = mapped_column(JSON, default=list, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    item: Mapped[Item] = relationship(back_populates="judgments")
    session: Mapped[BrowserSession] = relationship(back_populates="judgments")


def get_db() -> Generator[Session, None, None]:
    with SessionLocal() as db:
        yield db


def create_schema_with_retry(attempts: int = 30) -> None:
    for attempt in range(attempts):
        try:
            Base.metadata.create_all(engine)
            with engine.begin() as connection:
                connection.execute(
                    text(
                        "ALTER TABLE items ADD COLUMN IF NOT EXISTS "
                        "topics JSON NOT NULL DEFAULT '[]'::json"
                    )
                )
                connection.execute(
                    text(
                        "ALTER TABLE sessions ADD COLUMN IF NOT EXISTS "
                        "direct_dependencies JSON NOT NULL DEFAULT '[]'::json"
                    )
                )
                connection.execute(
                    text(
                        "ALTER TABLE sessions ADD COLUMN IF NOT EXISTS "
                        "manifest_prompt_dismissed BOOLEAN NOT NULL DEFAULT FALSE"
                    )
                )
            return
        except OperationalError:
            if attempt == attempts - 1:
                raise
            time.sleep(1)
