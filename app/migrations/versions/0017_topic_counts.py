"""Topic counts: how many public repositories on GitHub carry each topic, shared by every account.

The background reader fills `topic_counts` after it reads a person's dependency files. The previous release ignores
the table, so a rollback runs on this schema unchanged.

Revision ID: 0017_topic_counts
Revises: 0016_dependencies_read_at
"""

import sqlalchemy as sa
from alembic import op


revision = "0017_topic_counts"
down_revision = "0016_dependencies_read_at"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "topic_counts",
        sa.Column("tag", sa.String(50), primary_key=True),
        sa.Column("repositories", sa.Integer(), nullable=False),
        sa.Column("counted_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("topic_counts")
