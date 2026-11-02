"""Dependencies read: when the background reader last recorded the direct dependencies of a snapshot's repositories.

`github_snapshots.dependencies_read_at` stays empty until the reader finishes, and the reader writes each repository's
`dependencies` into the snapshot's JSON. The previous release ignores both, so a rollback runs on this schema
unchanged.

Revision ID: 0016_dependencies_read_at
Revises: 0015_account_tags
"""

import sqlalchemy as sa
from alembic import op


revision = "0016_dependencies_read_at"
down_revision = "0015_account_tags"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("github_snapshots", sa.Column("dependencies_read_at", sa.DateTime(timezone=True)))


def downgrade() -> None:
    op.drop_column("github_snapshots", "dependencies_read_at")
