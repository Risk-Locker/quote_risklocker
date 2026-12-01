"""Authentication and authorization services for password-based sessions."""

from __future__ import annotations

import math
import threading
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session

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
from app.models.tables import AuthSession, RateLimitBucket, User
from app.services.realtime_hub import realtime_hub
from app.services.security_telemetry_service import (
    compute_device_fingerprint,
    detect_login_anomalies,
    parse_user_agent,
    resolve_ip_geo,
)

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


def serialize_user(user: User, is_online: bool = False) -> dict:
    name = user.name or (user.email.split("@")[0].capitalize() if user.email else "Staff")
    return {
        "id": user.id,
        "name": name,
        "email": user.email,
        "role": user.role,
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
    idle = now + timedelta(hours=settings.session_idle_hours)
    absolute = now + timedelta(days=settings.session_max_days)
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

    session = AuthSession(
        user_id=user_id,
        token_hash=token_hash,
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
        device_type=parsed_ua.get("device_type"),
        device_os=parsed_ua.get("os"),
        device_browser=parsed_ua.get("browser"),
        device_fingerprint=fp,
        ip_drift_count=0,
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    return session, raw_token


def authenticate_session(
    db: Session,
    settings: Settings,
    raw_token: str,
    *,
    ip_address: str | None = None,
    user_agent: str | None = None,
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
    if now > session.absolute_expires_at or now > session.idle_expires_at:
        raise AppError("Your session has expired. Please log in again.", 401)

    user = session.user
    if user is None:
        user = db.get(User, session.user_id)
    if user is None or user.status != AccountStatus.ACTIVE.value:
        if session.revoked_at is None:
            session.revoked_at = now
            db.commit()
        raise AppError("This account is not active.", 401)
    if getattr(settings, "app_env", "test") == "production" and user.role == Role.DEV.value:
        if session.revoked_at is None:
            session.revoked_at = now
            db.commit()
        raise AppError("This account type is not available in production.", 401)

    clean_ip = (ip_address or "").strip()
    if clean_ip and clean_ip != "unknown":
        prev_ip = getattr(session, "last_ip", None) or getattr(session, "ip_address", None)
        if prev_ip and prev_ip != clean_ip:
            session.ip_drift_count = int(getattr(session, "ip_drift_count", 0) or 0) + 1
            session.last_ip = clean_ip[:64]
            session.network_prefix = compute_network_prefix(clean_ip)[:64]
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

    session.last_activity_at = now
    session.idle_expires_at = now + timedelta(hours=settings.session_idle_hours)
    db.commit()
    return user, session


def revoke_session(db: Session, session: AuthSession, revoked_by: str | None = None) -> None:
    if session.revoked_at:
        return
    session.revoked_at = _utcnow()
    if revoked_by:
        session.revoked_by = revoked_by
    db.commit()
    realtime_hub.disconnect_session(session.id)


def revoke_user_sessions(
    db: Session,
    user_id: str,
    revoked_by: str | None = None,
    *,
    except_session_id: str | None = None,
) -> int:
    count = 0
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
        count += 1
    db.commit()
    realtime_hub.disconnect_user(user_id, except_session_id=except_session_id)
    return count


def revoke_all_other_sessions(db: Session, actor: User, keep_session_id: str) -> int:
    """Revoke all active sessions except the actor's current session (Admin cannot revoke Super Admin)."""
    now = _utcnow()
    query = (
        select(AuthSession, User.role)
        .join(User, AuthSession.user_id == User.id)
        .where(
            AuthSession.revoked_at.is_(None),
            AuthSession.id != keep_session_id,
        )
    )
    if actor.role != Role.SUPER_ADMIN.value:
        query = query.where(User.role != Role.SUPER_ADMIN.value)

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
        realtime_hub.disconnect_session(sid)
    return len(revoked_ids)


def _require_user_management_permission(actor: User, target: User | None = None) -> None:
    """Super admin can manage anyone except deleting themselves.
    Admin can manage admin, dev, and staff, but cannot manage super_admin or delete themselves.
    Dev can manage/delete staff, but cannot modify or delete admin, super_admin, or dev.
    Staff cannot manage any users."""
    if actor.role == Role.SUPER_ADMIN.value:
        if target is not None and target.id == actor.id:
            raise AppError("You cannot delete your own primary administrator account.", 403)
        return

    if actor.role == Role.ADMIN.value:
        if target is not None:
            if target.role == Role.SUPER_ADMIN.value:
                raise AppError("You do not have permission to manage the super administrator.", 403)
            if target.id == actor.id:
                raise AppError("You cannot modify your own account this way.", 403)
        return

    if actor.role == Role.DEV.value:
        if target is not None:
            if target.role in {Role.SUPER_ADMIN.value, Role.ADMIN.value, Role.DEV.value}:
                raise AppError("Developers cannot delete or modify administrators or developers.", 403)
            if target.id == actor.id:
                raise AppError("You cannot delete your own developer account.", 403)
        return

    raise AppError(
        "You do not have permission to manage users. Only the master administrator, administrators, and developers can manage accounts.",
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
    if getattr(settings, "app_env", "test") == "production" and user.role == Role.DEV.value:
        _record_failed_login_audit(
            db,
            attempted_email=normalized,
            reason="dev_blocked_in_production",
            ip_address=ip_address,
            user_agent=user_agent,
            geo=geo,
            user_id=user.id,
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


def create_user(
    db: Session,
    actor: User,
    email: str,
    role: str,
    password: str | None = None,
    status: str = AccountStatus.ACTIVE.value,
    name: str | None = None,
) -> User:
    _require_user_management_permission(actor)
    normalized = _normalize_email(email)
    if role not in {Role.SUPER_ADMIN.value, Role.ADMIN.value, Role.STAFF.value, Role.DEV.value}:
        raise AppError("Invalid role.", 400)
    if role == Role.SUPER_ADMIN.value and actor.role != Role.SUPER_ADMIN.value:
        raise AppError("Only the super administrator can assign the super administrator role.", 403)
    if actor.role == Role.DEV.value and role != Role.STAFF.value:
        raise AppError("Developers can only create staff user accounts.", 403)
    if db.scalar(select(User).where(User.email == normalized)):
        raise AppError("A user with this email already exists.", 409)

    user = User(
        name=name.strip() if name else None,
        email=normalized,
        password_hash=hash_password(password) if password else "",
        role=role,
        status=status,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    _audit(db, actor.id, "create_user", "user", user.id, {"email": normalized, "role": role, "name": user.name})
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
) -> User:
    _require_user_management_permission(actor, target)
    prev_role = target.role
    prev_status = target.status
    should_revoke = False

    if name is not None:
        target.name = name.strip() if name else None
    if email is not None:
        normalized = _normalize_email(email)
        existing = db.scalar(select(User).where(User.email == normalized, User.id != target.id))
        if existing:
            raise AppError("A user with this email already exists.", 409)
        target.email = normalized
    if role is not None:
        if role not in {Role.SUPER_ADMIN.value, Role.ADMIN.value, Role.STAFF.value, Role.DEV.value}:
            raise AppError("Invalid role.", 400)
        # Only super_admin can create/promote another super_admin.
        if role == Role.SUPER_ADMIN.value and actor.role != Role.SUPER_ADMIN.value:
            raise AppError("Only the super administrator can assign the super administrator role.", 403)
        if actor.role == Role.DEV.value and role != Role.STAFF.value:
            raise AppError("Developers can only assign the staff role.", 403)
        if role != prev_role:
            should_revoke = True
        target.role = role
    if status is not None:
        if status not in {AccountStatus.ACTIVE.value, AccountStatus.INACTIVE.value}:
            raise AppError("Invalid status.", 400)
        if status == AccountStatus.INACTIVE.value and status != prev_status:
            should_revoke = True
        target.status = status
    if password is not None:
        if len(password) < 8:
            raise AppError("Password must be at least 8 characters.", 400)
        target.password_hash = hash_password(password)
        should_revoke = True
    if should_revoke:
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
            "role": target.role,
            "status": target.status,
            "prev_role": prev_role,
            "prev_status": prev_status,
            "sessions_revoked": should_revoke,
        },
    )
    db.commit()
    return target


def delete_user(db: Session, actor: User, target: User) -> None:
    """Permanently delete a user account, revoking active sessions."""
    _require_user_management_permission(actor, target)
    revoke_user_sessions(db, target.id, actor.id)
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


def bootstrap_primary_admin(db: Session, email: str, password: str) -> User:
    """Create the sole Primary Admin without modifying an existing owner."""

    if len(password) < 12:
        raise AppError("The bootstrap password must be at least 12 characters.", 400)
    normalized = _normalize_email(email)
    db.execute(text("SELECT pg_advisory_xact_lock(hashtext('risklocker_primary_admin_bootstrap'))"))
    owner = db.scalar(select(User).where(User.role == Role.SUPER_ADMIN.value).with_for_update())
    if owner is not None:
        raise AppError("A Primary Admin already exists. Bootstrap cannot modify it.", 409)
    if db.scalar(select(User).where(User.email == normalized).with_for_update()) is not None:
        raise AppError("A user with this email already exists.", 409)
    user = User(
        email=normalized,
        password_hash=hash_password(password),
        role=Role.SUPER_ADMIN.value,
        status=AccountStatus.ACTIVE.value,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def ensure_super_admin(db: Session, settings: Settings) -> User | None:
    """RL-DISABLED environment credential reset — disabled 2026-08-13; bootstrap once via CLI."""

    return None


def initial_super_admin_from_env(db: Session, settings: Settings) -> User | None:
    """RL-DISABLED legacy environment bootstrap — disabled 2026-08-13."""

    return None
