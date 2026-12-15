"""Automated AST & runtime firewall tests enforcing strict Motor <-> Non-Motor isolation."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from app.db.migrations import default_non_motor_migration_root, discover_migrations
from app.non_motor.db import assert_distinct_nonmotor_database

ROOT = Path(__file__).resolve().parents[2]
NON_MOTOR_DIR = ROOT / "backend" / "app" / "non_motor"
SHARED_DIR = ROOT / "backend" / "app" / "shared"
MOTOR_ISOLATED_PATHS = [
    ROOT / "backend" / "app" / "api" / "routers" / "tenures.py",
    ROOT / "backend" / "app" / "api" / "routers" / "comparison.py",
    ROOT / "backend" / "app" / "api" / "routers" / "sessions.py",
    ROOT / "backend" / "app" / "api" / "routers" / "catalogs.py",
    ROOT / "backend" / "app" / "api" / "routers" / "templates.py",
    ROOT / "backend" / "app" / "api" / "routers" / "verification.py",
    ROOT / "backend" / "app" / "services" / "insurance_tenure_service.py",
    ROOT / "backend" / "app" / "services" / "marketing_comparison_service.py",
    ROOT / "backend" / "app" / "services" / "ledger_query_service.py",
    ROOT / "backend" / "app" / "extraction",
    ROOT / "backend" / "app" / "rendering",
]

FORBIDDEN_IN_NON_MOTOR_PREFIXES = (
    "app.models.tables",
    "app.db.session",
    "app.services.insurance_tenure_service",
    "app.services.marketing_comparison_service",
    "app.services.ledger_query_service",
    "app.services.workspace",
    "app.services.generation_service",
    "app.extraction",
    "app.rendering",
)

FORBIDDEN_IN_SHARED_PREFIXES = (
    "app.models",
    "app.db",
    "app.non_motor",
    "app.services",
    "app.extraction",
    "app.rendering",
    "app.api",
    "sqlalchemy",
)


def _iter_imported_modules(py_file: Path) -> list[str]:
    tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
    imported: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.append(node.module)
    return imported


def test_non_motor_package_never_imports_motor_models_or_services():
    py_files = sorted(NON_MOTOR_DIR.rglob("*.py"))
    assert py_files, "Expected files inside backend/app/non_motor/"
    violations: list[str] = []
    for py_file in py_files:
        for mod in _iter_imported_modules(py_file):
            if any(mod == prefix or mod.startswith(f"{prefix}.") for prefix in FORBIDDEN_IN_NON_MOTOR_PREFIXES):
                violations.append(f"{py_file.relative_to(ROOT)} imports forbidden Motor module {mod!r}")
    assert not violations, "\n".join(violations)


def test_motor_modules_never_import_non_motor_package():
    violations: list[str] = []
    for target in MOTOR_ISOLATED_PATHS:
        files = sorted(target.rglob("*.py")) if target.is_dir() else [target]
        for py_file in files:
            if not py_file.exists():
                continue
            for mod in _iter_imported_modules(py_file):
                if mod == "app.non_motor" or mod.startswith("app.non_motor."):
                    violations.append(f"{py_file.relative_to(ROOT)} imports app.non_motor ({mod!r})")
    assert not violations, "\n".join(violations)


def test_non_motor_database_must_be_distinct_from_primary_database():
    with pytest.raises(RuntimeError, match="separate isolated database"):
        assert_distinct_nonmotor_database(
            "postgresql://postgres:ci@127.0.0.1:5432/postgres",
            "postgresql://postgres:ci@127.0.0.1:5432/postgres",
        )
    # Distinct database name passes cleanly
    assert_distinct_nonmotor_database(
        "postgresql://postgres:ci@127.0.0.1:5432/postgres",
        "postgresql://postgres:ci@127.0.0.1:5432/rl_nonmotor",
    )


def test_non_motor_migration_ledger_discovers_cleanly():
    migrations = discover_migrations(default_non_motor_migration_root())
    assert len(migrations) >= 3
    assert migrations[0].version == 1
    assert migrations[0].name == "001_non_motor_bootstrap.sql"
    assert migrations[1].version == 2
    assert migrations[1].name == "002_non_motor_sessions_and_documents.sql"
    assert migrations[2].version == 3
    assert migrations[2].name == "003_non_motor_ai_comparison_and_chat.sql"


def test_portal_rbac_and_persistence_lifecycle():
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    from app.api.deps import AuthContext, current_auth, current_user, settings_dep
    from app.db.session import get_db
    from app.main import app
    from app.models.tables import AuditEvent, AuthSession, Base, User, UserPortalRole
    from app.non_motor.db import get_nonmotor_db
    from app.non_motor.models import NonMotorBase, NonMotorPortalMeta
    from app.services.auth_service import create_user, serialize_user, update_user
    from app.auth.rbac import resolve_default_landing_route

    primary_engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(primary_engine)
    primary_factory = sessionmaker(bind=primary_engine, expire_on_commit=False)
    db_session = primary_factory()

    # Create isolated in-memory Non-Motor SQLite DB
    nm_engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    NonMotorBase.metadata.create_all(nm_engine)
    nm_factory = sessionmaker(bind=nm_engine, expire_on_commit=False)
    with nm_factory() as nm_seed:
        nm_seed.add(NonMotorPortalMeta(id=1, schema_stage="ui_blueprint", notes="test"))
        nm_seed.commit()

    dev_actor = User(
        id="00000000-0000-0000-0000-000000000001",
        name="Dev Owner",
        email="dev@risklocker.test",
        role="dev",
        status="active",
        password_hash="x",
    )
    db_session.add(dev_actor)
    db_session.commit()

    # 1. Create a Non-Motor-only staff user (Motor hidden)
    nm_only = create_user(
        db_session,
        dev_actor,
        "nm.only@risklocker.test",
        "staff",
        name="NM Staff",
        portal_roles={"motor": "none", "non_motor": "staff"},
    )
    ser = serialize_user(nm_only)
    assert ser["portal_roles"] == {"motor": "none", "non_motor": "staff"}
    assert ser["accessible_portals"] == ["non_motor"]
    assert resolve_default_landing_route(nm_only) == "/non-motor"

    # 2. Create a Motor-only user (Non-Motor hidden)
    motor_only = create_user(
        db_session,
        dev_actor,
        "motor.only@risklocker.test",
        "staff",
        name="Motor Staff",
        portal_roles={"motor": "staff", "non_motor": "none"},
    )
    assert serialize_user(motor_only)["accessible_portals"] == ["motor"]
    assert resolve_default_landing_route(motor_only) == "/upload/marketing-comparison"

    # 3. Create a No-Access user (both hidden)
    no_access = create_user(
        db_session,
        dev_actor,
        "hidden.both@risklocker.test",
        "staff",
        name="Hidden Staff",
        portal_roles={"motor": "none", "non_motor": "none"},
    )
    assert serialize_user(no_access)["accessible_portals"] == []
    assert resolve_default_landing_route(no_access) == "/hub"

    # 4. Update portal roles -> verify DB rows + AuditEvent
    update_user(
        db_session,
        dev_actor,
        nm_only,
        portal_roles={"motor": "staff", "non_motor": "admin"},
    )
    rows = db_session.scalars(select(UserPortalRole).where(UserPortalRole.user_id == nm_only.id)).all()
    assert {r.portal_key: r.portal_role for r in rows} == {"motor": "staff", "non_motor": "admin"}
    audit_actions = db_session.scalars(select(AuditEvent.action).where(AuditEvent.entity_id == nm_only.id)).all()
    assert "create_user" in audit_actions and "update_user" in audit_actions

    # Revert nm_only back to Motor hidden for API isolation testing
    update_user(db_session, dev_actor, nm_only, portal_roles={"motor": "none", "non_motor": "staff"})

    active_user_box = {"user": nm_only}

    def _override_user():
        return active_user_box["user"]

    def _override_auth():
        u = active_user_box["user"]
        return AuthContext(
            user=u,
            session=AuthSession(id="sess-1", user_id=u.id, token_hash="h"),
            raw_token="tok",
        )

    def _override_nm_db():
        s = nm_factory()
        try:
            yield s
        finally:
            s.close()

    def _override_settings():
        from dataclasses import replace
        from app.core.config import get_settings

        return replace(get_settings(), non_motor_storage_bucket="risklocker-nonmotor-pdfs")

    app.dependency_overrides[current_user] = _override_user
    app.dependency_overrides[current_auth] = _override_auth
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_nonmotor_db] = _override_nm_db
    app.dependency_overrides[settings_dep] = _override_settings
    try:
        client = TestClient(app)

        # Non-Motor-only user: allowed on /api/non-motor/health, blocked 403 on Motor endpoints
        resp_nm = client.get("/api/non-motor/health")
        assert resp_nm.status_code == 200
        assert resp_nm.json()["database_isolated"] is True

        resp_motor_tenures = client.get("/api/tenures")
        assert resp_motor_tenures.status_code == 403

        resp_motor_sessions = client.get("/api/sessions")
        assert resp_motor_sessions.status_code == 403

        # Motor-only user: blocked 403 on /api/non-motor/health
        active_user_box["user"] = motor_only
        resp_nm_denied = client.get("/api/non-motor/health")
        assert resp_nm_denied.status_code == 403

        # No-access user: blocked 403 on both
        active_user_box["user"] = no_access
        assert client.get("/api/non-motor/health").status_code == 403
        assert client.get("/api/tenures").status_code == 403

        # Non-Motor-only Admin: blocked 403 on Motor routes inside system.py, allowed on Non-Motor & platform backups
        nm_admin_user = create_user(
            db_session,
            dev_actor,
            "nm.admin@risklocker.test",
            "admin",
            name="NM Admin",
            portal_roles={"motor": "none", "non_motor": "admin"},
        )
        active_user_box["user"] = nm_admin_user
        assert client.get("/api/non-motor/health").status_code == 200
        assert client.get("/api/system/backups/status").status_code == 200
        assert client.get("/api/trash").status_code == 403
        assert client.get("/api/admin/companies").status_code == 403
        assert client.get("/api/admin/road-tax-rules").status_code == 403
        assert client.get("/api/admin/windscreen-catalog/status").status_code == 403
    finally:
        app.dependency_overrides.clear()
        db_session.close()
        primary_engine.dispose()
        nm_engine.dispose()


def test_portal_scoped_live_staff_follow_and_staging_email_suppression(monkeypatch):
    from types import SimpleNamespace

    from app.auth.rbac import resolve_observer_portals
    from app.services.realtime_hub import RealtimeHub
    from app.services.security_notification_service import send_otp_email

    hub = RealtimeHub()
    hub.set_user_activity(
        user_id="u-motor",
        user_email="m@rl.test",
        user_name="Motor User",
        user_role="staff",
        tab_id="t1",
        route="/ledger",
        page_kind="ledger",
        page_label="Motor Renewal Ledger",
        portal="motor",
    )
    hub.set_user_activity(
        user_id="u-nm",
        user_email="nm@rl.test",
        user_name="NM User",
        user_role="staff",
        tab_id="t2",
        route="/non-motor/compare",
        page_kind="comparison",
        page_label="Non-Motor Comparison",
        portal="non_motor",
    )

    motor_admin = SimpleNamespace(role="admin", portal_roles={"motor": "admin", "non_motor": "none"})
    nm_admin = SimpleNamespace(role="admin", portal_roles={"motor": "none", "non_motor": "admin"})
    hidden_admin = SimpleNamespace(role="admin", portal_roles={"motor": "none", "non_motor": "none"})
    staff_downgraded_admin = SimpleNamespace(role="admin", portal_roles={"motor": "staff", "non_motor": "staff"})
    legacy_admin = SimpleNamespace(role="admin")
    dev_user = SimpleNamespace(role="dev", portal_roles={"motor": "admin", "non_motor": "admin"})

    motor_feed = hub.get_live_staff_snapshot(allowed_portals=resolve_observer_portals(motor_admin))
    assert [row["user_id"] for row in motor_feed] == ["u-motor"]

    nm_feed = hub.get_live_staff_snapshot(allowed_portals=resolve_observer_portals(nm_admin))
    assert [row["user_id"] for row in nm_feed] == ["u-nm"]

    assert resolve_observer_portals(hidden_admin) == frozenset()
    assert resolve_observer_portals(staff_downgraded_admin) == frozenset()
    assert resolve_observer_portals(legacy_admin) == frozenset({"motor", "non_motor"})

    dev_feed = hub.get_live_staff_snapshot(allowed_portals=resolve_observer_portals(dev_user))
    assert {row["user_id"] for row in dev_feed} == {"u-motor", "u-nm"}

    # Staging email suppression guard must block Resend HTTP calls cleanly
    called = {"count": 0}
    monkeypatch.setattr("app.services.security_notification_service._post_resend_single", lambda *_a, **_kw: called.__setitem__("count", 1) or (True, 200, ""))
    ok, err = send_otp_email(
        SimpleNamespace(disable_outbound_emails=True, resend_api_key="rk_test", resend_from_email="a@b.com"),
        recipient_email="staff@risklocker.com",
        user_name="Tester",
        otp_code="12345678",
    )
    assert ok is True and err is None
    assert called["count"] == 0


def test_shared_package_has_zero_portal_or_orm_imports():
    py_files = sorted(SHARED_DIR.rglob("*.py"))
    assert py_files, "Expected files inside backend/app/shared/"
    violations: list[str] = []
    for py_file in py_files:
        for mod in _iter_imported_modules(py_file):
            if any(mod == prefix or mod.startswith(f"{prefix}.") for prefix in FORBIDDEN_IN_SHARED_PREFIXES):
                violations.append(f"{py_file.relative_to(ROOT)} imports forbidden module {mod!r}")
    assert not violations, "\n".join(violations)


def test_shared_pure_utilities(tmp_path):
    from datetime import date, datetime, timezone
    from decimal import Decimal
    from uuid import UUID

    from app.shared.artifact_preview import MIME_BY_EXTENSION, extract_tabular_or_text_preview
    from app.shared.gemini_parts import extract_json_object, extract_non_thought_text
    from app.shared.markdown_html_renderer import markdown_to_semantic_html, render_standalone_markdown_page
    from app.shared.python_sandbox import execute_isolated_python_script
    from app.shared.readonly_sql_validator import (
        ReadOnlySQLViolation,
        json_safe_cell,
        validate_readonly_select_sql,
    )
    from app.shared.text_utils import (
        normalize_identifier_dashes,
        normalize_whitespace,
        tokenize_word_diff,
    )

    assert normalize_whitespace("  Lot   12,\nJalan  Merdeka  ") == "Lot 12, Jalan Merdeka"
    assert normalize_identifier_dashes("JKW000237/26−01 – A") == "JKW000237/26-01-A"
    tokens = tokenize_word_diff("Unit 12A Jalan Api", "Unit 12 Jalan Api")
    assert any(t["kind"] == "added" and "12A" in t["text"] for t in tokens)
    assert any(t["kind"] == "removed" and "12" in t["text"] for t in tokens)

    gemini_payload = {
        "candidates": [
            {
                "content": {
                    "parts": [
                        {"text": "internal thought", "thought": True},
                        {"text": '```json\n{"ok": true, "count": 2}\n```'},
                    ]
                }
            }
        ]
    }
    assert "internal thought" not in extract_non_thought_text(gemini_payload)
    assert extract_json_object(gemini_payload) == {"ok": True, "count": 2}
    assert extract_json_object({"candidates": [{"content": {"parts": [{"text": "not json"}]}}]}) == {}

    allowed = frozenset({"nm_sessions", "nm_clause_rules"})
    forbidden = frozenset({"users", "quotation_sessions"})
    wrapped = validate_readonly_select_sql(
        "WITH c AS (SELECT id FROM nm_sessions) SELECT * FROM c JOIN nm_clause_rules ON 1=1",
        allowed_tables=allowed,
        forbidden_tables=forbidden,
        max_limit=50,
    )
    assert "LIMIT 50" in wrapped
    for bad_sql in (
        "",
        "SELECT 1; SELECT 2",
        "DELETE FROM nm_sessions",
        "SELECT * FROM users",
        "SELECT * FROM nm_unknown_table",
        "SELECT $$x$$",
        "SELECT * FROM pg_catalog.pg_tables",
    ):
        with pytest.raises(ReadOnlySQLViolation):
            validate_readonly_select_sql(bad_sql, allowed_tables=allowed, forbidden_tables=forbidden)
    with pytest.raises(ReadOnlySQLViolation):
        validate_readonly_select_sql("SELECT * FROM nm_sessions", allowed_tables=frozenset(), forbidden_tables=forbidden)

    assert json_safe_cell(Decimal("12.50")) == "12.50"
    assert json_safe_cell(date(2026, 1, 2)) == "2026-01-02"
    assert "2026-01-02" in json_safe_cell(datetime(2026, 1, 2, 3, 4, tzinfo=timezone.utc))
    assert json_safe_cell(UUID("00000000-0000-0000-0000-000000000001")) == "00000000-0000-0000-0000-000000000001"

    html_fragment = markdown_to_semantic_html("# Audit <script>alert(1)</script>\n- [x] Done\n| A | B |\n| --- | --- |\n| 1 | 2 |")
    assert "<script>" not in html_fragment and "&lt;script&gt;" in html_fragment
    assert "<table>" in html_fragment and "✅" in html_fragment
    page = render_standalone_markdown_page(title="Brief <1>", md_text="# Hello", download_url="/dl/1", portal_label="RiskLocker Non-Motor")
    assert "RiskLocker Non-Motor" in page and "Brief &lt;1&gt;" in page

    assert MIME_BY_EXTENSION[".csv"][0] == "csv"
    csv_path = tmp_path / "sample.csv"
    csv_path.write_text("code,amount\nFP012B,100\n", encoding="utf-8")
    csv_prev, csv_rows = extract_tabular_or_text_preview("csv", csv_path)
    assert csv_rows == 1 and csv_prev["columns"] == ["code", "amount"]

    sb_ok = tmp_path / "sb_ok"
    res_ok = execute_isolated_python_script(
        script_code='(OUT_DIR / "report.txt").write_text("hi:" + (IN_DIR / "in.txt").read_text(), encoding="utf-8")\nprint("ok")',
        sandbox_root=sb_ok,
        staged_inputs={"in.txt": b"42"},
        timeout_seconds=15,
    )
    assert res_ok.ok is True
    assert "ok" in res_ok.stdout
    assert [p.name for p in res_ok.generated_files] == ["report.txt"]

    outside_target = tmp_path / "outside.txt"
    sb_bad = tmp_path / "sb_bad"
    res_bad = execute_isolated_python_script(
        script_code=f'open({repr(str(outside_target))}, "w").write("nope")',
        sandbox_root=sb_bad,
        timeout_seconds=15,
    )
    assert res_bad.ok is False
    assert not outside_target.exists()
