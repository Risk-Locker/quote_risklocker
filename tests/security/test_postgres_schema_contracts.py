"""PostgreSQL schema, RLS, and migration ledger contracts.

These tests run against a real PostgreSQL instance (e.g. GitHub Actions
postgres:16 service container or local Docker) when RL_TEST_POSTGRES_URL
or TEST_POSTGRES_URL is configured. When unset, they are safely skipped,
preserving 100% hermetic offline execution during local development.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

POSTGRES_URL = os.getenv("RL_TEST_POSTGRES_URL") or os.getenv("TEST_POSTGRES_URL")
postgres_required = pytest.mark.skipif(
    not POSTGRES_URL,
    reason="Requires live PostgreSQL URL in RL_TEST_POSTGRES_URL or TEST_POSTGRES_URL (opt-in CI parity).",
)


@postgres_required
@pytest.mark.postgres
def test_all_migrations_apply_cleanly_on_fresh_postgres():
    from app.db.migrations import apply_migrations, default_migration_root, discover_migrations
    from app.db.session import _sqlalchemy_url, verify_schema_version

    engine = create_engine(_sqlalchemy_url(POSTGRES_URL), poolclass=NullPool)
    migrations = discover_migrations(default_migration_root())

    # Pre-create required roles if not existing (matching Supabase / CI setup)
    with engine.connect() as conn:
        conn.execute(
            text(
                """
                DO $$
                BEGIN
                    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'anon') THEN
                        CREATE ROLE anon NOLOGIN;
                    END IF;
                    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'authenticated') THEN
                        CREATE ROLE authenticated NOLOGIN;
                    END IF;
                END
                $$;
                """
            )
        )
        conn.commit()

    # Apply all migrations
    plan = apply_migrations(engine, migrations)
    assert len(plan) in {0, len(migrations)}, f"Expected 0 or {len(migrations)} migrations to apply on DB"

    # Schema version verify
    verify_schema_version(engine)

    # Idempotent re-run
    second_plan = apply_migrations(engine, migrations)
    assert len(second_plan) == 0, "Second migration execution must produce an empty plan"


@postgres_required
@pytest.mark.postgres
def test_schema_migrations_table_has_rls_and_revoked_roles():
    from app.db.session import _sqlalchemy_url

    engine = create_engine(_sqlalchemy_url(POSTGRES_URL), poolclass=NullPool)
    with engine.connect() as conn:
        # Check row level security is enabled
        rls_res = conn.execute(
            text(
                """
                SELECT relrowsecurity
                FROM pg_class
                WHERE relname = 'schema_migrations'
                """
            )
        ).scalar()
        assert rls_res is True, "RLS must be enabled on schema_migrations table"

        # Check privileges revoked from anon and authenticated
        priv_res = conn.execute(
            text(
                """
                SELECT grantee, privilege_type
                FROM information_schema.role_table_grants
                WHERE table_name = 'schema_migrations'
                  AND grantee IN ('anon', 'authenticated')
                """
            )
        ).all()
        assert len(priv_res) == 0, f"Expected 0 privileges for anon/authenticated on schema_migrations, found {priv_res}"


@postgres_required
@pytest.mark.postgres
def test_migration_advisory_locking():
    from app.db.migrations import MIGRATION_LOCK_KEY
    from app.db.session import _sqlalchemy_url

    engine = create_engine(_sqlalchemy_url(POSTGRES_URL), poolclass=NullPool)
    with engine.connect() as conn1, engine.connect() as conn2:
        # Acquire lock in session 1
        locked1 = conn1.execute(text("SELECT pg_try_advisory_lock(:key)"), {"key": MIGRATION_LOCK_KEY}).scalar()
        assert locked1 is True, "Session 1 should acquire advisory lock"

        # Session 2 try lock should return False
        locked2 = conn2.execute(text("SELECT pg_try_advisory_lock(:key)"), {"key": MIGRATION_LOCK_KEY}).scalar()
        assert locked2 is False, "Session 2 should be rejected while session 1 holds lock"

        # Release lock in session 1
        conn1.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": MIGRATION_LOCK_KEY})

        # Session 2 should now succeed
        locked2_retry = conn2.execute(text("SELECT pg_try_advisory_lock(:key)"), {"key": MIGRATION_LOCK_KEY}).scalar()
        assert locked2_retry is True, "Session 2 should acquire lock after session 1 releases"
        conn2.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": MIGRATION_LOCK_KEY})


@postgres_required
@pytest.mark.postgres
def test_migration_120_rls_and_check_constraints_contract():
    """Verify migration 120 tables enforce RLS, revoke anon/authenticated, and accept all app CHECK values."""
    from app.db.session import _sqlalchemy_url

    engine = create_engine(_sqlalchemy_url(POSTGRES_URL), poolclass=NullPool)
    new_tables = (
        "security_policies",
        "auth_oauth_challenges",
        "auth_otp_challenges",
        "security_bans",
        "security_threat_events",
    )
    with engine.connect() as conn:
        for tbl in new_tables:
            rls_enabled = conn.execute(
                text("SELECT relrowsecurity FROM pg_class WHERE relname = :tbl"),
                {"tbl": tbl},
            ).scalar()
            assert rls_enabled is True, f"RLS must be enabled on {tbl}"
            privs = conn.execute(
                text(
                    "SELECT grantee, privilege_type FROM information_schema.role_table_grants "
                    "WHERE table_name = :tbl AND grantee IN ('anon', 'authenticated')"
                ),
                {"tbl": tbl},
            ).all()
            assert privs == [], f"Expected 0 anon/authenticated grants on {tbl}, found {privs}"

        # Verify every ban_type and threat category used by backend services passes CHECK constraints cleanly
        trans = conn.begin_nested()
        try:
            for idx, btype in enumerate(("ip", "network_prefix", "google_email", "device_token_hash")):
                conn.execute(
                    text(
                        "INSERT INTO public.security_bans (id, ban_type, ban_value, is_active, source, reason) "
                        "VALUES (:id, :bt, :bv, true, 'manual', 'contract check')"
                    ),
                    {"id": f"00000000-0000-4000-8000-00000000010{idx}", "bt": btype, "bv": f"val-{idx}@test.local"},
                )
            for idx, cat in enumerate(
                (
                    "honeypot",
                    "owasp_waf",
                    "scanner_ua",
                    "banned_ip_probe",
                    "unauthorized_oauth",
                    "google_sub_mismatch",
                    "geofence_violation",
                    "otp_bruteforce",
                    "session_hijack_ip",
                    "session_hijack_device",
                    "overflow",
                )
            ):
                conn.execute(
                    text(
                        "INSERT INTO public.security_threat_events "
                        "(id, category, severity, rule_id, ip_address, action_taken) "
                        "VALUES (:id, :cat, 'high', 'contract_test', '203.0.113.99', 'blocked_403')"
                    ),
                    {"id": f"00000000-0000-4000-8000-0000000002{idx:02d}", "cat": cat},
                )
        finally:
            trans.rollback()


@postgres_required
@pytest.mark.postgres
def test_migration_133_rls_and_basic_premium_contract():
    """Verify migration 133 enforces RLS and revokes anon/authenticated on migrations 131-132 tables."""
    from app.db.session import _sqlalchemy_url

    engine = create_engine(_sqlalchemy_url(POSTGRES_URL), poolclass=NullPool)
    tables_131_132 = (
        "insurer_staff_assignments",
        "quote_special_account_rules",
        "quote_task_templates",
        "quote_template_windows",
        "tenure_quote_tasks",
        "workspace_change_logs",
    )
    with engine.connect() as conn:
        for tbl in tables_131_132:
            rls_enabled = conn.execute(
                text("SELECT relrowsecurity FROM pg_class WHERE relname = :tbl"),
                {"tbl": tbl},
            ).scalar()
            assert rls_enabled is True, f"RLS must be enabled on {tbl}"
            privs = conn.execute(
                text(
                    "SELECT grantee, privilege_type FROM information_schema.role_table_grants "
                    "WHERE table_name = :tbl AND grantee IN ('anon', 'authenticated')"
                ),
                {"tbl": tbl},
            ).all()
            assert privs == [], f"Expected 0 anon/authenticated grants on {tbl}, found {privs}"

