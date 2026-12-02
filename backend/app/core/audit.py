"""Audit event recording and forensic diff helpers."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any
import uuid

from app.core.client_address import resolve_request_client_ip
from app.core.config import get_settings
from app.models.tables import AuditEvent

if TYPE_CHECKING:
    from fastapi import Request
    from sqlalchemy.orm import Session


_DEFAULT_REDACT_KEYS = frozenset(
    {"password", "password_hash", "current_password", "new_password", "secret", "token", "api_key", "key"}
)


def _json_safe(value: Any) -> Any:
    """Recursively coerce Decimal, date/datetime, set/tuple, and non-primitives for JSON columns."""
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_json_safe(v) for v in value]
    return str(value)


def build_field_diff(
    before: dict[str, Any],
    after: dict[str, Any],
    *,
    redact_keys: frozenset[str] = _DEFAULT_REDACT_KEYS,
) -> dict[str, dict[str, Any]]:
    """Compute a compact {field: {'from': old, 'to': new}} diff for changed fields."""
    diff: dict[str, dict[str, Any]] = {}
    all_keys = list(dict.fromkeys([*before.keys(), *after.keys()]))
    for key in all_keys:
        if key.lower() in redact_keys:
            if before.get(key) != after.get(key):
                diff[key] = {"from": "[redacted]", "to": "[redacted]"}
            continue
        old_val = before.get(key)
        new_val = after.get(key)
        if old_val != new_val:
            diff[key] = {
                "from": str(old_val) if old_val is not None else None,
                "to": str(new_val) if new_val is not None else None,
            }
    return diff


def _coerce_uuid_or_none(value: Any) -> str | None:
    """Return canonical UUID string if value is a valid UUID, otherwise None."""
    if value is None:
        return None
    raw = str(value).strip()
    if not raw:
        return None
    try:
        return str(uuid.UUID(raw))
    except (ValueError, AttributeError, TypeError):
        return None


def record_audit_event(
    db: Session,
    actor_id: str | None,
    action: str,
    entity_type: str,
    entity_id: str | None,
    details: dict[str, Any] | None = None,
    *,
    request: Request | None = None,
    session_id: str | None = None,
    ip_address: str | None = None,
    geo_city: str | None = None,
    geo_country: str | None = None,
    user_agent: str | None = None,
) -> AuditEvent:
    """Record a structured forensic audit trail event in the active database session."""
    resolved_ip = ip_address
    resolved_ua = user_agent
    if request is not None:
        if not resolved_ip:
            try:
                resolved_ip = resolve_request_client_ip(request, get_settings().trusted_proxy_ips)
            except Exception:
                resolved_ip = request.client.host if getattr(request, "client", None) else None
        if not resolved_ua:
            resolved_ua = request.headers.get("user-agent")

    safe_details = _json_safe(details or {})
    if not isinstance(safe_details, dict):
        safe_details = {"value": safe_details}

    coerced_entity_id = _coerce_uuid_or_none(entity_id)
    if entity_id is not None and str(entity_id).strip() and coerced_entity_id is None:
        safe_details.setdefault("entity_ref", str(entity_id).strip())

    event = AuditEvent(
        actor_id=_coerce_uuid_or_none(actor_id),
        action=action,
        entity_type=entity_type,
        entity_id=coerced_entity_id,
        details=safe_details,
        session_id=session_id,
        ip_address=(resolved_ip[:64] if resolved_ip else None),
        geo_city=(geo_city[:120] if geo_city else None),
        geo_country=(geo_country[:80] if geo_country else None),
        user_agent=(resolved_ua[:500] if resolved_ua else None),
    )
    db.add(event)
    return event
