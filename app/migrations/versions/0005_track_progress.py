"""Track attempts: every answer submitted to a track case, and when its feedback was seen.

Only an addition, so the previous release still runs against the upgraded schema if a deploy rolls back.

Revision ID: 0005_track_progress
Revises: 0004_case_introductions
"""

import sqlalchemy as sa
from alembic import op


revision = "0005_track_progress"
down_revision = "0004_case_introductions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "track_attempts",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("session_id", sa.String(36), nullable=False),
        sa.Column("client_id", sa.String(36), nullable=False),
        sa.Column("track_key", sa.String(80), nullable=False),
        sa.Column("case_key", sa.String(80), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("answer_key", sa.String(80), nullable=False),
        sa.Column("correct", sa.Boolean(), nullable=False),
        sa.Column("hint_open", sa.Boolean(), nullable=False),
        sa.Column("opened_views", sa.JSON(), nullable=False),
        sa.Column("elapsed_ms", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("seen_at", sa.DateTime(timezone=True)),
        sa.Column("local_date", sa.Date()),
        sa.Column("timezone", sa.String(64)),
        sa.PrimaryKeyConstraint("id", name="track_attempts_pkey"),
        sa.ForeignKeyConstraint(
            ["session_id"], ["sessions.id"], name="track_attempts_session_id_fkey", ondelete="CASCADE"
        ),
        sa.UniqueConstraint("session_id", "client_id", name="one_attempt_per_submission"),
        sa.UniqueConstraint("session_id", "case_key", "number", name="one_attempt_per_position"),
    )
    op.create_index("ix_track_attempts_session_id", "track_attempts", ["session_id"])


def downgrade() -> None:
    op.drop_index("ix_track_attempts_session_id", table_name="track_attempts")
    op.drop_table("track_attempts")
