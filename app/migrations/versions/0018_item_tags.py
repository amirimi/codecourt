"""Item tags: the canonical tags each practice item carries, which suggestions match against a person's profile.

Startup fills the column from the fixture. It defaults to an empty list, so the previous release can still write items
on this schema during a rollback.

Revision ID: 0018_item_tags
Revises: 0017_topic_counts
"""

import sqlalchemy as sa
from alembic import op


revision = "0018_item_tags"
down_revision = "0017_topic_counts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("items", sa.Column("tags", sa.JSON(), nullable=False, server_default="[]"))


def downgrade() -> None:
    op.drop_column("items", "tags")
