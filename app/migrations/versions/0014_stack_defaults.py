"""Stack defaults: the manifest feature is gone, and the columns it used get server defaults for one release.

The new release no longer reads or writes `sessions.direct_dependencies`, `sessions.matched_packages`,
`sessions.manifest_prompt_dismissed` or `items.package_names`, so its inserts rely on these defaults. The previous
release still reads all four, so they stay until the next release drops them. A rollback to the previous release
runs on this schema unchanged.

Revision ID: 0014_stack_defaults
Revises: 0013_account_topics
"""

import sqlalchemy as sa
from alembic import op


revision = "0014_stack_defaults"
down_revision = "0013_account_topics"
branch_labels = None
depends_on = None

RETIRED = (
    ("sessions", "direct_dependencies", sa.text("'[]'::json")),
    ("sessions", "matched_packages", sa.text("'[]'::json")),
    ("sessions", "manifest_prompt_dismissed", sa.text("false")),
    ("items", "package_names", sa.text("'[]'::json")),
)


def upgrade() -> None:
    for table, column, default in RETIRED:
        op.alter_column(table, column, server_default=default)


def downgrade() -> None:
    for table, column, _ in RETIRED:
        op.alter_column(table, column, server_default=None)
