"""Case reports: a learner's disagreement with a case, tied to the practice judgment or track attempt it followed.

Only an addition, so the previous release still runs against the upgraded schema if a deploy rolls back.

Revision ID: 0009_case_reports
Revises: 0008_account_identities
"""

import sqlalchemy as sa
from alembic import op


revision = "0009_case_reports"
down_revision = "0008_account_identities"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "case_reports",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("session_id", sa.String(36), nullable=False),
        sa.Column("judgment_id", sa.String(36)),
        sa.Column("attempt_id", sa.String(36)),
        sa.Column("reason", sa.String(24), nullable=False),
        sa.Column("note", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="case_reports_pkey"),
        sa.ForeignKeyConstraint(["session_id"], ["sessions.id"], name="case_reports_session_id_fkey", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["judgment_id"], ["judgments.id"], name="case_reports_judgment_id_fkey", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["attempt_id"], ["track_attempts.id"], name="case_reports_attempt_id_fkey", ondelete="CASCADE"
        ),
        sa.UniqueConstraint("judgment_id", name="one_report_per_judgment"),
        sa.UniqueConstraint("attempt_id", name="one_report_per_attempt"),
        sa.CheckConstraint("(judgment_id IS NULL) <> (attempt_id IS NULL)", name="case_report_names_one_submission"),
        sa.CheckConstraint(
            "reason IN ('record_wrong', 'several_answers', 'too_much_context', 'other')", name="case_report_reason"
        ),
    )
    op.create_index("ix_case_reports_session_id", "case_reports", ["session_id"])


def downgrade() -> None:
    op.drop_index("ix_case_reports_session_id", table_name="case_reports")
    op.drop_table("case_reports")
