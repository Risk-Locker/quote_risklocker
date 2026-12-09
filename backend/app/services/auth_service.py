"""Authentication and authorization services for password-based sessions."""

from __future__ import annotations

import hmac
import math
import threading
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import delete, func, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.rbac import (
    normalize_portal_roles_payload,
    resolve_accessible_portals,
    resolve_user_portal_roles,
    sync_user_portal_roles,
)
from app.core.client_address import compute_network_prefix
from app.core.config import Settings
from app.core.errors import AppError
from app.core.rate_limit import RateLimitPolicy, consume_rate_limit
from app.core.security import (
    generate_session_token,
    hash_password,
    hash_session_token,
    keyed_hash,
    verify_password,
)
from app.models.enums import AccountStatus, Role
from app.models.tables import AuditEvent, AuthOtpChallenge, AuthSession, RateLimitBucket, User
from app.services.realtime_hub import realtime_hub
from app.services.realtime_pg_bridge import notify_security_sync
from app.services.security_policy_service import get_security_policy
from app.services.security_telemetry_service import (
    compute_device_fingerprint,
    compute_transport_fingerprint,
    detect_login_anomalies,
    parse_user_agent,
    resolve_ip_geo,
)
from app.services.threat_aggregator_service import threat_aggregator

# Token collision retry limit
MAX_SESSION_RETRIES = 3

# Account lockout invariants (5 consecutive failed passwords -> 120s cooldown)
LOCKOUT_THRESHOLD = 5
LOCKOUT_BLOCK_SECONDS = 120
LOCKOUT_WINDOW_SECONDS = 900  # 15 minutes failure window

_lockout_lock = threading.Lock()
_login_failures: dict[str, list[float]] = defaultdict(list)
_lockout_until: dict[str, float] = {}


def _lockout_key_hash(key: str, settings: Settings | None) -> str:
    secret = getattr(settings, "auth_hash_secret", "risklocker-lockout-fallback-secret")
    return keyed_hash(f"lockout:{key}", secret)


def check_login_lockout(key: str, db: Any = None, settings: Settings | None = None) -> None:
    """Raise AppError 429 if the given key (normalized email) is currently locked out."""
    if isinstance(db, Session):
        now_dt = datetime.now(timezone.utc)
        key_hash = _lockout_key_hash(key, settings)
        bucket = db.scalar(
            select(RateLimitBucket).where(
                RateLimitBucket.scope == "login_lockout",
                RateLimitBucket.key_hash == key_hash,
            )
        )
        if bucket and bucket.blocked_until:
            blocked = bucket.blocked_until
            if blocked.tzinfo is None:
                blocked = blocked.replace(tzinfo=timezone.utc)
            if blocked > now_dt:
                retry_after = max(1, math.ceil((blocked - now_dt).total_seconds()))
                raise AppError(
                    f"Too many failed login attempts. Account temporarily locked for 2 minutes. Try again in {retry_after} seconds.",
                    status_code=429,
                    headers={"Retry-After": str(retry_after)},
                    extra={"retry_after": retry_after},
                )

    now = datetime.now(timezone.utc).timestamp()
    with _lockout_lock:
        until = _lockout_until.get(key)
        if until is not None:
            if until > now:
                retry_after = max(1, math.ceil(until - now))
                raise AppError(
                    f"Too many failed login attempts. Account temporarily locked for 2 minutes. Try again in {retry_after} seconds.",
                    status_code=429,
                    headers={"Retry-After": str(retry_after)},
                    extra={"retry_after": retry_after},
                )
            else:
                _lockout_until.pop(key, None)
                _login_failures.pop(key, None)


def record_login_failure(key: str, db: Any = None, settings: Settings | None = None) -> int:
    """Record a failed attempt. If threshold reached, set lockout and return retry_after seconds."""
    if isinstance(db, Session):
        key_hash = _lockout_key_hash(key, settings)
        policy = RateLimitPolicy(
            scope="login_lockout",
            attempts=LOCKOUT_THRESHOLD - 1,
            window_seconds=LOCKOUT_WINDOW_SECONDS,
            block_seconds=LOCKOUT_BLOCK_SECONDS,
        )
        result = consume_rate_limit(db, "login_lockout", key_hash, policy)
        if not result.allowed:
            return max(1, result.retry_after)
        return 0

    now = datetime.now(timezone.utc).timestamp()
    with _lockout_lock:
        _login_failures[key] = [t for t in _login_failures[key] if now - t < LOCKOUT_WINDOW_SECONDS]
        _login_failures[key].append(now)
        if len(_login_failures[key]) >= LOCKOUT_THRESHOLD:
            _lockout_until[key] = now + LOCKOUT_BLOCK_SECONDS
            return LOCKOUT_BLOCK_SECONDS
    return 0


def reset_login_failures(key: str, db: Any = None, settings: Settings | None = None) -> None:
    """Reset failure tracker on successful login."""
    if isinstance(db, Session):
        key_hash = _lockout_key_hash(key, settings)
        bucket = db.scalar(
            select(RateLimitBucket).where(
                RateLimitBucket.scope == "login_lockout",
                RateLimitBucket.key_hash == key_hash,
            )
        )
        if bucket is not None:
            db.delete(bucket)
            db.flush()

    with _lockout_lock:
        _lockout_until.pop(key, None)
        _login_failures.pop(key, None)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _audit(
    db: Session,
    actor_id: str | None,
    action: str,
    entity_type: str,
    entity_id: str | None,
    details: dict,
    *,
    session_id: str | None = None,
    ip_address: str | None = None,
    geo_city: str | None = None,
    geo_country: str | None = None,
    user_agent: str | None = None,
) -> None:
    from app.models.tables import AuditEvent

    db.add(
        AuditEvent(
            actor_id=actor_id,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            details=details,
            session_id=session_id,
            ip_address=(ip_address[:64] if ip_address else None),
            geo_city=(geo_city[:120] if geo_city else None),
            geo_country=(geo_country[:80] if geo_country else None),
            user_agent=(user_agent[:500] if user_agent else None),
        )
    )


def _ensure_tz(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def serialize_user(user: User, is_online: bool = False) -> dict:
    name = user.name or (user.email.split("@")[0].capitalize() if user.email else "Staff")
    portal_roles = resolve_user_portal_roles(user)
    accessible_portals = resolve_accessible_portals(user)
    return {
        "id": user.id,
        "name": name,
        "email": user.email,
        "google_email": getattr(user, "google_email", None),
        "otp_email": getattr(user, "otp_email", None),
        "alert_email": getattr(user, "alert_email", None),
        "google_sub_linked": bool(getattr(user, "google_sub", None)),
        "google_linked_at": user.google_linked_at.isoformat() if getattr(user, "google_linked_at", None) else None,
        "auth_notified_at": user.auth_notified_at.isoformat() if getattr(user, "auth_notified_at", None) else None,
        "role": user.role,
        "portal_roles": portal_roles,
        "accessible_portals": accessible_portals,
        "status": user.status,
        "is_online": is_online,
        "created_at": user.created_at.isoformat() if user.created_at else None,
        "updated_at": user.updated_at.isoformat() if user.updated_at else None,
    }


def create_session(
    db: Session,
    settings: Settings,
    user: User | str,
    user_agent: str | None = None,
    ip_address: str | None = None,
    *,
    telemetry: dict[str, Any] | None = None,
) -> tuple[AuthSession, str]:
    user_id = user.id if hasattr(user, "id") else str(user)
    return _create_session(db, settings, user_id, user_agent, ip_address, telemetry=telemetry)


def _create_session(
    db: Session,
    settings: Settings,
    user_id: str,
    user_agent: str | None,
    ip_address: str | None,
    *,
    telemetry: dict[str, Any] | None = None,
) -> tuple[AuthSession, str]:
    now = _utcnow()
    policy = get_security_policy(db)
    idle_hours = min(int(policy.session_idle_hours), int(policy.session_max_hours))
    max_hours = int(policy.session_max_hours)
    idle = now + timedelta(hours=idle_hours)
    absolute = now + timedelta(hours=max_hours)
    if idle > absolute:
        idle = absolute
    raw_token = generate_session_token()
    token_hash = hash_session_token(raw_token)

    for _ in range(MAX_SESSION_RETRIES - 1):
        existing = db.scalar(select(AuthSession).where(AuthSession.token_hash == token_hash))
        if not existing:
            break
        raw_token = generate_session_token()
        token_hash = hash_session_token(raw_token)

    tel = telemetry or {}
    parsed_ua = tel.get("parsed_ua") or parse_user_agent(user_agent)
    geo = tel.get("geo") or {}
    net_prefix = geo.get("network_prefix") or compute_network_prefix(ip_address)
    fp = tel.get("device_fingerprint") or compute_device_fingerprint(user_agent)
    transport_fp = tel.get("transport_fingerprint")
    raw_lat = tel.get("browser_geo_lat")
    raw_lng = tel.get("browser_geo_lng")
    raw_acc = tel.get("browser_geo_accuracy_m")
    raw_gps_addr = tel.get("gps_address")
    raw_dist = tel.get("gps_ip_distance_km")

    max_sessions = max(1, int(policy.max_active_sessions_per_user))
    active_sessions = (
        list(
            db.scalars(
                select(AuthSession)
                .where(AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None))
                .order_by(AuthSession.created_at.desc())
            ).all()
        )
        if hasattr(db, "scalars")
        else []
    )
    evicted_ids: list[str] = []
    if len(active_sessions) >= max_sessions:
        to_revoke = active_sessions[max_sessions - 1 :]
        for old_sess in to_revoke:
            old_sess.revoked_at = now
            old_sess.revocation_reason = "new_login_single_session"
            evicted_ids.append(old_sess.id)

    session = AuthSession(
        user_id=user_id,
        token_hash=token_hash,
        auth_method=str(tel.get("auth_method") or "password")[:32],
        transport_fingerprint=transport_fp[:64] if transport_fp else None,
        last_activity_at=now,
        idle_expires_at=idle,
        absolute_expires_at=absolute,
        user_agent=user_agent[:500] if user_agent else None,
        ip_address=ip_address[:64] if ip_address else None,
        last_ip=ip_address[:64] if ip_address else None,
        network_prefix=net_prefix[:64] if net_prefix else None,
        geo_city=geo.get("city"),
        geo_region=geo.get("region"),
        geo_country=geo.get("country"),
        geo_country_code=geo.get("country_code"),
        geo_isp=geo.get("isp"),
        geo_asn=geo.get("asn"),
        browser_geo_lat=Decimal(str(round(float(raw_lat), 6))) if raw_lat is not None else None,
        browser_geo_lng=Decimal(str(round(float(raw_lng), 6))) if raw_lng is not None else None,
        browser_geo_accuracy_m=Decimal(str(round(float(raw_acc), 2))) if raw_acc is not None else None,
        gps_address=(str(raw_gps_addr).strip()[:320] if isinstance(raw_gps_addr, str) and raw_gps_addr.strip() else None),
        gps_ip_distance_km=Decimal(str(round(float(raw_dist), 2))) if raw_dist is not None else None,
        login_telemetry_json=dict(tel.get("login_telemetry_json") or {}),
        otp_verified_at=tel.get("otp_verified_at"),
        device_type=parsed_ua.get("device_type"),
        device_os=parsed_ua.get("os"),
        device_browser=parsed_ua.get("browser"),
        device_fingerprint=fp,
        ip_drift_count=0,
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    for sid in evicted_ids:
        realtime_hub.disconnect_session(sid, reason="new_login_single_session")
        notify_security_sync({"type": "session_revoked", "session_id": sid, "reason": "new_login_single_session"})
    return session, raw_token


def authenticate_session(
    db: Session,
    settings: Settings,
    raw_token: str,
    *,
    ip_address: str | None = None,
    user_agent: str | None = None,
    headers: dict[str, str] | None = None,
    device_token_hash: str | None = None,
) -> tuple[User, AuthSession]:
    token_hash = hash_session_token(raw_token)
    session = db.scalar(
        select(AuthSession)
        .where(
            AuthSession.token_hash == token_hash,
            AuthSession.revoked_at.is_(None),
        )
        .order_by(AuthSession.created_at.desc())
    )
    if not session:
        raise AppError("Please log in.", 401)

    now = _utcnow()
    idle_exp = _ensure_tz(session.idle_expires_at)
    abs_exp = _ensure_tz(session.absolute_expires_at)
    if now > abs_exp or now > idle_exp:
        raise AppError("Your session has expired. Please log in again.", 401)

    user = session.user
    if user is None:
        user = db.get(User, session.user_id)
    if user is None or user.status != AccountStatus.ACTIVE.value:
        if session.revoked_at is None:
            session.revoked_at = now
            session.revocation_reason = "account_inactive"
            db.commit()
        raise AppError("This account is not active.", 401)

    policy = get_security_policy(db)
    clean_ip = (ip_address or "").strip()
    if clean_ip and clean_ip != "unknown":
        prev_ip = getattr(session, "last_ip", None) or getattr(session, "ip_address", None)
        if prev_ip and prev_ip != "unknown":
            ip_drifted = False
            if policy.ip_drift_match_mode == "subnet_24":
                ip_drifted = compute_network_prefix(prev_ip) != compute_network_prefix(clean_ip)
            else:
                ip_drifted = prev_ip != clean_ip

            if ip_drifted:
                session.ip_drift_count = int(getattr(session, "ip_drift_count", 0) or 0) + 1
                session.last_ip = clean_ip[:64]
                session.network_prefix = compute_network_prefix(clean_ip)[:64]
                if policy.auto_revoke_on_ip_change:
                    session.revoked_at = now
                    session.revocation_reason = "ip_changed"
                    _audit(
                        db,
                        user.id,
                        "session.revoked_ip_drift",
                        "auth_session",
                        session.id,
                        {"from_ip": prev_ip, "to_ip": clean_ip, "mode": policy.ip_drift_match_mode},
                        session_id=session.id,
                        ip_address=clean_ip,
                        geo_city=getattr(session, "geo_city", None),
                        geo_country=getattr(session, "geo_country", None),
                        user_agent=user_agent or session.user_agent,
                    )
                    threat_aggregator.record(
                        category="session_hijack_ip",
                        severity="high",
                        owasp_code="A07:2021",
                        rule_id="auto_revoke_ip_change",
                        ip_address=clean_ip,
                        user_id=user.id,
                        user_agent=user_agent or session.user_agent,
                        action_taken="session_revoked",
                        evidence={"from_ip": prev_ip, "to_ip": clean_ip, "session_id": session.id},
                    )
                    db.commit()
                    realtime_hub.disconnect_session(session.id, reason="ip_changed")
                    notify_security_sync({"type": "session_revoked", "session_id": session.id, "reason": "ip_changed"})
                    raise AppError("Session terminated automatically: IP address changed.", 401)
                _audit(
                    db,
                    user.id,
                    "session.ip_drift",
                    "auth_session",
                    session.id,
                    {"from_ip": prev_ip, "to_ip": clean_ip, "drift_count": session.ip_drift_count},
                    session_id=session.id,
                    ip_address=clean_ip,
                    geo_city=getattr(session, "geo_city", None),
                    geo_country=getattr(session, "geo_country", None),
                    user_agent=user_agent or session.user_agent,
                )
        elif not getattr(session, "last_ip", None):
            session.last_ip = clean_ip[:64]

    stored_tf = getattr(session, "transport_fingerprint", None)
    if stored_tf and policy.auto_revoke_on_device_change and (headers is not None or user_agent is not None):
        lowered_headers = {str(k).lower(): str(v) for k, v in (headers or {}).items() if v is not None}
        eff_ua = user_agent or lowered_headers.get("user-agent")
        current_tf = compute_transport_fingerprint(
            eff_ua,
            accept_language=lowered_headers.get("accept-language"),
            sec_ch_ua_platform=lowered_headers.get("sec-ch-ua-platform"),
            device_token_hash=device_token_hash,
        )
        if not hmac.compare_digest(stored_tf, current_tf):
            session.revoked_at = now
            session.revocation_reason = "device_changed"
            threat_aggregator.record(
                category="session_hijack_device",
                severity="critical",
                owasp_code="A07:2021",
                rule_id="auto_revoke_device_change",
                ip_address=clean_ip or session.ip_address or "unknown",
                user_id=user.id,
                user_agent=eff_ua,
                action_taken="session_revoked",
                evidence={"session_id": session.id},
            )
            db.commit()
            realtime_hub.disconnect_session(session.id, reason="device_changed")
            notify_security_sync({"type": "session_revoked", "session_id": session.id, "reason": "device_changed"})
            raise AppError("Session terminated automatically: device fingerprint changed.", 401)

    session.last_activity_at = now
    new_idle = now + timedelta(hours=int(policy.session_idle_hours))
    session.idle_expires_at = min(new_idle, abs_exp)
    db.commit()
    return user, session


def revoke_session(db: Session, session: AuthSession, revoked_by: str | None = None, reason: str = "admin_revoked") -> None:
    if session.revoked_at:
        return
    session.revoked_at = _utcnow()
    if revoked_by:
        session.revoked_by = revoked_by
    if hasattr(session, "revocation_reason") and not session.revocation_reason:
        session.revocation_reason = reason[:80]
    db.commit()
    realtime_hub.disconnect_session(session.id, reason=reason)
    notify_security_sync({"type": "session_revoked", "session_id": session.id, "reason": reason})


def revoke_user_sessions(
    db: Session,
    user_id: str,
    revoked_by: str | None = None,
    *,
    except_session_id: str | None = None,
    reason: str = "user_sessions_revoked",
) -> int:
    count = 0
    revoked_ids: list[str] = []
    now = _utcnow()
    for session in db.scalars(
        select(AuthSession).where(
            AuthSession.user_id == user_id,
            AuthSession.revoked_at.is_(None),
        )
    ).all():
        if except_session_id and session.id == except_session_id:
            continue
        session.revoked_at = now
        if revoked_by:
            session.revoked_by = revoked_by
        if hasattr(session, "revocation_reason"):
            session.revocation_reason = reason[:80]
        revoked_ids.append(session.id)
        count += 1
    db.commit()
    realtime_hub.disconnect_user(user_id, except_session_id=except_session_id)
    for sid in revoked_ids:
        notify_security_sync({"type": "session_revoked", "session_id": sid, "reason": reason})
    return count


def revoke_all_other_sessions(db: Session, actor: User, keep_session_id: str) -> int:
    """Revoke all active sessions except the actor's current session (Admin cannot revoke Dev)."""
    now = _utcnow()
    query = (
        select(AuthSession, User.role)
        .join(User, AuthSession.user_id == User.id)
        .where(
            AuthSession.revoked_at.is_(None),
            AuthSession.id != keep_session_id,
        )
    )
    if actor.role != Role.DEV.value:
        query = query.where(User.role != Role.DEV.value)

    rows = db.execute(query).all()
    revoked_ids: list[str] = []
    for session, _role in rows:
        session.revoked_at = now
        session.revoked_by = actor.id
        revoked_ids.append(session.id)

    _audit(
        db,
        actor.id,
        "security.revoke_all_other_sessions",
        "auth_session",
        None,
        {"revoked_count": len(revoked_ids)},
        session_id=keep_session_id,
    )
    db.commit()
    for sid in revoked_ids:
        realtime_hub.disconnect_session(sid, reason="panic_revoke_all")
        notify_security_sync({"type": "session_revoked", "session_id": sid, "reason": "panic_revoke_all"})
    return len(revoked_ids)


def _require_user_management_permission(actor: User, target: User | None = None) -> None:
    """Dev can manage anyone except deleting/locking themselves.
    Admin can manage admin and staff, but cannot manage dev or modify themselves here.
    Staff cannot manage any users."""
    if actor.role == Role.DEV.value:
        if target is not None and target.id == actor.id:
            raise AppError("You cannot delete or modify your own active developer account this way.", 403)
        return

    if actor.role == Role.ADMIN.value:
        if target is not None:
            if target.role == Role.DEV.value:
                raise AppError("You do not have permission to manage a developer account.", 403)
            if target.id == actor.id:
                raise AppError("You cannot modify your own account this way.", 403)
        return

    raise AppError(
        "You do not have permission to manage users. Only developers and administrators can manage accounts.",
        403,
    )


def _normalize_email(email: str | None) -> str:
    if not email:
        raise AppError("Email is required.", 400)
    normalized = email.strip().lower()
    if "@" not in normalized or "." not in normalized.split("@")[-1]:
        raise AppError("Please provide a valid email address.", 400)
    return normalized


def _record_failed_login_audit(
    db: Any,
    *,
    attempted_email: str,
    reason: str,
    ip_address: str | None,
    user_agent: str | None,
    geo: dict[str, Any] | None,
    user_id: str | None = None,
) -> None:
    if not isinstance(db, Session):
        return
    try:
        _audit(
            db,
            user_id,
            "login_failed",
            "user",
            user_id,
            {
                "attempted_email": attempted_email,
                "reason": reason,
                "network_prefix": (geo or {}).get("network_prefix"),
            },
            ip_address=ip_address,
            geo_city=(geo or {}).get("city"),
            geo_country=(geo or {}).get("country"),
            user_agent=user_agent,
        )
        db.commit()
    except Exception:
        db.rollback()


def login_with_password(
    db: Session,
    settings: Settings,
    email: str,
    password: str,
    user_agent: str | None,
    ip_address: str | None,
    *,
    headers: dict[str, str] | None = None,
    geo_info: dict[str, Any] | None = None,
) -> tuple[User, AuthSession, str]:
    if get_security_policy(db).auth_mode == "google_otp_only":
        raise AppError("Password login has been retired. Use Google OAuth + Outlook OTP.", 410)
    normalized = _normalize_email(email)
    check_login_lockout(normalized, db=db, settings=settings)

    parsed_ua = parse_user_agent(user_agent)
    lowered_headers = {str(k).lower(): str(v) for k, v in (headers or {}).items() if v is not None}
    fingerprint = compute_device_fingerprint(
        user_agent,
        accept_language=lowered_headers.get("accept-language"),
        sec_ch_ua_platform=lowered_headers.get("sec-ch-ua-platform"),
        client_tz=lowered_headers.get("x-client-tz"),
        client_screen=lowered_headers.get("x-client-screen"),
    )
    geo = geo_info or resolve_ip_geo(db, ip_address, headers=headers)

    user = db.scalar(select(User).where(User.email == normalized))
    if not user or not user.password_hash or not verify_password(password, user.password_hash):
        retry_after = record_login_failure(normalized, db=db, settings=settings)
        _record_failed_login_audit(
            db,
            attempted_email=normalized,
            reason="invalid_credentials" if retry_after == 0 else "locked_out",
            ip_address=ip_address,
            user_agent=user_agent,
            geo=geo,
            user_id=user.id if user else None,
        )
        if retry_after > 0:
            raise AppError(
                f"Too many failed login attempts. Account temporarily locked for 2 minutes. Try again in {retry_after} seconds.",
                status_code=429,
                headers={"Retry-After": str(retry_after)},
                extra={"retry_after": retry_after},
            )
        raise AppError("Invalid email or password.", 401)
    if user.status != AccountStatus.ACTIVE.value:
        _record_failed_login_audit(
            db,
            attempted_email=normalized,
            reason="inactive_account",
            ip_address=ip_address,
            user_agent=user_agent,
            geo=geo,
            user_id=user.id,
        )
        raise AppError("This account is not active.", 401)

    anomalies = detect_login_anomalies(
        db,
        user.id,
        ip_address,
        geo.get("network_prefix"),
        geo.get("city"),
        fingerprint,
    )

    reset_login_failures(normalized, db=db, settings=settings)
    session, raw_token = _create_session(
        db,
        settings,
        user.id,
        user_agent,
        ip_address,
        telemetry={"parsed_ua": parsed_ua, "geo": geo, "device_fingerprint": fingerprint},
    )
    _audit(
        db,
        user.id,
        "login",
        "user",
        user.id,
        {
            "ip": ip_address,
            "ua": user_agent,
            "network_prefix": geo.get("network_prefix"),
            "city": geo.get("city"),
            "region": geo.get("region"),
            "country": geo.get("country"),
            "isp": geo.get("isp"),
            "device": parsed_ua.get("summary"),
            "device_fingerprint": fingerprint,
            "anomalies": anomalies,
        },
        session_id=session.id,
        ip_address=ip_address,
        geo_city=geo.get("city"),
        geo_country=geo.get("country"),
        user_agent=user_agent,
    )
    db.commit()
    return user, session, raw_token


def change_password(
    db: Session,
    user: User,
    current_password: str,
    new_password: str,
    *,
    current_session_id: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> User:
    if get_security_policy(db).auth_mode == "google_otp_only":
        raise AppError("Password management is retired in Google OAuth + OTP mode.", 410)
    if not verify_password(current_password, user.password_hash):
        raise AppError("Current password is incorrect.", 400)
    if len(new_password) < 8:
        raise AppError("Password must be at least 8 characters.", 400)
    user.password_hash = hash_password(new_password)
    revoked_others = revoke_user_sessions(db, user.id, user.id, except_session_id=current_session_id)
    _audit(
        db,
        user.id,
        "auth.change_password",
        "user",
        user.id,
        {"revoked_other_sessions": revoked_others},
        session_id=current_session_id,
        ip_address=ip_address,
        user_agent=user_agent,
    )
    db.commit()
    db.refresh(user)
    return user


def _normalize_optional_email(email: str | None) -> str | None:
    raw = (email or "").strip()
    if not raw:
        return None
    return _normalize_email(raw)


def create_user(
    db: Session,
    actor: User,
    email: str,
    role: str,
    password: str | None = None,
    status: str = AccountStatus.ACTIVE.value,
    name: str | None = None,
    google_email: str | None = None,
    otp_email: str | None = None,
    alert_email: str | None = None,
    portal_roles: dict[str, str] | None = None,
) -> User:
    _require_user_management_permission(actor)
    normalized = _normalize_email(email)
    norm_google = _normalize_optional_email(google_email)
    norm_otp = _normalize_optional_email(otp_email)
    norm_alert = _normalize_optional_email(alert_email)

    if role not in {Role.DEV.value, Role.ADMIN.value, Role.STAFF.value}:
        raise AppError("Invalid role.", 400)
    if role == Role.DEV.value and actor.role != Role.DEV.value:
        raise AppError("Only a developer can assign the developer role.", 403)
    desired_portals = normalize_portal_roles_payload(portal_roles, global_role=role)
    if db.scalar(select(User).where(User.email == normalized)):
        raise AppError("A user with this email already exists.", 409)
    if norm_google and db.scalar(select(User).where(func.lower(User.google_email) == norm_google)):
        raise AppError("Another user already has this Google OAuth email assigned.", 409)
    if norm_otp and status == AccountStatus.ACTIVE.value and db.scalar(
        select(User).where(func.lower(User.otp_email) == norm_otp, User.status == AccountStatus.ACTIVE.value)
    ):
        raise AppError("Another active user already has this Outlook OTP email assigned.", 409)

    user = User(
        name=name.strip() if name else None,
        email=normalized,
        google_email=norm_google,
        otp_email=norm_otp,
        alert_email=norm_alert or norm_otp,
        password_hash=hash_password(password) if password else "",
        role=role,
        status=status,
    )
    db.add(user)
    db.flush()
    sync_user_portal_roles(db, user, desired_portals, actor_id=actor.id)
    db.commit()
    db.refresh(user)
    _audit(
        db,
        actor.id,
        "create_user",
        "user",
        user.id,
        {
            "email": normalized,
            "role": role,
            "portal_roles": desired_portals,
            "name": user.name,
            "google_email": norm_google,
            "otp_email": norm_otp,
            "alert_email": user.alert_email,
        },
    )
    db.commit()
    return user


def update_user(
    db: Session,
    actor: User,
    target: User,
    email: str | None = None,
    role: str | None = None,
    status: str | None = None,
    password: str | None = None,
    name: str | None = None,
    google_email: str | None = None,
    otp_email: str | None = None,
    alert_email: str | None = None,
    reset_google_sub: bool = False,
    portal_roles: dict[str, str] | None = None,
) -> User:
    is_dev_self_identity_update = (
        actor.role == Role.DEV.value
        and target.id == actor.id
        and email is None
        and password is None
        and (role is None or role == target.role)
        and (status is None or status == target.status)
    )
    if not is_dev_self_identity_update:
        _require_user_management_permission(actor, target)
    prev_role = target.role
    prev_status = target.status
    prev_portal_roles = resolve_user_portal_roles(target)
    should_revoke = False

    if name is not None:
        target.name = name.strip() if name else None
    if email is not None:
        normalized = _normalize_email(email)
        existing = db.scalar(select(User).where(User.email == normalized, User.id != target.id))
        if existing:
            raise AppError("A user with this email already exists.", 409)
        target.email = normalized
    if google_email is not None:
        norm_google = _normalize_optional_email(google_email)
        if norm_google:
            dup = db.scalar(select(User).where(func.lower(User.google_email) == norm_google, User.id != target.id))
            if dup:
                raise AppError("Another user already has this Google OAuth email assigned.", 409)
        if norm_google != target.google_email:
            target.google_sub = None
            target.google_linked_at = None
            should_revoke = True
        target.google_email = norm_google
    if reset_google_sub:
        target.google_sub = None
        target.google_linked_at = None
        should_revoke = True
    if otp_email is not None:
        norm_otp = _normalize_optional_email(otp_email)
        if norm_otp:
            dup_otp = db.scalar(
                select(User).where(
                    func.lower(User.otp_email) == norm_otp,
                    User.status == AccountStatus.ACTIVE.value,
                    User.id != target.id,
                )
            )
            if dup_otp:
                raise AppError("Another active user already has this Outlook OTP email assigned.", 409)
        target.otp_email = norm_otp
    if alert_email is not None:
        target.alert_email = _normalize_optional_email(alert_email)
    if role is not None:
        if role not in {Role.DEV.value, Role.ADMIN.value, Role.STAFF.value}:
            raise AppError("Invalid role.", 400)
        if role == Role.DEV.value and actor.role != Role.DEV.value:
            raise AppError("Only a developer can assign the developer role.", 403)
        if role != prev_role:
            should_revoke = True
        target.role = role
    if status is not None:
        if status not in {AccountStatus.ACTIVE.value, AccountStatus.INACTIVE.value}:
            raise AppError("Invalid status.", 400)
        if status == AccountStatus.INACTIVE.value and status != prev_status:
            should_revoke = True
            db.execute(
                update(AuthOtpChallenge)
                .where(
                    AuthOtpChallenge.user_id == target.id,
                    AuthOtpChallenge.consumed_at.is_(None),
                    AuthOtpChallenge.invalidated_at.is_(None),
                )
                .values(invalidated_at=_utcnow())
            )
        target.status = status
    if password is not None:
        if len(password) < 8:
            raise AppError("Password must be at least 8 characters.", 400)
        target.password_hash = hash_password(password)
        should_revoke = True
    desired_portals = prev_portal_roles
    if portal_roles is not None:
        desired_portals = normalize_portal_roles_payload(
            portal_roles,
            global_role=target.role,
            existing=prev_portal_roles,
        )
        if desired_portals != prev_portal_roles:
            sync_user_portal_roles(db, target, desired_portals, actor_id=actor.id)
            if any(desired_portals[k] == "none" and prev_portal_roles[k] != "none" for k in desired_portals):
                should_revoke = True
    if should_revoke and target.id != actor.id:
        revoke_user_sessions(db, target.id, actor.id)
    db.commit()
    db.refresh(target)
    _audit(
        db,
        actor.id,
        "update_user",
        "user",
        target.id,
        {
            "email": target.email,
            "google_email": target.google_email,
            "otp_email": target.otp_email,
            "alert_email": target.alert_email,
            "role": target.role,
            "portal_roles": desired_portals,
            "prev_portal_roles": prev_portal_roles,
            "status": target.status,
            "prev_role": prev_role,
            "prev_status": prev_status,
            "sessions_revoked": should_revoke,
            "reset_google_sub": reset_google_sub,
        },
    )
    db.commit()
    return target


def delete_user(db: Session, actor: User, target: User) -> None:
    """Permanently delete a user account cleanly, or fail safely if historical business records exist."""
    _require_user_management_permission(actor, target)
    revoke_user_sessions(db, target.id, actor.id, reason="account_deleted")
    try:
        db.execute(delete(AuthOtpChallenge).where(AuthOtpChallenge.user_id == target.id))
        db.execute(update(AuthSession).where(AuthSession.revoked_by == target.id).values(revoked_by=None))
        db.execute(update(AuditEvent).where(AuditEvent.actor_id == target.id).values(actor_id=None))
        _audit(
            db,
            actor.id,
            "delete_user",
            "user",
            target.id,
            {"email": target.email, "role": target.role, "name": target.name},
        )
        db.delete(target)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise AppError(
            "This user owns historical quotations or batches and cannot be permanently deleted. Use Disable instead to immediately block all access.",
            409,
        ) from exc


def bootstrap_dev_user(db: Session, email: str, password: str, name: str | None = "Sadik") -> User:
    """Create the sole primary Dev user without modifying an existing owner."""

    if len(password) < 12:
        raise AppError("The bootstrap password must be at least 12 characters.", 400)
    normalized = _normalize_email(email)
    db.execute(text("SELECT pg_advisory_xact_lock(hashtext('risklocker_primary_dev_bootstrap'))"))
    owner = db.scalar(select(User).where(User.role == Role.DEV.value).with_for_update())
    if owner is not None:
        raise AppError("A Dev account already exists. Bootstrap cannot modify it.", 409)
    if db.scalar(select(User).where(User.email == normalized).with_for_update()) is not None:
        raise AppError("A user with this email already exists.", 409)
    user = User(
        name=name,
        email=normalized,
        password_hash=hash_password(password),
        role=Role.DEV.value,
        status=AccountStatus.ACTIVE.value,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def bootstrap_primary_admin(db: Session, email: str, password: str) -> User:
    """Compatibility alias forwarding to bootstrap_dev_user."""
    return bootstrap_dev_user(db, email, password)


def ensure_dev_account(db: Session, settings: Settings) -> User | None:
    """RL-DISABLED environment credential reset — disabled 2026-08-13; bootstrap once via CLI."""

    return None
