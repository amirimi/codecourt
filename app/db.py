from __future__ import annotations

from collections.abc import Generator
from datetime import date, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    create_engine,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship, sessionmaker

from app.config import CONFIG


engine = create_engine(CONFIG.database_url)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


class Motif(Base):
    __tablename__ = "motifs"

    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    sort_order: Mapped[int] = mapped_column(Integer, unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(160), unique=True, nullable=False)
    move: Mapped[str] = mapped_column(Text, nullable=False)
    move_note: Mapped[str] = mapped_column(Text, nullable=False)
    command: Mapped[str] = mapped_column(Text, nullable=False)
    hits: Mapped[list[dict[str, str]]] = mapped_column(JSON, nullable=False)

    items: Mapped[list[Item]] = relationship(back_populates="motif")
    carries: Mapped[list[Carry]] = relationship(back_populates="motif")


class Item(Base):
    __tablename__ = "items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    slug: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, unique=True, nullable=False)
    repository: Mapped[str] = mapped_column(String(160), nullable=False)
    version_context: Mapped[str | None] = mapped_column(String(120))
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    purpose: Mapped[str] = mapped_column(Text, nullable=False)
    language: Mapped[str] = mapped_column(String(20), nullable=False)
    topics: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    tags: Mapped[list[str]] = mapped_column(JSON, nullable=False, server_default="[]")
    tier: Mapped[str] = mapped_column(String(20), nullable=False)
    difficulty_tier: Mapped[int] = mapped_column(Integer, nullable=False)
    classification: Mapped[str] = mapped_column(String(20), nullable=False)
    outcome: Mapped[str] = mapped_column(Text, nullable=False)
    motif_key: Mapped[str] = mapped_column(ForeignKey("motifs.key"), nullable=False)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    commit_url: Mapped[str] = mapped_column(Text, nullable=False)
    provenance_label: Mapped[str] = mapped_column(String(160), nullable=False)
    provenance_placeholder: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    outcome_url: Mapped[str] = mapped_column(Text, nullable=False)
    outcome_link_label: Mapped[str] = mapped_column(String(160), nullable=False)
    comparison_note: Mapped[str] = mapped_column(Text, nullable=False)
    files: Mapped[list[dict[str, str]]] = mapped_column(JSON, nullable=False)
    context_cards: Mapped[list[dict[str, object]]] = mapped_column(JSON, nullable=False)
    findings: Mapped[list[dict[str, object]]] = mapped_column(JSON, nullable=False)
    silence: Mapped[str] = mapped_column(Text, nullable=False)
    diagnosis: Mapped[dict[str, object]] = mapped_column(JSON, nullable=False)
    argument_for: Mapped[str | None] = mapped_column(Text)
    argument_against: Mapped[str | None] = mapped_column(Text)
    featured: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    introduction: Mapped[dict[str, str] | None] = mapped_column(JSON)
    correction: Mapped[str | None] = mapped_column(Text)

    motif: Mapped[Motif] = relationship(back_populates="items")
    judgments: Mapped[list[Judgment]] = relationship(back_populates="item")
    carries: Mapped[list[Carry]] = relationship(back_populates="item")

    @property
    def motif_name(self) -> str:
        return self.motif.name


class Account(Base):
    """A person, reached through one identity per sign-in provider. Email, name and photo are profile only."""

    __tablename__ = "accounts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    email: Mapped[str | None] = mapped_column(Text)
    name: Mapped[str | None] = mapped_column(Text)
    picture_url: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_sign_in_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    onboarded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    owner: Mapped[Owner | None] = relationship(back_populates="account")
    identities: Mapped[list[AccountIdentity]] = relationship(
        back_populates="account",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="AccountIdentity.created_at",
    )
    tags: Mapped[list[AccountTag]] = relationship(
        back_populates="account",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="AccountTag.tag",
    )


class AccountTag(Base):
    """One topic an account chose to practise, as a canonical tag in GitHub's topic format."""

    __tablename__ = "account_tags"

    account_id: Mapped[str] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE", name="account_tags_account_id_fkey"),
        primary_key=True,
    )
    tag: Mapped[str] = mapped_column(String(50), primary_key=True)

    account: Mapped[Account] = relationship(back_populates="tags")


class TopicCount(Base):
    """How many public repositories on GitHub carry one topic, as repository search last answered. Every account shares
    it, and it describes no person."""

    __tablename__ = "topic_counts"

    tag: Mapped[str] = mapped_column(String(50), primary_key=True)
    repositories: Mapped[int] = mapped_column(Integer, nullable=False)
    counted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class AccountIdentity(Base):
    """One provider's issuer and subject for an account. A provider's identity reaches exactly one account."""

    __tablename__ = "account_identities"
    __table_args__ = (
        UniqueConstraint("issuer", "subject", name="one_account_per_identity"),
        UniqueConstraint("account_id", "provider", name="one_identity_per_provider"),
        CheckConstraint("provider IN ('google', 'github')", name="account_identities_provider"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    account_id: Mapped[str] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE", name="account_identities_account_id_fkey"),
        nullable=False,
    )
    provider: Mapped[str] = mapped_column(String(20), nullable=False)
    issuer: Mapped[str] = mapped_column(Text, nullable=False)
    subject: Mapped[str] = mapped_column(String(255), nullable=False)
    login: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_sign_in_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    account: Mapped[Account] = relationship(back_populates="identities")
    snapshot: Mapped[GitHubSnapshot | None] = relationship(
        back_populates="identity",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class GitHubSnapshot(Base):
    """A GitHub identity's public repositories as last read at sign-in. Each read replaces the row."""

    __tablename__ = "github_snapshots"

    identity_id: Mapped[str] = mapped_column(
        ForeignKey("account_identities.id", ondelete="CASCADE", name="github_snapshots_identity_id_fkey"),
        primary_key=True,
    )
    public_repos: Mapped[int] = mapped_column(Integer, nullable=False)
    repositories: Mapped[list[dict[str, object]]] = mapped_column(JSON, nullable=False)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    dependencies_read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    identity: Mapped[AccountIdentity] = relationship(back_populates="snapshot")


class Owner(Base):
    """Whoever personal records belong to: one guest browser, or one account.

    The table predates accounts and keeps its original name, `sessions`, and the foreign keys that point at it
    keep theirs, `session_id`, so earlier releases still run against this schema. An owner is never a credential.
    Requests authenticate with an `AuthSession`, which names the owner it acts for.
    """

    __tablename__ = "sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    resume_path: Mapped[str] = mapped_column(Text, default="/", nullable=False)
    cohort: Mapped[str | None] = mapped_column(String(60))
    account_id: Mapped[str | None] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE", name="sessions_account_id_fkey"),
        unique=True,
    )

    account: Mapped[Account | None] = relationship(back_populates="owner")
    judgments: Mapped[list[Judgment]] = relationship(
        back_populates="owner",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    carries: Mapped[list[Carry]] = relationship(
        back_populates="owner",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    investigations: Mapped[list[Investigation]] = relationship(
        back_populates="owner",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    interactions: Mapped[list[InteractionRecord]] = relationship(
        back_populates="owner",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    case_attempts: Mapped[list[CaseAttempt]] = relationship(
        back_populates="owner",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    case_reports: Mapped[list[CaseReport]] = relationship(
        back_populates="owner",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class AuthSession(Base):
    """One revocable credential. The browser holds a random token and the server keeps only its SHA-256."""

    __tablename__ = "auth_sessions"
    __table_args__ = (CheckConstraint("kind IN ('guest', 'account')", name="auth_session_kind"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    owner_id: Mapped[str] = mapped_column(
        ForeignKey("sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    kind: Mapped[str] = mapped_column(String(12), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    idle_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    absolute_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Judgment(Base):
    __tablename__ = "judgments"
    __table_args__ = (UniqueConstraint("session_id", "item_id", name="one_judgment_per_session_item"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    owner_id: Mapped[str] = mapped_column(
        "session_id",
        ForeignKey("sessions.id", ondelete="CASCADE"),
        nullable=False,
    )
    item_id: Mapped[int] = mapped_column(ForeignKey("items.id"), nullable=False)
    decision: Mapped[str] = mapped_column(String(24), nullable=False)
    reason: Mapped[str | None] = mapped_column(Text)
    confidence: Mapped[int | None] = mapped_column(Integer)
    findings_read: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    time_to_judgment_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    opened_contexts: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    selected_lines: Mapped[list[dict[str, object]]] = mapped_column(JSON, default=list, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    item: Mapped[Item] = relationship(back_populates="judgments")
    owner: Mapped[Owner] = relationship(back_populates="judgments")


class Carry(Base):
    __tablename__ = "carries"
    __table_args__ = (UniqueConstraint("session_id", "motif_key", name="one_carry_per_session_motif"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    owner_id: Mapped[str] = mapped_column(
        "session_id",
        ForeignKey("sessions.id", ondelete="CASCADE"),
        nullable=False,
    )
    item_id: Mapped[int] = mapped_column(ForeignKey("items.id"), nullable=False)
    motif_key: Mapped[str] = mapped_column(ForeignKey("motifs.key"), nullable=False)
    outcome: Mapped[str] = mapped_column(String(24), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    owner: Mapped[Owner] = relationship(back_populates="carries")
    item: Mapped[Item] = relationship(back_populates="carries")
    motif: Mapped[Motif] = relationship(back_populates="carries")


class Investigation(Base):
    __tablename__ = "investigations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    owner_id: Mapped[str] = mapped_column(
        "session_id",
        ForeignKey("sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    case_key: Mapped[str] = mapped_column(String(80), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    owner: Mapped[Owner] = relationship(back_populates="investigations")
    events: Mapped[list[InvestigationEvent]] = relationship(
        back_populates="investigation",
        cascade="all, delete-orphan",
        order_by="InvestigationEvent.seq",
    )


class InvestigationEvent(Base):
    """One immutable entry in an investigation's log. Rows are inserted and never updated."""

    __tablename__ = "investigation_events"
    __table_args__ = (UniqueConstraint("investigation_id", "seq", name="one_event_per_position"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    investigation_id: Mapped[str] = mapped_column(
        ForeignKey("investigations.id", ondelete="CASCADE"),
        nullable=False,
    )
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    kind: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    payload: Mapped[dict[str, object]] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    investigation: Mapped[Investigation] = relationship(back_populates="events")


def get_db() -> Generator[Session, None, None]:
    with SessionLocal() as db:
        yield db


class InteractionRecord(Base):
    """One step a person took through LiCode, kept for discovery. No address, agent or free text is stored."""

    __tablename__ = "interaction_records"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    owner_id: Mapped[str] = mapped_column(
        "session_id",
        ForeignKey("sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    subject: Mapped[str | None] = mapped_column(String(120))
    detail: Mapped[dict[str, object]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)

    owner: Mapped[Owner] = relationship(back_populates="interactions")


class CaseAttempt(Base):
    """One submitted answer to a case. `number` 1 is the first attempt and is never replaced.

    The page names each submission with `client_id`, so a repeated request returns the stored attempt. `seen_at` and
    `local_date` are stamped once, when the page reports that the feedback was shown. A case is complete once any of
    its attempts has been seen.
    """

    __tablename__ = "case_attempts"
    __table_args__ = (
        UniqueConstraint("session_id", "client_id", name="one_attempt_per_submission"),
        UniqueConstraint("session_id", "case_key", "number", name="one_attempt_per_position"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    owner_id: Mapped[str] = mapped_column(
        "session_id",
        ForeignKey("sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    client_id: Mapped[str] = mapped_column(String(36), nullable=False)
    case_key: Mapped[str] = mapped_column(String(80), nullable=False)
    number: Mapped[int] = mapped_column(Integer, nullable=False)
    answer_key: Mapped[str] = mapped_column(String(80), nullable=False)
    correct: Mapped[bool] = mapped_column(Boolean, nullable=False)
    hint_open: Mapped[bool] = mapped_column(Boolean, nullable=False)
    opened_views: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    elapsed_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    local_date: Mapped[date | None] = mapped_column(Date)
    timezone: Mapped[str | None] = mapped_column(String(64))

    owner: Mapped[Owner] = relationship(back_populates="case_attempts")


class CaseReport(Base):
    """One learner's disagreement with a case, tied to the practice judgment or case attempt it followed.

    Exactly one of `judgment_id` and `attempt_id` is set, and each submission holds at most one report. Sending again
    replaces the reason and note in place.
    """

    __tablename__ = "case_reports"
    __table_args__ = (
        CheckConstraint("(judgment_id IS NULL) <> (attempt_id IS NULL)", name="case_report_names_one_submission"),
        CheckConstraint(
            "reason IN ('record_wrong', 'several_answers', 'too_much_context', 'other')", name="case_report_reason"
        ),
        UniqueConstraint("judgment_id", name="one_report_per_judgment"),
        UniqueConstraint("attempt_id", name="one_report_per_attempt"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    owner_id: Mapped[str] = mapped_column(
        "session_id",
        ForeignKey("sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    judgment_id: Mapped[str | None] = mapped_column(ForeignKey("judgments.id", ondelete="CASCADE"))
    attempt_id: Mapped[str | None] = mapped_column(ForeignKey("case_attempts.id", ondelete="CASCADE"))
    reason: Mapped[str] = mapped_column(String(24), nullable=False)
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    owner: Mapped[Owner] = relationship(back_populates="case_reports")
