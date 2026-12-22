import os
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timezone
from uuid import uuid4

import psycopg
import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from sqlalchemy import Engine, create_engine, inspect, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import Base
from app.identity import Auth, authenticate
from app.migrate import BaselineMismatch, alembic_config, establish_baseline, head_revision, migrate
from app.migrations import baseline


GUEST = "11111111-1111-4111-8111-111111111111"
COHORT = "22222222-2222-4222-8222-222222222222"
NOW = datetime(2026, 5, 1, 9, 30, tzinfo=timezone.utc)


def database_url() -> str:
    return os.environ["DATABASE_URL"]


@contextmanager
def scratch_database() -> Iterator[Engine]:
    name = f"codecourt_migration_{uuid4().hex[:12]}"
    admin_url = database_url().replace("postgresql+psycopg://", "postgresql://")
    with psycopg.connect(admin_url, autocommit=True) as admin:
        admin.execute(f'CREATE DATABASE "{name}"')
    base, _, _ = database_url().rpartition("/")
    engine = create_engine(f"{base}/{name}")
    try:
        yield engine
    finally:
        engine.dispose()
        with psycopg.connect(admin_url, autocommit=True) as admin:
            admin.execute(f'DROP DATABASE "{name}" WITH (FORCE)')


RETIRED_COLUMNS = {
    ("sessions", "direct_dependencies"),
    ("sessions", "matched_packages"),
    ("sessions", "manifest_prompt_dismissed"),
    ("items", "package_names"),
}
RETIRED_TABLES = {"account_topics"}


def differences(engine: Engine, metadata) -> list:
    """Schema drift from the models. Retired columns and tables stay in the database for one release after the models
    drop them."""

    def ours(schema_object, name, type_, _reflected, _compare_to) -> bool:
        if type_ == "table" and (name == "alembic_version" or name in RETIRED_TABLES):
            return False
        return not (type_ == "column" and (schema_object.table.name, name) in RETIRED_COLUMNS)

    with engine.connect() as connection:
        context = MigrationContext.configure(connection, opts={"compare_type": True, "include_object": ours})
        return compare_metadata(context, metadata)


def populate_release_1b664b7(engine: Engine) -> None:
    baseline.metadata.create_all(engine)
    with engine.begin() as connection:
        connection.execute(text("INSERT INTO motifs VALUES ('m1', 1, 'Motif', 'move', 'note', 'cmd', '[]')"))
        connection.execute(
            text(
                """
                INSERT INTO items (id, slug, sort_order, repository, package_names, title, purpose, language, topics,
                    tier, difficulty_tier, classification, outcome, motif_key, explanation, commit_url,
                    provenance_label, provenance_placeholder, outcome_url, outcome_link_label, comparison_note,
                    files, context_cards, findings, silence, diagnosis, featured)
                VALUES (1, 'item-one', 1, 'repo', '[]', 'Title', 'purpose', 'go', '[]', 'VERBATIM', 1, 'defect',
                    'outcome', 'm1', 'why', 'https://x.test', 'label', false, 'https://y.test', 'link', 'note',
                    '[]', '[]', '[]', 'silence', '{}', false)
                """
            )
        )
        for owner, cohort in ((GUEST, None), (COHORT, "seeded")):
            connection.execute(
                text("INSERT INTO sessions VALUES (:id, :at, :at, '[\"grpc\"]', '[]', false, '/items/item-one', false, :cohort)"),
                {"id": owner, "at": NOW, "cohort": cohort},
            )
        connection.execute(
            text("INSERT INTO judgments VALUES ('j1', :owner, 1, 'merge', 'reason', 4, true, 100, '[]', '[]', :at)"),
            {"owner": GUEST, "at": NOW},
        )
        connection.execute(text("INSERT INTO carries VALUES ('c1', :owner, 1, 'm1', 'found', :at)"), {"owner": GUEST, "at": NOW})
        connection.execute(
            text("INSERT INTO investigations VALUES ('i1', :owner, 'tenant-profile-cache', :at)"), {"owner": GUEST, "at": NOW}
        )
        connection.execute(
            text("INSERT INTO investigation_events VALUES ('e1', 'i1', 1, 'prediction_skipped', '{\"kept\": [1]}', :at)"),
            {"at": NOW},
        )


def test_a_fresh_database_upgrades_to_head_and_matches_the_models():
    with scratch_database() as engine:
        assert migrate(engine) == head_revision()
        assert differences(engine, Base.metadata) == []
        assert migrate(engine) == head_revision()


def test_a_populated_database_from_release_1b664b7_keeps_its_guest_cookies_and_drops_its_investigations():
    with scratch_database() as engine:
        populate_release_1b664b7(engine)

        assert migrate(engine) == head_revision()

        assert {"investigations", "investigation_events"}.isdisjoint(inspect(engine).get_table_names())
        assert differences(engine, Base.metadata) == []
        with Session(engine) as db:
            legacy = authenticate(db, GUEST.upper(), datetime.now(timezone.utc))
            assert isinstance(legacy, Auth)
            assert legacy.owner_id == GUEST and legacy.kind == "guest"
            assert authenticate(db, COHORT, datetime.now(timezone.utc)) is None
            assert authenticate(db, str(uuid4()), datetime.now(timezone.utc)) is None


def test_a_database_aligned_by_older_releases_is_repaired_to_the_baseline():
    with scratch_database() as engine:
        populate_release_1b664b7(engine)
        with engine.begin() as connection:
            connection.execute(text("ALTER TABLE items DROP CONSTRAINT items_motif_key_fkey"))
            connection.execute(text("ALTER TABLE items ALTER COLUMN motif_key DROP NOT NULL"))
            connection.execute(text("ALTER TABLE items ALTER COLUMN topics SET DEFAULT '[]'::json"))
        with engine.connect() as connection:
            establish_baseline(connection)

        items = inspect(engine)
        assert [key["name"] for key in items.get_foreign_keys("items")] == ["items_motif_key_fkey"]
        assert next(column for column in items.get_columns("items") if column["name"] == "motif_key")["nullable"] is False
        assert migrate(engine) == head_revision()


def test_a_schema_that_differs_from_the_baseline_is_left_unstamped():
    with scratch_database() as engine:
        populate_release_1b664b7(engine)
        with engine.begin() as connection:
            connection.execute(text("ALTER TABLE sessions ADD COLUMN unexpected TEXT"))

        with pytest.raises(BaselineMismatch, match="unexpected"):
            migrate(engine)

        tables = set(inspect(engine).get_table_names())
        assert "alembic_version" not in tables and "auth_sessions" not in tables


def test_two_migrators_at_once_upgrade_the_database_exactly_once():
    with scratch_database() as engine:
        populate_release_1b664b7(engine)
        with ThreadPoolExecutor(max_workers=2) as pool:
            revisions = list(pool.map(lambda _: migrate(engine), range(2)))
        assert revisions == [head_revision(), head_revision()]
        with engine.connect() as connection:
            credentials = connection.execute(text("SELECT count(*) FROM auth_sessions")).scalar_one()
        assert credentials == 1


def test_the_accounts_revision_downgrades_to_the_baseline_and_upgrades_again():
    with scratch_database() as engine:
        populate_release_1b664b7(engine)
        migrate(engine)
        with engine.connect() as connection:
            command.downgrade(alembic_config(connection), "0001_baseline")
            connection.commit()
        assert differences(engine, baseline.metadata) == []
        assert migrate(engine) == head_revision()
        assert differences(engine, Base.metadata) == []


def test_account_identities_move_off_accounts_and_back_again():
    google = "33333333-3333-4333-8333-333333333333"
    github_only = "44444444-4444-4444-8444-444444444444"
    with scratch_database() as engine:
        with engine.connect() as connection:
            command.upgrade(alembic_config(connection), "0007_item_correction")
            connection.commit()
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO accounts (id, issuer, subject, email, name, created_at, last_sign_in_at) "
                    "VALUES (:id, 'https://accounts.google.com', 'google-subject', 'a@example.test', 'A', :at, :at)"
                ),
                {"id": google, "at": NOW},
            )

        assert migrate(engine) == head_revision()

        with engine.begin() as connection:
            moved = connection.execute(
                text("SELECT id, account_id, provider, issuer, subject FROM account_identities")
            ).fetchall()
            assert moved == [(google, google, "google", "https://accounts.google.com", "google-subject")]
            assert "issuer" not in {column["name"] for column in inspect(connection).get_columns("accounts")}
            connection.execute(
                text("INSERT INTO accounts (id, created_at, last_sign_in_at) VALUES (:id, :at, :at)"),
                {"id": github_only, "at": NOW},
            )
            connection.execute(
                text(
                    "INSERT INTO account_identities VALUES "
                    "(:id, :id, 'github', 'https://github.com', '42', 'octo', :at, :at)"
                ),
                {"id": github_only, "at": NOW},
            )
        with engine.connect() as connection:
            command.downgrade(alembic_config(connection), "0007_item_correction")
            connection.commit()
        with engine.begin() as connection:
            restored = connection.execute(text("SELECT id, issuer, subject FROM accounts")).fetchall()
        assert restored == [(google, "https://accounts.google.com", "google-subject")]
        assert migrate(engine) == head_revision()
        assert differences(engine, Base.metadata) == []


def insert_item(connection, item_id: int, slug: str) -> None:
    connection.execute(
        text(
            """
            INSERT INTO items (id, slug, sort_order, repository, package_names, title, purpose, language, topics,
                tier, difficulty_tier, classification, outcome, motif_key, explanation, commit_url,
                provenance_label, provenance_placeholder, outcome_url, outcome_link_label, comparison_note,
                files, context_cards, findings, silence, diagnosis, featured)
            VALUES (:id, :slug, :id, 'repo', '[]', 'Title', 'purpose', 'go', '[]', 'VERBATIM', 1, 'defect',
                'outcome', 'm1', 'why', 'https://x.test', 'label', false, 'https://y.test', 'link', 'note',
                '[]', '[]', '[]', 'silence', '{}', false)
            """
        ),
        {"id": item_id, "slug": slug},
    )


def test_the_cut_cases_leave_with_every_row_that_names_them():
    with scratch_database() as engine:
        with engine.connect() as connection:
            command.upgrade(alembic_config(connection), "0009_case_reports")
            connection.commit()
        with engine.begin() as connection:
            connection.execute(text("INSERT INTO motifs VALUES ('m1', 1, 'Motif', 'move', 'note', 'cmd', '[]')"))
            insert_item(connection, 1, "django-message-header-parser")
            insert_item(connection, 2, "requests-root-uri-auth")
            connection.execute(
                text(
                    "INSERT INTO sessions (id, created_at, last_seen_at, direct_dependencies, matched_packages, "
                    "manifest_prompt_dismissed, resume_path, shortcut_hint_seen) "
                    "VALUES (:id, :at, :at, '[]', '[]', false, '/items/requests-root-uri-auth?stack=1', false)"
                ),
                {"id": GUEST, "at": NOW},
            )
            for judgment, item_id in (("kept", 1), ("cut", 2)):
                connection.execute(
                    text(
                        "INSERT INTO judgments VALUES "
                        "(:id, :owner, :item, 'merge', null, null, false, 100, '[\"caller\", \"history\"]', '[]', :at)"
                    ),
                    {"id": judgment, "owner": GUEST, "item": item_id, "at": NOW},
                )
            connection.execute(
                text(
                    "INSERT INTO case_reports (id, session_id, judgment_id, reason, created_at, updated_at) "
                    "VALUES ('report', :owner, 'cut', 'record_wrong', :at, :at)"
                ),
                {"owner": GUEST, "at": NOW},
            )
            connection.execute(
                text("INSERT INTO carries (id, session_id, motif_key, item_id, outcome, created_at) VALUES ('c', :owner, 'm1', 2, 'found', :at)"),
                {"owner": GUEST, "at": NOW},
            )
            for attempt, case in (("a-cut", "explicit-authorization-netrc"), ("a-kept", "netrc-hostname-lookup")):
                connection.execute(
                    text(
                        "INSERT INTO track_attempts (id, session_id, client_id, track_key, case_key, number, answer_key, "
                        "correct, hint_open, opened_views, elapsed_ms, created_at) "
                        "VALUES (:id, :owner, :id, 'requests-credentials', :case, 1, 'x', false, false, '[]', 0, :at)"
                    ),
                    {"id": attempt, "owner": GUEST, "case": case, "at": NOW},
                )
            for record, subject in (("r-item", "requests-root-uri-auth"), ("r-case", "explicit-authorization-netrc"), ("r-kept", "django-message-header-parser")):
                connection.execute(
                    text("INSERT INTO interaction_records VALUES (:id, :owner, 'case_opened', :subject, '{}', :at)"),
                    {"id": record, "owner": GUEST, "subject": subject, "at": NOW},
                )

        with engine.connect() as connection:
            command.upgrade(alembic_config(connection), "0010_remove_cut_cases")
            connection.commit()

        with engine.begin() as connection:
            assert connection.execute(text("SELECT slug FROM items")).scalars().all() == ["django-message-header-parser"]
            assert connection.execute(text("SELECT id, opened_contexts::text FROM judgments")).all() == [("kept", '["caller"]')]
            assert connection.execute(text("SELECT count(*) FROM case_reports")).scalar() == 0
            assert connection.execute(text("SELECT count(*) FROM carries")).scalar() == 0
            assert connection.execute(text("SELECT id FROM track_attempts")).scalars().all() == ["a-kept"]
            assert connection.execute(text("SELECT id FROM interaction_records")).scalars().all() == ["r-kept"]
            assert connection.execute(text("SELECT resume_path FROM sessions")).scalar() == "/"


def test_track_attempts_become_case_attempts_and_case_addresses_drop_their_track():
    with scratch_database() as engine:
        with engine.connect() as connection:
            command.upgrade(alembic_config(connection), "0011_drop_shortcut_hint")
            connection.commit()
        paths = {
            GUEST: "/tracks/cancel-cleanly/shield-keeps-worker?from=home",
            COHORT: "/tracks/cancel-cleanly",
        }
        with engine.begin() as connection:
            for owner, path in paths.items():
                connection.execute(
                    text(
                        "INSERT INTO sessions (id, created_at, last_seen_at, direct_dependencies, matched_packages, "
                        "manifest_prompt_dismissed, resume_path) VALUES (:id, :at, :at, '[]', '[]', false, :path)"
                    ),
                    {"id": owner, "at": NOW, "path": path},
                )
            connection.execute(
                text(
                    "INSERT INTO track_attempts (id, session_id, client_id, track_key, case_key, number, answer_key, "
                    "correct, hint_open, opened_views, elapsed_ms, created_at) "
                    "VALUES ('kept', :owner, 'client', 'cancel-cleanly', 'shield-keeps-worker', 1, 'x', true, false, "
                    "'[]', 0, :at)"
                ),
                {"owner": GUEST, "at": NOW},
            )
            connection.execute(
                text(
                    "INSERT INTO case_reports (id, session_id, attempt_id, reason, created_at, updated_at) "
                    "VALUES ('report', :owner, 'kept', 'other', :at, :at)"
                ),
                {"owner": GUEST, "at": NOW},
            )

        with engine.connect() as connection:
            command.upgrade(alembic_config(connection), "0012_case_attempts")
            connection.commit()

        with engine.begin() as connection:
            assert connection.execute(text("SELECT id, case_key FROM case_attempts")).all() == [("kept", "shield-keeps-worker")]
            assert "track_key" not in {column["name"] for column in inspect(connection).get_columns("case_attempts")}
            assert "track_attempts" not in inspect(connection).get_table_names()
            assert connection.execute(text("SELECT attempt_id FROM case_reports")).scalars().all() == ["kept"]
            stored = dict(connection.execute(text("SELECT id, resume_path FROM sessions")).tuples().all())
            assert stored == {GUEST: "/cases/shield-keeps-worker?from=home", COHORT: "/tracks/cancel-cleanly"}

        with engine.connect() as connection:
            command.downgrade(alembic_config(connection), "0011_drop_shortcut_hint")
            connection.commit()
        with engine.begin() as connection:
            assert connection.execute(text("SELECT id, track_key FROM track_attempts")).all() == [("kept", "cancel-cleanly")]
            stored = dict(connection.execute(text("SELECT id, resume_path FROM sessions")).tuples().all())
            assert stored == paths


def test_the_retired_stack_columns_fill_themselves_until_a_later_release_drops_them():
    owner = "55555555-5555-4555-8555-555555555555"
    with scratch_database() as engine:
        migrate(engine)
        with engine.begin() as connection:
            connection.execute(
                text("INSERT INTO sessions (id, created_at, last_seen_at, resume_path) VALUES (:id, now(), now(), '/')"),
                {"id": owner},
            )
            row = connection.execute(
                text(
                    "SELECT direct_dependencies::text, matched_packages::text, manifest_prompt_dismissed "
                    "FROM sessions WHERE id = :id"
                ),
                {"id": owner},
            ).one()
        assert tuple(row) == ("[]", "[]", False)


def test_saved_topics_move_to_their_tags_and_the_old_table_keeps_its_rows():
    account = "66666666-6666-4666-8666-666666666666"
    with scratch_database() as engine:
        with engine.connect() as connection:
            command.upgrade(alembic_config(connection), "0014_stack_defaults")
            connection.commit()
        with engine.begin() as connection:
            connection.execute(
                text("INSERT INTO accounts (id, created_at, last_sign_in_at) VALUES (:id, now(), now())"), {"id": account}
            )
            for key in ("async-cancellation", "http-clients", "python"):
                connection.execute(
                    text("INSERT INTO account_topics (account_id, topic_key) VALUES (:id, :key)"), {"id": account, "key": key}
                )
        assert migrate(engine) == head_revision()
        with engine.connect() as connection:
            tags = connection.execute(text("SELECT tag FROM account_tags WHERE account_id = :id ORDER BY tag"), {"id": account})
            kept = connection.execute(text("SELECT count(*) FROM account_topics WHERE account_id = :id"), {"id": account})
            assert [row[0] for row in tags] == ["asyncio", "http-client", "python"]
            assert kept.scalar_one() == 3


def test_case_attempts_become_one_ungraded_call_per_case_and_the_graded_ones_leave():
    owner = "77777777-7777-4777-8777-777777777777"
    with scratch_database() as engine:
        with engine.connect() as connection:
            command.upgrade(alembic_config(connection), "0018_item_tags")
            connection.commit()
        with engine.begin() as connection:
            connection.execute(
                text("INSERT INTO sessions (id, created_at, last_seen_at, resume_path) VALUES (:id, now(), now(), '/')"),
                {"id": owner},
            )
            connection.execute(
                text(
                    "INSERT INTO case_attempts (id, session_id, client_id, case_key, number, answer_key, correct, "
                    "hint_open, opened_views, elapsed_ms, created_at) "
                    "VALUES ('graded', :owner, 'client', 'shield-keeps-worker', 1, 'keeps-running', true, false, "
                    "'[]', 0, now())"
                ),
                {"owner": owner},
            )
            connection.execute(
                text(
                    "INSERT INTO case_reports (id, session_id, attempt_id, reason, created_at, updated_at) "
                    "VALUES ('report', :owner, 'graded', 'several_answers', now(), now())"
                ),
                {"owner": owner},
            )

        assert migrate(engine) == head_revision()

        with engine.begin() as connection:
            assert connection.execute(text("SELECT count(*) FROM case_attempts")).scalar_one() == 0
            assert connection.execute(text("SELECT count(*) FROM case_reports")).scalar_one() == 0
            columns = {column["name"] for column in inspect(connection).get_columns("case_attempts")}
            assert {"number", "correct", "hint_open", "answer_key"}.isdisjoint(columns)
            assert {"direction_key", "note"} <= columns
        assert differences(engine, Base.metadata) == []

        insert = text(
            "INSERT INTO case_attempts (id, session_id, client_id, case_key, direction_key, opened_views, elapsed_ms, "
            "created_at) VALUES (:id, :owner, :client, 'shield-keeps-worker', 'carry', '[]', 0, now())"
        )
        with engine.begin() as connection:
            connection.execute(insert, {"id": "first", "owner": owner, "client": "one"})
        with pytest.raises(IntegrityError):
            with engine.begin() as connection:
                connection.execute(insert, {"id": "second", "owner": owner, "client": "two"})

        with engine.connect() as connection:
            command.downgrade(alembic_config(connection), "0018_item_tags")
            connection.commit()
        with engine.begin() as connection:
            columns = {column["name"] for column in inspect(connection).get_columns("case_attempts")}
            assert {"number", "correct", "hint_open", "answer_key"} <= columns
            assert {"direction_key", "note"}.isdisjoint(columns)
            assert connection.execute(text("SELECT count(*) FROM case_attempts")).scalar_one() == 0


def test_practice_items_leave_with_their_judgments_carries_reports_and_the_seeded_cohort():
    guest = "88888888-8888-4888-8888-888888888888"
    cohort = "99999999-9999-4999-8999-999999999999"
    with scratch_database() as engine:
        with engine.connect() as connection:
            command.upgrade(alembic_config(connection), "0019_case_directions")
            connection.commit()
        with engine.begin() as connection:
            connection.execute(text("INSERT INTO motifs VALUES ('m1', 1, 'Motif', 'move', 'note', 'cmd', '[]')"))
            connection.execute(
                text(
                    """
                    INSERT INTO items (id, slug, sort_order, repository, title, purpose, language, topics, tier,
                        difficulty_tier, classification, outcome, motif_key, explanation, commit_url, provenance_label,
                        provenance_placeholder, outcome_url, outcome_link_label, comparison_note, files, context_cards,
                        findings, silence, diagnosis, featured)
                    VALUES (1, 'item-one', 1, 'repo', 'Title', 'purpose', 'go', '[]', 'VERBATIM', 1, 'defect',
                        'outcome', 'm1', 'why', 'https://x.test', 'label', false, 'https://y.test', 'link', 'note',
                        '[]', '[]', '[]', 'silence', '{}', true)
                    """
                )
            )
            for owner, group in ((guest, None), (cohort, "seeded")):
                connection.execute(
                    text("INSERT INTO sessions (id, created_at, last_seen_at, resume_path, cohort) VALUES (:id, :at, :at, '/', :group)"),
                    {"id": owner, "at": NOW, "group": group},
                )
            connection.execute(
                text("INSERT INTO judgments VALUES ('j1', :owner, 1, 'merge', NULL, NULL, true, 100, '[]', '[]', :at)"),
                {"owner": guest, "at": NOW},
            )
            connection.execute(text("INSERT INTO carries VALUES ('c1', :owner, 1, 'm1', 'found', :at)"), {"owner": guest, "at": NOW})
            connection.execute(
                text(
                    "INSERT INTO case_attempts (id, session_id, client_id, case_key, direction_key, opened_views, elapsed_ms, "
                    "created_at) VALUES ('a1', :owner, 'client', 'shield-keeps-worker', 'carry', '[]', 0, :at)"
                ),
                {"owner": guest, "at": NOW},
            )
            for report, column, target, reason in (("r1", "judgment_id", "j1", "several_answers"), ("r2", "attempt_id", "a1", "record_wrong")):
                connection.execute(
                    text(
                        f"INSERT INTO case_reports (id, session_id, {column}, reason, created_at, updated_at) "
                        "VALUES (:id, :owner, :target, :reason, :at, :at)"
                    ),
                    {"id": report, "owner": guest, "target": target, "reason": reason, "at": NOW},
                )

        assert migrate(engine) == head_revision()

        with engine.begin() as connection:
            tables = set(inspect(connection).get_table_names())
            assert {"items", "motifs", "judgments", "carries"}.isdisjoint(tables)
            assert connection.execute(text("SELECT id FROM sessions")).scalars().all() == [guest]
            assert "cohort" not in {column["name"] for column in inspect(connection).get_columns("sessions")}
            assert connection.execute(text("SELECT id, attempt_id FROM case_reports")).all() == [("r2", "a1")]
        assert differences(engine, Base.metadata) == []
        with pytest.raises(IntegrityError):
            with engine.begin() as connection:
                connection.execute(
                    text(
                        "INSERT INTO case_reports (id, session_id, attempt_id, reason, created_at, updated_at) "
                        "VALUES ('r3', :owner, 'a1', 'several_answers', :at, :at)"
                    ),
                    {"owner": guest, "at": NOW},
                )

        with engine.connect() as connection:
            command.downgrade(alembic_config(connection), "0019_case_directions")
            connection.commit()
        with engine.begin() as connection:
            assert {"items", "motifs", "judgments", "carries"} <= set(inspect(connection).get_table_names())
            assert connection.execute(text("SELECT count(*) FROM items")).scalar_one() == 0
            assert "judgment_id" in {column["name"] for column in inspect(connection).get_columns("case_reports")}
        assert migrate(engine) == head_revision()


def test_track_steps_and_addresses_become_journey_steps_and_back_again():
    owner = "12121212-1212-4121-8121-121212121212"
    with scratch_database() as engine:
        with engine.connect() as connection:
            command.upgrade(alembic_config(connection), "0020_remove_practice_items")
            connection.commit()
        with engine.begin() as connection:
            connection.execute(
                text("INSERT INTO sessions (id, created_at, last_seen_at, resume_path) VALUES (:id, now(), now(), '/tracks/cancel-cleanly')"),
                {"id": owner},
            )
            for kind, detail in (("track_case_opened", '{"track": "cancel-cleanly"}'), ("visit", "{}")):
                connection.execute(
                    text(
                        "INSERT INTO interaction_records (id, session_id, kind, subject, detail, created_at) "
                        "VALUES (gen_random_uuid()::text, :owner, :kind, NULL, CAST(:detail AS json), now())"
                    ),
                    {"owner": owner, "kind": kind, "detail": detail},
                )

        assert migrate(engine) == head_revision()

        with engine.begin() as connection:
            stored = connection.execute(text("SELECT kind, detail::text FROM interaction_records ORDER BY kind")).all()
            assert stored == [("journey_case_opened", '{"journey": "cancel-cleanly"}'), ("visit", "{}")]
            assert connection.execute(text("SELECT resume_path FROM sessions")).scalar_one() == "/journeys/cancel-cleanly"
        assert differences(engine, Base.metadata) == []

        with engine.connect() as connection:
            command.downgrade(alembic_config(connection), "0020_remove_practice_items")
            connection.commit()
        with engine.begin() as connection:
            assert connection.execute(text("SELECT kind FROM interaction_records ORDER BY kind")).scalars().all() == ["track_case_opened", "visit"]
            assert connection.execute(text("SELECT resume_path FROM sessions")).scalar_one() == "/tracks/cancel-cleanly"


def test_investigations_leave_with_their_events_and_come_back_empty():
    owner = str(uuid4())
    with scratch_database() as engine:
        with engine.connect() as connection:
            command.upgrade(alembic_config(connection), "0021_journeys")
            connection.commit()
        with engine.begin() as connection:
            for resume_path in ("/investigate/tenant-profile-cache", "/cases/tenant-profile-cache"):
                connection.execute(
                    text("INSERT INTO sessions (id, created_at, last_seen_at, resume_path) VALUES (gen_random_uuid()::text, now(), now(), :path)"),
                    {"path": resume_path},
                )
            connection.execute(
                text("INSERT INTO sessions (id, created_at, last_seen_at, resume_path) VALUES (:id, now(), now(), '/checks/abc')"),
                {"id": owner},
            )
            connection.execute(text("INSERT INTO investigations VALUES ('i1', :owner, 'tenant-profile-cache', now())"), {"owner": owner})
            connection.execute(text("INSERT INTO investigation_events VALUES ('e1', 'i1', 1, 'edited', '{}', now())"))

        assert migrate(engine) == head_revision()

        assert {"investigations", "investigation_events"}.isdisjoint(inspect(engine).get_table_names())
        with engine.begin() as connection:
            paths = connection.execute(text("SELECT resume_path FROM sessions ORDER BY resume_path")).scalars().all()
        assert paths == ["/", "/", "/cases/tenant-profile-cache"]
        assert differences(engine, Base.metadata) == []

        with engine.connect() as connection:
            command.downgrade(alembic_config(connection), "0021_journeys")
            connection.commit()
        with engine.begin() as connection:
            assert connection.execute(text("SELECT count(*) FROM investigations")).scalar_one() == 0
            assert connection.execute(text("SELECT count(*) FROM investigation_events")).scalar_one() == 0
        assert migrate(engine) == head_revision()
