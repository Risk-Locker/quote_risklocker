"""Bounded RAM threat aggregator + 5s batch DB flush + PDPA retention pruner."""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import delete, update
from sqlalchemy.orm import Session

from app.core.client_address import compute_network_prefix
from app.core.config import Settings, get_settings
from app.models.tables import AuthOAuthChallenge, AuthOtpChallenge, AuthSession, SecurityThreatEvent, new_id
from app.services.security_ban_service import BanEntry, ban_cache, create_ban, is_ip_in_trusted_list
from app.services.security_policy_service import SecurityPolicySnapshot, get_cached_policy_snapshot, get_security_policy
from app.services.security_telemetry_service import parse_user_agent, resolve_ip_geo

logger = logging.getLogger(__name__)

MAX_BUFFER_KEYS = 4096
_OVERFLOW_BUCKET = ("0.0.0.0", "overflow", "buffer_overflow_aggregate", "/overflow")


@dataclass
class _AggregatedThreat:
    category: str
    severity: str
    owasp_code: str | None
    rule_id: str
    ip_address: str
    method: str | None
    path: str | None
    attempted_email: str | None = None
    google_sub: str | None = None
    user_id: str | None = None
    browser_geo_lat: float | None = None
    browser_geo_lng: float | None = None
    gps_address: str | None = None
    gps_ip_distance_km: float | None = None
    user_agent: str | None = None
    action_taken: str = "blocked_403"
    hit_count: int = 1
    evidence_json: dict[str, Any] = field(default_factory=dict)
    first_seen_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    last_seen_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


class ThreatAggregator:
    """In-memory bounded threat accumulator preventing DB overload during floods."""

    def __init__(self, *, max_keys: int = MAX_BUFFER_KEYS) -> None:
        self._max_keys = max_keys
        self._lock = threading.Lock()
        self._buffer: dict[tuple[str, str, str, str], _AggregatedThreat] = {}
        self._bot_windows: dict[str, list[float]] = {}
        self._pending_auto_bans: dict[str, tuple[str, dict[str, Any]]] = {}
        self.total_dropped_overflow: int = 0
        self.last_flush_at: datetime | None = None

    def reset(self) -> None:
        with self._lock:
            self._buffer.clear()
            self._bot_windows.clear()
            self._pending_auto_bans.clear()
            self.total_dropped_overflow = 0
            self.last_flush_at = None

    def buffer_size(self) -> int:
        with self._lock:
            return len(self._buffer)

    def record(
        self,
        *,
        category: str,
        severity: str,
        rule_id: str,
        ip_address: str,
        method: str | None = None,
        path: str | None = None,
        owasp_code: str | None = None,
        attempted_email: str | None = None,
        google_sub: str | None = None,
        user_id: str | None = None,
        browser_geo_lat: float | None = None,
        browser_geo_lng: float | None = None,
        gps_address: str | None = None,
        gps_ip_distance_km: float | None = None,
        user_agent: str | None = None,
        action_taken: str = "blocked_403",
        evidence: dict[str, Any] | None = None,
        count_towards_bot_ban: bool = False,
        policy: SecurityPolicySnapshot | None = None,
    ) -> bool:
        """Buffer threat telemetry in RAM. Returns True if bot auto-ban threshold just tripped."""
        now_dt = datetime.now(timezone.utc)
        now_mono = time.monotonic()
        clean_ip = (ip_address or "0.0.0.0")[:64]
        clean_path = (path or "/")[:500]
        key = (clean_ip, category[:32], rule_id[:80], clean_path[:180])
        eff_policy = policy or get_cached_policy_snapshot()
        tripped_auto_ban = False

        with self._lock:
            existing = self._buffer.get(key)
            if existing is not None:
                existing.hit_count += 1
                existing.last_seen_at = now_dt
                if evidence:
                    existing.evidence_json["latest"] = evidence
            elif len(self._buffer) < self._max_keys:
                self._buffer[key] = _AggregatedThreat(
                    category=category[:32],
                    severity=severity[:16],
                    owasp_code=owasp_code[:16] if owasp_code else None,
                    rule_id=rule_id[:80],
                    ip_address=clean_ip,
                    method=method[:12] if method else None,
                    path=clean_path,
                    attempted_email=attempted_email[:255] if attempted_email else None,
                    google_sub=google_sub[:255] if google_sub else None,
                    user_id=user_id,
                    browser_geo_lat=browser_geo_lat,
                    browser_geo_lng=browser_geo_lng,
                    gps_address=(gps_address[:320] if isinstance(gps_address, str) and gps_address.strip() else None),
                    gps_ip_distance_km=gps_ip_distance_km,
                    user_agent=user_agent[:500] if user_agent else None,
                    action_taken=action_taken[:40],
                    hit_count=1,
                    evidence_json=dict(evidence or {}),
                    first_seen_at=now_dt,
                    last_seen_at=now_dt,
                )
            else:
                self.total_dropped_overflow += 1
                ov = self._buffer.get(_OVERFLOW_BUCKET)
                if ov is None:
                    self._buffer[_OVERFLOW_BUCKET] = _AggregatedThreat(
                        category="overflow",
                        severity="high",
                        owasp_code=None,
                        rule_id="buffer_overflow_aggregate",
                        ip_address="0.0.0.0",
                        method=None,
                        path="/overflow",
                        action_taken="aggregated_overflow",
                        hit_count=1,
                        evidence_json={"dropped_distinct_keys": 1},
                        first_seen_at=now_dt,
                        last_seen_at=now_dt,
                    )
                else:
                    ov.hit_count += 1
                    ov.last_seen_at = now_dt
                    ov.evidence_json["dropped_distinct_keys"] = self.total_dropped_overflow

            if (
                count_towards_bot_ban
                and eff_policy.bot_trap_enabled
                and eff_policy.bot_trap_auto_ban_enabled
                and not is_ip_in_trusted_list(clean_ip, eff_policy.trusted_ips)
            ):
                window_sec = max(60, int(eff_policy.bot_trap_window_seconds))
                threshold = max(1, int(eff_policy.bot_trap_ban_threshold))
                cutoff = now_mono - window_sec
                if clean_ip not in self._bot_windows and len(self._bot_windows) >= self._max_keys:
                    # Evict oldest window key to keep memory strictly bounded
                    oldest_key = next(iter(self._bot_windows))
                    self._bot_windows.pop(oldest_key, None)
                hits = [ts for ts in self._bot_windows.get(clean_ip, []) if ts >= cutoff]
                hits.append(now_mono)
                self._bot_windows[clean_ip] = hits
                if len(hits) >= threshold:
                    tripped_auto_ban = True
                    reason = f"Auto-banned: {len(hits)} bot/WAF trap hits within {window_sec}s ({rule_id})"
                    self._pending_auto_bans[clean_ip] = (
                        reason,
                        {"rule_id": rule_id, "path": clean_path, "hits_in_window": len(hits)},
                    )
                    ban_cache.add_entry_memory(
                        BanEntry(
                            id="pending-flush",
                            ban_type="ip",
                            ban_value=clean_ip,
                            reason=reason[:300],
                            source="auto_bot_trap",
                            banned_at=now_dt,
                        )
                    )

        return tripped_auto_ban

    def flush_to_db(self, db: Session, settings: Settings | None = None) -> int:
        with self._lock:
            if not self._buffer and not self._pending_auto_bans:
                self.last_flush_at = datetime.now(timezone.utc)
                return 0
            batch = list(self._buffer.values())
            pending_bans = dict(self._pending_auto_bans)
            self._buffer.clear()
            self._pending_auto_bans.clear()

        eff_settings = settings or get_settings()
        geo_by_ip: dict[str, dict[str, Any]] = {}
        written = 0

        for item in batch:
            geo = geo_by_ip.get(item.ip_address)
            if geo is None:
                try:
                    geo = resolve_ip_geo(
                        db,
                        item.ip_address,
                        trust_cloudflare_headers=getattr(eff_settings, "trust_cloudflare_headers", False),
                    )
                except Exception:
                    geo = {}
                geo_by_ip[item.ip_address] = geo
            parsed_ua = parse_user_agent(item.user_agent)
            eff_gps_address = item.gps_address
            if (
                not eff_gps_address
                and item.browser_geo_lat is not None
                and item.browser_geo_lng is not None
            ):
                try:
                    from app.services.reverse_geocoding_service import reverse_geocode_gps

                    resolved_addr = reverse_geocode_gps(
                        db,
                        eff_settings,
                        item.browser_geo_lat,
                        item.browser_geo_lng,
                    )
                    if resolved_addr:
                        eff_gps_address = resolved_addr.get("formatted_address")
                except Exception:
                    pass
            db.add(
                SecurityThreatEvent(
                    id=new_id(),
                    category=item.category,
                    severity=item.severity,
                    owasp_code=item.owasp_code,
                    rule_id=item.rule_id,
                    ip_address=item.ip_address,
                    network_prefix=geo.get("network_prefix") or compute_network_prefix(item.ip_address),
                    method=item.method,
                    path=item.path,
                    attempted_email=item.attempted_email,
                    google_sub=item.google_sub,
                    user_id=item.user_id,
                    geo_city=geo.get("city"),
                    geo_region=geo.get("region"),
                    geo_country=geo.get("country"),
                    geo_country_code=geo.get("country_code"),
                    geo_isp=geo.get("isp"),
                    geo_asn=geo.get("asn"),
                    latitude=Decimal(str(geo["latitude"])) if geo.get("latitude") is not None else None,
                    longitude=Decimal(str(geo["longitude"])) if geo.get("longitude") is not None else None,
                    browser_geo_lat=(
                        Decimal(str(round(item.browser_geo_lat, 6)))
                        if item.browser_geo_lat is not None
                        else None
                    ),
                    browser_geo_lng=(
                        Decimal(str(round(item.browser_geo_lng, 6)))
                        if item.browser_geo_lng is not None
                        else None
                    ),
                    gps_address=(eff_gps_address[:320] if isinstance(eff_gps_address, str) and eff_gps_address.strip() else None),
                    gps_ip_distance_km=(
                        Decimal(str(round(item.gps_ip_distance_km, 2)))
                        if item.gps_ip_distance_km is not None
                        else None
                    ),
                    device_type=parsed_ua.get("device_type"),
                    device_os=parsed_ua.get("os"),
                    device_browser=parsed_ua.get("browser"),
                    user_agent=item.user_agent,
                    action_taken=item.action_taken,
                    hit_count=item.hit_count,
                    evidence_json=item.evidence_json,
                    first_seen_at=item.first_seen_at,
                    last_seen_at=item.last_seen_at,
                )
            )
            written += 1

        for ip_addr, (reason, ev) in pending_bans.items():
            try:
                create_ban(
                    db,
                    ban_type="ip",
                    ban_value=ip_addr,
                    reason=reason,
                    source="auto_bot_trap",
                    evidence=ev,
                    auto_commit=False,
                )
            except Exception as exc:
                logger.warning("Pending auto-ban persistence skipped for %s: %s", ip_addr, exc)

        db.commit()
        self.last_flush_at = datetime.now(timezone.utc)
        if pending_bans:
            from app.services.realtime_pg_bridge import notify_security_sync

            notify_security_sync({"type": "bans_changed"})
        return written


threat_aggregator = ThreatAggregator()


def prune_retention_and_pdpa(db: Session, policy: SecurityPolicySnapshot | None = None) -> dict[str, int]:
    """Enforce configurable retention windows on threats, old GPS coordinates, and stale challenges."""
    eff_policy = policy or get_security_policy(db)
    now = datetime.now(timezone.utc)
    threat_cutoff = now - timedelta(days=max(7, int(eff_policy.threat_retention_days)))
    gps_cutoff = now - timedelta(days=max(7, int(eff_policy.gps_retention_days)))
    challenge_cutoff = now - timedelta(days=7)

    del_threats = db.execute(
        delete(SecurityThreatEvent).where(SecurityThreatEvent.last_seen_at < threat_cutoff)
    ).rowcount or 0

    redacted_gps = db.execute(
        update(AuthSession)
        .where(
            AuthSession.created_at < gps_cutoff,
            (AuthSession.browser_geo_lat.is_not(None)) | (AuthSession.browser_geo_lng.is_not(None)),
        )
        .values(browser_geo_lat=None, browser_geo_lng=None, browser_geo_accuracy_m=None, gps_address=None)
    ).rowcount or 0

    del_oauth = db.execute(
        delete(AuthOAuthChallenge).where(AuthOAuthChallenge.expires_at < challenge_cutoff)
    ).rowcount or 0
    del_otp = db.execute(
        delete(AuthOtpChallenge).where(AuthOtpChallenge.expires_at < challenge_cutoff)
    ).rowcount or 0

    db.commit()
    return {
        "threats_deleted": int(del_threats),
        "gps_redacted": int(redacted_gps),
        "oauth_challenges_deleted": int(del_oauth),
        "otp_challenges_deleted": int(del_otp),
    }
