"""Interaction records: the steps people take through a case, kept for discovery.

Only an addition, so the previous release still runs against the upgraded schema if a deploy rolls back.

Revision ID: 0003_interaction_records
Revises: 0002_accounts
"""

import sqlalchemy as sa
from alembic import op


revision = "0003_interaction_records"
down_revision = "0002_accounts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "interaction_records",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("session_id", sa.String(36), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("subject", sa.String(120)),
        sa.Column("detail", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="interaction_records_pkey"),
        sa.ForeignKeyConstraint(
            ["session_id"], ["sessions.id"], name="interaction_records_session_id_fkey", ondelete="CASCADE"
        ),
    )
    op.create_index("ix_interaction_records_session_id", "interaction_records", ["session_id"])
    op.create_index("ix_interaction_records_created_at", "interaction_records", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_interaction_records_created_at", table_name="interaction_records")
    op.drop_index("ix_interaction_records_session_id", table_name="interaction_records")
    op.drop_table("interaction_records")
