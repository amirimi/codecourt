"""Drop the one-time keyboard hint flag. Keyboard help now opens on `?`, so nothing records whether an owner saw it.

The previous release writes this column, so rolling back means running this downgrade before starting it.

Revision ID: 0011_drop_shortcut_hint
Revises: 0010_remove_cut_cases
"""

import sqlalchemy as sa
from alembic import op


revision = "0011_drop_shortcut_hint"
down_revision = "0010_remove_cut_cases"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_column("sessions", "shortcut_hint_seen")


def downgrade() -> None:
    op.add_column("sessions", sa.Column("shortcut_hint_seen", sa.Boolean(), nullable=False, server_default=sa.false()))
