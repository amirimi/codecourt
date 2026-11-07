"""Case attempts become one ungraded call per case. A call names the direction the learner took and may carry a note,
and nothing grades it, so `correct`, the attempt `number` and the retired hint's `hint_open` go.

Every existing attempt names an answer that no longer exists, so the upgrade deletes them, and their reports leave
through the cascade. The previous release writes the dropped columns, so rolling back means running this downgrade
before starting it. The downgrade empties the table again, because no call maps back to a graded answer.

Revision ID: 0019_case_directions
Revises: 0018_item_tags
"""

import sqlalchemy as sa
from alembic import op


revision = "0019_case_directions"
down_revision = "0018_item_tags"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("DELETE FROM case_attempts")
    op.drop_constraint("one_attempt_per_position", "case_attempts", type_="unique")
    op.drop_column("case_attempts", "number")
    op.drop_column("case_attempts", "correct")
    op.drop_column("case_attempts", "hint_open")
    op.alter_column("case_attempts", "answer_key", new_column_name="direction_key")
    op.add_column("case_attempts", sa.Column("note", sa.String(280)))
    op.create_unique_constraint("one_call_per_case", "case_attempts", ["session_id", "case_key"])


def downgrade() -> None:
    op.execute("DELETE FROM case_attempts")
    op.drop_constraint("one_call_per_case", "case_attempts", type_="unique")
    op.drop_column("case_attempts", "note")
    op.alter_column("case_attempts", "direction_key", new_column_name="answer_key")
    op.add_column("case_attempts", sa.Column("hint_open", sa.Boolean(), nullable=False))
    op.add_column("case_attempts", sa.Column("correct", sa.Boolean(), nullable=False))
    op.add_column("case_attempts", sa.Column("number", sa.Integer(), nullable=False))
    op.create_unique_constraint("one_attempt_per_position", "case_attempts", ["session_id", "case_key", "number"])
