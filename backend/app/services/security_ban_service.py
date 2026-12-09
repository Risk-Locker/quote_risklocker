"""O(1) in-memory security ban cache + PostgreSQL persistence and cross-worker sync."""

from __future__ import annotations

import ipaddress
import logging
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models.tables import AuditEvent, SecurityBan, User
from app.services.security_policy_service import get_security_policy

logger = logging.getLogger(__name__)

ALLOWED_BAN_TYPES = frozenset({"ip", "network_prefix", "google_email", "device_token_hash"})


@dataclass(frozen=True)
class BanEntry:
    id: str
    ban_type: str
    ban_value: str
    reason: str
    source: str
    banned_at: datetime


def normalize_ban_value(ban_type: str, ban_value: str) -> str:
    btype = (ban_type or "").strip().lower()
    raw = (ban_value or "").strip()
    if btype not in ALLOWED_BAN_TYPES:
        raise AppError(f"Unsupported ban_type: {ban_type}", 422)
    if not raw:
        raise AppError("ban_value cannot be empty.", 422)
    if btype == "ip":
        try:
            return str(ipaddress.ip_address(raw))
        except ValueError as exc:
            raise AppError(f"Invalid IP address: {raw}", 422) from exc
    if btype == "network_prefix":
        try:
            net = ipaddress.ip_network(raw, strict=False)
        except ValueError as exc:
            raise AppError(f"Invalid network CIDR prefix: {raw}", 422) from exc
        if net.version == 4 and net.prefixlen < 16:
            raise AppError("IPv4 network ban prefix must be /16 or narrower.", 422)
        if net.version == 6 and net.prefixlen < 32:
            raise AppError("IPv6 network ban prefix must be /32 or narrower.", 422)
        return str(net)
    if btype == "google_email":
        if "@" not in raw or len(raw) > 255:
            raise AppError(f"Invalid email for ban: {raw}", 422)
        return raw.lower()
    return raw.lower()


def is_ip_in_trusted_list(ip_str: str | None, trusted_ips: tuple[str, ...] | list[str]) -> bool:
    if not ip_str or not trusted_ips:
        return False
    try:
        ip_obj = ipaddress.ip_address(ip_str.strip())
    except ValueError:
        return False
    for entry in trusted_ips:
        try:
            net = ipaddress.ip_network(str(entry).strip(), strict=False)
            if ip_obj in net:
                return True
        except ValueError:
            continue
    return False


class BanCache:
    """Thread-safe O(1) dictionary cache for instant middleware enforcement."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._ips: dict[str, BanEntry] = {}
        self._prefixes: dict[str, BanEntry] = {}
        self._emails: dict[str, BanEntry] = {}
        self._devices: dict[str, BanEntry] = {}
        self.hydrated: bool = False
        self.last_hydrated_at: datetime | None = None
        self._last_reconcile_mono: float = 0.0
        self._refresh_requested: bool = True

    def reset(self) -> None:
        with self._lock:
            self._ips.clear()
            self._prefixes.clear()
            self._emails.clear()
            self._devices.clear()
            self.hydrated = False
            self.last_hydrated_at = None
            self._refresh_requested = True

    def schedule_refresh(self) -> None:
        with self._lock:
            self._refresh_requested = True

    def _bucket_for(self, ban_type: str) -> dict[str, BanEntry]:
        if ban_type == "ip":
            return self._ips
        if ban_type == "network_prefix":
            return self._prefixes
        if ban_type == "google_email":
            return self._emails
        return self._devices

    def hydrate_from_db(self, db: Session) -> int:
        rows = db.scalars(select(SecurityBan).where(SecurityBan.is_active.is_(True))).all()
        ips: dict[str, BanEntry] = {}
        prefixes: dict[str, BanEntry] = {}
        emails: dict[str, BanEntry] = {}
        devices: dict[str, BanEntry] = {}
        for row in rows:
            entry = BanEntry(
                id=row.id,
                ban_type=row.ban_type,
                ban_value=row.ban_value,
                reason=row.reason,
                source=row.source,
                banned_at=row.banned_at,
            )
            val = row.ban_value.strip().lower() if row.ban_type != "ip" else row.ban_value.strip()
            if row.ban_type == "ip":
                ips[val] = entry
            elif row.ban_type == "network_prefix":
                prefixes[val] = entry
            elif row.ban_type == "google_email":
                emails[val] = entry
            elif row.ban_type == "device_token_hash":
                devices[val] = entry
        now = datetime.now(timezone.utc)
        with self._lock:
            self._ips = ips
            self._prefixes = prefixes
            self._emails = emails
            self._devices = devices
            self.hydrated = True
            self.last_hydrated_at = now
            self._last_reconcile_mono = time.monotonic()
            self._refresh_requested = False
        return len(rows)

    def maybe_reconcile(self, db: Session, *, max_age_seconds: float = 60.0) -> None:
        with self._lock:
            stale = self._refresh_requested or not self.hydrated or (
                time.monotonic() - self._last_reconcile_mono >= max_age_seconds
            )
        if stale:
            try:
                self.hydrate_from_db(db)
            except Exception as exc:
                logger.debug("BanCache reconcile skipped: %s", exc)

    def add_entry_memory(self, entry: BanEntry) -> None:
        key = entry.ban_value.strip().lower() if entry.ban_type != "ip" else entry.ban_value.strip()
        with self._lock:
            self._bucket_for(entry.ban_type)[key] = entry
            self.hydrated = True

    def remove_entry_memory(self, ban_type: str, ban_value: str) -> None:
        key = ban_value.strip().lower() if ban_type != "ip" else ban_value.strip()
        with self._lock:
            self._bucket_for(ban_type).pop(key, None)

    def match_request(
        self,
        *,
        ip_address: str | None = None,
        network_prefix: str | None = None,
        google_email: str | None = None,
        device_token_hash: str | None = None,
    ) -> BanEntry | None:
        with self._lock:
            if ip_address:
                norm_ip = ip_address.strip()
                hit = self._ips.get(norm_ip)
                if hit is not None:
                    return hit
            if network_prefix:
                hit = self._prefixes.get(network_prefix.strip().lower())
                if hit is not None:
                    return hit
            if google_email:
                hit = self._emails.get(google_email.strip().lower())
                if hit is not None:
                    return hit
            if device_token_hash:
                hit = self._devices.get(device_token_hash.strip().lower())
                if hit is not None:
                    return hit
            return None

    def stats(self) -> dict[str, Any]:
        with self._lock:
            return {
                "hydrated": self.hydrated,
                "last_hydrated_at": self.last_hydrated_at.isoformat() if self.last_hydrated_at else None,
                "active_counts": {
                    "ip": len(self._ips),
                    "network_prefix": len(self._prefixes),
                    "google_email": len(self._emails),
                    "device_token_hash": len(self._devices),
                },
                "total_active": len(self._ips) + len(self._prefixes) + len(self._emails) + len(self._devices),
            }


ban_cache = BanCache()


def create_ban(
    db: Session,
    *,
    ban_type: str,
    ban_value: str,
    reason: str,
    source: str = "auto_intrusion",
    actor: User | None = None,
    evidence: dict[str, Any] | None = None,
    auto_commit: bool = True,
) -> SecurityBan | None:
    """Create or increment an active permanent security ban and broadcast across workers."""
    norm_type = (ban_type or "").strip().lower()
    norm_val = normalize_ban_value(norm_type, ban_value)
    policy = get_security_policy(db)

    if norm_type == "ip" and is_ip_in_trusted_list(norm_val, policy.trusted_ips):
        if source == "manual":
            raise AppError(f"IP {norm_val} is in trusted_ips_json; remove it from Trusted IPs before banning.", 400)
        logger.info("Skipping auto-ban for trusted IP %s", norm_val)
        return None

    existing = db.scalar(
        select(SecurityBan).where(
            SecurityBan.ban_type == norm_type,
            SecurityBan.ban_value == norm_val,
            SecurityBan.is_active.is_(True),
        )
    )
    now = datetime.now(timezone.utc)
    if existing is not None:
        existing.hit_count = int(existing.hit_count or 1) + 1
        existing.last_hit_at = now
        if auto_commit:
            db.commit()
        return existing

    row = SecurityBan(
        ban_type=norm_type,
        ban_value=norm_val,
        is_active=True,
        source=source,
        reason=(reason or "Security policy violation")[:300],
        evidence_json=dict(evidence or {}),
        hit_count=1,
        last_hit_at=now,
        banned_by=actor.id if actor else None,
        banned_at=now,
    )
    db.add(row)
    db.flush()
    db.add(
        AuditEvent(
            actor_id=actor.id if actor else None,
            action="security_ban_created",
            entity_type="security_ban",
            entity_id=row.id,
            details={"ban_type": norm_type, "ban_value": norm_val, "source": source, "reason": row.reason},
        )
    )
    if auto_commit:
        db.commit()
        db.refresh(row)

    ban_cache.add_entry_memory(
        BanEntry(
            id=row.id,
            ban_type=row.ban_type,
            ban_value=row.ban_value,
            reason=row.reason,
            source=row.source,
            banned_at=row.banned_at,
        )
    )
    if auto_commit:
        from app.services.realtime_pg_bridge import notify_security_sync

        notify_security_sync({"type": "ban_added", "ban_id": row.id})
    return row


def _related_bans_for_email(db: Session, norm_email: str) -> list[SecurityBan]:
    active_rows = db.scalars(select(SecurityBan).where(SecurityBan.is_active.is_(True))).all()
    matched: list[SecurityBan] = []
    marker = f"({norm_email})"
    for cand in active_rows:
        ev_email = str((cand.evidence_json or {}).get("google_email") or "").strip().lower()
        reason_low = (cand.reason or "").lower()
        if cand.ban_type == "google_email" and cand.ban_value.strip().lower() == norm_email:
            matched.append(cand)
        elif ev_email == norm_email or marker in reason_low:
            matched.append(cand)
    return matched


def revoke_ban(
    db: Session,
    ban_id: str,
    *,
    actor: User | None,
    lift_reason: str = "Unbanned by administrator",
    cascade_related_email: bool = True,
) -> SecurityBan:
    row = db.get(SecurityBan, ban_id)
    if row is None:
        raise AppError("Security ban not found.", 404)
    if not row.is_active:
        return row
    now = datetime.now(timezone.utc)
    targets: list[SecurityBan] = [row]
    if cascade_related_email and row.ban_type == "google_email":
        norm_email = row.ban_value.strip().lower()
        for rel in _related_bans_for_email(db, norm_email):
            if rel.id != row.id:
                targets.append(rel)

    clean_reason = (lift_reason or "Unbanned")[:300]
    for item in targets:
        item.is_active = False
        item.lifted_by = actor.id if actor else None
        item.lifted_at = now
        item.lift_reason = clean_reason
        db.add(
            AuditEvent(
                actor_id=actor.id if actor else None,
                action="security_ban_revoked",
                entity_type="security_ban",
                entity_id=item.id,
                details={"ban_type": item.ban_type, "ban_value": item.ban_value, "lift_reason": clean_reason},
            )
        )
    db.commit()
    db.refresh(row)

    from app.services.realtime_pg_bridge import notify_security_sync

    for item in targets:
        ban_cache.remove_entry_memory(item.ban_type, item.ban_value)
        notify_security_sync({"type": "ban_revoked", "ban_id": item.id})
    return row


def unblock_email_and_related(
    db: Session,
    email: str,
    *,
    actor: User | None,
    lift_reason: str = "Email and linked device/IP blocks lifted by administrator",
) -> list[SecurityBan]:
    """Lift all active bans on a Google email plus any linked device or IP bans in one action."""
    norm_email = (email or "").strip().lower()
    if "@" not in norm_email:
        raise AppError("Please enter a valid email address to unblock.", 422)
    matched = _related_bans_for_email(db, norm_email)
    if not matched:
        return []
    now = datetime.now(timezone.utc)
    clean_reason = (lift_reason or "Unbanned")[:300]
    for item in matched:
        item.is_active = False
        item.lifted_by = actor.id if actor else None
        item.lifted_at = now
        item.lift_reason = clean_reason
        db.add(
            AuditEvent(
                actor_id=actor.id if actor else None,
                action="security_ban_revoked",
                entity_type="security_ban",
                entity_id=item.id,
                details={
                    "ban_type": item.ban_type,
                    "ban_value": item.ban_value,
                    "lift_reason": clean_reason,
                    "unblock_email": norm_email,
                },
            )
        )
    db.commit()

    from app.services.realtime_pg_bridge import notify_security_sync

    for item in matched:
        ban_cache.remove_entry_memory(item.ban_type, item.ban_value)
    notify_security_sync({"type": "ban_revoked", "unblock_email": norm_email})
    return matched
