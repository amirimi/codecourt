"""Item corrections: a note on a case whose content was corrected after people had answered it.

Only an addition, so the previous release still runs against the upgraded schema if a deploy rolls back.

Revision ID: 0007_item_correction
Revises: 0006_account_picture
"""

import sqlalchemy as sa
from alembic import op


revision = "0007_item_correction"
down_revision = "0006_account_picture"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("items", sa.Column("correction", sa.Text()))


def downgrade() -> None:
    op.drop_column("items", "correction")
