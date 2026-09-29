"""The schema of release 1b664b7, created from the frozen baseline.

An existing database created by that release, or brought to it by the column alignments earlier releases ran
at start, is verified against the same frozen tables and then stamped at this revision by `app.migrate`.

Revision ID: 0001_baseline
Revises:
"""

from alembic import op

from app.migrations import baseline


revision = "0001_baseline"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    baseline.metadata.create_all(op.get_bind())


def downgrade() -> None:
    baseline.metadata.drop_all(op.get_bind())
