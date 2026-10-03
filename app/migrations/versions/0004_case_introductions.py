"""Case introductions: the question, situation, area and background every listing leads with.

Only an addition, so the previous release still runs against the upgraded schema if a deploy rolls back.

Revision ID: 0004_case_introductions
Revises: 0003_interaction_records
"""

import sqlalchemy as sa
from alembic import op


revision = "0004_case_introductions"
down_revision = "0003_interaction_records"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("items", sa.Column("introduction", sa.JSON()))


def downgrade() -> None:
    op.drop_column("items", "introduction")
