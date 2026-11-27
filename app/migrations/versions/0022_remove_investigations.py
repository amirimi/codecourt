"""The investigation workbench leaves. Its two tables go with every investigation and event in them, and a resume path
that pointed into the workbench returns to Home.

The owner accepted losing these rows while production holds only their own activity and one friend's. The previous
release reads both tables, so rolling back means running this downgrade first. The downgrade recreates them empty.

Revision ID: 0022_remove_investigations
Revises: 0021_journeys
"""

from alembic import op

from app.migrations import baseline


revision = "0022_remove_investigations"
down_revision = "0021_journeys"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_table("investigation_events")
    op.drop_table("investigations")
    op.execute(
        "UPDATE sessions SET resume_path = '/' "
        "WHERE resume_path LIKE '/investigate/%' OR resume_path LIKE '/checks/%' OR resume_path = '/patterns'"
    )


def downgrade() -> None:
    bind = op.get_bind()
    baseline.investigations.create(bind)
    baseline.investigation_events.create(bind)
