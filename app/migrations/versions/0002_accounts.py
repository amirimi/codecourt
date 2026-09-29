"""Accounts, revocable credentials, and one guest credential for every existing browser.

Only additions, so release 1b664b7 still runs against the upgraded schema if a deploy rolls back.

The data step gives each existing non-cohort owner a guest credential whose token is the owner's id, which is
exactly the value its browser already holds in the `licode_session` cookie. The server stores only the SHA-256,
so the old cookie keeps opening the same work and nothing else. Cohort owners get no credential.

Revision ID: 0002_accounts
Revises: 0001_baseline
"""

import sqlalchemy as sa
from alembic import op


revision = "0002_accounts"
down_revision = "0001_baseline"
branch_labels = None
depends_on = None

LEGACY_GUEST_LIFETIME = "365 days"


def upgrade() -> None:
    op.create_table(
        "accounts",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("issuer", sa.Text(), nullable=False),
        sa.Column("subject", sa.String(255), nullable=False),
        sa.Column("email", sa.Text()),
        sa.Column("name", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_sign_in_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="accounts_pkey"),
        sa.UniqueConstraint("issuer", "subject", name="one_account_per_identity"),
    )
    op.add_column("sessions", sa.Column("account_id", sa.String(36)))
    op.create_unique_constraint("sessions_account_id_key", "sessions", ["account_id"])
    op.create_foreign_key(
        "sessions_account_id_fkey", "sessions", "accounts", ["account_id"], ["id"], ondelete="CASCADE"
    )
    op.create_table(
        "auth_sessions",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column("owner_id", sa.String(36), nullable=False),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("idle_expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("absolute_expires_at", sa.DateTime(timezone=True)),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        sa.PrimaryKeyConstraint("id", name="auth_sessions_pkey"),
        sa.UniqueConstraint("token_hash", name="auth_sessions_token_hash_key"),
        sa.ForeignKeyConstraint(["owner_id"], ["sessions.id"], name="auth_sessions_owner_id_fkey", ondelete="CASCADE"),
        sa.CheckConstraint("kind IN ('guest', 'account')", name="auth_session_kind"),
    )
    op.create_index("ix_auth_sessions_owner_id", "auth_sessions", ["owner_id"])
    op.execute(
        f"""
        INSERT INTO auth_sessions (id, token_hash, owner_id, kind, created_at, last_seen_at, idle_expires_at)
        SELECT
            gen_random_uuid()::text,
            encode(sha256(convert_to(id, 'UTF8')), 'hex'),
            id,
            'guest',
            created_at,
            last_seen_at,
            greatest(last_seen_at, now()) + interval '{LEGACY_GUEST_LIFETIME}'
        FROM sessions
        WHERE cohort IS NULL
        """
    )


def downgrade() -> None:
    op.drop_index("ix_auth_sessions_owner_id", table_name="auth_sessions")
    op.drop_table("auth_sessions")
    op.drop_constraint("sessions_account_id_fkey", "sessions", type_="foreignkey")
    op.drop_constraint("sessions_account_id_key", "sessions", type_="unique")
    op.drop_column("sessions", "account_id")
    op.drop_table("accounts")
