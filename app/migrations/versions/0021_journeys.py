"""Tracks become journeys. Interaction records the page wrote as `track_*` steps, with the track's key under `track`,
are renamed to `journey_*` steps with the key under `journey`, and resume paths under `/tracks/` move to `/journeys/`.

The previous release reads the old names, so rolling back means running this downgrade first, which renames them back.

Revision ID: 0021_journeys
Revises: 0020_remove_practice_items
"""

from alembic import op


revision = "0021_journeys"
down_revision = "0020_remove_practice_items"
branch_labels = None
depends_on = None


def rename(old: str, new: str) -> None:
    op.execute(
        f"""
        UPDATE interaction_records
        SET kind = '{new}_' || substr(kind, length('{old}_') + 1),
            detail = CASE
                WHEN detail::jsonb ? '{old}'
                THEN ((detail::jsonb - '{old}') || jsonb_build_object('{new}', detail::jsonb -> '{old}'))::json
                ELSE detail
            END
        WHERE kind LIKE '{old}\\_%'
        """
    )
    op.execute(f"UPDATE sessions SET resume_path = '/{new}s/' || substr(resume_path, length('/{old}s/') + 1) WHERE resume_path LIKE '/{old}s/%'")


def upgrade() -> None:
    rename("track", "journey")


def downgrade() -> None:
    rename("journey", "track")
