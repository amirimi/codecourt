"""Account topics: what an account chose to practise, and when it finished the onboarding wizard.

`accounts.onboarded_at` stays empty until the wizard's topics step is saved or skipped. `account_topics` holds one row
per chosen topic key from `app/fixtures/topics.yaml`. The previous release ignores the new column and table, so a
rolled-back release runs on this schema unchanged.

Revision ID: 0013_account_topics
Revises: 0012_case_attempts
"""

import sqlalchemy as sa
from alembic import op


revision = "0013_account_topics"
down_revision = "0012_case_attempts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("accounts", sa.Column("onboarded_at", sa.DateTime(timezone=True)))
    op.create_table(
        "account_topics",
        sa.Column(
            "account_id",
            sa.String(36),
            sa.ForeignKey("accounts.id", ondelete="CASCADE", name="account_topics_account_id_fkey"),
            primary_key=True,
        ),
        sa.Column("topic_key", sa.String(80), primary_key=True),
    )


def downgrade() -> None:
    op.drop_table("account_topics")
    op.drop_column("accounts", "onboarded_at")
