"""Regression tests for production-safe application lifecycle behavior."""

from __future__ import annotations

import asyncio
from dataclasses import replace
import os
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import MagicMock


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

os.environ.update(
    {
        "APP_ENV": "test",
        "DATABASE_PROVIDER": "supabase_postgres",
        "DATABASE_URL": "postgresql://postgres:password@db.test.supabase.co:5432/postgres",
        "AUTH_HASH_SECRET": "test-auth-hash-secret-that-is-long-enough",
        "STORAGE_DRIVER": "supabase",
        "SUPABASE_URL": "https://project-ref.supabase.co",
        "SUPABASE_SERVICE_ROLE_KEY": "test-service-role-key",
    }
)

from app import main as main_module
from app.db import init_db


class FakeSessionContext:
    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return None

    def get_bind(self):
        return object()

    def commit(self):
        return None


def test_web_startup_checks_dependencies_without_mutating_schema_credentials_or_retention(monkeypatch):
    calls = {"database": 0, "readiness": 0, "storage": 0, "schema": 0, "seed": 0, "retention": 0}

    monkeypatch.setattr(
        main_module,
        "verify_database_connection",
        lambda: calls.__setitem__("database", calls["database"] + 1),
    )
    monkeypatch.setattr(
        main_module,
        "verify_schema_version",
        lambda: calls.__setitem__("readiness", calls["readiness"] + 1),
    )
    monkeypatch.setattr(
        main_module.Base.metadata,
        "create_all",
        lambda **_kwargs: calls.__setitem__("schema", calls["schema"] + 1),
    )
    monkeypatch.setattr(
        main_module,
        "seed_defaults",
        lambda *_args: calls.__setitem__("seed", calls["seed"] + 1),
        raising=False,
    )
    monkeypatch.setattr(
        main_module,
        "purge_expired_pdfs",
        lambda *_args: calls.__setitem__("retention", calls["retention"] + 1),
        raising=False,
    )
    monkeypatch.setattr(main_module, "SessionLocal", FakeSessionContext)

    base_settings = main_module.get_settings()

    class FakeStorage:
        def __init__(self, _settings, bucket=None):
            pass

        def ensure_bucket(self):
            calls["storage"] += 1

    monkeypatch.setattr(
        main_module,
        "get_settings",
        lambda: replace(base_settings, non_motor_database_url=""),
    )
    monkeypatch.setattr(main_module, "SupabaseStorage", FakeStorage)
    application = main_module.create_app()

    async def exercise_lifecycle() -> None:
        async with application.router.lifespan_context(application):
            pass

    asyncio.run(exercise_lifecycle())

    assert calls == {"database": 1, "readiness": 1, "storage": 1, "schema": 0, "seed": 0, "retention": 0}
    assert not hasattr(application.state, "storage_retention_task")


def test_default_data_seed_never_bootstraps_or_resets_primary_admin(monkeypatch):
    bootstrap = MagicMock()
    monkeypatch.setattr(init_db, "ensure_dev_account", bootstrap)
    db = MagicMock()

    init_db.seed_defaults(db, cast(Any, SimpleNamespace()))

    bootstrap.assert_not_called()


def test_production_lifespan_without_embedded_worker_starts_routine_purity_audit(monkeypatch):
    from app.services import ai_purity_audit_service, realtime_pg_bridge

    base_settings = main_module.get_settings()
    cleanup_calls = 0

    def fake_cleanup(_db):
        nonlocal cleanup_calls
        cleanup_calls += 1
        return 0

    class FakeStorage:
        def __init__(self, _settings, bucket=None):
            pass

        def ensure_bucket(self):
            return None

    monkeypatch.setattr(
        main_module,
        "get_settings",
        lambda: replace(base_settings, app_env="production", non_motor_database_url=""),
    )
    monkeypatch.setenv("ENABLE_EMBEDDED_WORKER", "0")
    monkeypatch.setenv("ENABLE_ROUTINE_PURITY_AUDIT", "1")
    monkeypatch.setattr(main_module, "verify_database_connection", lambda: None)
    monkeypatch.setattr(main_module, "verify_schema_version", lambda: None)
    monkeypatch.setattr(main_module, "SupabaseStorage", FakeStorage)
    monkeypatch.setattr(main_module, "SessionLocal", FakeSessionContext)
    monkeypatch.setattr(ai_purity_audit_service, "mark_stale_audit_runs_interrupted", fake_cleanup)
    monkeypatch.setattr(realtime_pg_bridge, "start_pg_realtime_listener", lambda _hub: None)

    application = main_module.create_app()

    async def exercise_lifecycle() -> None:
        async with application.router.lifespan_context(application):
            await asyncio.sleep(0)

    asyncio.run(exercise_lifecycle())

    assert cleanup_calls == 1
