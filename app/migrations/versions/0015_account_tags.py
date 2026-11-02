"""Account tags: saved topics move from the 40 keys of the retired topic list to canonical tags.

`account_tags` holds each account's saved tags. The upgrade copies `account_topics` into it through a fixed map of the
old keys, and leaves `account_topics` untouched, because the previous release still reads it. A rollback therefore
shows each person the topics they had before this release. The release after this one drops `account_topics`.

Revision ID: 0015_account_tags
Revises: 0014_stack_defaults
"""

import sqlalchemy as sa
from alembic import op


revision = "0015_account_tags"
down_revision = "0014_stack_defaults"
branch_labels = None
depends_on = None

TAG_OF_KEY = {
    "python": "python",
    "go": "go",
    "typescript": "typescript",
    "javascript": "javascript",
    "rust": "rust",
    "java": "java",
    "kotlin": "kotlin",
    "csharp": "csharp",
    "ruby": "ruby",
    "php": "php",
    "django": "django",
    "fastapi": "fastapi",
    "flask": "flask",
    "rails": "rails",
    "spring": "spring",
    "dotnet": "dotnet",
    "laravel": "laravel",
    "react": "react",
    "nodejs": "nodejs",
    "gin": "gin",
    "tokio": "tokio",
    "async-cancellation": "asyncio",
    "concurrency": "concurrency",
    "http-clients": "http-client",
    "auth-credentials": "authentication",
    "tls": "tls",
    "security": "security",
    "api-design": "api",
    "databases": "database",
    "migrations": "database-migrations",
    "caching": "cache",
    "error-handling": "error-handling",
    "performance": "performance",
    "observability": "observability",
    "testing": "testing",
    "ci-cd": "continuous-integration",
    "containers": "docker",
    "infrastructure": "terraform",
    "machine-learning": "machine-learning",
    "data-pipelines": "data-engineering",
}


def upgrade() -> None:
    op.create_table(
        "account_tags",
        sa.Column(
            "account_id",
            sa.String(36),
            sa.ForeignKey("accounts.id", ondelete="CASCADE", name="account_tags_account_id_fkey"),
            primary_key=True,
        ),
        sa.Column("tag", sa.String(50), primary_key=True),
    )
    pairs = ", ".join(f"('{key}', '{tag}')" for key, tag in TAG_OF_KEY.items())
    op.execute(
        "INSERT INTO account_tags (account_id, tag) "
        "SELECT DISTINCT saved.account_id, mapped.tag FROM account_topics AS saved "
        f"JOIN (VALUES {pairs}) AS mapped (key, tag) ON mapped.key = saved.topic_key "
        "ON CONFLICT DO NOTHING"
    )


def downgrade() -> None:
    op.drop_table("account_tags")
