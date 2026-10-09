"""Account identities: an account reaches LiCode through one identity per provider, Google or GitHub.

Each account's issuer and subject move into `account_identities` as its Google identity, and the two columns leave
`accounts`. A GitHub identity's public repositories are kept in `github_snapshots`. The previous release reads the
dropped columns, so sign-in fails while a rolled-back release runs on this schema. Guests are unaffected.

Revision ID: 0008_account_identities
Revises: 0007_item_correction
"""

import sqlalchemy as sa
from alembic import op


revision = "0008_account_identities"
down_revision = "0007_item_correction"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "account_identities",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "account_id",
            sa.String(36),
            sa.ForeignKey("accounts.id", ondelete="CASCADE", name="account_identities_account_id_fkey"),
            nullable=False,
        ),
        sa.Column("provider", sa.String(20), nullable=False),
        sa.Column("issuer", sa.Text(), nullable=False),
        sa.Column("subject", sa.String(255), nullable=False),
        sa.Column("login", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_sign_in_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("account_id", "provider", name="one_identity_per_provider"),
        sa.CheckConstraint("provider IN ('google', 'github')", name="account_identities_provider"),
    )
    op.execute(
        "INSERT INTO account_identities (id, account_id, provider, issuer, subject, created_at, last_sign_in_at) "
        "SELECT id, id, 'google', issuer, subject, created_at, last_sign_in_at FROM accounts"
    )
    op.drop_constraint("one_account_per_identity", "accounts", type_="unique")
    op.create_unique_constraint("one_account_per_identity", "account_identities", ["issuer", "subject"])
    op.drop_column("accounts", "issuer")
    op.drop_column("accounts", "subject")
    op.create_table(
        "github_snapshots",
        sa.Column(
            "identity_id",
            sa.String(36),
            sa.ForeignKey("account_identities.id", ondelete="CASCADE", name="github_snapshots_identity_id_fkey"),
            primary_key=True,
        ),
        sa.Column("public_repos", sa.Integer(), nullable=False),
        sa.Column("repositories", sa.JSON(), nullable=False),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    """Restore each account's issuer and subject from its Google identity. Accounts that only have GitHub are deleted."""
    op.drop_table("github_snapshots")
    op.add_column("accounts", sa.Column("issuer", sa.Text()))
    op.add_column("accounts", sa.Column("subject", sa.String(255)))
    op.execute(
        "UPDATE accounts SET issuer = identity.issuer, subject = identity.subject "
        "FROM account_identities AS identity "
        "WHERE identity.account_id = accounts.id AND identity.provider = 'google'"
    )
    op.execute("DELETE FROM accounts WHERE issuer IS NULL")
    op.alter_column("accounts", "issuer", nullable=False)
    op.alter_column("accounts", "subject", nullable=False)
    op.drop_constraint("one_account_per_identity", "account_identities", type_="unique")
    op.create_unique_constraint("one_account_per_identity", "accounts", ["issuer", "subject"])
    op.drop_table("account_identities")
