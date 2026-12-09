"""Database-driven security policy engine with 15s TTL cache and self-lockout guardrails."""

from __future__ import annotations

import ipaddress
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.auth.rbac import require_role
from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.models.enums import AccountStatus, Role
from app.models.tables import AuditEvent, SecurityPolicy, User

_POLICY_CACHE_TTL_SECONDS = 15.0
_CACHE_LOCK = threading.RLock()
_CACHED_SNAPSHOT: "SecurityPolicySnapshot | None" = None
_CACHED_EXPIRES_AT = 0.0


@dataclass(frozen=True)
class SecurityPolicySnapshot:
    auth_mode: str = "transition"
    require_live_geolocation: bool = True
    geolocation_max_age_seconds: int = 180
    otp_length: int = 8
    otp_ttl_seconds: int = 120
    otp_max_attempts: int = 3
    session_idle_hours: int = 72
    session_max_hours: int = 72
    max_active_sessions_per_user: int = 1
    auto_revoke_on_ip_change: bool = True
    ip_drift_match_mode: str = "subnet_24"
    auto_revoke_on_device_change: bool = True
    auto_ban_unauthorized_google: bool = True
    auto_ban_unauthorized_ip: bool = False
    gps_ip_mismatch_alert_km: float = 250.0
    geofence_enabled: bool = False
    geofence_label: str | None = None
    geofence_center_lat: float | None = None
    geofence_center_lng: float | None = None
    geofence_radius_km: float | None = None
    geofence_action: str = "alert_only"
    bot_trap_enabled: bool = True
    bot_trap_auto_ban_enabled: bool = True
    bot_trap_ban_threshold: int = 3
    bot_trap_window_seconds: int = 600
    threat_retention_days: int = 90
    gps_retention_days: int = 90
    trusted_ips: tuple[str, ...] = ()
    notify_user_on_login: bool = True
    alert_recipient_user_ids: tuple[str, ...] = ()
    updated_by: str | None = None
    updated_at: str | None = None


def invalidate_policy_cache() -> None:
    global _CACHED_SNAPSHOT, _CACHED_EXPIRES_AT
    with _CACHE_LOCK:
        _CACHED_SNAPSHOT = None
        _CACHED_EXPIRES_AT = 0.0


def _to_snapshot(row: SecurityPolicy) -> SecurityPolicySnapshot:
    raw_ips = row.trusted_ips_json if isinstance(row.trusted_ips_json, list) else []
    trusted = tuple(str(item).strip() for item in raw_ips if str(item).strip())
    raw_recipient_ids = (
        row.alert_recipient_user_ids_json
        if isinstance(getattr(row, "alert_recipient_user_ids_json", None), list)
        else []
    )
    recipient_ids = tuple(str(item).strip() for item in raw_recipient_ids if str(item).strip())
    return SecurityPolicySnapshot(
        auth_mode=str(row.auth_mode or "transition"),
        require_live_geolocation=bool(row.require_live_geolocation),
        geolocation_max_age_seconds=int(row.geolocation_max_age_seconds or 180),
        otp_length=int(row.otp_length or 8),
        otp_ttl_seconds=int(row.otp_ttl_seconds or 120),
        otp_max_attempts=int(row.otp_max_attempts or 3),
        session_idle_hours=int(row.session_idle_hours or 72),
        session_max_hours=int(row.session_max_hours or 72),
        max_active_sessions_per_user=int(row.max_active_sessions_per_user or 1),
        auto_revoke_on_ip_change=bool(row.auto_revoke_on_ip_change),
        ip_drift_match_mode=str(row.ip_drift_match_mode or "subnet_24"),
        auto_revoke_on_device_change=bool(row.auto_revoke_on_device_change),
        auto_ban_unauthorized_google=bool(row.auto_ban_unauthorized_google),
        auto_ban_unauthorized_ip=bool(row.auto_ban_unauthorized_ip),
        gps_ip_mismatch_alert_km=float(row.gps_ip_mismatch_alert_km or 250.0),
        geofence_enabled=bool(row.geofence_enabled),
        geofence_label=row.geofence_label,
        geofence_center_lat=float(row.geofence_center_lat) if row.geofence_center_lat is not None else None,
        geofence_center_lng=float(row.geofence_center_lng) if row.geofence_center_lng is not None else None,
        geofence_radius_km=float(row.geofence_radius_km) if row.geofence_radius_km is not None else None,
        geofence_action=str(row.geofence_action or "alert_only"),
        bot_trap_enabled=bool(row.bot_trap_enabled),
        bot_trap_auto_ban_enabled=bool(row.bot_trap_auto_ban_enabled),
        bot_trap_ban_threshold=int(row.bot_trap_ban_threshold or 3),
        bot_trap_window_seconds=int(row.bot_trap_window_seconds or 600),
        threat_retention_days=int(row.threat_retention_days or 90),
        gps_retention_days=int(row.gps_retention_days or 90),
        trusted_ips=trusted,
        notify_user_on_login=bool(getattr(row, "notify_user_on_login", True)),
        alert_recipient_user_ids=recipient_ids,
        updated_by=row.updated_by,
        updated_at=row.updated_at.isoformat() if row.updated_at else None,
    )


def get_cached_policy_snapshot() -> SecurityPolicySnapshot:
    """Return cached snapshot without requiring an active DB session (fail-safe defaults if cold)."""
    with _CACHE_LOCK:
        if _CACHED_SNAPSHOT is not None and time.monotonic() < _CACHED_EXPIRES_AT:
            return _CACHED_SNAPSHOT
        return _CACHED_SNAPSHOT or SecurityPolicySnapshot()


def _ensure_singleton_row(db: Session) -> SecurityPolicy:
    row = db.get(SecurityPolicy, 1)
    if row is None:
        row = SecurityPolicy(id=1)
        db.add(row)
        db.flush()
    return row


def get_security_policy(db: Session | Any, *, bypass_cache: bool = False) -> SecurityPolicySnapshot:
    """Load the singleton DB security policy strictly read-only using a 15-second cache."""
    global _CACHED_SNAPSHOT, _CACHED_EXPIRES_AT
    if not isinstance(db, Session):
        return get_cached_policy_snapshot()
    now = time.monotonic()
    if not bypass_cache:
        with _CACHE_LOCK:
            if _CACHED_SNAPSHOT is not None and now < _CACHED_EXPIRES_AT:
                return _CACHED_SNAPSHOT

    row = db.get(SecurityPolicy, 1)
    snapshot = _to_snapshot(row) if row is not None else SecurityPolicySnapshot()
    with _CACHE_LOCK:
        _CACHED_SNAPSHOT = snapshot
        _CACHED_EXPIRES_AT = time.monotonic() + _POLICY_CACHE_TTL_SECONDS
    return snapshot


def serialize_security_policy(snap: SecurityPolicySnapshot) -> dict[str, Any]:
    return {
        "auth_mode": snap.auth_mode,
        "require_live_geolocation": snap.require_live_geolocation,
        "geolocation_max_age_seconds": snap.geolocation_max_age_seconds,
        "otp_length": snap.otp_length,
        "otp_ttl_seconds": snap.otp_ttl_seconds,
        "otp_max_attempts": snap.otp_max_attempts,
        "session_idle_hours": snap.session_idle_hours,
        "session_max_hours": snap.session_max_hours,
        "max_active_sessions_per_user": snap.max_active_sessions_per_user,
        "auto_revoke_on_ip_change": snap.auto_revoke_on_ip_change,
        "ip_drift_match_mode": snap.ip_drift_match_mode,
        "auto_revoke_on_device_change": snap.auto_revoke_on_device_change,
        "auto_ban_unauthorized_google": snap.auto_ban_unauthorized_google,
        "auto_ban_unauthorized_ip": snap.auto_ban_unauthorized_ip,
        "gps_ip_mismatch_alert_km": snap.gps_ip_mismatch_alert_km,
        "geofence_enabled": snap.geofence_enabled,
        "geofence_label": snap.geofence_label,
        "geofence_center_lat": snap.geofence_center_lat,
        "geofence_center_lng": snap.geofence_center_lng,
        "geofence_radius_km": snap.geofence_radius_km,
        "geofence_action": snap.geofence_action,
        "bot_trap_enabled": snap.bot_trap_enabled,
        "bot_trap_auto_ban_enabled": snap.bot_trap_auto_ban_enabled,
        "bot_trap_ban_threshold": snap.bot_trap_ban_threshold,
        "bot_trap_window_seconds": snap.bot_trap_window_seconds,
        "threat_retention_days": snap.threat_retention_days,
        "gps_retention_days": snap.gps_retention_days,
        "trusted_ips_json": list(snap.trusted_ips),
        "notify_user_on_login": snap.notify_user_on_login,
        "alert_recipient_user_ids_json": list(snap.alert_recipient_user_ids),
        "updated_by": snap.updated_by,
        "updated_at": snap.updated_at,
    }


def _validate_trusted_ips(entries: Any) -> list[str]:
    if entries is None:
        return []
    if not isinstance(entries, list):
        raise AppError("trusted_ips_json must be a list of IP addresses or CIDR ranges.", 422)
    cleaned: list[str] = []
    seen: set[str] = set()
    for raw in entries:
        item = str(raw or "").strip()
        if not item:
            continue
        try:
            net = ipaddress.ip_network(item, strict=False)
        except ValueError as exc:
            raise AppError(f"Invalid IP or CIDR range in trusted_ips_json: {item}", 422) from exc
        norm = str(net)
        if norm not in seen:
            seen.add(norm)
            cleaned.append(norm)
    return cleaned


def _validate_alert_recipient_user_ids(db: Session, entries: Any) -> list[str]:
    if entries is None:
        return []
    if not isinstance(entries, list):
        raise AppError("alert_recipient_user_ids_json must be a list of user IDs.", 422)
    cleaned: list[str] = []
    seen: set[str] = set()
    for raw in entries:
        uid = str(raw or "").strip()
        if not uid or uid in seen:
            continue
        seen.add(uid)
        cleaned.append(uid)
    if cleaned:
        found = set(db.scalars(select(User.id).where(User.id.in_(cleaned))).all())
        missing = [uid for uid in cleaned if uid not in found]
        if missing:
            raise AppError(f"Unknown alert recipient user ID(s): {', '.join(missing)}", 422)
    return cleaned


def _validate_strict_cutover_readiness(db: Session, actor: User, settings: Settings) -> None:
    if not (
        settings.google_client_id
        and settings.google_client_secret
        and settings.google_redirect_uri
    ):
        raise AppError(
            "Cannot switch to google_otp_only: Google OAuth credentials (GOOGLE_CLIENT_ID/SECRET/REDIRECT_URI) are not configured.",
            400,
        )
    if not (settings.resend_api_key and settings.resend_from_email):
        raise AppError(
            "Cannot switch to google_otp_only: Resend email configuration (RESEND_API_KEY / RESEND_FROM_EMAIL) is missing.",
            400,
        )
    if not (actor.google_email and actor.otp_email):
        raise AppError(
            "Cannot switch to google_otp_only: your own account must have both google_email and otp_email configured first.",
            400,
        )
    active_devs = db.scalars(
        select(User).where(
            User.role == Role.DEV.value,
            User.status == AccountStatus.ACTIVE.value,
        )
    ).all()
    if not any(u.google_email and u.otp_email for u in active_devs):
        raise AppError(
            "Cannot switch to google_otp_only: at least one active Dev account must have both google_email and otp_email set.",
            400,
        )


def _check_int_range(value: Any, name: str, lo: int, hi: int) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError) as exc:
        raise AppError(f"{name} must be an integer.", 422) from exc
    if parsed < lo or parsed > hi:
        raise AppError(f"{name} must be between {lo} and {hi}.", 422)
    return parsed


def update_security_policy(
    db: Session,
    actor: User,
    payload: dict[str, Any],
    *,
    settings: Settings | None = None,
) -> SecurityPolicySnapshot:
    """Validate self-lockout guardrails, persist policy updates, and notify all workers."""
    require_role(actor, Role.DEV, Role.ADMIN)
    effective_settings = settings or get_settings()
    row = _ensure_singleton_row(db)
    before = _to_snapshot(row)

    next_auth_mode = str(payload.get("auth_mode", row.auth_mode) or "").strip()
    if next_auth_mode not in {"transition", "google_otp_only"}:
        raise AppError("auth_mode must be 'transition' or 'google_otp_only'.", 422)
    if next_auth_mode == "google_otp_only":
        _validate_strict_cutover_readiness(db, actor, effective_settings)

    geo_max_age = _check_int_range(
        payload.get("geolocation_max_age_seconds", row.geolocation_max_age_seconds),
        "geolocation_max_age_seconds",
        30,
        900,
    )
    otp_length = _check_int_range(payload.get("otp_length", row.otp_length), "otp_length", 6, 8)
    if otp_length not in {6, 8}:
        raise AppError("otp_length must be 6 or 8.", 422)
    otp_ttl = _check_int_range(payload.get("otp_ttl_seconds", row.otp_ttl_seconds), "otp_ttl_seconds", 30, 300)
    otp_attempts = _check_int_range(payload.get("otp_max_attempts", row.otp_max_attempts), "otp_max_attempts", 1, 10)
    idle_hours = _check_int_range(payload.get("session_idle_hours", row.session_idle_hours), "session_idle_hours", 1, 72)
    max_hours = _check_int_range(payload.get("session_max_hours", row.session_max_hours), "session_max_hours", 1, 720)
    if idle_hours > max_hours:
        raise AppError("session_idle_hours cannot exceed session_max_hours.", 422)
    max_sessions = _check_int_range(
        payload.get("max_active_sessions_per_user", row.max_active_sessions_per_user),
        "max_active_sessions_per_user",
        1,
        10,
    )
    ip_drift_mode = str(payload.get("ip_drift_match_mode", row.ip_drift_match_mode) or "exact").strip()
    if ip_drift_mode not in {"exact", "subnet_24"}:
        raise AppError("ip_drift_match_mode must be 'exact' or 'subnet_24'.", 422)

    bot_threshold = _check_int_range(
        payload.get("bot_trap_ban_threshold", row.bot_trap_ban_threshold),
        "bot_trap_ban_threshold",
        1,
        50,
    )
    bot_window = _check_int_range(
        payload.get("bot_trap_window_seconds", row.bot_trap_window_seconds),
        "bot_trap_window_seconds",
        60,
        86400,
    )
    threat_ret = _check_int_range(
        payload.get("threat_retention_days", row.threat_retention_days),
        "threat_retention_days",
        7,
        365,
    )
    gps_ret = _check_int_range(
        payload.get("gps_retention_days", row.gps_retention_days),
        "gps_retention_days",
        7,
        365,
    )

    geofence_enabled = bool(payload.get("geofence_enabled", row.geofence_enabled))
    geofence_action = str(payload.get("geofence_action", row.geofence_action) or "alert_only").strip()
    if geofence_action not in {"alert_only", "block"}:
        raise AppError("geofence_action must be 'alert_only' or 'block'.", 422)

    raw_lat = payload.get("geofence_center_lat", row.geofence_center_lat)
    raw_lng = payload.get("geofence_center_lng", row.geofence_center_lng)
    raw_radius = payload.get("geofence_radius_km", row.geofence_radius_km)

    lat_dec = Decimal(str(raw_lat)) if raw_lat is not None and str(raw_lat) != "" else None
    lng_dec = Decimal(str(raw_lng)) if raw_lng is not None and str(raw_lng) != "" else None
    rad_dec = Decimal(str(raw_radius)) if raw_radius is not None and str(raw_radius) != "" else None
    if geofence_enabled:
        if lat_dec is None or lng_dec is None or rad_dec is None:
            raise AppError("Enabled geofence requires center latitude, longitude, and radius (km).", 422)
        if lat_dec < Decimal("-90") or lat_dec > Decimal("90"):
            raise AppError("geofence_center_lat must be between -90 and 90.", 422)
        if lng_dec < Decimal("-180") or lng_dec > Decimal("180"):
            raise AppError("geofence_center_lng must be between -180 and 180.", 422)
        if rad_dec <= Decimal("0"):
            raise AppError("geofence_radius_km must be greater than 0.", 422)

    mismatch_alert_km = Decimal(
        str(payload.get("gps_ip_mismatch_alert_km", row.gps_ip_mismatch_alert_km or "250.00"))
    )
    if mismatch_alert_km < Decimal("1"):
        raise AppError("gps_ip_mismatch_alert_km must be at least 1 km.", 422)

    trusted_ips = _validate_trusted_ips(
        payload.get("trusted_ips_json", row.trusted_ips_json if isinstance(row.trusted_ips_json, list) else [])
    )
    if "alert_recipient_user_ids_json" in payload:
        alert_recipient_ids = _validate_alert_recipient_user_ids(db, payload.get("alert_recipient_user_ids_json"))
    else:
        existing_ids = getattr(row, "alert_recipient_user_ids_json", None)
        alert_recipient_ids = [str(item).strip() for item in (existing_ids if isinstance(existing_ids, list) else []) if str(item).strip()]

    row.auth_mode = next_auth_mode
    row.require_live_geolocation = bool(payload.get("require_live_geolocation", row.require_live_geolocation))
    row.geolocation_max_age_seconds = geo_max_age
    row.otp_length = otp_length
    row.otp_ttl_seconds = otp_ttl
    row.otp_max_attempts = otp_attempts
    row.session_idle_hours = idle_hours
    row.session_max_hours = max_hours
    row.max_active_sessions_per_user = max_sessions
    row.auto_revoke_on_ip_change = bool(payload.get("auto_revoke_on_ip_change", row.auto_revoke_on_ip_change))
    row.ip_drift_match_mode = ip_drift_mode
    row.auto_revoke_on_device_change = bool(
        payload.get("auto_revoke_on_device_change", row.auto_revoke_on_device_change)
    )
    row.auto_ban_unauthorized_google = bool(
        payload.get("auto_ban_unauthorized_google", row.auto_ban_unauthorized_google)
    )
    row.auto_ban_unauthorized_ip = bool(payload.get("auto_ban_unauthorized_ip", row.auto_ban_unauthorized_ip))
    row.gps_ip_mismatch_alert_km = mismatch_alert_km
    row.geofence_enabled = geofence_enabled
    row.geofence_label = str(payload.get("geofence_label", row.geofence_label) or "").strip()[:120] or None
    row.geofence_center_lat = lat_dec
    row.geofence_center_lng = lng_dec
    row.geofence_radius_km = rad_dec
    row.geofence_action = geofence_action
    row.bot_trap_enabled = bool(payload.get("bot_trap_enabled", row.bot_trap_enabled))
    row.bot_trap_auto_ban_enabled = bool(payload.get("bot_trap_auto_ban_enabled", row.bot_trap_auto_ban_enabled))
    row.bot_trap_ban_threshold = bot_threshold
    row.bot_trap_window_seconds = bot_window
    row.threat_retention_days = threat_ret
    row.gps_retention_days = gps_ret
    row.trusted_ips_json = trusted_ips
    flag_modified(row, "trusted_ips_json")
    row.notify_user_on_login = bool(
        payload.get("notify_user_on_login", getattr(row, "notify_user_on_login", True))
    )
    row.alert_recipient_user_ids_json = alert_recipient_ids
    flag_modified(row, "alert_recipient_user_ids_json")
    row.updated_by = actor.id
    row.updated_at = datetime.now(timezone.utc)

    db.add(
        AuditEvent(
            actor_id=actor.id,
            action="security_policy_updated",
            entity_type="security_policy",
            entity_id=None,
            details={
                "policy_id": 1,
                "before_auth_mode": before.auth_mode,
                "after_auth_mode": row.auth_mode,
                "changed_fields": sorted(payload.keys()),
            },
        )
    )
    db.commit()
    db.refresh(row)

    invalidate_policy_cache()
    snap = get_security_policy(db, bypass_cache=True)

    from app.services.realtime_pg_bridge import notify_security_sync

    notify_security_sync({"type": "policy_updated"})
    return snap
