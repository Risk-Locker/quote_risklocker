"""Hermetic tests for RBAC permissions (dev > admin > staff) and isolation invariants."""

from unittest.mock import MagicMock
import pytest
from app.core.errors import AppError
from app.models.enums import Role
from app.models.tables import User
from app.services.auth_service import (
    _require_user_management_permission,
    delete_user,
)


def _make_user(user_id: str, email: str, role: Role) -> User:
    u = User()
    u.id = user_id
    u.email = email
    u.role = role.value
    u.status = "active"
    return u


def test_staff_cannot_manage_users():
    staff = _make_user("staff-1", "staff@risklocker.com", Role.STAFF)
    target = _make_user("staff-2", "staff2@risklocker.com", Role.STAFF)

    with pytest.raises(AppError) as exc:
        _require_user_management_permission(staff, target)
    assert "permission to manage users" in exc.value.message


def test_dev_can_manage_all_other_roles():
    dev = _make_user("dev-1", "system@risklocker.com", Role.DEV)
    other_dev = _make_user("dev-2", "dev2@risklocker.com", Role.DEV)
    admin = _make_user("admin-1", "admin@risklocker.com", Role.ADMIN)
    staff = _make_user("staff-1", "staff@risklocker.com", Role.STAFF)

    _require_user_management_permission(dev, None)
    for target in (staff, admin, other_dev):
        _require_user_management_permission(dev, target)


def test_admin_can_manage_admin_and_staff_but_not_dev():
    admin = _make_user("admin-1", "admin@risklocker.com", Role.ADMIN)
    other_admin = _make_user("admin-2", "admin2@risklocker.com", Role.ADMIN)
    staff = _make_user("staff-1", "staff@risklocker.com", Role.STAFF)
    dev = _make_user("dev-1", "system@risklocker.com", Role.DEV)

    _require_user_management_permission(admin, None)
    _require_user_management_permission(admin, staff)
    _require_user_management_permission(admin, other_admin)

    with pytest.raises(AppError) as exc:
        _require_user_management_permission(admin, dev)
    assert exc.value.status_code == 403
    assert "developer account" in exc.value.message


def test_cannot_delete_self():
    admin = _make_user("admin-1", "admin@risklocker.com", Role.ADMIN)
    with pytest.raises(AppError) as exc:
        _require_user_management_permission(admin, admin)
    assert "cannot modify your own account" in exc.value.message


def test_delete_user_service_flow():
    db = MagicMock()
    dev = _make_user("dev-1", "system@risklocker.com", Role.DEV)
    staff = _make_user("staff-1", "staff@risklocker.com", Role.STAFF)
    admin = _make_user("admin-1", "admin@risklocker.com", Role.ADMIN)

    db.query.return_value.filter.return_value.delete.return_value = 0

    # Dev deleting staff & admin succeeds
    delete_user(db, dev, staff)
    assert db.delete.called
    assert db.commit.called

    delete_user(db, dev, admin)

    # Admin deleting dev fails hermetically
    with pytest.raises(AppError) as exc:
        delete_user(db, admin, dev)
    assert exc.value.status_code == 403


def test_security_endpoints_reject_staff_and_isolate_dev():
    from datetime import datetime, timedelta, timezone
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    from app.api import routes
    from app.api.deps import AuthContext, current_auth
    from app.core.errors import register_error_handlers
    from app.db.session import get_db
    from app.models.tables import AuthSession, Base, User

    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    db = SessionLocal()

    now = datetime.now(timezone.utc)
    dev = User(id="11111111-1111-1111-1111-111111111111", email="system@risklocker.com", name="Sadik", password_hash="x", role="dev", status="active")
    adm = User(id="22222222-2222-2222-2222-222222222222", email="admin@risklocker.com", password_hash="x", role="admin", status="active")
    stf = User(id="33333333-3333-3333-3333-333333333333", email="staff@risklocker.com", password_hash="x", role="staff", status="active")
    db.add_all([dev, adm, stf])
    db.flush()

    dev_sess = AuthSession(
        id="aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
        user_id=dev.id,
        token_hash="h_dev",
        last_activity_at=now,
        idle_expires_at=now + timedelta(hours=12),
        absolute_expires_at=now + timedelta(hours=12),
        ip_address="203.0.113.1",
    )
    adm_sess = AuthSession(
        id="bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
        user_id=adm.id,
        token_hash="h_adm",
        last_activity_at=now,
        idle_expires_at=now + timedelta(hours=12),
        absolute_expires_at=now + timedelta(hours=12),
        ip_address="203.0.113.2",
    )
    stf_sess = AuthSession(
        id="cccccccc-cccc-cccc-cccc-cccccccccccc",
        user_id=stf.id,
        token_hash="h_stf",
        last_activity_at=now,
        idle_expires_at=now + timedelta(hours=12),
        absolute_expires_at=now + timedelta(hours=12),
        ip_address="203.0.113.3",
    )
    db.add_all([dev_sess, adm_sess, stf_sess])
    db.commit()

    active_ctx = {"ctx": AuthContext(user=stf, session=stf_sess, raw_token="tok")}
    app = FastAPI()
    register_error_handlers(app)
    app.include_router(routes.router, prefix="/api")
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[current_auth] = lambda: active_ctx["ctx"]
    client = TestClient(app)

    # Staff blocked on all /api/security/* endpoints
    active_ctx["ctx"] = AuthContext(user=stf, session=stf_sess, raw_token="tok")
    assert client.get("/api/security/overview").status_code == 403
    assert client.get("/api/security/sessions").status_code == 403
    assert client.get("/api/security/audit-events").status_code == 403
    assert client.get("/api/security/runtime").status_code == 403

    # Admin allowed, cannot see or revoke dev session
    active_ctx["ctx"] = AuthContext(user=adm, session=adm_sess, raw_token="tok")
    ov = client.get("/api/security/overview")
    assert ov.status_code == 200
    assert ov.json()["kpis"]["active_sessions"] == 2  # admin + staff only
    sess_list = client.get("/api/security/sessions").json()["sessions"]
    assert all(s["user_role"] != "dev" for s in sess_list)
    assert client.post(f"/api/security/sessions/{dev_sess.id}/revoke").status_code == 403

    # Dev sees all sessions and can revoke staff session
    active_ctx["ctx"] = AuthContext(user=dev, session=dev_sess, raw_token="tok")
    assert client.get("/api/security/overview").json()["kpis"]["active_sessions"] == 3
    rev = client.post(f"/api/security/sessions/{stf_sess.id}/revoke")
    assert rev.status_code == 200
    assert rev.json()["revoked"] is True
    db.close()
