"""Consolidated hermetic and Postgres-optional tests for Enterprise Auth (Google OAuth + OTP),
3-role RBAC, DB-driven Security Policies, O(1) BanCache, ThreatShield WAF/Honeypot, and SOC Map.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine, inspect

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.db.migrations import discover_migrations
from app.models.enums import Role
from app.models.tables import Base


def test_migration_120_discovered_and_orm_tables_create_cleanly():
    migrations = discover_migrations(ROOT / "migrations")
    versions = [m.version for m in migrations]
    assert 120 in versions
    assert 121 in versions
    assert any(m.name == "120_enterprise_auth_soc_and_policies.sql" for m in migrations)
    assert any(m.name == "121_security_alert_recipients_policy.sql" for m in migrations)

    assert Role.DEV.value == "dev"
    assert Role.ADMIN.value == "admin"
    assert Role.STAFF.value == "staff"
    assert not hasattr(Role, "SUPER_ADMIN")

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    for expected in (
        "security_policies",
        "auth_oauth_challenges",
        "auth_otp_challenges",
        "security_bans",
        "security_threat_events",
    ):
        assert expected in tables

    user_cols = {c["name"] for c in inspector.get_columns("users")}
    assert {"google_email", "google_sub", "otp_email", "alert_email", "google_linked_at", "auth_notified_at"} <= user_cols

    sess_cols = {c["name"] for c in inspector.get_columns("auth_sessions")}
    assert {
        "auth_method",
        "transport_fingerprint",
        "browser_geo_lat",
        "browser_geo_lng",
        "browser_geo_accuracy_m",
        "gps_ip_distance_km",
        "login_telemetry_json",
        "otp_verified_at",
        "revocation_reason",
    } <= sess_cols

    pol_cols = {c["name"] for c in inspector.get_columns("security_policies")}
    assert {"notify_user_on_login", "alert_recipient_user_ids_json"} <= pol_cols


def test_three_role_hierarchy_dev_highest_and_zero_super_admin_refs():
    """Verify dev > admin > staff hierarchy, dev allowed in production, and zero legacy super_admin tokens."""
    from unittest.mock import MagicMock
    from app.auth.rbac import ADMIN_ROLES, BUSINESS_ROLES, DEV_ROLES, can_manage_target
    from app.core.errors import AppError
    from app.models.tables import User
    from app.services.auth_service import _require_user_management_permission

    dev_user = User(id="d1", email="system@risklocker.com", name="Sadik", role="dev", status="active")
    admin_user = User(id="a1", email="admin@risklocker.com", name="Admin", role="admin", status="active")
    staff_user = User(id="s1", email="staff@risklocker.com", name="Staff", role="staff", status="active")

    assert DEV_ROLES == {"dev"}
    assert ADMIN_ROLES == {"dev", "admin"}
    assert BUSINESS_ROLES == {"dev", "admin", "staff"}
    assert can_manage_target(dev_user, "admin") is True
    assert can_manage_target(dev_user, "staff") is True
    assert can_manage_target(admin_user, "staff") is True
    assert can_manage_target(admin_user, "dev") is False
    assert can_manage_target(staff_user, "staff") is False

    # Dev can manage admin and staff, cannot delete self
    _require_user_management_permission(dev_user, admin_user)
    _require_user_management_permission(dev_user, staff_user)
    with pytest.raises(AppError):
        _require_user_management_permission(dev_user, dev_user)

    # Admin cannot manage dev
    with pytest.raises(AppError) as exc:
        _require_user_management_permission(admin_user, dev_user)
    assert exc.value.status_code == 403

    # Verify zero leftover super_admin / Master Admin strings in backend/app or frontend/src
    forbidden = ("Role.SUPER_ADMIN", "super_admin", "Master Admin", "Primary Admin", "Super Admin")
    offenders: list[str] = []
    for base in (ROOT / "backend" / "app", ROOT / "frontend" / "src"):
        for path in base.rglob("*"):
            if path.suffix not in {".py", ".ts", ".tsx"}:
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            for tok in forbidden:
                if tok in text:
                    offenders.append(f"{path.relative_to(ROOT)}:{tok}")
    assert not offenders, f"Leftover legacy role references found: {offenders[:20]}"



def test_security_policy_cache_guardrails_and_pg_sync_dispatch(monkeypatch):
    from dataclasses import replace
    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    from app.core.config import get_settings
    from app.core.errors import AppError
    from app.models.tables import AuditEvent, Base, User, new_id
    from app.services import realtime_pg_bridge
    from app.services.security_policy_service import (
        get_security_policy,
        invalidate_policy_cache,
        update_security_policy,
    )

    invalidate_policy_cache()
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    db = TestingSession()

    dev = User(
        id=new_id(),
        email="system@risklocker.com",
        name="Sadik",
        password_hash="x",
        role="dev",
        status="active",
        google_email="sadik@gmail.com",
        otp_email=None,  # Missing otp_email initially!
    )
    db.add(dev)
    db.commit()

    snap = get_security_policy(db)
    assert snap.auth_mode == "transition"
    assert snap.otp_length == 8
    assert snap.otp_ttl_seconds == 120
    assert snap.session_idle_hours == 72
    assert snap.session_max_hours == 72
    assert snap.ip_drift_match_mode == "subnet_24"
    assert snap.max_active_sessions_per_user == 1

    fake_settings = replace(
        get_settings(),
        google_client_id="cid",
        google_client_secret="csec",
        google_redirect_uri="https://quote.risklocker.com/api/auth/google/callback",
        resend_api_key="rk",
        resend_from_email="no-reply@quote.risklocker.com",
    )

    # Guardrail 1: Cannot switch to google_otp_only while actor lacks otp_email
    with pytest.raises(AppError, match="google_email and otp_email"):
        update_security_policy(db, dev, {"auth_mode": "google_otp_only"}, settings=fake_settings)

    # Guardrail 2: Cannot switch if geofence enabled without valid center/radius
    with pytest.raises(AppError, match="geofence"):
        update_security_policy(db, dev, {"geofence_enabled": True}, settings=fake_settings)

    # Guardrail 3: Rejects invalid CIDR/IP
    with pytest.raises(AppError, match="Invalid IP or CIDR"):
        update_security_policy(db, dev, {"trusted_ips_json": ["not-an-ip"]}, settings=fake_settings)

    # Complete dev otp_email + valid update -> succeeds and notifies PG channel
    dev.otp_email = "sadik@risklocker.com"
    db.commit()
    sync_calls = []
    monkeypatch.setattr(realtime_pg_bridge, "notify_security_sync", lambda ev: sync_calls.append(ev))

    updated = update_security_policy(
        db,
        dev,
        {
            "auth_mode": "google_otp_only",
            "geofence_enabled": True,
            "geofence_label": "Setia Tropika",
            "geofence_center_lat": "1.546900",
            "geofence_center_lng": "103.712800",
            "geofence_radius_km": "10.00",
            "trusted_ips_json": ["203.0.113.0/24"],
        },
        settings=fake_settings,
    )
    assert updated.auth_mode == "google_otp_only"
    assert updated.geofence_enabled is True
    assert updated.trusted_ips == ("203.0.113.0/24",)
    assert sync_calls == [{"type": "policy_updated"}]
    ev = db.scalar(select(AuditEvent).where(AuditEvent.action == "security_policy_updated"))
    assert ev is not None
    assert ev.entity_id is None

    # Cross-worker bridge invalidates local cache and disconnects revoked sessions
    disconnected = []

    class FakeHub:
        def disconnect_session(self, session_id=None, user_id=None, reason="session_revoked"):
            disconnected.append((session_id, user_id, reason))

    realtime_pg_bridge._handle_security_sync_event(FakeHub(), {"type": "policy_updated"})
    realtime_pg_bridge._handle_security_sync_event(
        FakeHub(),
        {"type": "session_revoked", "session_id": "s-123", "reason": "ip_drift"},
    )
    assert disconnected == [("s-123", None, "ip_drift")]
    invalidate_policy_cache()
    db.close()


def test_threat_shield_honeypot_waf_malaysian_safety_and_bancache():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    from app.core.config import get_settings
    from app.core.http_security import RequestSecurityMiddleware, SecurityHeadersMiddleware
    from app.core.security import csrf_token_for_session
    from app.core.threat_shield import ThreatShieldMiddleware, canonicalize_probe_path
    from app.models.tables import Base, SecurityPolicy
    from app.services.security_ban_service import ban_cache, create_ban
    from app.services.security_policy_service import invalidate_policy_cache
    from app.services.threat_aggregator_service import ThreatAggregator, threat_aggregator

    ban_cache.reset()
    threat_aggregator.reset()
    invalidate_policy_cache()

    settings = get_settings()
    app = FastAPI()

    @app.get("/api/health")
    def _health():
        return {"ok": True}

    @app.get("/api/sessions")
    def _sessions(q: str = ""):
        return {"q": q}

    @app.post("/api/auth/otp/verify")
    def _otp_verify():
        return {"verified": True}

    app.add_middleware(RequestSecurityMiddleware, settings=settings, csrf_exempt_paths={"/api/auth/login", "/api/auth/google/init"})
    app.add_middleware(ThreatShieldMiddleware, settings=settings)
    app.add_middleware(SecurityHeadersMiddleware, production=False)

    client = TestClient(app)

    # 1. Malaysian names, apostrophes, and single SQL words are NOT false positives
    for safe_q in ("D'Souza", "Muhammad Ali bin Ahmad", "WYY 1234", "Union Assurance Motor"):
        ok_res = client.get("/api/sessions", params={"q": safe_q})
        assert ok_res.status_code == 200, f"Unexpected false positive for {safe_q}"
        assert "geolocation=(self)" in (ok_res.headers.get("permissions-policy") or "")

    # 2. Auth route Cache-Control: no-store + OTP pending CSRF check
    otp_pending = "otp-tok-abc"
    bad_otp = client.post(
        "/api/auth/otp/verify",
        cookies={settings.effective_otp_pending_cookie_name: otp_pending},
        headers={"Origin": settings.app_origin},
    )
    assert bad_otp.status_code == 403
    valid_csrf = csrf_token_for_session(otp_pending, settings.auth_hash_secret)
    good_otp = client.post(
        "/api/auth/otp/verify",
        cookies={
            settings.effective_otp_pending_cookie_name: otp_pending,
            settings.effective_otp_csrf_cookie_name: valid_csrf,
        },
        headers={"Origin": settings.app_origin, "X-CSRF-Token": valid_csrf},
    )
    assert good_otp.status_code == 200
    assert "no-store" in (good_otp.headers.get("cache-control") or "")

    # 3. Cross-site Sec-Fetch-Site rejected
    cross_res = client.post(
        "/api/auth/otp/verify",
        headers={"Origin": settings.app_origin, "Sec-Fetch-Site": "cross-site"},
    )
    assert cross_res.status_code == 403

    # 4. Honeypot probes blocked 403 immediately (direct + obfuscated paths)
    assert canonicalize_probe_path("//wp-admin/") == "/wp-admin"
    assert canonicalize_probe_path("/foo/../.env") == "/.env"
    for probe in ("/wp-admin", "http://testserver//wp-admin/", "/./wp-admin", "/foo/../wp-admin", "/%2eenv", "/.git/config", "/WP-LOGIN.PHP"):
        res = client.get(probe)
        assert res.status_code == 403, f"Expected 403 for honeypot {probe}"
        assert "no-store" in (res.headers.get("cache-control") or "")

    # After >=3 bot-trap hits, auto-ban locks out subsequent requests on even clean paths
    assert client.get("/api/sessions?q=clean").status_code == 403
    ban_cache.reset()
    threat_aggregator._bot_windows.clear()

    # 5. Scanner User-Agent blocked 403
    assert client.get("/api/sessions", headers={"User-Agent": "sqlmap/1.7"}).status_code == 403

    # 6. OWASP SQLi/XSS/SSRF blocked 403
    assert client.get("/api/sessions?q=1' OR 1=1--").status_code == 403
    assert client.get("/api/sessions?q=<script>alert(1)</script>").status_code == 403
    assert client.get("/api/sessions?q=http://169.254.169.254/latest/meta-data/").status_code == 403

    # 7. ThreatAggregator bounded memory overflow check
    small_agg = ThreatAggregator(max_keys=3)
    for i in range(6):
        small_agg.record(category="honeypot", severity="high", rule_id="probe", ip_address=f"198.51.100.{i}", path=f"/p{i}")
    assert small_agg.buffer_size() <= 4  # 3 normal + 1 overflow bucket
    assert small_agg.total_dropped_overflow == 3

    # 8. Trusted IP immunity + auto-ban flush
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    db.add(SecurityPolicy(id=1, trusted_ips_json=["198.51.100.10/32"]))
    db.commit()
    invalidate_policy_cache()

    assert create_ban(db, ban_type="ip", ban_value="198.51.100.10", reason="test", source="auto_intrusion") is None
    ban_row = create_ban(db, ban_type="ip", ban_value="198.51.100.99", reason="intruder", source="auto_intrusion")
    assert ban_row is not None
    assert ban_cache.match_request(ip_address="198.51.100.99") is not None

    flushed = threat_aggregator.flush_to_db(db, settings)
    assert flushed >= 1
    db.close()
    ban_cache.reset()
    threat_aggregator.reset()
    invalidate_policy_cache()


def test_google_oauth_pkce_jwks_haversine_sub_pinning_and_unauthorized_ban(monkeypatch):
    import json
    from dataclasses import replace
    from datetime import timedelta
    from urllib.parse import parse_qs, urlparse

    import jwt
    from cryptography.hazmat.primitives.asymmetric import rsa
    from jwt.algorithms import RSAAlgorithm
    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    from app.core.config import get_settings
    from app.core.errors import AppError
    from app.models.tables import Base, SecurityBan, SecurityPolicy, SecurityThreatEvent, User, new_id
    from app.services import google_oauth_service
    from app.services.security_ban_service import ban_cache
    from app.services.security_policy_service import invalidate_policy_cache
    from app.services.threat_aggregator_service import threat_aggregator

    ban_cache.reset()
    threat_aggregator.reset()
    invalidate_policy_cache()

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()

    sadik = User(
        id=new_id(),
        email="system@risklocker.com",
        name="Sadik",
        password_hash="x",
        role="dev",
        status="active",
        google_email="sadik.dev@gmail.com",
        otp_email="sadik@risklocker.com",
        alert_email="sadik@risklocker.com",
    )
    db.add(sadik)
    db.add(SecurityPolicy(id=1, require_live_geolocation=True, auto_ban_unauthorized_google=True))
    db.commit()

    settings = replace(
        get_settings(),
        google_client_id="692462833904-test.apps.googleusercontent.com",
        google_client_secret="test-client-secret",
        google_redirect_uri="http://localhost:3000/api/auth/google/callback",
    )

    # 1. Haversine Setia Tropika -> KL Sentral (~290 km)
    dist = google_oauth_service.haversine_km(1.5469, 103.7128, 3.1344, 101.6861)
    assert 275.0 < dist < 310.0

    # 2. HKDF-Fernet PKCE roundtrip
    enc = google_oauth_service.encrypt_pkce_verifier("secret-verifier-xyz", settings.auth_hash_secret)
    assert enc != "secret-verifier-xyz"
    assert google_oauth_service.decrypt_pkce_verifier(enc, settings.auth_hash_secret) == "secret-verifier-xyz"

    # 3. Missing live GPS rejected when policy requires geolocation
    with pytest.raises(AppError, match="Live location permission"):
        google_oauth_service.init_google_oauth(
            db,
            settings,
            redirect_to="/sessions",
            client_ip="203.0.113.5",
            headers={"User-Agent": "Mozilla/5.0"},
            gps_lat=None,
            gps_lng=None,
            gps_accuracy_m=None,
            gps_captured_at=None,
            device_token_hash="devhash1",
        )

    # 4. Generate RS256 test keypair & mock JWKS + token exchange
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwk_pub = json.loads(RSAAlgorithm.to_jwk(private_key.public_key()))
    jwk_pub["kid"] = "test-kid-1"
    monkeypatch.setattr(google_oauth_service, "_fetch_google_jwks", lambda force_refresh=False: [jwk_pub])

    def _run_oauth_flow(email_claim: str, sub_claim: str, dev_hash: str = "devhash-ok"):
        auth_url, binding = google_oauth_service.init_google_oauth(
            db,
            settings,
            redirect_to="/sessions",
            client_ip="203.0.113.5",
            headers={"User-Agent": "Mozilla/5.0 Chrome/120.0.0.0 Safari/537.36"},
            gps_lat=1.5469,
            gps_lng=103.7128,
            gps_accuracy_m=12.5,
            gps_captured_at=None,
            device_token_hash=dev_hash,
        )
        qs = parse_qs(urlparse(auth_url).query)
        state = qs["state"][0]
        nonce = qs["nonce"][0]

        import datetime as dt

        now = dt.datetime.now(dt.timezone.utc)
        id_tok = jwt.encode(
            {
                "iss": "https://accounts.google.com",
                "aud": settings.google_client_id,
                "sub": sub_claim,
                "email": email_claim,
                "email_verified": True,
                "nonce": nonce,
                "iat": int(now.timestamp()),
                "exp": int((now + timedelta(minutes=5)).timestamp()),
            },
            private_key,
            algorithm="RS256",
            headers={"kid": "test-kid-1"},
        )
        monkeypatch.setattr(
            google_oauth_service,
            "_exchange_code_for_tokens",
            lambda **kw: {"id_token": id_tok},
        )
        return google_oauth_service.complete_google_oauth(
            db,
            settings,
            code="auth-code-123",
            state=state,
            binding_cookie=binding,
            client_ip="203.0.113.5",
            headers={"User-Agent": "Mozilla/5.0 Chrome/120.0.0.0 Safari/537.36"},
            device_token_hash=dev_hash,
        )

    # First login pins google_sub
    res = _run_oauth_flow("sadik.dev@gmail.com", "sub-sadik-001")
    assert res.user.id == sadik.id
    assert res.user.google_sub == "sub-sadik-001"

    # Mismatched google_sub is blocked as hijack attempt
    with pytest.raises(google_oauth_service.GoogleOAuthBlockedError, match="subject mismatch"):
        _run_oauth_flow("sadik.dev@gmail.com", "sub-spoofed-999")

    # Unauthorized Gmail triggers permanent email + device ban and threat event
    with pytest.raises(google_oauth_service.GoogleOAuthBlockedError, match="Unauthorized Google"):
        _run_oauth_flow("outsider@gmail.com", "sub-outsider-1", dev_hash="bad-dev-hash")

    assert ban_cache.match_request(google_email="outsider@gmail.com") is not None
    assert ban_cache.match_request(device_token_hash="bad-dev-hash") is not None
    bans = db.scalars(select(SecurityBan).where(SecurityBan.ban_value == "outsider@gmail.com")).all()
    assert len(bans) == 1
    threats = db.scalars(select(SecurityThreatEvent).where(SecurityThreatEvent.attempted_email == "outsider@gmail.com")).all()
    assert len(threats) == 1

    db.close()
    ban_cache.reset()
    threat_aggregator.reset()
    invalidate_policy_cache()


def test_otp_60s_expiry_3_attempts_12h_single_session_and_auto_revoke():
    from dataclasses import replace
    from datetime import datetime, timedelta, timezone

    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    from app.core.config import get_settings
    from app.core.errors import AppError
    from app.models.tables import AuthOtpChallenge, AuthSession, Base, SecurityPolicy, User, new_id
    from app.services.auth_service import (
        authenticate_session,
        change_password,
        create_user,
        login_with_password,
        update_user,
    )
    from app.services.google_oauth_service import GoogleOAuthCompletionResult
    from app.services.otp_service import (
        OtpChallengeTerminatedError,
        create_otp_challenge,
        verify_otp_challenge,
    )
    from app.services.security_policy_service import invalidate_policy_cache
    from app.services.security_telemetry_service import compute_transport_fingerprint
    from app.services.threat_aggregator_service import threat_aggregator

    threat_aggregator.reset()
    invalidate_policy_cache()
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()

    dev = User(
        id=new_id(),
        email="system@risklocker.com",
        name="Sadik",
        password_hash="hash-unused",
        role="dev",
        status="active",
        google_email="sadik.dev@gmail.com",
        google_sub="sub-sadik",
        otp_email="sadik@risklocker.com",
        alert_email="sadik@risklocker.com",
    )
    db.add(dev)
    db.add(
        SecurityPolicy(
            id=1,
            auth_mode="transition",
            otp_length=8,
            otp_ttl_seconds=60,
            otp_max_attempts=3,
            session_idle_hours=12,
            session_max_hours=12,
            max_active_sessions_per_user=1,
            auto_revoke_on_ip_change=True,
            ip_drift_match_mode="exact",
            auto_revoke_on_device_change=True,
        )
    )
    db.commit()
    settings = replace(get_settings())
    headers_ok = {
        "User-Agent": "Mozilla/5.0 Chrome/121.0.0.0 Safari/537.36",
        "Accept-Language": "en-MY,en;q=0.9",
        "Sec-Ch-Ua-Platform": '"Windows"',
    }
    tf_ok = compute_transport_fingerprint(
        headers_ok["User-Agent"],
        accept_language=headers_ok["Accept-Language"],
        sec_ch_ua_platform=headers_ok["Sec-Ch-Ua-Platform"],
        device_token_hash="devtok-1",
    )

    completion = GoogleOAuthCompletionResult(
        user=dev,
        google_email="sadik.dev@gmail.com",
        google_sub="sub-sadik",
        redirect_to="/sessions",
        ip_address="203.0.113.10",
        network_prefix="203.0.113.0/24",
        transport_fingerprint=tf_ok,
        device_fingerprint="dfp-1",
        device_token_hash="devtok-1",
        user_agent=headers_ok["User-Agent"],
        browser_geo_lat=1.5469,
        browser_geo_lng=103.7128,
        browser_geo_accuracy_m=10.0,
        gps_ip_distance_km=5.2,
        ip_geo={"city": "Johor Bahru", "country": "Malaysia"},
        anomalies=(),
    )

    # 1. Valid 8-digit OTP -> 12h session created
    ch1, tok1, code1 = create_otp_challenge(db, settings, completion)
    assert len(code1) == 8 and code1.isdigit()
    u1, sess1, raw_sess1, _summary = verify_otp_challenge(
        db,
        settings,
        pending_token=tok1,
        code=code1,
        client_ip="203.0.113.10",
        headers=headers_ok,
        device_token_hash="devtok-1",
    )
    assert u1.id == dev.id
    assert sess1.auth_method == "google_oauth_otp"
    assert sess1.otp_verified_at is not None
    diff_hours = (sess1.absolute_expires_at - sess1.created_at).total_seconds() / 3600.0
    assert 11.9 <= diff_hours <= 12.1

    # 2. Second OTP verification revokes first session (max_active_sessions_per_user = 1)
    _, tok2, code2 = create_otp_challenge(db, settings, completion)
    _, sess2, raw_sess2, _ = verify_otp_challenge(
        db,
        settings,
        pending_token=tok2,
        code=code2,
        client_ip="203.0.113.10",
        headers=headers_ok,
        device_token_hash="devtok-1",
    )
    db.refresh(sess1)
    assert sess1.revoked_at is not None
    assert sess1.revocation_reason == "new_login_single_session"

    # 3. Valid request succeeds, IP drift auto-revokes immediately
    authenticate_session(
        db,
        settings,
        raw_sess2,
        ip_address="203.0.113.10",
        user_agent=headers_ok["User-Agent"],
        headers=headers_ok,
        device_token_hash="devtok-1",
    )
    with pytest.raises(AppError, match="IP address changed"):
        authenticate_session(
            db,
            settings,
            raw_sess2,
            ip_address="203.0.113.99",
            user_agent=headers_ok["User-Agent"],
            headers=headers_ok,
            device_token_hash="devtok-1",
        )
    db.refresh(sess2)
    assert sess2.revoked_at is not None
    assert sess2.revocation_reason == "ip_changed"

    # 4. Device / transport fingerprint change auto-revokes immediately
    _, tok3, code3 = create_otp_challenge(db, settings, completion)
    _, sess3, raw_sess3, _ = verify_otp_challenge(
        db,
        settings,
        pending_token=tok3,
        code=code3,
        client_ip="203.0.113.10",
        headers=headers_ok,
        device_token_hash="devtok-1",
    )
    with pytest.raises(AppError, match="device fingerprint changed"):
        authenticate_session(
            db,
            settings,
            raw_sess3,
            ip_address="203.0.113.10",
            user_agent="Mozilla/5.0 Firefox/120.0",
            headers={"User-Agent": "Mozilla/5.0 Firefox/120.0", "Accept-Language": "fr-FR"},
            device_token_hash="devtok-1",
        )
    db.refresh(sess3)
    assert sess3.revocation_reason == "device_changed"

    # 5. 60-second expiry terminates OTP challenge cleanly
    ch_exp, tok_exp, code_exp = create_otp_challenge(db, settings, completion)
    ch_exp.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    db.commit()
    with pytest.raises(OtpChallengeTerminatedError, match="expired"):
        verify_otp_challenge(db, settings, pending_token=tok_exp, code=code_exp, client_ip="203.0.113.10", headers=headers_ok)

    # 6. Max 3 wrong attempts invalidates OTP challenge & requires restart
    ch_fail, tok_fail, code_fail = create_otp_challenge(db, settings, completion)
    wrong = "00000000" if code_fail != "00000000" else "99999999"
    with pytest.raises(AppError, match="2 attempt"):
        verify_otp_challenge(db, settings, pending_token=tok_fail, code=wrong, client_ip="203.0.113.10", headers=headers_ok)
    with pytest.raises(AppError, match="1 attempt"):
        verify_otp_challenge(db, settings, pending_token=tok_fail, code=wrong, client_ip="203.0.113.10", headers=headers_ok)
    with pytest.raises(OtpChallengeTerminatedError, match="3 incorrect"):
        verify_otp_challenge(db, settings, pending_token=tok_fail, code=wrong, client_ip="203.0.113.10", headers=headers_ok)
    db.refresh(ch_fail)
    assert ch_fail.invalidated_at is not None

    # 7. Dual-email create_user + update_user reset_google_sub + 410 Gone in google_otp_only
    staff = create_user(
        db,
        dev,
        "ali@risklocker.com",
        "staff",
        name="Ali",
        google_email="ali.work@gmail.com",
        otp_email="ali@risklocker.com",
        alert_email="ali@risklocker.com",
    )
    assert staff.google_email == "ali.work@gmail.com"
    assert staff.otp_email == "ali@risklocker.com"
    staff.google_sub = "sub-ali"
    db.commit()
    updated_staff = update_user(db, dev, staff, reset_google_sub=True)
    assert updated_staff.google_sub is None

    policy_row = db.get(SecurityPolicy, 1)
    policy_row.auth_mode = "google_otp_only"
    db.commit()
    invalidate_policy_cache()
    with pytest.raises(AppError) as exc_login:
        login_with_password(db, settings, "system@risklocker.com", "pw", None, "203.0.113.10")
    assert exc_login.value.status_code == 410
    with pytest.raises(AppError) as exc_cp:
        change_password(db, dev, "old", "newpassword123")
    assert exc_cp.value.status_code == 410

    db.close()
    threat_aggregator.reset()
    invalidate_policy_cache()


def test_resend_security_notification_otp_batch_throttle_and_circuit_breaker(monkeypatch):
    from dataclasses import replace
    from datetime import datetime, timezone
    from unittest.mock import MagicMock, patch

    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    from app.core.config import get_settings
    from app.models.tables import Base, SecurityPolicy, User, new_id
    from app.services.security_notification_service import (
        _BRAND_LOGO_CID,
        collect_login_alert_recipients,
        collect_privileged_alert_recipients,
        reset_notification_state_for_tests,
        send_intrusion_alert,
        send_login_alert_batch,
        send_otp_email,
        send_signin_attempt_alert_batch,
    )
    from app.services.security_policy_service import invalidate_policy_cache

    reset_notification_state_for_tests()
    invalidate_policy_cache()
    monkeypatch.setenv("RESEND_API_KEY", "re_test_12345")
    monkeypatch.setenv("RESEND_FROM_EMAIL", "RiskLocker Security <no-reply@quote.risklocker.com>")

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()

    dev = User(id=new_id(), email="system@risklocker.com", name="Sadik", password_hash="x", role="dev", status="active", alert_email="sadik.ops@outlook.com")
    adm = User(id=new_id(), email="admin@risklocker.com", name="Admin", password_hash="x", role="admin", status="active", alert_email="admin.ops@outlook.com")
    stf = User(id=new_id(), email="staff@risklocker.com", name="Staff", password_hash="x", role="staff", status="active", otp_email="staff.otp@outlook.com", alert_email="staff.alert@outlook.com")
    other_stf = User(id=new_id(), email="other@risklocker.com", name="Other", password_hash="x", role="staff", status="active", alert_email="other@outlook.com")
    pol = SecurityPolicy(id=1, notify_user_on_login=True, alert_recipient_user_ids_json=[])
    db.add_all([dev, adm, stf, other_stf, pol])
    db.commit()

    # 0a. With empty alert_recipient_user_ids_json, ONLY the logging-in user receives sign-in confirmation (zero hardcoded all-admins)
    assert collect_privileged_alert_recipients(db) == []
    assert collect_login_alert_recipients(db, stf) == ["staff.alert@outlook.com"]

    # 0b. Selecting 1 admin + 1 staff notifier sends to [actor + adm + other_stf] and omits unselected dev
    pol.alert_recipient_user_ids_json = [adm.id, other_stf.id]
    db.commit()
    invalidate_policy_cache()
    recipients = collect_login_alert_recipients(db, stf)
    assert set(recipients) == {"staff.alert@outlook.com", "admin.ops@outlook.com", "other@outlook.com"}
    assert "sadik.ops@outlook.com" not in recipients

    # 0c. Self-login deduplication: if selected notifier (adm) signs in themselves, adm gets ONLY 1 email, never 2!
    adm_self = collect_login_alert_recipients(db, adm)
    assert adm_self.count("admin.ops@outlook.com") == 1
    assert set(adm_self) == {"admin.ops@outlook.com", "other@outlook.com"}

    # 0d. notify_user_on_login=False omits logging-in staff unless they are an alert recipient
    pol.notify_user_on_login = False
    db.commit()
    invalidate_policy_cache()
    assert set(collect_login_alert_recipients(db, stf)) == {"admin.ops@outlook.com", "other@outlook.com"}

    pol.notify_user_on_login = True
    pol.alert_recipient_user_ids_json = [dev.id, adm.id]
    db.commit()
    invalidate_policy_cache()
    recipients = collect_login_alert_recipients(db, stf)

    settings = replace(
        get_settings(),
        resend_api_key="re_test_12345",
        resend_from_email="RiskLocker Security <no-reply@quote.risklocker.com>",
    )

    with patch("httpx.Client.post") as mock_post:
        mock_post.return_value = MagicMock(status_code=200, text="ok")

        # 1. OTP email sent strictly to Outlook otp_email with 8-digit code & from RiskLocker Security
        ok, err = send_otp_email(
            settings,
            recipient_email="staff.otp@outlook.com",
            user_name="Staff",
            otp_code="48291034",
            ttl_seconds=120,
            ip_address="203.0.113.15",
            location_label="Johor Bahru, Malaysia",
            device_summary="Chrome 121 · Windows",
        )
        assert ok is True and err is None
        otp_payload = mock_post.call_args.kwargs["json"]
        assert otp_payload["from"] == "RiskLocker Security <no-reply@quote.risklocker.com>"
        assert otp_payload["to"] == ["staff.otp@outlook.com"]
        assert "48291034" in otp_payload["html"]
        assert "2 minutes" in otp_payload["html"]
        assert f"cid:{_BRAND_LOGO_CID}" in otp_payload["html"]
        assert otp_payload["attachments"][0]["content_id"] == _BRAND_LOGO_CID
        for forbidden_style in ("border-radius: 999px", "Courier New", "#065f46", "#475569", "#f1f5f9", "#0f172a"):
            assert forbidden_style not in otp_payload["html"]
        for expected_tok in ("#f5f5f7", "#1b1717", "#e5e5ea", "JetBrains Mono"):
            assert expected_tok in otp_payload["html"]

        # 1b. Incomplete Sign-In Attempt alert goes to [actor + configured recipients] with DD/MM/YYYY MYT & DESIGN-SYSTEM styling
        sent_notice = send_signin_attempt_alert_batch(
            settings,
            recipients=recipients,
            actor_name="Staff",
            actor_email="staff@risklocker.com",
            actor_role="staff",
            google_email="staff.login@gmail.com",
            ip_address="203.0.113.15",
            location_label="Johor Bahru, Malaysia",
            isp="TM Net",
            device_summary="Chrome 121 · Windows",
            gps_lat=1.5469,
            gps_lng=103.7128,
            gps_ip_distance_km=4.5,
            failure_reason="Verification code expired before completion",
            attempt_time_utc=datetime(2026, 12, 8, 12, 0, 0, tzinfo=timezone.utc),
        )
        assert sent_notice is True
        notice_body = mock_post.call_args.kwargs["json"]
        assert set(notice_body["to"]) == set(recipients)
        assert f"cid:{_BRAND_LOGO_CID}" in notice_body["html"]
        assert notice_body["attachments"][0]["content_id"] == _BRAND_LOGO_CID
        assert "08/12/2026, 20:00:00 MYT" in notice_body["html"]
        assert "Sign-in attempt not completed" in notice_body["subject"]

        # 2. Login confirmed alert formats DD/MM/YYYY MYT, DESIGN-SYSTEM styling, inline CID logo, and clickable Maps link
        sent_batch = send_login_alert_batch(
            settings,
            recipients=recipients,
            actor_name="Staff",
            actor_email="staff@risklocker.com",
            actor_role="staff",
            google_email="staff.login@gmail.com",
            ip_address="203.0.113.15",
            location_label="Johor Bahru, Malaysia",
            isp="TM Net",
            device_summary="Chrome 121 · Windows",
            gps_lat=1.5469,
            gps_lng=103.7128,
            gps_ip_distance_km=4.5,
            anomalies=[],
            login_time_utc=datetime(2026, 12, 8, 12, 0, 0, tzinfo=timezone.utc),
        )
        assert sent_batch is True
        batch_body = mock_post.call_args.kwargs["json"]
        assert set(batch_body["to"]) == set(recipients)
        assert f"cid:{_BRAND_LOGO_CID}" in batch_body["html"]
        assert batch_body["attachments"][0]["content_id"] == _BRAND_LOGO_CID
        assert "Sign-in recorded: Staff" == batch_body["subject"]
        assert "08/12/2026, 20:00:00 MYT" in batch_body["html"]
        assert "https://maps.google.com/?q=1.546900,103.712800" in batch_body["html"]
        for forbidden_style in ("border-radius: 999px", "Courier New", "#065f46", "#475569", "#f1f5f9", "#0f172a"):
            assert forbidden_style not in batch_body["html"]

        # 3. Intrusion throttle allows first alert even when VM uptime (monotonic clock) < 600s,
        #    and suppresses duplicate alert within cooldown window
        with patch("app.services.security_notification_service.time.monotonic", return_value=12.5):
            assert send_intrusion_alert(settings, recipients=["sadik.ops@outlook.com"], event_type="unauthorized_google", attempted_email="bad@gmail.com", ip_address="198.51.100.77") is True
            assert send_intrusion_alert(settings, recipients=["sadik.ops@outlook.com"], event_type="unauthorized_google", attempted_email="bad@gmail.com", ip_address="198.51.100.77") is False

        # 4. 429 quota shield trips circuit breaker cleanly
        mock_post.return_value = MagicMock(status_code=429, text="rate_limited")
        assert send_intrusion_alert(settings, recipients=["sadik.ops@outlook.com"], event_type="other_event", attempted_email="bad2@gmail.com", ip_address="198.51.100.88") is False
        ok2, err2 = send_otp_email(settings, recipient_email="staff.otp@outlook.com", user_name="Staff", otp_code="11112222")
        assert ok2 is False and "throttled" in (err2 or "").lower()

    reset_notification_state_for_tests()
    invalidate_policy_cache()
    db.close()


def test_auth_oauth_otp_flow_and_soc_endpoints_end_to_end(monkeypatch):
    import json
    from dataclasses import replace
    from datetime import datetime, timedelta, timezone
    from unittest.mock import MagicMock, patch
    from urllib.parse import parse_qs, urlparse

    import jwt
    from cryptography.hazmat.primitives.asymmetric import rsa
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from jwt.algorithms import RSAAlgorithm
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    from app.api import routes
    from app.api.deps import settings_dep
    from app.core.config import get_settings
    from app.core.errors import register_error_handlers
    from app.core.http_security import RequestSecurityMiddleware, SecurityHeadersMiddleware
    from app.db.session import get_db
    from app.models.tables import Base, IpGeoCache, SecurityBan, SecurityPolicy, User, new_id
    from app.services import google_oauth_service, otp_service
    from app.services.security_ban_service import ban_cache
    from app.services.security_notification_service import reset_notification_state_for_tests
    from app.services.security_policy_service import invalidate_policy_cache
    from app.services.threat_aggregator_service import threat_aggregator

    ban_cache.reset()
    threat_aggregator.reset()
    invalidate_policy_cache()
    reset_notification_state_for_tests()
    monkeypatch.setenv("RESEND_API_KEY", "re_test_e2e_key")

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    db = SessionLocal()

    sadik = User(
        id=new_id(),
        email="system@risklocker.com",
        name="Sadik",
        password_hash="x",
        role="dev",
        status="active",
        google_email="sadik.dev@gmail.com",
        otp_email="sadik@risklocker.com",
        alert_email="sadik@risklocker.com",
    )
    staff = User(
        id=new_id(),
        email="nina@risklocker.com",
        name="Nina",
        password_hash="x",
        role="staff",
        status="active",
        google_email="nina.rl@gmail.com",
        otp_email="nina@risklocker.com",
        alert_email="nina@risklocker.com",
    )
    db.add_all([sadik, staff])
    db.add(
        SecurityPolicy(
            id=1,
            auth_mode="transition",
            require_live_geolocation=True,
            auto_ban_unauthorized_google=True,
            notify_user_on_login=True,
            alert_recipient_user_ids_json=[sadik.id],
        )
    )
    db.add(
        IpGeoCache(
            ip_address="203.0.113.55",
            network_prefix="203.0.113.0/24",
            city="Johor Bahru",
            country="Malaysia",
            country_code="MY",
            latitude=1.5469,
            longitude=103.7128,
            source="test",
        )
    )
    db.commit()

    settings = replace(
        get_settings(),
        app_origin="http://localhost:3000",
        cors_origins=("http://localhost:3000",),
        google_client_id="692462833904-e2e.apps.googleusercontent.com",
        google_client_secret="e2e-secret",
        google_redirect_uri="http://localhost:3000/api/auth/google/callback",
        resend_api_key="re_test_e2e_key",
        resend_from_email="RiskLocker Security <no-reply@quote.risklocker.com>",
    )

    app = FastAPI()
    register_error_handlers(app)
    app.add_middleware(
        RequestSecurityMiddleware,
        settings=settings,
        csrf_exempt_paths={"/api/auth/login", "/api/auth/google/init"},
    )
    app.add_middleware(SecurityHeadersMiddleware, production=False)
    app.include_router(routes.router, prefix="/api")

    def _override_db():
        yield db

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[settings_dep] = lambda: settings

    client = TestClient(app, base_url="http://localhost:3000", follow_redirects=False)

    # 1. Public /api/auth/mode (OPSEC-safe: omits geofence_enabled, geofence_label, otp_max_attempts, etc.)
    mode_res = client.get("/api/auth/mode")
    assert mode_res.status_code == 200
    mode_json = mode_res.json()
    assert mode_json["auth_mode"] == "transition"
    assert mode_json["google_oauth_configured"] is True
    assert set(mode_json.keys()) == {"auth_mode", "require_live_geolocation", "google_oauth_configured"}

    # 2. Google OAuth Init -> sets tx & device cookies
    init_res = client.post(
        "/api/auth/google/init",
        json={"redirect_to": "/sessions", "gps_lat": 1.5469, "gps_lng": 103.7128, "gps_accuracy_m": 8.0},
        headers={"Origin": "http://localhost:3000", "User-Agent": "Mozilla/5.0 Chrome/121.0.0.0 Safari/537.36"},
    )
    assert init_res.status_code == 200
    auth_url = init_res.json()["authorize_url"]
    qs = parse_qs(urlparse(auth_url).query)
    state, nonce = qs["state"][0], qs["nonce"][0]

    # 3. Mock Google JWKS + token endpoint + Resend, capture generated OTP plaintext
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwk_pub = json.loads(RSAAlgorithm.to_jwk(private_key.public_key()))
    jwk_pub["kid"] = "e2e-kid"
    monkeypatch.setattr(google_oauth_service, "_fetch_google_jwks", lambda force_refresh=False: [jwk_pub])

    now = datetime.now(timezone.utc)
    id_tok = jwt.encode(
        {
            "iss": "https://accounts.google.com",
            "aud": settings.google_client_id,
            "sub": "sub-sadik-e2e",
            "email": "sadik.dev@gmail.com",
            "email_verified": True,
            "nonce": nonce,
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(minutes=5)).timestamp()),
        },
        private_key,
        algorithm="RS256",
        headers={"kid": "e2e-kid"},
    )
    monkeypatch.setattr(google_oauth_service, "_exchange_code_for_tokens", lambda **kw: {"id_token": id_tok})
    monkeypatch.setattr(otp_service, "generate_numeric_otp", lambda length=8: "87654321")

    with patch("app.services.security_notification_service._post_resend_single", return_value=(True, 200, "ok")) as mock_single, patch(
        "app.services.security_notification_service._post_resend_group", return_value=True
    ) as mock_group:
        cb_res = client.get(
            f"/api/auth/google/callback?code=c1&state={state}",
            headers={"User-Agent": "Mozilla/5.0 Chrome/121.0.0.0 Safari/537.36"},
        )
        assert cb_res.status_code == 302
        assert "/login/verify-otp" in cb_res.headers["location"]
        assert "masked_email" not in cb_res.headers["location"]
        otp_csrf = client.cookies.get(settings.effective_otp_csrf_cookie_name)
        assert otp_csrf
        assert mock_single.call_count == 1  # OTP email strictly to staff otp_email
        assert mock_group.call_count == 0   # No pre-OTP group notice

        # 4. Complete OTP verification -> sets canonical session cookies + triggers single Login Confirmed alert
        ver_res = client.post(
            "/api/auth/otp/verify",
            json={"code": "87654321"},
            headers={
                "Origin": "http://localhost:3000",
                "X-CSRF-Token": otp_csrf,
                "User-Agent": "Mozilla/5.0 Chrome/121.0.0.0 Safari/537.36",
            },
        )
        assert ver_res.status_code == 200
        assert ver_res.json()["user"]["email"] == "system@risklocker.com"
        assert ver_res.json()["user"]["name"] == "Sadik"
        assert ver_res.json()["redirect_to"] == "/sessions"
        assert mock_group.call_count == 1  # Single Login Confirmed batch

    # 4b. Failed/expired OTP verification triggers 1 Sign-In Attempt Not Logged In alert to [actor + Dev/Admin]
    unauth_client = TestClient(app, base_url="http://localhost:3000", follow_redirects=False)
    init2_res = unauth_client.post(
        "/api/auth/google/init",
        json={"redirect_to": "/sessions", "gps_lat": 1.5469, "gps_lng": 103.7128, "gps_accuracy_m": 8.0},
        headers={"Origin": "http://localhost:3000", "User-Agent": "Mozilla/5.0 Chrome/121.0.0.0 Safari/537.36"},
    )
    assert init2_res.status_code == 200
    qs2 = parse_qs(urlparse(init2_res.json()["authorize_url"]).query)
    state2, nonce2 = qs2["state"][0], qs2["nonce"][0]
    id_tok2 = jwt.encode(
        {
            "iss": "https://accounts.google.com",
            "aud": settings.google_client_id,
            "sub": "sub-sadik-e2e",
            "email": "sadik.dev@gmail.com",
            "email_verified": True,
            "nonce": nonce2,
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(minutes=5)).timestamp()),
        },
        private_key,
        algorithm="RS256",
        headers={"kid": "e2e-kid"},
    )
    monkeypatch.setattr(google_oauth_service, "_exchange_code_for_tokens", lambda **kw: {"id_token": id_tok2})
    with patch("app.services.security_notification_service._post_resend_single", return_value=(True, 200, "ok")), patch(
        "app.services.security_notification_service._post_resend_group", return_value=True
    ) as mock_attempt_group:
        cb2_res = unauth_client.get(
            f"/api/auth/google/callback?code=c2&state={state2}",
            headers={"User-Agent": "Mozilla/5.0 Chrome/121.0.0.0 Safari/537.36"},
        )
        assert cb2_res.status_code == 302
        otp2_csrf = unauth_client.cookies.get(settings.effective_otp_csrf_cookie_name)
        assert otp2_csrf
        assert mock_attempt_group.call_count == 0
        for _ in range(3):
            bad_res = unauth_client.post(
                "/api/auth/otp/verify",
                json={"code": "00000000"},
                headers={
                    "Origin": "http://localhost:3000",
                    "X-CSRF-Token": otp2_csrf,
                    "User-Agent": "Mozilla/5.0 Chrome/121.0.0.0 Safari/537.36",
                },
            )
            assert bad_res.status_code == 401
        assert mock_attempt_group.call_count == 1
        sent_attempt_payload = mock_attempt_group.call_args.args[1]
        assert "Sign-in attempt not completed" in sent_attempt_payload["subject"]
        assert "sadik@risklocker.com" in sent_attempt_payload["to"]

    csrf_tok = client.cookies.get(settings.effective_csrf_cookie_name)
    assert csrf_tok

    # 5. SOC policy switch & available_recipients picker check (any role including staff selectable)
    get_pol = client.get(
        "/api/security/policies",
        headers={"User-Agent": "Mozilla/5.0 Chrome/121.0.0.0 Safari/537.36"},
    )
    assert get_pol.status_code == 200
    avail_ids = {r["id"] for r in get_pol.json()["available_recipients"]}
    assert {sadik.id, staff.id} <= avail_ids

    pol_res = client.patch(
        "/api/security/policies",
        json={
            "auth_mode": "google_otp_only",
            "alert_recipient_user_ids_json": [sadik.id, staff.id],
            "notify_user_on_login": False,
        },
        headers={"Origin": "http://localhost:3000", "X-CSRF-Token": csrf_tok, "User-Agent": "Mozilla/5.0 Chrome/121.0.0.0 Safari/537.36"},
    )
    assert pol_res.status_code == 200
    assert pol_res.json()["policy"]["auth_mode"] == "google_otp_only"
    assert pol_res.json()["policy"]["notify_user_on_login"] is False
    assert pol_res.json()["policy"]["alert_recipient_user_ids_json"] == [sadik.id, staff.id]

    # Password login now returns 410 Gone
    gone_res = client.post(
        "/api/auth/login",
        json={"email": "system@risklocker.com", "password": "ignored"},
        headers={"Origin": "http://localhost:3000"},
    )
    assert gone_res.status_code == 410

    # 6. Manual Ban + Revoke Ban + SOC Map + Notify Onboarding
    ban_res = client.post(
        "/api/security/bans",
        json={"ban_type": "ip", "ban_value": "198.51.100.77", "reason": "Manual test ban"},
        headers={"Origin": "http://localhost:3000", "X-CSRF-Token": csrf_tok, "User-Agent": "Mozilla/5.0 Chrome/121.0.0.0 Safari/537.36"},
    )
    assert ban_res.status_code == 200
    ban_id = ban_res.json()["ban"]["id"]

    assert len(client.get("/api/security/bans", headers={"User-Agent": "Mozilla/5.0 Chrome/121.0.0.0 Safari/537.36"}).json()["bans"]) >= 1
    rev_res = client.post(
        f"/api/security/bans/{ban_id}/revoke",
        json={"lift_reason": "Verified test"},
        headers={"Origin": "http://localhost:3000", "X-CSRF-Token": csrf_tok, "User-Agent": "Mozilla/5.0 Chrome/121.0.0.0 Safari/537.36"},
    )
    assert rev_res.status_code == 200 and rev_res.json()["revoked"] is True

    # 6b. Ban email + linked device, then one-click unblock-email lifts both
    from app.services.security_ban_service import create_ban

    create_ban(
        db,
        ban_type="google_email",
        ban_value="wrongban@gmail.com",
        reason="Unauthorized Google account",
        source="auto_intrusion",
    )
    create_ban(
        db,
        ban_type="device_token_hash",
        ban_value="deadbeef1234",
        reason="Device used by unauthorized Google account (wrongban@gmail.com)",
        source="auto_intrusion",
        evidence={"google_email": "wrongban@gmail.com"},
    )
    free_res = client.post(
        "/api/security/bans/unblock-email",
        json={"email": "wrongban@gmail.com"},
        headers={"Origin": "http://localhost:3000", "X-CSRF-Token": csrf_tok, "User-Agent": "Mozilla/5.0 Chrome/121.0.0.0 Safari/537.36"},
    )
    assert free_res.status_code == 200
    assert free_res.json()["unblocked_count"] == 2

    map_res = client.get("/api/security/map", headers={"User-Agent": "Mozilla/5.0 Chrome/121.0.0.0 Safari/537.36"})
    assert map_res.status_code == 200
    assert map_res.json()["counts"]["active_sessions"] >= 1

    with patch("app.services.security_notification_service._post_resend_single", return_value=(True, 200, "ok")):
        notif_res = client.post(
            f"/api/users/{staff.id}/notify-onboarding",
            headers={"Origin": "http://localhost:3000", "X-CSRF-Token": csrf_tok, "User-Agent": "Mozilla/5.0 Chrome/121.0.0.0 Safari/537.36"},
        )
        assert notif_res.status_code == 200
        assert notif_res.json()["notified"] is True

    rt_res = client.get("/api/security/runtime", headers={"User-Agent": "Mozilla/5.0 Chrome/121.0.0.0 Safari/537.36"})
    assert rt_res.status_code == 200
    assert rt_res.json()["security_engine"]["auth_mode"] == "google_otp_only"

    db.close()
    ban_cache.reset()
    threat_aggregator.reset()
    invalidate_policy_cache()
    reset_notification_state_for_tests()


def test_pilot_identity_seeding_preserves_uuids_and_breakglass_cli(monkeypatch):
    import importlib.util
    from unittest.mock import patch

    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    from app.models.tables import Base, SecurityBan, SecurityPolicy, User, new_id
    from app.services.security_ban_service import ban_cache
    from app.services.security_policy_service import invalidate_policy_cache

    def _load_cmd(name: str):
        spec = importlib.util.spec_from_file_location(name, ROOT / "commands" / f"{name}.py")
        mod = importlib.util.module_from_spec(spec)
        assert spec and spec.loader
        spec.loader.exec_module(mod)
        return mod

    seed_mod = _load_cmd("seed_auth_identities")
    bg_mod = _load_cmd("auth_breakglass")

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()

    ids = [new_id(), new_id(), new_id(), new_id()]
    db.add_all(
        [
            User(id=ids[0], email="system@risklocker.com", name="Sadik", role="dev", status="active", password_hash="x"),
            User(id=ids[1], email="admin@risklocker.com", name="Admin", role="admin", status="active", password_hash="x"),
            User(id=ids[2], email="staff1@risklocker.com", name="Staff1", role="staff", status="active", password_hash="x"),
            User(id=ids[3], email="staff2@risklocker.com", name="Staff2", role="staff", status="active", password_hash="x"),
        ]
    )
    db.add(SecurityPolicy(id=1, auth_mode="google_otp_only"))
    db.add(SecurityBan(id=new_id(), ban_type="ip", ban_value="198.51.100.44", is_active=True, reason="test", source="manual"))
    db.commit()

    entries = [
        {"email": "system@risklocker.com", "role": "dev", "name": "Sadik", "google_email": "sadik.dev@gmail.com", "otp_email": "sadik@risklocker.com"},
        {"email": "admin@risklocker.com", "role": "admin", "name": "Admin", "google_email": "admin.rl@gmail.com", "otp_email": "admin@risklocker.com"},
        {"email": "staff1@risklocker.com", "role": "staff", "name": "Staff1", "google_email": "s1.rl@gmail.com", "otp_email": "staff1@risklocker.com"},
        {"email": "staff2@risklocker.com", "role": "staff", "name": "Staff2", "google_email": "s2.rl@gmail.com", "otp_email": "staff2@risklocker.com"},
    ]

    dry = seed_mod.apply_identity_seeding(db, entries, apply=False)
    assert len(dry) == 4 and all(r["status"] == "DRY-RUN" for r in dry)

    monkeypatch.setenv("RESEND_API_KEY", "re_cli_test")
    with patch("app.services.security_notification_service._post_resend_single", return_value=(True, 200, "ok")):
        applied = seed_mod.apply_identity_seeding(db, entries, apply=True, notify=True)
    assert len(applied) == 4 and all(r["status"] == "APPLIED" and r["notified"] is True for r in applied)

    # Original UUIDs preserved 100%
    assert [r["user_id"] for r in applied] == ids
    db_sadik = db.get(User, ids[0])
    assert db_sadik.google_email == "sadik.dev@gmail.com"
    db_sadik.google_sub = "sub-123"
    db.commit()

    # Break-glass: rollback, unban, clear google_sub
    assert "transition" in bg_mod.rollback_to_transition(db)
    assert bg_mod.unban_value(db, "198.51.100.44") == 1
    assert bg_mod.clear_google_sub(db, "system@risklocker.com") is True
    db.refresh(db_sadik)
    assert db_sadik.google_sub is None
    assert db.get(SecurityPolicy, 1).auth_mode == "transition"

    db.close()
    ban_cache.reset()
    invalidate_policy_cache()


def test_pre_deploy_cidr_floor_dev_self_identity_and_intrusion_email_details():
    import pytest
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    from app.core.errors import AppError
    from app.models.tables import Base, User, new_id
    from app.services.auth_service import delete_user, update_user
    from app.services.google_oauth_service import GoogleOAuthBlockedError
    from app.services.security_ban_service import normalize_ban_value

    # 1. CIDR safety floor prevents banning entire internet / oversized ranges
    assert normalize_ban_value("network_prefix", "203.0.113.55/24") == "203.0.113.0/24"
    with pytest.raises(AppError, match="/16 or narrower"):
        normalize_ban_value("network_prefix", "0.0.0.0/0")
    with pytest.raises(AppError, match="/32 or narrower"):
        normalize_ban_value("network_prefix", "2001:db8::/16")

    # 2. Dev can update own dual-email identity without self-demotion
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    dev = User(
        id=new_id(),
        email="system@risklocker.com",
        name="Sadik",
        password_hash="x",
        role="dev",
        status="active",
    )
    db.add(dev)
    db.commit()

    updated = update_user(
        db,
        dev,
        dev,
        google_email="sadik.personal@gmail.com",
        otp_email="sadik@risklocker.com",
        alert_email="sadik@risklocker.com",
    )
    assert updated.google_email == "sadik.personal@gmail.com"
    assert updated.otp_email == "sadik@risklocker.com"

    with pytest.raises(AppError, match="cannot delete or modify your own active developer account"):
        update_user(db, dev, dev, role="staff")
    with pytest.raises(AppError, match="cannot delete or modify your own active developer account"):
        delete_user(db, dev, dev)

    # 3. GoogleOAuthBlockedError retains attempted_email in extra payload for intrusion alerts
    err = GoogleOAuthBlockedError("unauthorized_google_account", "Blocked", extra={"attempted_email": "intruder@gmail.com"})
    assert err.extra["attempted_email"] == "intruder@gmail.com"

    # 4. Delete clean staff user clears nullable session/audit references without FK errors
    from datetime import datetime, timedelta, timezone
    from app.models.tables import AuditEvent, AuthSession

    staff = User(
        id=new_id(),
        email="tempstaff@risklocker.com",
        name="Temp Staff",
        password_hash="x",
        role="staff",
        status="active",
    )
    db.add(staff)
    db.flush()
    now_dt = datetime.now(timezone.utc)
    db.add(
        AuthSession(
            id=new_id(),
            user_id=dev.id,
            token_hash="tok-hash-del-test",
            last_activity_at=now_dt,
            idle_expires_at=now_dt + timedelta(hours=1),
            absolute_expires_at=now_dt + timedelta(hours=1),
            revoked_by=staff.id,
        )
    )
    db.add(AuditEvent(actor_id=staff.id, action="login", entity_type="user", entity_id=staff.id))
    db.commit()

    delete_user(db, dev, staff)
    assert db.get(User, staff.id) is None
    db.close()


def test_migration_122_legacy_cleanup_and_reverse_geocoding(monkeypatch):
    from dataclasses import replace
    from datetime import datetime, timedelta, timezone
    from decimal import Decimal
    from unittest.mock import MagicMock

    from sqlalchemy import create_engine, inspect, text
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    from app.core.config import get_settings
    from app.models.tables import AuthSession, Base, GeoAddressCache, User, new_id
    from app.services import reverse_geocoding_service as rg

    migrations = discover_migrations(ROOT / "migrations")
    versions = [m.version for m in migrations]
    assert 122 in versions
    assert any(m.name == "122_security_gps_address_otp_alerts_and_legacy_cleanup.sql" for m in migrations)

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    inspector = inspect(engine)
    assert "geo_address_cache" in set(inspector.get_table_names())
    assert "gps_address" in {c["name"] for c in inspector.get_columns("auth_sessions")}
    assert {"gps_address", "attempt_alert_sent_at"} <= {c["name"] for c in inspector.get_columns("auth_otp_challenges")}
    assert "gps_address" in {c["name"] for c in inspector.get_columns("security_threat_events")}

    db = sessionmaker(bind=engine, autoflush=False, autocommit=False)()
    staff = User(id=new_id(), email="staff.clean@risklocker.com", name="Staff", role="staff", status="active", password_hash="x")
    db.add(staff)
    db.flush()

    now = datetime.now(timezone.utc)
    legacy_expired = AuthSession(
        id=new_id(),
        user_id=staff.id,
        token_hash="legacy-expired-1",
        last_activity_at=now - timedelta(days=5),
        idle_expires_at=now - timedelta(days=4),
        absolute_expires_at=now - timedelta(days=4),
        browser_geo_lat=None,
        browser_geo_lng=None,
    )
    legacy_revoked = AuthSession(
        id=new_id(),
        user_id=staff.id,
        token_hash="legacy-revoked-2",
        last_activity_at=now - timedelta(hours=2),
        idle_expires_at=now + timedelta(hours=6),
        absolute_expires_at=now + timedelta(hours=6),
        revoked_at=now - timedelta(hours=1),
        browser_geo_lat=None,
        browser_geo_lng=None,
    )
    gps_old_session = AuthSession(
        id=new_id(),
        user_id=staff.id,
        token_hash="gps-kept-3",
        last_activity_at=now - timedelta(days=2),
        idle_expires_at=now - timedelta(days=1),
        absolute_expires_at=now - timedelta(days=1),
        browser_geo_lat=Decimal("1.546900"),
        browser_geo_lng=Decimal("103.712800"),
    )
    db.add_all([legacy_expired, legacy_revoked, gps_old_session])
    db.commit()
    staff_id = staff.id
    legacy_expired_id = legacy_expired.id
    legacy_revoked_id = legacy_revoked.id
    gps_old_id = gps_old_session.id

    # Run the exact cleanup predicate from migration 123
    db.execute(
        text(
            "DELETE FROM auth_sessions "
            "WHERE browser_geo_lat IS NULL "
            "AND (revoked_at IS NOT NULL OR absolute_expires_at <= :now OR idle_expires_at <= :now)"
        ),
        {"now": now},
    )
    db.commit()
    db.expire_all()

    assert db.get(User, staff_id) is not None
    assert db.get(AuthSession, legacy_expired_id) is None
    assert db.get(AuthSession, legacy_revoked_id) is None
    assert db.get(AuthSession, gps_old_id) is not None

    # Reverse geocoding: Google primary + Plus Code stripping + DB coordinate cache
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.delenv("GEOAPIFY_API_KEY", raising=False)
    settings_google = replace(get_settings(), geoapify_api_key="", google_maps_geocoding_api_key="test-geocode-key")
    http_calls = {"count": 0}

    class _FakeResp:
        def __init__(self, payload: dict):
            self.status_code = 200
            self._payload = payload

        def json(self):
            return self._payload

    class _FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, url, params=None, headers=None):
            http_calls["count"] += 1
            if "googleapis.com" in url:
                return _FakeResp(
                    {
                        "status": "OK",
                        "results": [
                            {
                                "types": ["plus_code"],
                                "formatted_address": "GPV7+4W Skudai, Johor, Malaysia",
                                "address_components": [],
                            },
                            {
                                "types": ["street_address"],
                                "formatted_address": "GPV7+4W 77-01, Jalan 4, Taman Skudai Baru, 81300 Skudai, Johor, Malaysia",
                                "address_components": [
                                    {"long_name": "77-01", "types": ["street_number"]},
                                    {"long_name": "Jalan 4", "types": ["route"]},
                                    {"long_name": "Taman Skudai Baru", "types": ["sublocality_level_1"]},
                                    {"long_name": "Skudai", "types": ["locality"]},
                                    {"long_name": "Johor", "types": ["administrative_area_level_1"]},
                                    {"long_name": "81300", "types": ["postal_code"]},
                                    {"long_name": "Malaysia", "types": ["country"]},
                                ],
                            },
                        ],
                    }
                )
            return _FakeResp(
                {
                    "address": {
                        "house_number": "12",
                        "road": "Jalan Sutera",
                        "suburb": "Taman Sutera Utama",
                        "postcode": "81300",
                        "city": "Skudai",
                        "state": "Johor",
                        "country": "Malaysia",
                    }
                }
            )

    monkeypatch.setattr(rg.httpx, "Client", _FakeClient)
    first = rg.reverse_geocode_gps(db, settings_google, 1.53912, 103.65789)
    assert first is not None
    assert first["provider"] == "google"
    assert first["formatted_address"] == "77-01, Jalan 4, Taman Skudai Baru, 81300 Skudai, Johor, Malaysia"
    assert http_calls["count"] == 1

    # Second call within ~11m grid hits DB cache with zero HTTP calls
    second = rg.reverse_geocode_gps(db, settings_google, 1.53911, 103.65791)
    assert second is not None
    assert second["formatted_address"] == first["formatted_address"]
    assert http_calls["count"] == 1
    assert db.get(GeoAddressCache, first["coord_key"]) is not None

    # Nominatim fallback when Google key is absent (new coordinates)
    settings_no_key = replace(get_settings(), google_maps_geocoding_api_key="")
    monkeypatch.setattr(rg, "_NOMINATIM_LAST_CALL", 0.0)
    third = rg.reverse_geocode_gps(db, settings_no_key, 1.55123, 103.68123)
    assert third is not None
    assert third["provider"] == "nominatim"
    assert "12, Jalan Sutera, Taman Sutera Utama, 81300 Skudai, Johor, Malaysia" == third["formatted_address"]
    assert http_calls["count"] == 2
    db.close()


def test_strict_login_email_lifecycle_abandoned_otp_and_soc_map(monkeypatch):
    import json
    from dataclasses import replace
    from datetime import datetime, timedelta, timezone
    from unittest.mock import patch
    from urllib.parse import parse_qs, urlparse

    import jwt
    from cryptography.hazmat.primitives.asymmetric import rsa
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from jwt.algorithms import RSAAlgorithm
    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    from app.api import routes
    from app.api.deps import settings_dep
    from app.core.config import get_settings
    from app.core.errors import register_error_handlers
    from app.core.http_security import RequestSecurityMiddleware, SecurityHeadersMiddleware
    from app.core.security import csrf_token_for_session
    from app.db.session import get_db
    from app.models.tables import AuthOtpChallenge, AuthSession, Base, SecurityPolicy, User, new_id
    from app.services import google_oauth_service, otp_service, reverse_geocoding_service
    from app.services.security_ban_service import ban_cache
    from app.services.security_notification_service import reset_notification_state_for_tests
    from app.services.security_policy_service import invalidate_policy_cache
    from app.services.threat_aggregator_service import threat_aggregator

    ban_cache.reset()
    threat_aggregator.reset()
    invalidate_policy_cache()
    reset_notification_state_for_tests()
    monkeypatch.setenv("RESEND_API_KEY", "re_test_lifecycle")

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine, autoflush=False, autocommit=False)()

    sadik = User(
        id=new_id(),
        email="system@risklocker.com",
        name="Sadik",
        password_hash="x",
        role="dev",
        status="active",
        google_email="sadik.dev@gmail.com",
        otp_email="sadik@risklocker.com",
        alert_email="sadik@risklocker.com",
    )
    db.add(sadik)
    db.add(
        SecurityPolicy(
            id=1,
            auth_mode="google_otp_only",
            require_live_geolocation=True,
            auto_ban_unauthorized_google=True,
            notify_user_on_login=True,
            alert_recipient_user_ids_json=[sadik.id],
        )
    )
    # Seed a legacy active-looking IP-only session (no GPS) to ensure /security/map hides it
    now_dt = datetime.now(timezone.utc)
    db.add(
        AuthSession(
            id=new_id(),
            user_id=sadik.id,
            token_hash="ip-only-legacy",
            last_activity_at=now_dt,
            idle_expires_at=now_dt + timedelta(hours=4),
            absolute_expires_at=now_dt + timedelta(hours=4),
            ip_address="203.0.113.99",
            last_ip="203.0.113.99",
            geo_city="Kuala Lumpur",
            geo_country="Malaysia",
            browser_geo_lat=None,
            browser_geo_lng=None,
        )
    )
    db.commit()

    settings = replace(
        get_settings(),
        app_origin="http://localhost:3000",
        cors_origins=("http://localhost:3000",),
        google_client_id="692462833904-life.apps.googleusercontent.com",
        google_client_secret="life-secret",
        google_redirect_uri="http://localhost:3000/api/auth/google/callback",
        google_maps_browser_key="AIzaSyBrowserKeyTest",
        resend_api_key="re_test_lifecycle",
    )

    app = FastAPI()
    register_error_handlers(app)
    app.add_middleware(RequestSecurityMiddleware, settings=settings, csrf_exempt_paths={"/api/auth/google/init"})
    app.add_middleware(SecurityHeadersMiddleware, production=False)
    app.include_router(routes.router, prefix="/api")
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[settings_dep] = lambda: settings

    client = TestClient(app, base_url="http://localhost:3000", follow_redirects=False)

    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwk_pub = json.loads(RSAAlgorithm.to_jwk(private_key.public_key()))
    jwk_pub["kid"] = "life-kid"
    monkeypatch.setattr(google_oauth_service, "_fetch_google_jwks", lambda force_refresh=False: [jwk_pub])
    monkeypatch.setattr(
        google_oauth_service,
        "reverse_geocode_gps",
        lambda *_a, **_kw: {"formatted_address": "77-01, Jalan 4, Skudai, Johor, Malaysia", "provider": "google"},
    )

    sent_emails: list[dict] = []

    def _capture_resend(api_key, payload):
        sent_emails.append(payload)
        return True, 200, "ok"

    monkeypatch.setattr("app.services.security_notification_service._post_resend_single", _capture_resend)

    def _start_oauth_and_callback(email: str, sub: str):
        init_res = client.post(
            "/api/auth/google/init",
            json={"redirect_to": "/sessions", "gps_lat": 1.5469, "gps_lng": 103.7128, "gps_accuracy_m": 6.0},
            headers={"Origin": "http://localhost:3000", "User-Agent": "Mozilla/5.0 Chrome/121.0.0.0 Safari/537.36"},
        )
        assert init_res.status_code == 200
        qs = parse_qs(urlparse(init_res.json()["authorize_url"]).query)
        id_tok = jwt.encode(
            {
                "iss": "https://accounts.google.com",
                "aud": settings.google_client_id,
                "sub": sub,
                "email": email,
                "email_verified": True,
                "nonce": qs["nonce"][0],
                "iat": int(now_dt.timestamp()),
                "exp": int((now_dt + timedelta(minutes=5)).timestamp()),
            },
            private_key,
            algorithm="RS256",
            headers={"kid": "life-kid"},
        )
        with patch.object(google_oauth_service, "_exchange_code_for_tokens", return_value={"id_token": id_tok}):
            return client.get(
                f"/api/auth/google/callback?code=c1&state={qs['state'][0]}",
                headers={"User-Agent": "Mozilla/5.0 Chrome/121.0.0.0 Safari/537.36"},
            )

    # Case A: Registered member starts login -> receives ONLY OTP email (no admin attempt email yet)
    sent_emails.clear()
    cb_a = _start_oauth_and_callback("sadik.dev@gmail.com", "sub-sadik-life")
    assert cb_a.status_code == 302 and "/login/verify-otp" in cb_a.headers["location"]
    assert len(sent_emails) == 1
    assert "verification code" in sent_emails[0]["subject"].lower()
    assert "77-01, Jalan 4, Skudai, Johor, Malaysia" in sent_emails[0]["html"]

    # Case B: Member abandons OTP until 2m expiry -> background sweeper sends ONLY 1 attempt email
    ch = db.scalar(select(AuthOtpChallenge).order_by(AuthOtpChallenge.created_at.desc()))
    assert ch is not None
    ch.expires_at = datetime.now(timezone.utc) - timedelta(seconds=5)
    db.commit()

    sent_emails.clear()
    swept = otp_service.sweep_abandoned_otp_challenges(db, settings)
    assert swept == 1
    assert len(sent_emails) == 1
    assert "attempt not completed" in sent_emails[0]["subject"].lower()
    assert "77-01, Jalan 4, Skudai, Johor, Malaysia" in sent_emails[0]["html"]
    # Second sweep is an idempotent 0-email no-op
    assert otp_service.sweep_abandoned_otp_challenges(db, settings) == 0

    # Case C: Complete OAuth + OTP -> sends OTP first, then ONLY login confirmation email with street address
    sent_emails.clear()
    cb_ok = _start_oauth_and_callback("sadik.dev@gmail.com", "sub-sadik-life")
    assert cb_ok.status_code == 302 and "/login/verify-otp" in cb_ok.headers["location"]
    assert len(sent_emails) == 1
    otp_code = sent_emails[0]["subject"].split(":")[-1].strip()
    sent_emails.clear()

    otp_tok = client.cookies.get("rl_otp_pending")
    otp_csrf = csrf_token_for_session(otp_tok, settings.auth_hash_secret)
    ver = client.post(
        "/api/auth/otp/verify",
        json={"code": otp_code},
        headers={"Origin": "http://localhost:3000", "X-CSRF-Token": otp_csrf, "User-Agent": "Mozilla/5.0 Chrome/121.0.0.0 Safari/537.36"},
    )
    assert ver.status_code == 200
    assert len(sent_emails) == 1
    assert "sign-in recorded" in sent_emails[0]["subject"].lower()
    assert "77-01, Jalan 4, Skudai, Johor, Malaysia" in sent_emails[0]["html"]

    # Case D: Outsider unauthorized Google login (separate client/device) -> sends ONLY 1 intrusion email
    outsider_client = TestClient(app, base_url="http://localhost:3000", follow_redirects=False)
    sent_emails.clear()
    init_out = outsider_client.post(
        "/api/auth/google/init",
        json={"redirect_to": "/sessions", "gps_lat": 1.5469, "gps_lng": 103.7128, "gps_accuracy_m": 6.0},
        headers={"Origin": "http://localhost:3000", "User-Agent": "Mozilla/5.0 Chrome/121.0.0.0 Safari/537.36"},
    )
    assert init_out.status_code == 200
    qs_out = parse_qs(urlparse(init_out.json()["authorize_url"]).query)
    id_tok_out = jwt.encode(
        {
            "iss": "https://accounts.google.com",
            "aud": settings.google_client_id,
            "sub": "sub-outsider",
            "email": "outsider@gmail.com",
            "email_verified": True,
            "nonce": qs_out["nonce"][0],
            "iat": int(now_dt.timestamp()),
            "exp": int((now_dt + timedelta(minutes=5)).timestamp()),
        },
        private_key,
        algorithm="RS256",
        headers={"kid": "life-kid"},
    )
    with patch.object(google_oauth_service, "_exchange_code_for_tokens", return_value={"id_token": id_tok_out}):
        cb_out = outsider_client.get(
            f"/api/auth/google/callback?code=c1&state={qs_out['state'][0]}",
            headers={"User-Agent": "Mozilla/5.0 Chrome/121.0.0.0 Safari/537.36"},
        )
    assert cb_out.status_code == 302 and "unauthorized_google_account" in cb_out.headers["location"]
    assert len(sent_emails) == 1
    assert "unauthorized sign-in attempt blocked" in sent_emails[0]["subject"].lower()
    assert "77-01, Jalan 4, Skudai, Johor, Malaysia" in sent_emails[0]["html"]

    # Case E: /security/map excludes legacy IP-only staff session & exposes GPS address + Google browser key
    map_res = client.get("/api/security/map", headers={"User-Agent": "Mozilla/5.0 Chrome/121.0.0.0 Safari/537.36"})
    assert map_res.status_code == 200
    map_json = map_res.json()
    assert map_json["google_maps_browser_key"] == "AIzaSyBrowserKeyTest"
    sess_markers = [m for m in map_json["markers"] if m["kind"] in {"active_session", "recent_login"}]
    assert len(sess_markers) == 1
    assert sess_markers[0]["gps_address"] == "77-01, Jalan 4, Skudai, Johor, Malaysia"
    assert sess_markers[0]["coord_source"] == "browser_gps"

    # Case F: Auth audit filter & failed/blocked 24h KPI include Google/OTP events
    audit_res = client.get("/api/security/audit-events?category=auth", headers={"User-Agent": "Mozilla/5.0 Chrome/121.0.0.0 Safari/537.36"})
    assert audit_res.status_code == 200
    actions = {ev["action"] for ev in audit_res.json()["events"]}
    assert {"login_google_otp_verified", "unauthorized_google_login_blocked"} <= actions

    ov_res = client.get("/api/security/overview", headers={"User-Agent": "Mozilla/5.0 Chrome/121.0.0.0 Safari/537.36"})
    assert ov_res.status_code == 200
    assert ov_res.json()["kpis"]["failed_logins_24h"] >= 1

    db.close()
    ban_cache.reset()
    threat_aggregator.reset()
    invalidate_policy_cache()
    reset_notification_state_for_tests()


def test_geoapify_photon_search_and_security_map_search_endpoint(monkeypatch):
    from dataclasses import replace
    from datetime import datetime, timedelta, timezone

    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    from app.api import routes
    from app.api.deps import settings_dep
    from app.core.config import get_settings
    from app.core.errors import register_error_handlers
    from app.core.http_security import RequestSecurityMiddleware, SecurityHeadersMiddleware
    from app.core.security import generate_session_token, hash_session_token
    from app.db.session import get_db
    from app.models.tables import AuthSession, Base, GeoAddressCache, User, new_id
    from app.services import reverse_geocoding_service as rg

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine, autoflush=False, autocommit=False)()

    monkeypatch.setenv("APP_ENV", "local")
    settings_geoapify = replace(get_settings(), geoapify_api_key="geoapify-free-key", google_maps_geocoding_api_key="")
    settings_zero_key = replace(get_settings(), geoapify_api_key="", google_maps_geocoding_api_key="")
    calls = {"count": 0}

    class _FakeResp:
        def __init__(self, payload: dict):
            self.status_code = 200
            self._payload = payload

        def json(self):
            return self._payload

    class _FakeHttpClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, url, params=None, headers=None):
            calls["count"] += 1
            if "api.geoapify.com/v1/geocode/reverse" in url:
                return _FakeResp(
                    {
                        "results": [
                            {
                                "housenumber": "77-01",
                                "street": "Jalan 4",
                                "suburb": "Taman Skudai Baru",
                                "postcode": "81300",
                                "city": "Skudai",
                                "state": "Johor",
                                "country": "Malaysia",
                            }
                        ]
                    }
                )
            if "api.geoapify.com/v1/geocode/autocomplete" in url:
                return _FakeResp(
                    {
                        "results": [
                            {
                                "address_line1": "77-01, Jalan 4",
                                "address_line2": "Taman Skudai Baru, 81300 Skudai, Johor, Malaysia",
                                "lat": 1.5391,
                                "lon": 103.6579,
                                "bbox": {"lon1": 103.65, "lat1": 1.53, "lon2": 103.66, "lat2": 1.54},
                            }
                        ]
                    }
                )
            if "photon.komoot.io/api" in url:
                return _FakeResp(
                    {
                        "features": [
                            {
                                "geometry": {"coordinates": [103.6579, 1.5391]},
                                "properties": {
                                    "name": "Skudai",
                                    "city": "Johor Bahru",
                                    "state": "Johor",
                                    "country": "Malaysia",
                                    "extent": [103.62, 1.58, 103.69, 1.51],
                                },
                            }
                        ]
                    }
                )
            return _FakeResp(
                {
                    "address": {
                        "road": "Jalan Kempas Baru",
                        "suburb": "Kempas",
                        "postcode": "81200",
                        "city": "Johor Bahru",
                        "state": "Johor",
                        "country": "Malaysia",
                    }
                }
            )

    monkeypatch.setattr(rg.httpx, "Client", _FakeHttpClient)

    # 1. Geoapify reverse geocoding + DB cache hit
    res1 = rg.reverse_geocode_gps(db, settings_geoapify, 1.53912, 103.65789)
    assert res1 is not None
    assert res1["provider"] == "geoapify"
    assert res1["formatted_address"] == "77-01, Jalan 4, Taman Skudai Baru, 81300 Skudai, Johor, Malaysia"
    assert calls["count"] == 1
    res1_cached = rg.reverse_geocode_gps(db, settings_geoapify, 1.53911, 103.65791)
    assert res1_cached is not None and res1_cached["formatted_address"] == res1["formatted_address"]
    assert calls["count"] == 1
    assert db.get(GeoAddressCache, res1["coord_key"]) is not None

    # 2. Zero-key Nominatim fallback when Geoapify key is blank
    monkeypatch.setattr(rg, "_NOMINATIM_LAST_CALL", 0.0)
    res2 = rg.reverse_geocode_gps(db, settings_zero_key, 1.54500, 103.71100)
    assert res2 is not None and res2["provider"] == "nominatim"
    assert "Jalan Kempas Baru" in res2["formatted_address"]

    # 3. search_map_places: Geoapify primary + Photon zero-key fallback
    g_search = rg.search_map_places(settings_geoapify, "Skudai")
    assert g_search["provider"] == "geoapify"
    assert g_search["results"][0]["label"] == "77-01, Jalan 4"
    assert g_search["results"][0]["bbox"] == [103.65, 1.53, 103.66, 1.54]

    p_search = rg.search_map_places(settings_zero_key, "Skudai")
    assert p_search["provider"] == "photon"
    assert p_search["results"][0]["label"] == "Skudai"
    assert p_search["results"][0]["bbox"] == [103.62, 1.51, 103.69, 1.58]

    # 4. Endpoint /api/security/map/search RBAC (200 for Admin/Dev, 403 for Staff)
    admin = User(id=new_id(), email="admin.map@risklocker.com", name="Admin", role="admin", status="active", password_hash="x")
    staff = User(id=new_id(), email="staff.map@risklocker.com", name="Staff", role="staff", status="active", password_hash="x")
    db.add_all([admin, staff])
    db.flush()

    now_dt = datetime.now(timezone.utc)
    admin_tok = generate_session_token()
    staff_tok = generate_session_token()
    db.add_all(
        [
            AuthSession(
                id=new_id(),
                user_id=admin.id,
                token_hash=hash_session_token(admin_tok),
                last_activity_at=now_dt,
                idle_expires_at=now_dt + timedelta(hours=2),
                absolute_expires_at=now_dt + timedelta(hours=4),
            ),
            AuthSession(
                id=new_id(),
                user_id=staff.id,
                token_hash=hash_session_token(staff_tok),
                last_activity_at=now_dt,
                idle_expires_at=now_dt + timedelta(hours=2),
                absolute_expires_at=now_dt + timedelta(hours=4),
            ),
        ]
    )
    db.commit()

    app = FastAPI()
    register_error_handlers(app)
    app.add_middleware(RequestSecurityMiddleware, settings=settings_geoapify, csrf_exempt_paths=set())
    app.add_middleware(SecurityHeadersMiddleware, production=False)
    app.include_router(routes.router, prefix="/api")
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[settings_dep] = lambda: settings_geoapify

    admin_client = TestClient(app, base_url="http://localhost:3000")
    admin_client.cookies.set(settings_geoapify.effective_session_cookie_name, admin_tok)
    ok_res = admin_client.get("/api/security/map/search?q=Skudai", headers={"User-Agent": "Mozilla/5.0 Chrome/121.0.0.0"})
    assert ok_res.status_code == 200
    assert ok_res.json()["provider"] == "geoapify"
    assert len(ok_res.json()["results"]) == 1

    staff_client = TestClient(app, base_url="http://localhost:3000")
    staff_client.cookies.set(settings_geoapify.effective_session_cookie_name, staff_tok)
    forb_res = staff_client.get("/api/security/map/search?q=Skudai", headers={"User-Agent": "Mozilla/5.0 Chrome/121.0.0.0"})
    assert forb_res.status_code == 403

    db.close()


def test_google_oauth_otp_full_http_flow_across_all_browsers_and_stale_session_cookies(monkeypatch):
    """Verify full OAuth + OTP + /auth/me flow across all major desktop/mobile browsers,
    stale/evicted session cookies, Safari/WebKit Origin:null, Firefox/Brave Client Hint stripping,
    and cross-browser switching without 403 lockouts while preserving strict CSRF/origin security.
    """
    import datetime as dt
    import json
    from dataclasses import replace
    from datetime import timedelta
    from urllib.parse import parse_qs, urlparse

    import jwt
    from cryptography.hazmat.primitives.asymmetric import rsa
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from jwt.algorithms import RSAAlgorithm
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    from app.api import routes
    from app.api.deps import settings_dep
    from app.core.config import get_settings
    from app.core.errors import register_error_handlers
    from app.core.http_security import RequestSecurityMiddleware, SecurityHeadersMiddleware
    from app.db.session import get_db
    from app.models.tables import Base, SecurityPolicy, User, new_id
    from app.services import google_oauth_service
    from app.services import security_notification_service
    from app.services.security_ban_service import ban_cache
    from app.services.security_policy_service import invalidate_policy_cache
    from app.services.security_telemetry_service import parse_user_agent
    from app.services.threat_aggregator_service import threat_aggregator

    ban_cache.reset()
    threat_aggregator.reset()
    invalidate_policy_cache()

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    db = TestingSession()

    staff = User(
        id=new_id(),
        email="staff.crossbrowser@risklocker.com",
        name="Cross Browser Staff",
        password_hash="x",
        role="staff",
        status="active",
        google_email="staff.cb@gmail.com",
        otp_email="staff.cb@risklocker.com",
        alert_email="staff.cb@risklocker.com",
    )
    db.add(staff)
    db.add(
        SecurityPolicy(
            id=1,
            auth_mode="google_otp_only",
            require_live_geolocation=False,
            otp_length=8,
            otp_ttl_seconds=120,
            otp_max_attempts=3,
            max_active_sessions_per_user=1,
            auto_revoke_on_ip_change=True,
            ip_drift_match_mode="subnet_24",
            auto_revoke_on_device_change=True,
        )
    )
    db.commit()

    prod_settings = replace(
        get_settings(),
        app_env="production",
        app_origin="https://quote.risklocker.com",
        trusted_hosts=("quote.risklocker.com",),
        trusted_proxy_ips=("127.0.0.1",),
        cors_origins=("https://quote.risklocker.com",),
        session_cookie_secure=True,
        google_client_id="692462833904-cbtest.apps.googleusercontent.com",
        google_client_secret="test-secret",
        google_redirect_uri="https://quote.risklocker.com/api/auth/google/callback",
        resend_api_key="re_test_key",
        resend_from_email="RiskLocker Security <no-reply@quote.risklocker.com>",
    )

    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwk_pub = json.loads(RSAAlgorithm.to_jwk(private_key.public_key()))
    jwk_pub["kid"] = "cb-kid-1"
    monkeypatch.setattr(google_oauth_service, "_fetch_google_jwks", lambda force_refresh=False: [jwk_pub])

    issued_otps: list[str] = []

    def _fake_send_otp(settings_arg, **kwargs):
        issued_otps.append(kwargs["otp_code"])
        return True, None

    monkeypatch.setattr(security_notification_service, "send_otp_email", _fake_send_otp)
    # Also patch the direct import inside app.api.routers.auth
    from app.api.routers import auth as auth_router_mod

    monkeypatch.setattr(auth_router_mod, "send_otp_email", _fake_send_otp)

    app = FastAPI()
    register_error_handlers(app)
    app.add_middleware(
        RequestSecurityMiddleware,
        settings=prod_settings,
        csrf_exempt_paths={
            "/api/auth/login",
            "/auth/login",
            "/api/auth/google/init",
            "/auth/google/init",
            "/api/auth/otp/verify",
            "/auth/otp/verify",
        },
    )
    app.add_middleware(SecurityHeadersMiddleware, production=True)
    app.include_router(routes.router, prefix="/api")
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[settings_dep] = lambda: prod_settings

    # UA classification coverage across newly added modern browsers
    ua_checks = [
        ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) FxiOS/126.0 Mobile/15E148 Safari/605.1.15", "Firefox 126"),
        ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) OPiOS/4.5.0 Mobile/15E148 Safari/605.1.15", "Opera 4"),
        ("Mozilla/5.0 (Linux; Android 14; SM-S928B) AppleWebKit/537.36 (KHTML, like Gecko) SamsungBrowser/25.0 Chrome/121.0.0.0 Mobile Safari/537.36", "Samsung Internet 25"),
        ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36 Vivaldi/6.8.3381.48", "Vivaldi 6"),
        ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 YaBrowser/24.6.0.0 Safari/537.36", "Yandex 24"),
        ("Mozilla/5.0 (Linux; U; Android 13; en-US; Pixel 7) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/100.0.4896.58 UCBrowser/13.5.0.1306 Mobile Safari/537.36", "UC Browser 13"),
        ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 DuckDuckGo/7 Safari/605.1.15", "DuckDuckGo 7"),
        ("Mozilla/5.0 (Linux; Android 12; HarmonyOS) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/99.0.4844.88 HuaweiBrowser/14.0.5.303 Mobile Safari/537.36", "Huawei Browser 14"),
        ("Mozilla/5.0 (Linux; U; Android 13; en-us; Xiaomi 13) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/109.0.5414.118 Mobile Safari/537.36 XiaoMi/MiuiBrowser/14.5.0", "MIUI Browser 14"),
        ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Whale/3.26.244.21 Safari/537.36", "Whale 3"),
    ]
    for ua_str, expected_browser in ua_checks:
        assert parse_user_agent(ua_str)["browser"] == expected_browser

    browser_profiles = [
        ("Chrome Windows", {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36", "Accept-Language": "en-MY,en;q=0.9", "Sec-CH-UA-Platform": '"Windows"'}, True),
        ("Edge Windows", {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36 Edg/126.0.0.0", "Accept-Language": "en-US,en;q=0.9", "Sec-CH-UA-Platform": '"Windows"'}, True),
        ("Safari macOS (Origin: null)", {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Safari/605.1.15", "Accept-Language": "en-GB,en;q=0.9"}, "origin_null"),
        ("Firefox Windows", {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:127.0) Gecko/20100101 Firefox/127.0", "Accept-Language": "en-US,en;q=0.5"}, False),
        ("Firefox Privacy (omitted Origin)", {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:127.0) Gecko/20100101 Firefox/127.0", "Accept-Language": "en-US,en;q=0.5"}, "omitted_origin"),
        ("Brave Windows (Client Hint stripped)", {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36", "Accept-Language": "en-US,en;q=0.9", "Sec-CH-UA-Platform": '"Windows"'}, "strip_ch"),
        ("Opera Windows", {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36 OPR/111.0.0.0", "Accept-Language": "en-US,en;q=0.9", "Sec-CH-UA-Platform": '"Windows"'}, True),
        ("Vivaldi Windows", {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36 Vivaldi/6.8.3381.48", "Accept-Language": "en-US,en;q=0.9"}, False),
        ("Arc macOS", {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36", "Accept-Language": "en-US,en;q=0.9", "Sec-CH-UA-Platform": '"macOS"'}, True),
        ("DuckDuckGo macOS", {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 DuckDuckGo/7 Safari/605.1.15", "Accept-Language": "en-US,en;q=0.9"}, "omitted_origin"),
        ("Yandex Windows", {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 YaBrowser/24.6.0.0 Safari/537.36", "Accept-Language": "en-US,en;q=0.9"}, True),
        ("Naver Whale Windows", {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Whale/3.26.244.21 Safari/537.36", "Accept-Language": "en-US,en;q=0.9"}, True),
        ("LibreWolf / Tor Gecko", {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; rv:115.0) Gecko/20100101 Firefox/115.0", "Accept-Language": "en-US,en;q=0.5"}, "omitted_origin"),
        ("Safari iOS", {"User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1", "Accept-Language": "en-MY,en;q=0.9"}, "origin_null"),
        ("Chrome Android", {"User-Agent": "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36", "Accept-Language": "en-MY,en;q=0.9", "Sec-CH-UA-Platform": '"Android"'}, True),
        ("Chrome iOS", {"User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) CriOS/126.0.6478.108 Mobile/15E148 Safari/604.1", "Accept-Language": "en-MY,en;q=0.9"}, False),
        ("Edge Android", {"User-Agent": "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36 EdgA/126.0.0.0", "Accept-Language": "en-US,en;q=0.9"}, True),
        ("Edge iOS", {"User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 EdgiOS/126.2592.78 Mobile/15E148 Safari/605.1.15", "Accept-Language": "en-US,en;q=0.9"}, False),
        ("Firefox iOS", {"User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) FxiOS/126.0 Mobile/15E148 Safari/605.1.15", "Accept-Language": "en-US,en;q=0.9"}, False),
        ("Samsung Internet", {"User-Agent": "Mozilla/5.0 (Linux; Android 14; SM-S928B) AppleWebKit/537.36 (KHTML, like Gecko) SamsungBrowser/25.0 Chrome/121.0.0.0 Mobile Safari/537.36", "Accept-Language": "en-MY,en;q=0.9"}, True),
        ("Opera iOS", {"User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) OPiOS/4.5.0 Mobile/15E148 Safari/605.1.15", "Accept-Language": "en-US,en;q=0.9"}, False),
        ("UC Browser", {"User-Agent": "Mozilla/5.0 (Linux; U; Android 13; en-US; Pixel 7) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/100.0.4896.58 UCBrowser/13.5.0.1306 Mobile Safari/537.36", "Accept-Language": "en-US,en;q=0.9"}, False),
        ("Huawei Browser", {"User-Agent": "Mozilla/5.0 (Linux; Android 12; HarmonyOS) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/99.0.4844.88 HuaweiBrowser/14.0.5.303 Mobile Safari/537.36", "Accept-Language": "en-US,en;q=0.9"}, False),
        ("MIUI Browser", {"User-Agent": "Mozilla/5.0 (Linux; U; Android 13; en-us; Xiaomi 13) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/109.0.5414.118 Mobile Safari/537.36 XiaoMi/MiuiBrowser/14.5.0", "Accept-Language": "en-US,en;q=0.9"}, False),
    ]

    def _run_browser_login(name: str, base_headers: dict[str, str], mode):
        client = TestClient(app, base_url="https://quote.risklocker.com")
        # Simulate stale/evicted session cookie from an earlier login on this browser
        client.cookies.set(prod_settings.effective_session_cookie_name, "stale-evicted-session-token")

        post_headers = dict(base_headers)
        if mode == "origin_null":
            post_headers["Origin"] = "null"
            post_headers["Sec-Fetch-Site"] = "same-origin"
        elif mode == "omitted_origin":
            post_headers["Sec-Fetch-Site"] = "same-origin"
        else:
            post_headers["Origin"] = "https://quote.risklocker.com"
            post_headers["Sec-Fetch-Site"] = "same-origin"

        init_res = client.post("/api/auth/google/init", json={"redirect_to": "/hub"}, headers=post_headers)
        assert init_res.status_code == 200, f"[{name}] init failed: {init_res.text}"
        auth_url = init_res.json()["authorize_url"]
        qs = parse_qs(urlparse(auth_url).query)
        state = qs["state"][0]
        nonce = qs["nonce"][0]

        now = dt.datetime.now(dt.timezone.utc)
        id_tok = jwt.encode(
            {
                "iss": "https://accounts.google.com",
                "aud": prod_settings.google_client_id,
                "sub": "sub-staff-cb-001",
                "email": "staff.cb@gmail.com",
                "email_verified": True,
                "nonce": nonce,
                "iat": int(now.timestamp()),
                "exp": int((now + timedelta(minutes=5)).timestamp()),
            },
            private_key,
            algorithm="RS256",
            headers={"kid": "cb-kid-1"},
        )
        monkeypatch.setattr(google_oauth_service, "_exchange_code_for_tokens", lambda **kw: {"id_token": id_tok})

        cb_res = client.get(
            f"/api/auth/google/callback?code=code-{name}&state={state}",
            headers=base_headers,
            follow_redirects=False,
        )
        assert cb_res.status_code == 302, f"[{name}] callback failed: {cb_res.status_code} {cb_res.text}"
        loc = cb_res.headers["location"]
        assert loc.startswith("/login/verify-otp?"), f"[{name}] unexpected redirect location: {loc}"

        status_res = client.get("/api/auth/otp/status", headers=base_headers)
        assert status_res.status_code == 200
        status_json = status_res.json()
        assert status_json["active"] is True, f"[{name}] otp status not active: {status_json}"
        assert status_json["code_length"] == 8

        # Worst-case defense-in-depth: re-inject stale session cookie right before OTP verify
        client.cookies.set(prod_settings.effective_session_cookie_name, "stale-evicted-session-token")
        otp_csrf = client.cookies.get("rl_otp_csrf") or ""
        assert otp_csrf, f"[{name}] missing rl_otp_csrf cookie"

        otp_code = issued_otps[-1]
        verify_headers = {**post_headers, "X-CSRF-Token": otp_csrf}
        if mode == "strip_ch":
            verify_headers.pop("Sec-CH-UA-Platform", None)

        verify_res = client.post(
            "/api/auth/otp/verify",
            json={"code": otp_code},
            headers=verify_headers,
        )
        assert verify_res.status_code == 200, f"[{name}] otp verify failed: {verify_res.status_code} {verify_res.text}"

        me_headers = dict(base_headers)
        if mode == "strip_ch":
            me_headers.pop("Sec-CH-UA-Platform", None)
        me_res = client.get("/api/auth/me", headers=me_headers)
        assert me_res.status_code == 200, f"[{name}] /auth/me failed: {me_res.status_code} {me_res.text}"
        assert me_res.json()["email"] == staff.email
        return client

    # Run all 24 browser profiles sequentially (each evicts the previous session via max_active_sessions_per_user=1)
    first_client = None
    for b_name, b_headers, b_mode in browser_profiles:
        c = _run_browser_login(b_name, b_headers, b_mode)
        if first_client is None:
            first_client = c

    # Cross-browser round-trip back to Browser A after its earlier session was evicted by Browser 24!
    assert first_client is not None
    evicted_me = first_client.get("/api/auth/me", headers=browser_profiles[0][1])
    assert evicted_me.status_code == 401
    # Re-login on Browser A with its evicted session cookie still in the jar -> MUST succeed (no permanent 403 lockout!)
    _run_browser_login("Chrome Windows Return", browser_profiles[0][1], browser_profiles[0][2])

    # Security invariants must remain strictly enforced:
    sec_client = TestClient(app, base_url="https://quote.risklocker.com")
    # 1. Status with no cookie returns missing_cookie
    no_cookie_status = sec_client.get("/api/auth/otp/status")
    assert no_cookie_status.status_code == 200
    assert no_cookie_status.json() == {"active": False, "reason": "missing_cookie"}

    # 2. Missing/wrong X-CSRF-Token on /api/auth/otp/verify with rl_otp_pending cookie -> 403
    sec_client.cookies.set(prod_settings.effective_otp_pending_cookie_name, "pending-tok-xyz")
    assert sec_client.post(
        "/api/auth/otp/verify",
        json={"code": "12345678"},
        headers={"Origin": "https://quote.risklocker.com"},
    ).status_code == 403

    # 3. Cross-site / untrusted Origin / missing all origin headers in production -> 403
    assert sec_client.post(
        "/api/auth/otp/verify",
        json={"code": "12345678"},
        headers={"Origin": "https://attacker.example"},
    ).status_code == 403
    assert sec_client.post(
        "/api/auth/otp/verify",
        json={"code": "12345678"},
        headers={"Origin": "https://quote.risklocker.com", "Sec-Fetch-Site": "cross-site"},
    ).status_code == 403
    assert sec_client.post(
        "/api/auth/otp/verify",
        json={"code": "12345678"},
    ).status_code == 403

    db.close()
    ban_cache.reset()
    threat_aggregator.reset()
    invalidate_policy_cache()


