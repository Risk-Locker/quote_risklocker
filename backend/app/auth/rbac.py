"""Role and per-portal access checks for API operations."""

from __future__ import annotations

from typing import Any

from fastapi import status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models.enums import Role
from app.models.tables import User, UserPortalRole

DEV_ROLES = {Role.DEV.value}
ADMIN_ROLES = {Role.DEV.value, Role.ADMIN.value}
PRIVILEGED_ROLES = {Role.DEV.value, Role.ADMIN.value}
BUSINESS_ROLES = {Role.DEV.value, Role.ADMIN.value, Role.STAFF.value}

PORTAL_KEYS = ("motor", "non_motor")
PORTAL_ROLES = ("none", "staff", "admin")
ACTIVE_PORTAL_ROLES = frozenset({"staff", "admin"})


def _default_portal_role_for_global_role(global_role: str | None) -> str:
    norm = (global_role or Role.STAFF.value).strip().lower()
    if norm in ADMIN_ROLES:
        return "admin"
    return "staff"


def resolve_user_portal_roles(user: Any) -> dict[str, str]:
    """Resolve effective per-portal access ('none' | 'staff' | 'admin') for motor and non_motor."""
    global_role = str(getattr(user, "role", Role.STAFF.value) or Role.STAFF.value).strip().lower()
    default_role = _default_portal_role_for_global_role(global_role)

    # Support explicit dict override on lightweight test doubles
    explicit_dict = getattr(user, "portal_roles", None)
    if isinstance(explicit_dict, dict):
        out: dict[str, str] = {}
        for key in PORTAL_KEYS:
            val = str(explicit_dict.get(key, default_role)).strip().lower()
            out[key] = val if val in PORTAL_ROLES else default_role
        return out

    entries = getattr(user, "portal_role_entries", None)
    if entries:
        mapped = {
            str(entry.portal_key).strip().lower(): str(entry.portal_role).strip().lower()
            for entry in entries
            if getattr(entry, "portal_key", None) in PORTAL_KEYS
        }
        return {
            key: (mapped[key] if mapped.get(key) in PORTAL_ROLES else ("admin" if global_role == Role.DEV.value else "none"))
            for key in PORTAL_KEYS
        }

    # Fallback for users/test fixtures without explicit portal_role_entries rows
    return {key: default_role for key in PORTAL_KEYS}


def resolve_accessible_portals(user: Any) -> list[str]:
    roles = resolve_user_portal_roles(user)
    return [key for key in PORTAL_KEYS if roles.get(key) in ACTIVE_PORTAL_ROLES]


def resolve_observer_portals(user: Any) -> frozenset[str]:
    """Return portal scopes this user may observe via Admin Live Staff Follow."""
    global_role = str(getattr(user, "role", "") or "").strip().lower()
    if global_role == Role.DEV.value:
        return frozenset({"motor", "non_motor", "platform"})
    portal_roles = resolve_user_portal_roles(user)
    portals = {key for key in PORTAL_KEYS if portal_roles.get(key) == "admin"}
    return frozenset(portals)


def has_portal_access(user: Any, portal_key: str) -> bool:
    if portal_key not in PORTAL_KEYS:
        return False
    return resolve_user_portal_roles(user).get(portal_key) in ACTIVE_PORTAL_ROLES


def has_portal_admin(user: Any, portal_key: str) -> bool:
    if portal_key not in PORTAL_KEYS:
        return False
    if str(getattr(user, "role", "") or "").strip().lower() == Role.DEV.value:
        return has_portal_access(user, portal_key)
    return resolve_user_portal_roles(user).get(portal_key) == "admin"


def require_portal_access(user: Any, portal_key: str) -> None:
    if not has_portal_access(user, portal_key):
        raise AppError("You do not have permission to access this portal.", status.HTTP_403_FORBIDDEN)


def require_portal_role(user: Any, portal_key: str, *allowed: str) -> None:
    effective = resolve_user_portal_roles(user).get(portal_key, "none")
    if effective not in set(allowed):
        raise AppError("You do not have permission to do this in this portal.", status.HTTP_403_FORBIDDEN)


def resolve_default_landing_route(user: Any, requested_redirect: str | None = None) -> str:
    accessible = resolve_accessible_portals(user)
    req = (requested_redirect or "").strip()
    if req.startswith("/non-motor") and "non_motor" in accessible:
        return req
    if req and not req.startswith("/non-motor") and req != "/hub":
        if req.startswith("/settings") or "motor" in accessible:
            return req
    if len(accessible) == 1:
        return "/non-motor" if accessible[0] == "non_motor" else "/upload/marketing-comparison"
    return "/hub"


def normalize_portal_roles_payload(
    raw_portal_roles: dict[str, str] | None,
    *,
    global_role: str,
    existing: dict[str, str] | None = None,
) -> dict[str, str]:
    default_role = _default_portal_role_for_global_role(global_role)
    base = dict(existing or {key: default_role for key in PORTAL_KEYS})
    if not raw_portal_roles:
        return base
    for key, raw_val in raw_portal_roles.items():
        clean_key = str(key).strip().lower()
        if clean_key not in PORTAL_KEYS:
            raise AppError(f"Unsupported portal key: {key}", status.HTTP_400_BAD_REQUEST)
        clean_val = str(raw_val).strip().lower()
        if clean_val not in PORTAL_ROLES:
            raise AppError(f"Invalid portal role for {clean_key}: {raw_val}", status.HTTP_400_BAD_REQUEST)
        base[clean_key] = clean_val
    return base


def sync_user_portal_roles(
    db: Session,
    target: User,
    desired: dict[str, str],
    *,
    actor_id: str | None = None,
) -> dict[str, str]:
    existing_by_key = {entry.portal_key: entry for entry in (target.portal_role_entries or [])}
    for key in PORTAL_KEYS:
        val = desired.get(key, "none")
        entry = existing_by_key.get(key)
        if entry is None:
            entry = UserPortalRole(
                user_id=target.id,
                portal_key=key,
                portal_role=val,
                granted_by=actor_id,
            )
            db.add(entry)
            target.portal_role_entries.append(entry)
        else:
            entry.portal_role = val
            entry.granted_by = actor_id
    return {key: desired.get(key, "none") for key in PORTAL_KEYS}


def require_role(user: User, *roles: Role) -> None:
    if user.role not in {role.value for role in roles}:
        raise AppError("You do not have permission to do this.", status.HTTP_403_FORBIDDEN)


def can_view_owner(user: User, owner_id: str) -> bool:
    return user.role in BUSINESS_ROLES


def can_view_owner_record(db: Session, actor: User, owner_id: str) -> bool:
    return actor.role in BUSINESS_ROLES


def can_manage_target(actor: User, target_role: str) -> bool:
    if actor.role == Role.DEV.value:
        return True
    if actor.role == Role.ADMIN.value:
        return target_role != Role.DEV.value
    return False


def list_portal_staff_directory(db: Session, portal_key: str) -> list[dict[str, Any]]:
    """List active staff/admin users granted access to a specific portal."""
    if portal_key not in PORTAL_KEYS:
        return []
    users = list(db.scalars(select(User).where(User.status == "active")).all())
    items: list[dict[str, Any]] = []
    for u in users:
        role = resolve_user_portal_roles(u).get(portal_key, "none")
        if role in ACTIVE_PORTAL_ROLES:
            items.append({
                "id": str(u.id),
                "name": (u.name or u.email or "").strip(),
                "email": u.email,
                "portal_role": role,
            })
    items.sort(key=lambda x: (x["name"].lower(), x["email"].lower()))
    return items


def resolve_portal_user_name(db: Session, user_id: str) -> str | None:
    """Resolve an active user's display name for portal assignment."""
    u = db.get(User, user_id)
    if u is None or u.status != "active":
        return None
    return (u.name or u.email or "").strip() or None
