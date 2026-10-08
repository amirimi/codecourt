"""Account photos: the profile photo address the sign-in provider sent at the latest sign-in.

Only an addition, so the previous release still runs against the upgraded schema if a deploy rolls back.

Revision ID: 0006_account_picture
Revises: 0005_track_progress
"""

import sqlalchemy as sa
from alembic import op


revision = "0006_account_picture"
down_revision = "0005_track_progress"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("accounts", sa.Column("picture_url", sa.Text()))


def downgrade() -> None:
    op.drop_column("accounts", "picture_url")
