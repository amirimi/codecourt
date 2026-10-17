"""Track attempts become case attempts. A case is addressed by its key alone and may move between tracks, so neither
its attempts nor its address name a track. Resume paths move from `/tracks/<track>/<case>` to `/cases/<case>`.

The previous release reads `track_attempts.track_key`, so rolling back means running this downgrade before starting it.
The downgrade restores each track key from the tracks this release ships, and drops attempts on any other case.

Revision ID: 0012_case_attempts
Revises: 0011_drop_shortcut_hint
"""

import sqlalchemy as sa
from alembic import op


revision = "0012_case_attempts"
down_revision = "0011_drop_shortcut_hint"
branch_labels = None
depends_on = None

TRACK_OF_CASE = {
    "netrc-hostname-lookup": "requests-credentials",
    "redirect-auth-root-uri": "requests-credentials",
    "redirect-auth-default-ports": "requests-credentials",
    "shared-ssl-context": "requests-credentials",
    "shield-keeps-worker": "cancel-cleanly",
    "fire-and-forget-audit": "cancel-cleanly",
    "swallowed-cancellation": "cancel-cleanly",
    "taskgroup-batch": "cancel-cleanly",
    "shutdown-before-cleanup": "cancel-cleanly",
}
RENAMED = (
    ("track_attempts_pkey", "case_attempts_pkey"),
    ("track_attempts_session_id_fkey", "case_attempts_session_id_fkey"),
)


def upgrade() -> None:
    op.rename_table("track_attempts", "case_attempts")
    for old, new in RENAMED:
        op.execute(f"ALTER TABLE case_attempts RENAME CONSTRAINT {old} TO {new}")
    op.execute("ALTER INDEX ix_track_attempts_session_id RENAME TO ix_case_attempts_session_id")
    op.drop_column("case_attempts", "track_key")
    op.execute(
        "UPDATE sessions SET resume_path = regexp_replace(resume_path, '^/tracks/[^/?#]+/([^/?#]+)', '/cases/\\1') "
        "WHERE resume_path ~ '^/tracks/[^/?#]+/[^/?#]+'"
    )


def downgrade() -> None:
    op.add_column("case_attempts", sa.Column("track_key", sa.String(80)))
    for case_key, track_key in TRACK_OF_CASE.items():
        op.execute(
            sa.text("UPDATE case_attempts SET track_key = :track WHERE case_key = :case").bindparams(
                track=track_key, case=case_key
            )
        )
        op.execute(
            sa.text(
                "UPDATE sessions SET resume_path = '/tracks/' || :track || '/' || substring(resume_path FROM 8) "
                "WHERE resume_path = :path OR resume_path LIKE :query"
            ).bindparams(track=track_key, path=f"/cases/{case_key}", query=f"/cases/{case_key}?%")
        )
    op.execute("DELETE FROM case_attempts WHERE track_key IS NULL")
    op.alter_column("case_attempts", "track_key", nullable=False)
    op.execute("ALTER INDEX ix_case_attempts_session_id RENAME TO ix_track_attempts_session_id")
    for old, new in RENAMED:
        op.execute(f"ALTER TABLE case_attempts RENAME CONSTRAINT {new} TO {old}")
    op.rename_table("case_attempts", "track_attempts")
