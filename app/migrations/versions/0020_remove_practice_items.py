"""Practice items leave. The five items are cases now, so the item, motif, judgment and carry tables go, with the seeded
cohort whose only purpose was judging items, and the reports that named a judgment. Only a judgment could be
reported as having several answers, so that reason goes too.

Every judgment and carry is deleted, which the owner accepted while production holds only their own activity. A
report now always names a case attempt. The previous release reads all of these, so rolling back means running this
downgrade first. The downgrade recreates the tables and columns empty, and the previous release seeds its items and
cohort again when it starts.

Revision ID: 0020_remove_practice_items
Revises: 0019_case_directions
"""

import sqlalchemy as sa
from alembic import op

from app.migrations import baseline


revision = "0020_remove_practice_items"
down_revision = "0019_case_directions"
branch_labels = None
depends_on = None

REASONS = "('record_wrong', 'too_much_context', 'other')"
PREVIOUS_REASONS = "('record_wrong', 'several_answers', 'too_much_context', 'other')"


def upgrade() -> None:
    op.execute("DELETE FROM case_reports WHERE judgment_id IS NOT NULL")
    op.drop_constraint("case_report_names_one_submission", "case_reports", type_="check")
    op.drop_constraint("case_report_reason", "case_reports", type_="check")
    op.create_check_constraint("case_report_reason", "case_reports", f"reason IN {REASONS}")
    op.drop_constraint("one_report_per_judgment", "case_reports", type_="unique")
    op.drop_constraint("case_reports_judgment_id_fkey", "case_reports", type_="foreignkey")
    op.drop_column("case_reports", "judgment_id")
    op.alter_column("case_reports", "attempt_id", nullable=False)
    op.drop_table("carries")
    op.drop_table("judgments")
    op.drop_table("items")
    op.drop_table("motifs")
    op.execute("DELETE FROM sessions WHERE cohort IS NOT NULL")
    op.drop_column("sessions", "cohort")


def downgrade() -> None:
    op.add_column("sessions", sa.Column("cohort", sa.String(60)))
    bind = op.get_bind()
    for table in (baseline.motifs, baseline.items, baseline.judgments, baseline.carries):
        table.create(bind)
    op.alter_column("items", "package_names", server_default=sa.text("'[]'::json"))
    op.add_column("items", sa.Column("introduction", sa.JSON()))
    op.add_column("items", sa.Column("correction", sa.Text()))
    op.add_column("items", sa.Column("tags", sa.JSON(), nullable=False, server_default="[]"))
    op.drop_constraint("case_report_reason", "case_reports", type_="check")
    op.create_check_constraint("case_report_reason", "case_reports", f"reason IN {PREVIOUS_REASONS}")
    op.alter_column("case_reports", "attempt_id", nullable=True)
    op.add_column("case_reports", sa.Column("judgment_id", sa.String(36)))
    op.create_foreign_key(
        "case_reports_judgment_id_fkey", "case_reports", "judgments", ["judgment_id"], ["id"], ondelete="CASCADE"
    )
    op.create_unique_constraint("one_report_per_judgment", "case_reports", ["judgment_id"])
    op.create_check_constraint(
        "case_report_names_one_submission", "case_reports", "(judgment_id IS NULL) <> (attempt_id IS NULL)"
    )
