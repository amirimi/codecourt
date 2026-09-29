"""The schema as release 1b664b7 created it, frozen so the baseline migration and legacy checks share one copy.

Constraint names are the ones PostgreSQL gave the unnamed constraints that `create_all` emitted, so a database
created by that release compares equal to one created by the baseline migration. Never edit this module. Change
the schema with a new revision instead.
"""

from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Integer,
    MetaData,
    PrimaryKeyConstraint,
    String,
    Table,
    Text,
    UniqueConstraint,
)


metadata = MetaData()

motifs = Table(
    "motifs",
    metadata,
    Column("key", String(80), nullable=False),
    Column("sort_order", Integer, nullable=False),
    Column("name", String(160), nullable=False),
    Column("move", Text, nullable=False),
    Column("move_note", Text, nullable=False),
    Column("command", Text, nullable=False),
    Column("hits", JSON, nullable=False),
    PrimaryKeyConstraint("key", name="motifs_pkey"),
    UniqueConstraint("sort_order", name="motifs_sort_order_key"),
    UniqueConstraint("name", name="motifs_name_key"),
)

items = Table(
    "items",
    metadata,
    Column("id", Integer, nullable=False),
    Column("slug", String(100), nullable=False),
    Column("sort_order", Integer, nullable=False),
    Column("repository", String(160), nullable=False),
    Column("package_names", JSON, nullable=False),
    Column("version_context", String(120)),
    Column("title", String(240), nullable=False),
    Column("purpose", Text, nullable=False),
    Column("language", String(20), nullable=False),
    Column("topics", JSON, nullable=False),
    Column("tier", String(20), nullable=False),
    Column("difficulty_tier", Integer, nullable=False),
    Column("classification", String(20), nullable=False),
    Column("outcome", Text, nullable=False),
    Column("motif_key", String(80), nullable=False),
    Column("explanation", Text, nullable=False),
    Column("commit_url", Text, nullable=False),
    Column("provenance_label", String(160), nullable=False),
    Column("provenance_placeholder", Boolean, nullable=False),
    Column("outcome_url", Text, nullable=False),
    Column("outcome_link_label", String(160), nullable=False),
    Column("comparison_note", Text, nullable=False),
    Column("files", JSON, nullable=False),
    Column("context_cards", JSON, nullable=False),
    Column("findings", JSON, nullable=False),
    Column("silence", Text, nullable=False),
    Column("diagnosis", JSON, nullable=False),
    Column("argument_for", Text),
    Column("argument_against", Text),
    Column("featured", Boolean, nullable=False),
    PrimaryKeyConstraint("id", name="items_pkey"),
    UniqueConstraint("slug", name="items_slug_key"),
    UniqueConstraint("sort_order", name="items_sort_order_key"),
    ForeignKeyConstraint(["motif_key"], ["motifs.key"], name="items_motif_key_fkey"),
)

sessions = Table(
    "sessions",
    metadata,
    Column("id", String(36), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("last_seen_at", DateTime(timezone=True), nullable=False),
    Column("direct_dependencies", JSON, nullable=False),
    Column("matched_packages", JSON, nullable=False),
    Column("manifest_prompt_dismissed", Boolean, nullable=False),
    Column("resume_path", Text, nullable=False),
    Column("shortcut_hint_seen", Boolean, nullable=False),
    Column("cohort", String(60)),
    PrimaryKeyConstraint("id", name="sessions_pkey"),
)

judgments = Table(
    "judgments",
    metadata,
    Column("id", String(36), nullable=False),
    Column("session_id", String(36), nullable=False),
    Column("item_id", Integer, nullable=False),
    Column("decision", String(24), nullable=False),
    Column("reason", Text),
    Column("confidence", Integer),
    Column("findings_read", Boolean, nullable=False),
    Column("time_to_judgment_ms", Integer, nullable=False),
    Column("opened_contexts", JSON, nullable=False),
    Column("selected_lines", JSON, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    PrimaryKeyConstraint("id", name="judgments_pkey"),
    UniqueConstraint("session_id", "item_id", name="one_judgment_per_session_item"),
    ForeignKeyConstraint(["session_id"], ["sessions.id"], name="judgments_session_id_fkey", ondelete="CASCADE"),
    ForeignKeyConstraint(["item_id"], ["items.id"], name="judgments_item_id_fkey"),
)

carries = Table(
    "carries",
    metadata,
    Column("id", String(36), nullable=False),
    Column("session_id", String(36), nullable=False),
    Column("item_id", Integer, nullable=False),
    Column("motif_key", String(80), nullable=False),
    Column("outcome", String(24), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    PrimaryKeyConstraint("id", name="carries_pkey"),
    UniqueConstraint("session_id", "motif_key", name="one_carry_per_session_motif"),
    ForeignKeyConstraint(["session_id"], ["sessions.id"], name="carries_session_id_fkey", ondelete="CASCADE"),
    ForeignKeyConstraint(["item_id"], ["items.id"], name="carries_item_id_fkey"),
    ForeignKeyConstraint(["motif_key"], ["motifs.key"], name="carries_motif_key_fkey"),
)

investigations = Table(
    "investigations",
    metadata,
    Column("id", String(36), nullable=False),
    Column("session_id", String(36), nullable=False),
    Column("case_key", String(80), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    PrimaryKeyConstraint("id", name="investigations_pkey"),
    ForeignKeyConstraint(
        ["session_id"], ["sessions.id"], name="investigations_session_id_fkey", ondelete="CASCADE"
    ),
    Index("ix_investigations_session_id", "session_id"),
)

investigation_events = Table(
    "investigation_events",
    metadata,
    Column("id", String(36), nullable=False),
    Column("investigation_id", String(36), nullable=False),
    Column("seq", Integer, nullable=False),
    Column("kind", String(24), nullable=False),
    Column("payload", JSON, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    PrimaryKeyConstraint("id", name="investigation_events_pkey"),
    UniqueConstraint("investigation_id", "seq", name="one_event_per_position"),
    ForeignKeyConstraint(
        ["investigation_id"],
        ["investigations.id"],
        name="investigation_events_investigation_id_fkey",
        ondelete="CASCADE",
    ),
    Index("ix_investigation_events_kind", "kind"),
)

TABLES = tuple(metadata.tables)

LEGACY_ALIGNMENTS = (
    "ALTER TABLE items DROP COLUMN IF EXISTS motif",
    "ALTER TABLE items ADD COLUMN IF NOT EXISTS topics JSON NOT NULL DEFAULT '[]'::json",
    "ALTER TABLE items ADD COLUMN IF NOT EXISTS motif_key VARCHAR(80)",
    "ALTER TABLE items ADD COLUMN IF NOT EXISTS findings JSON NOT NULL DEFAULT '[]'::json",
    "ALTER TABLE items ADD COLUMN IF NOT EXISTS silence TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE items ADD COLUMN IF NOT EXISTS diagnosis JSON NOT NULL DEFAULT '{}'::json",
    "ALTER TABLE sessions ADD COLUMN IF NOT EXISTS direct_dependencies JSON NOT NULL DEFAULT '[]'::json",
    "ALTER TABLE sessions ADD COLUMN IF NOT EXISTS manifest_prompt_dismissed BOOLEAN NOT NULL DEFAULT FALSE",
    "ALTER TABLE sessions ADD COLUMN IF NOT EXISTS cohort VARCHAR(60)",
    "ALTER TABLE judgments ADD COLUMN IF NOT EXISTS findings_read BOOLEAN NOT NULL DEFAULT FALSE",
    "ALTER TABLE items ALTER COLUMN motif_key SET NOT NULL",
    """
    DO $$
    BEGIN
        IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'items_motif_key_fkey') THEN
            ALTER TABLE items ADD CONSTRAINT items_motif_key_fkey FOREIGN KEY (motif_key) REFERENCES motifs (key);
        END IF;
    END $$
    """,
)
"""The column alignments earlier releases ran at every start, plus the two repairs that make an aligned
`items.motif_key` match the baseline. They run once, only while establishing the baseline on an unversioned
database, and each is a no-op on a database that already matches."""
