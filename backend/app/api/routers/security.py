"""Security Command Center API router: sessions, networks/GeoIP, forensic audit log, and container telemetry."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import AuthContext, current_auth, settings_dep
from app.api.routers.common import DecimalNumberAPIRoute
from app.api.schemas import (
    CreateSecurityBanRequest,
    RevokeSecurityBanRequest,
    SecurityPolicyUpdateRequest,
    UnblockEmailRequest,
)
from app.auth.rbac import require_role
from app.core.audit import record_audit_event
from app.core.client_address import compute_network_prefix
from app.core.config import Settings
from app.core.errors import AppError
from app.db.session import get_db
from app.models.enums import AccountStatus, Role
from app.models.tables import AuditEvent, AuthSession, IpGeoCache, SecurityBan, SecurityThreatEvent, User
from app.services.auth_service import revoke_all_other_sessions, revoke_session
from app.services.realtime_hub import realtime_hub
from app.services.reverse_geocoding_service import lookup_cached_gps_address, search_map_places
from app.services.security_ban_service import create_ban, revoke_ban, unblock_email_and_related
from app.services.security_policy_service import (
    get_security_policy,
    serialize_security_policy,
    update_security_policy,
)
from app.services.security_telemetry_service import _lookup_mmdb_geo, get_container_runtime_telemetry, parse_user_agent

router = APIRouter(prefix="/security", tags=["security"], route_class=DecimalNumberAPIRoute)

_AUTH_ACTIONS = frozenset(
    {
        "login",
        "login_failed",
        "login_google_otp_verified",
        "unauthorized_google_login_blocked",
        "otp_failed",
        "otp_expired",
        "auth.logout",
        "auth.change_password",
        "session.ip_drift",
    }
)
_ADMIN_SECURITY_ACTIONS = frozenset(
    {
        "create_user",
        "update_user",
        "delete_user",
        "security.revoke_session",
        "security.revoke_user_sessions",
        "security.revoke_all_other_sessions",
        "security.policy.update",
        "security.ban.create",
        "security.ban.revoke",
        "security.ban.unblock_email",
        "admin.road_tax_rule.save",
        "admin.road_tax_rule.delete",
        "admin.runner_fee.update",
        "admin.upload_limits.update",
        "settings.gemini.add_key",
        "settings.gemini.delete_key",
        "settings.gemini.toggle_pause",
        "settings.gemini.workload_scope",
        "settings.copilot_policy.update",
        "settings.workflow_policy.update",
    }
)


def _utc_aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _session_is_active(session: AuthSession, now: datetime) -> bool:
    if session.revoked_at is not None:
        return False
    idle = _utc_aware(session.idle_expires_at)
    abs_exp = _utc_aware(session.absolute_expires_at)
    return bool(idle and abs_exp and idle > now and abs_exp > now)


def _serialize_security_session(
    session: AuthSession,
    user: User,
    *,
    now: datetime,
    current_session_id: str,
    actor_role: str,
    user_active_networks: dict[str, set[str]],
) -> dict[str, Any]:
    last_activity = _utc_aware(session.last_activity_at)
    is_online = bool(
        _session_is_active(session, now)
        and last_activity is not None
        and last_activity >= (now - timedelta(minutes=5))
    )
    parsed_ua = parse_user_agent(session.user_agent)
    effective_ip = session.last_ip or session.ip_address or "unknown"
    network_prefix = session.network_prefix or compute_network_prefix(effective_ip)

    risk_flags: list[str] = []
    if (session.ip_drift_count or 0) > 0:
        risk_flags.append(f"IP changed {session.ip_drift_count}x")
    if len(user_active_networks.get(user.id, set())) > 1:
        risk_flags.append("Concurrent multi-network login")
    if parsed_ua["device_type"] == "bot":
        risk_flags.append("Automated / CLI client")

    can_revoke = (
        session.revoked_at is None
        and session.id != current_session_id
        and (actor_role == Role.DEV.value or user.role != Role.DEV.value)
    )

    return {
        "id": session.id,
        "user_id": user.id,
        "user_name": user.name or (user.email.split("@")[0].capitalize() if user.email else "Staff"),
        "user_email": user.email,
        "user_role": user.role,
        "ip_address": session.ip_address,
        "last_ip": session.last_ip or session.ip_address,
        "ip_drift_count": int(session.ip_drift_count or 0),
        "network_prefix": network_prefix,
        "geo_city": session.geo_city,
        "geo_region": session.geo_region,
        "geo_country": session.geo_country,
        "geo_country_code": session.geo_country_code,
        "geo_isp": session.geo_isp,
        "geo_asn": session.geo_asn,
        "device_type": session.device_type or parsed_ua["device_type"],
        "device_os": session.device_os or parsed_ua["os"],
        "device_browser": session.device_browser or parsed_ua["browser"],
        "device_fingerprint": session.device_fingerprint,
        "user_agent": session.user_agent,
        "created_at": session.created_at.isoformat() if session.created_at else None,
        "last_activity_at": session.last_activity_at.isoformat() if session.last_activity_at else None,
        "idle_expires_at": session.idle_expires_at.isoformat() if session.idle_expires_at else None,
        "absolute_expires_at": session.absolute_expires_at.isoformat() if session.absolute_expires_at else None,
        "revoked_at": session.revoked_at.isoformat() if session.revoked_at else None,
        "is_online": is_online,
        "is_active": _session_is_active(session, now),
        "is_current": session.id == current_session_id,
        "can_revoke": can_revoke,
        "risk_flags": risk_flags,
        "auth_method": getattr(session, "auth_method", "password"),
        "browser_geo_lat": float(session.browser_geo_lat) if getattr(session, "browser_geo_lat", None) is not None else None,
        "browser_geo_lng": float(session.browser_geo_lng) if getattr(session, "browser_geo_lng", None) is not None else None,
        "browser_geo_accuracy_m": float(session.browser_geo_accuracy_m) if getattr(session, "browser_geo_accuracy_m", None) is not None else None,
        "gps_address": getattr(session, "gps_address", None),
        "gps_ip_distance_km": float(session.gps_ip_distance_km) if getattr(session, "gps_ip_distance_km", None) is not None else None,
        "revocation_reason": getattr(session, "revocation_reason", None),
        "otp_verified_at": session.otp_verified_at.isoformat() if getattr(session, "otp_verified_at", None) else None,
    }


@router.get("/overview")
def security_overview(
    auth: AuthContext = Depends(current_auth),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Read-only Security & Access overview KPIs, active networks, locations, and device breakdown."""
    require_role(auth.user, Role.DEV, Role.ADMIN)
    now = datetime.now(timezone.utc)
    five_mins_ago = now - timedelta(minutes=5)
    since_24h = now - timedelta(hours=24)

    stmt = (
        select(AuthSession, User)
        .join(User, AuthSession.user_id == User.id)
        .where(
            AuthSession.revoked_at.is_(None),
            AuthSession.idle_expires_at > now,
            AuthSession.absolute_expires_at > now,
        )
        .order_by(AuthSession.last_activity_at.desc())
    )
    if auth.user.role != Role.DEV.value:
        stmt = stmt.where(User.role != Role.DEV.value)

    active_rows = db.execute(stmt).all()

    online_user_ids: set[str] = set()
    unique_ips: set[str] = set()
    unique_networks: set[str] = set()
    unique_cities: set[str] = set()
    user_networks: dict[str, set[str]] = defaultdict(set)

    networks_map: dict[str, dict[str, Any]] = {}
    locations_map: dict[tuple[str, str, str], dict[str, Any]] = {}
    devices_map: dict[tuple[str, str, str], int] = defaultdict(int)

    for s, u in active_rows:
        eff_ip = (s.last_ip or s.ip_address or "unknown").strip()
        net_prefix = s.network_prefix or compute_network_prefix(eff_ip)
        user_networks[u.id].add(net_prefix)

    anomaly_sessions = 0
    for s, u in active_rows:
        eff_ip = (s.last_ip or s.ip_address or "unknown").strip()
        net_prefix = s.network_prefix or compute_network_prefix(eff_ip)
        last_act = _utc_aware(s.last_activity_at)
        if last_act and last_act >= five_mins_ago:
            online_user_ids.add(u.id)
        if eff_ip and eff_ip != "unknown":
            unique_ips.add(eff_ip)
        if net_prefix and net_prefix != "unknown":
            unique_networks.add(net_prefix)

        city = s.geo_city or "Unknown"
        region = s.geo_region or ""
        country = s.geo_country or "Unknown"
        if s.geo_city:
            unique_cities.add(f"{city}, {country}")

        parsed = parse_user_agent(s.user_agent)
        if (s.ip_drift_count or 0) > 0 or len(user_networks.get(u.id, set())) > 1 or parsed["device_type"] == "bot":
            anomaly_sessions += 1

        net_entry = networks_map.setdefault(
            net_prefix,
            {
                "network_prefix": net_prefix,
                "ips": set(),
                "isp": s.geo_isp or "Unknown ISP",
                "city": s.geo_city or "Unknown",
                "country": s.geo_country or "Unknown",
                "session_count": 0,
                "users": set(),
            },
        )
        if eff_ip != "unknown":
            net_entry["ips"].add(eff_ip)
        net_entry["session_count"] += 1
        net_entry["users"].add(u.email)

        loc_key = (city, region, country)
        loc_entry = locations_map.setdefault(
            loc_key,
            {
                "city": city,
                "region": region or None,
                "country": country,
                "country_code": s.geo_country_code,
                "session_count": 0,
                "users": set(),
            },
        )
        loc_entry["session_count"] += 1
        loc_entry["users"].add(u.email)

        dev_key = (
            s.device_type or parsed["device_type"],
            s.device_os or parsed["os"],
            s.device_browser or parsed["browser"],
        )
        devices_map[dev_key] += 1

    failed_audit_24h = int(
        db.scalar(
            select(func.count(AuditEvent.id)).where(
                AuditEvent.action.in_({"login_failed", "unauthorized_google_login_blocked"}),
                AuditEvent.created_at >= since_24h,
            )
        )
        or 0
    )
    failed_threat_24h = int(
        db.scalar(
            select(func.count(SecurityThreatEvent.id)).where(
                SecurityThreatEvent.category.in_({"unauthorized_oauth", "otp_bruteforce"}),
                SecurityThreatEvent.last_seen_at >= since_24h,
            )
        )
        or 0
    )
    failed_logins_24h = failed_audit_24h + failed_threat_24h
    total_audit_events_24h = int(
        db.scalar(
            select(func.count(AuditEvent.id)).where(AuditEvent.created_at >= since_24h)
        )
        or 0
    )
    sse_streams = realtime_hub.get_active_subscribers_snapshot()

    networks_list = [
        {
            "network_prefix": v["network_prefix"],
            "ips": sorted(v["ips"]),
            "isp": v["isp"],
            "city": v["city"],
            "country": v["country"],
            "session_count": v["session_count"],
            "users": sorted(v["users"]),
        }
        for v in sorted(networks_map.values(), key=lambda x: x["session_count"], reverse=True)
    ]
    locations_list = [
        {
            "city": v["city"],
            "region": v["region"],
            "country": v["country"],
            "country_code": v["country_code"],
            "session_count": v["session_count"],
            "users": sorted(v["users"]),
        }
        for v in sorted(locations_map.values(), key=lambda x: x["session_count"], reverse=True)
    ]
    devices_list = [
        {"device_type": k[0], "os": k[1], "browser": k[2], "count": count}
        for k, count in sorted(devices_map.items(), key=lambda kv: kv[1], reverse=True)
    ]

    return {
        "kpis": {
            "active_sessions": len(active_rows),
            "online_users_5m": len(online_user_ids),
            "unique_active_ips": len(unique_ips),
            "unique_active_networks": len(unique_networks),
            "unique_active_cities": len(unique_cities),
            "live_sse_streams": len(sse_streams),
            "failed_logins_24h": failed_logins_24h,
            "total_audit_events_24h": total_audit_events_24h,
            "anomaly_sessions": anomaly_sessions,
        },
        "networks": networks_list,
        "locations": locations_list,
        "devices": devices_list,
    }


@router.get("/sessions")
def security_sessions_list(
    status: Literal["active", "revoked", "all"] = Query(default="active"),
    user_id: str | None = Query(default=None, max_length=80),
    search: str | None = Query(default=None, max_length=120),
    limit: int = Query(default=100, ge=1, le=250),
    auth: AuthContext = Depends(current_auth),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """List active or historical user sessions with IP, network prefix, GeoIP, and device fingerprint."""
    require_role(auth.user, Role.DEV, Role.ADMIN)
    now = datetime.now(timezone.utc)

    stmt = (
        select(AuthSession, User)
        .join(User, AuthSession.user_id == User.id)
        .order_by(AuthSession.last_activity_at.desc())
    )
    if auth.user.role != Role.DEV.value:
        stmt = stmt.where(User.role != Role.DEV.value)
    if user_id:
        stmt = stmt.where(AuthSession.user_id == user_id)

    if status == "active":
        stmt = stmt.where(
            AuthSession.revoked_at.is_(None),
            AuthSession.idle_expires_at > now,
            AuthSession.absolute_expires_at > now,
        )
    elif status == "revoked":
        stmt = stmt.where(
            or_(
                AuthSession.revoked_at.is_not(None),
                AuthSession.idle_expires_at <= now,
                AuthSession.absolute_expires_at <= now,
            )
        )

    if search and search.strip():
        pat = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                User.email.ilike(pat),
                User.name.ilike(pat),
                AuthSession.ip_address.ilike(pat),
                AuthSession.last_ip.ilike(pat),
                AuthSession.geo_city.ilike(pat),
                AuthSession.geo_country.ilike(pat),
                AuthSession.geo_isp.ilike(pat),
                AuthSession.gps_address.ilike(pat),
                AuthSession.device_os.ilike(pat),
                AuthSession.device_browser.ilike(pat),
            )
        )

    rows = db.execute(stmt.limit(limit)).all()

    user_active_networks: dict[str, set[str]] = defaultdict(set)
    for s, u in rows:
        if _session_is_active(s, now):
            eff_ip = s.last_ip or s.ip_address or "unknown"
            user_active_networks[u.id].add(s.network_prefix or compute_network_prefix(eff_ip))

    return {
        "sessions": [
            _serialize_security_session(
                s,
                u,
                now=now,
                current_session_id=auth.session.id,
                actor_role=auth.user.role,
                user_active_networks=user_active_networks,
            )
            for s, u in rows
        ]
    }


@router.post("/sessions/{session_id}/revoke")
def security_revoke_single_session(
    session_id: str,
    request: Request,
    auth: AuthContext = Depends(current_auth),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Immediately revoke a single session and disconnect its live SSE stream."""
    require_role(auth.user, Role.DEV, Role.ADMIN)
    target_session = db.get(AuthSession, session_id)
    if not target_session:
        raise AppError("Session not found.", 404)
    target_user = db.get(User, target_session.user_id)
    if auth.user.role != Role.DEV.value and target_user and target_user.role == Role.DEV.value:
        raise AppError("You do not have permission to revoke a developer's session.", 403)

    record_audit_event(
        db,
        auth.user.id,
        "security.revoke_session",
        "auth_session",
        target_session.id,
        {
            "target_user_id": target_session.user_id,
            "target_email": target_user.email if target_user else None,
            "target_ip": target_session.last_ip or target_session.ip_address,
        },
        request=request,
        session_id=auth.session.id,
        geo_city=auth.session.geo_city,
        geo_country=auth.session.geo_country,
    )
    revoke_session(db, target_session, auth.user.id)
    return {"revoked": True, "session_id": session_id}


@router.post("/sessions/revoke-all-others")
def security_revoke_all_other_sessions(
    request: Request,
    auth: AuthContext = Depends(current_auth),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Emergency button: revoke every active session except the caller's current session."""
    require_role(auth.user, Role.DEV, Role.ADMIN)
    count = revoke_all_other_sessions(db, auth.user, auth.session.id)
    record_audit_event(
        db,
        auth.user.id,
        "security.revoke_all_other_sessions_request",
        "auth_session",
        auth.session.id,
        {"revoked_sessions": count},
        request=request,
        session_id=auth.session.id,
        geo_city=auth.session.geo_city,
        geo_country=auth.session.geo_country,
    )
    db.commit()
    return {"revoked_sessions": count}


@router.get("/audit-events")
def security_audit_events(
    category: Literal["all", "auth", "mutations", "admin"] = Query(default="all"),
    action: str | None = Query(default=None, max_length=120),
    user_id: str | None = Query(default=None, max_length=80),
    ip: str | None = Query(default=None, max_length=64),
    search: str | None = Query(default=None, max_length=120),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    auth: AuthContext = Depends(current_auth),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Paginated forensic audit trail showing actor, IP, city, entity, and before/after diffs."""
    require_role(auth.user, Role.DEV, Role.ADMIN)

    stmt = (
        select(AuditEvent, User)
        .outerjoin(User, AuditEvent.actor_id == User.id)
        .order_by(AuditEvent.created_at.desc())
    )
    count_stmt = select(func.count(AuditEvent.id)).outerjoin(User, AuditEvent.actor_id == User.id)

    predicates: list[Any] = []
    if category == "auth":
        predicates.append(AuditEvent.action.in_(_AUTH_ACTIONS))
    elif category == "admin":
        predicates.append(AuditEvent.action.in_(_ADMIN_SECURITY_ACTIONS))
    elif category == "mutations":
        predicates.append(~AuditEvent.action.in_(_AUTH_ACTIONS | _ADMIN_SECURITY_ACTIONS))

    if action and action.strip():
        predicates.append(AuditEvent.action == action.strip())
    if user_id and user_id.strip():
        predicates.append(AuditEvent.actor_id == user_id.strip())
    if ip and ip.strip():
        predicates.append(AuditEvent.ip_address.ilike(f"%{ip.strip()}%"))
    if search and search.strip():
        pat = f"%{search.strip()}%"
        predicates.append(
            or_(
                AuditEvent.action.ilike(pat),
                AuditEvent.entity_type.ilike(pat),
                AuditEvent.ip_address.ilike(pat),
                AuditEvent.geo_city.ilike(pat),
                User.email.ilike(pat),
                User.name.ilike(pat),
            )
        )

    for pred in predicates:
        stmt = stmt.where(pred)
        count_stmt = count_stmt.where(pred)

    total = int(db.scalar(count_stmt) or 0)
    rows = db.execute(stmt.offset(offset).limit(limit)).all()

    events = [
        {
            "id": ev.id,
            "created_at": ev.created_at.isoformat() if ev.created_at else None,
            "actor_id": ev.actor_id,
            "actor_name": (u.name or u.email) if u else None,
            "actor_email": u.email if u else None,
            "actor_role": u.role if u else None,
            "action": ev.action,
            "entity_type": ev.entity_type,
            "entity_id": ev.entity_id,
            "session_id": ev.session_id,
            "ip_address": ev.ip_address,
            "geo_city": ev.geo_city,
            "geo_country": ev.geo_country,
            "user_agent": ev.user_agent,
            "details": ev.details or {},
        }
        for ev, u in rows
    ]
    return {"events": events, "total": total, "limit": limit, "offset": offset}


@router.get("/runtime")
def security_runtime_telemetry(
    auth: AuthContext = Depends(current_auth),
    db: Session = Depends(get_db),
    settings: Settings = Depends(settings_dep),
) -> dict[str, Any]:
    """Read-only container, SSE, Postgres, process, TCP socket, and security posture telemetry."""
    require_role(auth.user, Role.DEV, Role.ADMIN)
    return get_container_runtime_telemetry(db, settings=settings)


def _list_available_alert_recipients(db: Session) -> list[dict[str, Any]]:
    role_rank = {Role.DEV.value: 0, Role.ADMIN.value: 1, Role.STAFF.value: 2}
    users = db.scalars(
        select(User).where(User.status == AccountStatus.ACTIVE.value)
    ).all()
    ordered = sorted(
        users,
        key=lambda u: (
            role_rank.get(u.role, 9),
            (u.name or u.email or "").lower(),
        ),
    )
    return [
        {
            "id": u.id,
            "name": u.name or u.email,
            "email": u.email,
            "role": u.role,
            "delivery_email": u.alert_email or u.otp_email or u.email,
        }
        for u in ordered
    ]


@router.get("/policies")
def security_policies_get(
    auth: AuthContext = Depends(current_auth),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_role(auth.user, Role.DEV, Role.ADMIN)
    return {
        "policy": serialize_security_policy(get_security_policy(db)),
        "available_recipients": _list_available_alert_recipients(db),
    }


@router.patch("/policies")
def security_policies_update(
    payload: SecurityPolicyUpdateRequest,
    auth: AuthContext = Depends(current_auth),
    db: Session = Depends(get_db),
    settings: Settings = Depends(settings_dep),
) -> dict[str, Any]:
    require_role(auth.user, Role.DEV, Role.ADMIN)
    updated = update_security_policy(
        db,
        auth.user,
        payload.model_dump(exclude_none=True),
        settings=settings,
    )
    return {
        "policy": serialize_security_policy(updated),
        "available_recipients": _list_available_alert_recipients(db),
    }


@router.get("/bans")
def security_bans_list(
    active_only: bool = Query(default=True),
    limit: int = Query(default=200, ge=1, le=500),
    auth: AuthContext = Depends(current_auth),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_role(auth.user, Role.DEV, Role.ADMIN)
    stmt = select(SecurityBan).order_by(SecurityBan.banned_at.desc())
    if active_only:
        stmt = stmt.where(SecurityBan.is_active.is_(True))
    rows = db.scalars(stmt.limit(limit)).all()
    return {
        "bans": [
            {
                "id": b.id,
                "ban_type": b.ban_type,
                "ban_value": b.ban_value,
                "is_active": b.is_active,
                "source": b.source,
                "reason": b.reason,
                "hit_count": int(b.hit_count or 1),
                "last_hit_at": b.last_hit_at.isoformat() if b.last_hit_at else None,
                "banned_at": b.banned_at.isoformat() if b.banned_at else None,
                "lifted_at": b.lifted_at.isoformat() if b.lifted_at else None,
                "lift_reason": b.lift_reason,
                "evidence_json": b.evidence_json or {},
            }
            for b in rows
        ]
    }


@router.post("/bans")
def security_ban_create(
    payload: CreateSecurityBanRequest,
    auth: AuthContext = Depends(current_auth),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_role(auth.user, Role.DEV, Role.ADMIN)
    row = create_ban(
        db,
        ban_type=payload.ban_type,
        ban_value=payload.ban_value,
        reason=payload.reason,
        source="manual",
        actor=auth.user,
    )
    assert row is not None
    return {
        "ban": {
            "id": row.id,
            "ban_type": row.ban_type,
            "ban_value": row.ban_value,
            "is_active": row.is_active,
            "source": row.source,
            "reason": row.reason,
            "banned_at": row.banned_at.isoformat() if row.banned_at else None,
        }
    }


@router.post("/bans/{ban_id}/revoke")
def security_ban_revoke(
    ban_id: str,
    payload: RevokeSecurityBanRequest,
    auth: AuthContext = Depends(current_auth),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_role(auth.user, Role.DEV, Role.ADMIN)
    row = revoke_ban(db, ban_id, actor=auth.user, lift_reason=payload.lift_reason)
    return {
        "revoked": True,
        "ban_id": row.id,
        "is_active": row.is_active,
        "lifted_at": row.lifted_at.isoformat() if row.lifted_at else None,
    }


@router.post("/bans/unblock-email")
def security_ban_unblock_email(
    payload: UnblockEmailRequest,
    auth: AuthContext = Depends(current_auth),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_role(auth.user, Role.DEV, Role.ADMIN)
    lifted = unblock_email_and_related(
        db,
        payload.email,
        actor=auth.user,
        lift_reason=payload.lift_reason,
    )
    return {
        "unblocked_count": len(lifted),
        "lifted": [
            {"id": item.id, "ban_type": item.ban_type, "ban_value": item.ban_value}
            for item in lifted
        ],
    }


@router.get("/threats")
def security_threats_list(
    category: str | None = Query(default=None, max_length=32),
    severity: str | None = Query(default=None, max_length=16),
    hours: int = Query(default=72, ge=1, le=8760),
    search: str | None = Query(default=None, max_length=120),
    limit: int = Query(default=150, ge=1, le=500),
    auth: AuthContext = Depends(current_auth),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_role(auth.user, Role.DEV, Role.ADMIN)
    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
    stmt = (
        select(SecurityThreatEvent)
        .where(SecurityThreatEvent.last_seen_at >= cutoff)
        .order_by(SecurityThreatEvent.last_seen_at.desc())
    )
    if category and category != "all":
        stmt = stmt.where(SecurityThreatEvent.category == category)
    if severity and severity != "all":
        stmt = stmt.where(SecurityThreatEvent.severity == severity)
    if search and search.strip():
        pat = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                SecurityThreatEvent.ip_address.ilike(pat),
                SecurityThreatEvent.path.ilike(pat),
                SecurityThreatEvent.rule_id.ilike(pat),
                SecurityThreatEvent.attempted_email.ilike(pat),
                SecurityThreatEvent.geo_city.ilike(pat),
                SecurityThreatEvent.gps_address.ilike(pat),
            )
        )
    rows = db.scalars(stmt.limit(limit)).all()
    by_category: dict[str, int] = defaultdict(int)
    for r in rows:
        by_category[r.category] += int(r.hit_count or 1)
    return {
        "threats": [
            {
                "id": t.id,
                "category": t.category,
                "severity": t.severity,
                "owasp_code": t.owasp_code,
                "rule_id": t.rule_id,
                "ip_address": t.ip_address,
                "method": t.method,
                "path": t.path,
                "attempted_email": t.attempted_email,
                "geo_city": t.geo_city,
                "geo_country": t.geo_country,
                "geo_country_code": t.geo_country_code,
                "geo_isp": t.geo_isp,
                "latitude": float(t.latitude) if t.latitude is not None else None,
                "longitude": float(t.longitude) if t.longitude is not None else None,
                "browser_geo_lat": float(t.browser_geo_lat) if t.browser_geo_lat is not None else None,
                "browser_geo_lng": float(t.browser_geo_lng) if t.browser_geo_lng is not None else None,
                "gps_address": getattr(t, "gps_address", None),
                "gps_ip_distance_km": float(t.gps_ip_distance_km) if t.gps_ip_distance_km is not None else None,
                "device_type": t.device_type,
                "device_os": t.device_os,
                "device_browser": t.device_browser,
                "action_taken": t.action_taken,
                "hit_count": int(t.hit_count or 1),
                "first_seen_at": t.first_seen_at.isoformat() if t.first_seen_at else None,
                "last_seen_at": t.last_seen_at.isoformat() if t.last_seen_at else None,
                "evidence_json": t.evidence_json or {},
            }
            for t in rows
        ],
        "summary_by_category": dict(by_category),
    }


@router.get("/map")
def security_map_feed(
    hours: int = Query(default=72, ge=1, le=720),
    auth: AuthContext = Depends(current_auth),
    db: Session = Depends(get_db),
    settings: Settings = Depends(settings_dep),
) -> dict[str, Any]:
    """Unified GeoJSON-ready map feed: GPS-verified sessions, threats, and geofence overlay."""
    require_role(auth.user, Role.DEV, Role.ADMIN)
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=hours)
    policy = get_security_policy(db)

    sess_stmt = (
        select(AuthSession, User)
        .join(User, AuthSession.user_id == User.id)
        .where(
            AuthSession.created_at >= cutoff,
            AuthSession.browser_geo_lat.is_not(None),
            AuthSession.browser_geo_lng.is_not(None),
        )
        .order_by(AuthSession.last_activity_at.desc())
        .limit(200)
    )
    if auth.user.role != Role.DEV.value:
        sess_stmt = sess_stmt.where(User.role != Role.DEV.value)

    markers: list[dict[str, Any]] = []

    for s, u in db.execute(sess_stmt).all():
        lat = float(s.browser_geo_lat)
        lng = float(s.browser_geo_lng)
        gps_addr = getattr(s, "gps_address", None)
        if not gps_addr:
            cached_addr = lookup_cached_gps_address(db, lat, lng)
            if cached_addr and cached_addr.get("formatted_address"):
                gps_addr = str(cached_addr["formatted_address"])[:320]

        active = _session_is_active(s, now)
        markers.append(
            {
                "id": f"sess:{s.id}",
                "kind": "active_session" if active else "recent_login",
                "lat": lat,
                "lng": lng,
                "accuracy_m": float(s.browser_geo_accuracy_m) if getattr(s, "browser_geo_accuracy_m", None) is not None else None,
                "coord_source": "browser_gps",
                "gps_address": gps_addr,
                "title": u.name or u.email,
                "subtitle": u.email,
                "role": u.role,
                "ip_address": s.last_ip or s.ip_address,
                "city": s.geo_city,
                "country": s.geo_country,
                "isp": s.geo_isp,
                "auth_method": getattr(s, "auth_method", "password"),
                "gps_ip_distance_km": float(s.gps_ip_distance_km) if getattr(s, "gps_ip_distance_km", None) is not None else None,
                "timestamp": s.last_activity_at.isoformat() if s.last_activity_at else None,
                "revoked": s.revoked_at is not None,
                "revocation_reason": getattr(s, "revocation_reason", None),
            }
        )

    threat_rows = db.scalars(
        select(SecurityThreatEvent)
        .where(SecurityThreatEvent.last_seen_at >= cutoff)
        .order_by(SecurityThreatEvent.last_seen_at.desc())
        .limit(300)
    ).all()
    for t in threat_rows:
        lat = (
            float(t.browser_geo_lat)
            if t.browser_geo_lat is not None
            else (float(t.latitude) if t.latitude is not None else None)
        )
        lng = (
            float(t.browser_geo_lng)
            if t.browser_geo_lng is not None
            else (float(t.longitude) if t.longitude is not None else None)
        )
        mmdb_t = None
        if (lat is None or lng is None) and t.ip_address:
            mmdb_t = _lookup_mmdb_geo(t.ip_address)
            if mmdb_t and mmdb_t.get("latitude") is not None and mmdb_t.get("longitude") is not None:
                lat = float(mmdb_t["latitude"])
                lng = float(mmdb_t["longitude"])
        if lat is None or lng is None:
            continue
        markers.append(
            {
                "id": f"threat:{t.id}",
                "kind": "blocked_threat",
                "category": t.category,
                "severity": t.severity,
                "owasp_code": t.owasp_code,
                "lat": lat,
                "lng": lng,
                "accuracy_m": None,
                "coord_source": "browser_gps" if t.browser_geo_lat is not None else "ip_geo",
                "gps_address": getattr(t, "gps_address", None),
                "title": t.rule_id,
                "subtitle": t.attempted_email or t.path or t.ip_address,
                "ip_address": t.ip_address,
                "city": t.geo_city or (mmdb_t.get("city") if mmdb_t else None),
                "country": t.geo_country or (mmdb_t.get("country") if mmdb_t else None),
                "isp": t.geo_isp,
                "hit_count": int(t.hit_count or 1),
                "action_taken": t.action_taken,
                "timestamp": t.last_seen_at.isoformat() if t.last_seen_at else None,
            }
        )

    geofence = None
    if policy.geofence_enabled and policy.geofence_center_lat is not None and policy.geofence_center_lng is not None and policy.geofence_radius_km is not None:
        geofence = {
            "label": policy.geofence_label or "Permitted Geofence",
            "lat": policy.geofence_center_lat,
            "lng": policy.geofence_center_lng,
            "radius_km": policy.geofence_radius_km,
            "action": policy.geofence_action,
        }

    return {
        "markers": markers,
        "geofence": geofence,
        "google_maps_browser_key": settings.google_maps_browser_key or None,
        "geocoding_provider": (
            "geoapify"
            if settings.geoapify_api_key
            else ("google" if settings.google_maps_geocoding_api_key else "nominatim")
        ),
        "counts": {
            "active_sessions": sum(1 for m in markers if m["kind"] == "active_session"),
            "recent_logins": sum(1 for m in markers if m["kind"] == "recent_login"),
            "blocked_threats": sum(1 for m in markers if m["kind"] == "blocked_threat"),
        },
    }


@router.get("/map/search")
def security_map_search(
    q: str = Query(..., min_length=2, max_length=160),
    limit: int = Query(default=6, ge=1, le=10),
    auth: AuthContext = Depends(current_auth),
    settings: Settings = Depends(settings_dep),
) -> dict[str, Any]:
    """Search streets, Tamans, cities, or places for the SOC map search bar."""
    require_role(auth.user, Role.DEV, Role.ADMIN)
    return search_map_places(settings, q, limit=limit)
