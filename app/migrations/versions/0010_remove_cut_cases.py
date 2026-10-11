"""Remove the cases the 2026-10-11 audit cut, and every row that names them.

Four practice items leave the fixture, along with the `explicit-authorization-netrc` track case. Their judgments, case
reports, carries, track attempts and interaction records are deleted, and so are the items themselves. Context cards
`issue` and `history` no longer exist on any item, so they leave every stored list of opened contexts. A resume path
that pointed at a deleted item returns to Home. LiCode had no users besides its owner, so nothing is kept, and the
downgrade restores nothing.

Revision ID: 0010_remove_cut_cases
Revises: 0009_case_reports
"""

import sqlalchemy as sa
from alembic import op


revision = "0010_remove_cut_cases"
down_revision = "0009_case_reports"
branch_labels = None
depends_on = None

CUT_ITEMS = (
    "grpc-xds-cache-retention",
    "requests-root-uri-auth",
    "requests-chunked-response-thread",
    "requests-default-port-auth",
)
CUT_TRACK = "requests-credentials"
CUT_CASE = "explicit-authorization-netrc"
DELETED_CARDS = ("issue", "history")


def upgrade() -> None:
    connection = op.get_bind()
    slugs = {"slugs": list(CUT_ITEMS)}
    cut_ids = "SELECT id FROM items WHERE slug = ANY(:slugs)"
    connection.execute(sa.text(f"DELETE FROM judgments WHERE item_id IN ({cut_ids})"), slugs)
    connection.execute(sa.text(f"DELETE FROM carries WHERE item_id IN ({cut_ids})"), slugs)
    connection.execute(
        sa.text("DELETE FROM track_attempts WHERE track_key = :track AND case_key = :case"),
        {"track": CUT_TRACK, "case": CUT_CASE},
    )
    connection.execute(
        sa.text("DELETE FROM interaction_records WHERE subject = ANY(:subjects)"),
        {"subjects": [*CUT_ITEMS, CUT_CASE]},
    )
    connection.execute(
        sa.text("UPDATE sessions SET resume_path = '/' WHERE resume_path LIKE ANY(:paths)"),
        {"paths": [f"/items/{slug}%" for slug in CUT_ITEMS] + [f"/tracks/{CUT_TRACK}/{CUT_CASE}%"]},
    )
    connection.execute(
        sa.text(
            "UPDATE judgments SET opened_contexts = ("
            "SELECT COALESCE(json_agg(opened), '[]'::json) FROM json_array_elements_text(opened_contexts) AS opened "
            "WHERE opened <> ALL(:deleted)) "
            "WHERE EXISTS (SELECT 1 FROM json_array_elements_text(opened_contexts) AS opened WHERE opened = ANY(:deleted))"
        ),
        {"deleted": list(DELETED_CARDS)},
    )
    connection.execute(sa.text("DELETE FROM items WHERE slug = ANY(:slugs)"), slugs)


def downgrade() -> None:
    """The deleted cases and their rows are not restored."""
