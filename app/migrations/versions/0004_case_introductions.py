"""Case introductions and start-here picks on items, replacing the featured flag.

Only additions and a server default, so the previous release still runs against the upgraded schema if a deploy
rolls back. That release still reads `featured`, which now defaults to false for newly seeded rows.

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
    op.add_column("items", sa.Column("start_here_rank", sa.Integer()))
    op.add_column("items", sa.Column("start_here_reason", sa.Text()))
    op.alter_column("items", "featured", server_default=sa.false())


def downgrade() -> None:
    op.alter_column("items", "featured", server_default=None)
    op.drop_column("items", "start_here_reason")
    op.drop_column("items", "start_here_rank")
    op.drop_column("items", "introduction")
