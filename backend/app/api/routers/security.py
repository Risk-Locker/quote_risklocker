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
from app.auth.rbac import require_role
from app.core.audit import record_audit_event
from app.core.client_address import compute_network_prefix
from app.core.config import Settings
from app.core.errors import AppError
from app.db.session import get_db
from app.models.enums import Role
from app.models.tables import AuditEvent, AuthSession, User
from app.services.auth_service import revoke_all_other_sessions, revoke_session
from app.services.realtime_hub import realtime_hub
from app.services.security_telemetry_service import get_container_runtime_telemetry, parse_user_agent

router = APIRouter(prefix="/security", tags=["security"], route_class=DecimalNumberAPIRoute)

_AUTH_ACTIONS = frozenset(
    {
        "login",
        "login_failed",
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
        and (actor_role == Role.SUPER_ADMIN.value or user.role != Role.SUPER_ADMIN.value)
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
    }


@router.get("/overview")
def security_overview(
    auth: AuthContext = Depends(current_auth),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Read-only Security & Access overview KPIs, active networks, locations, and device breakdown."""
    require_role(auth.user, Role.SUPER_ADMIN, Role.ADMIN)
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
    if auth.user.role != Role.SUPER_ADMIN.value:
        stmt = stmt.where(User.role != Role.SUPER_ADMIN.value)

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

    failed_logins_24h = int(
        db.scalar(
            select(func.count(AuditEvent.id)).where(
                AuditEvent.action == "login_failed",
                AuditEvent.created_at >= since_24h,
            )
        )
        or 0
    )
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
    require_role(auth.user, Role.SUPER_ADMIN, Role.ADMIN)
    now = datetime.now(timezone.utc)

    stmt = (
        select(AuthSession, User)
        .join(User, AuthSession.user_id == User.id)
        .order_by(AuthSession.last_activity_at.desc())
    )
    if auth.user.role != Role.SUPER_ADMIN.value:
        stmt = stmt.where(User.role != Role.SUPER_ADMIN.value)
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
    require_role(auth.user, Role.SUPER_ADMIN, Role.ADMIN)
    target_session = db.get(AuthSession, session_id)
    if not target_session:
        raise AppError("Session not found.", 404)
    target_user = db.get(User, target_session.user_id)
    if auth.user.role != Role.SUPER_ADMIN.value and target_user and target_user.role == Role.SUPER_ADMIN.value:
        raise AppError("You do not have permission to revoke the super administrator's session.", 403)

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
    require_role(auth.user, Role.SUPER_ADMIN, Role.ADMIN)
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
    require_role(auth.user, Role.SUPER_ADMIN, Role.ADMIN)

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
    require_role(auth.user, Role.SUPER_ADMIN, Role.ADMIN)
    return get_container_runtime_telemetry(db, settings=settings)
