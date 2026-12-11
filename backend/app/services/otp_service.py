"""CSPRNG 8-digit 60-second Outlook OTP service with single-use & 3-attempt concurrency lock."""

from __future__ import annotations

import hmac
import logging
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Mapping

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError
from app.core.security import hash_session_token, keyed_hash
from app.models.enums import AccountStatus
from app.models.tables import AuditEvent, AuthOtpChallenge, AuthSession, User
from app.services.google_oauth_service import GoogleOAuthCompletionResult
from app.services.security_policy_service import get_security_policy
from app.services.security_telemetry_service import compute_transport_fingerprint
from app.services.threat_aggregator_service import threat_aggregator

logger = logging.getLogger(__name__)


class OtpChallengeTerminatedError(AppError):
    """Raised when an OTP challenge is expired, invalidated, or exhausted (must restart login)."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "otp_restart_required",
        attempt_info: dict[str, Any] | None = None,
    ):
        super().__init__(message, 401, extra={"code": code, "restart_required": True})
        self.term_code = code
        self.attempt_info = attempt_info


def _build_attempt_info(
    db: Session,
    challenge: AuthOtpChallenge,
    *,
    client_ip: str,
    user_agent: str | None,
    failure_reason: str,
) -> dict[str, Any]:
    """Build a detach-safe summary dict when an active OTP challenge terminates incomplete."""
    tel = dict(challenge.telemetry_json or {})
    actor = db.get(User, challenge.user_id)
    return {
        "user_id": challenge.user_id,
        "user_name": actor.name if actor is not None else None,
        "user_email": (actor.email if actor is not None else None) or challenge.otp_sent_to,
        "user_role": actor.role if actor is not None else "staff",
        "google_email": challenge.google_email,
        "failure_reason": failure_reason,
        "ip_address": client_ip,
        "ip_geo": dict(tel.get("ip_geo") or {}),
        "user_agent": user_agent or tel.get("user_agent"),
        "browser_geo_lat": tel.get("browser_geo_lat"),
        "browser_geo_lng": tel.get("browser_geo_lng"),
        "gps_address": challenge.gps_address or tel.get("gps_address"),
        "gps_ip_distance_km": tel.get("gps_ip_distance_km"),
        "anomalies": list(tel.get("anomalies") or []),
    }


def generate_numeric_otp(length: int = 8) -> str:
    digits = max(6, min(int(length), 8))
    return "".join(str(secrets.randbelow(10)) for _ in range(digits))


def inspect_otp_challenge_status(db: Session, pending_token: str | None) -> dict[str, Any]:
    """Read-only status check for an active OTP pending cookie (never mutates DB state)."""
    if not pending_token:
        return {"active": False, "reason": "missing_cookie"}
    pending_hash = hash_session_token(pending_token)
    challenge = db.scalar(select(AuthOtpChallenge).where(AuthOtpChallenge.pending_token_hash == pending_hash))
    if challenge is None:
        return {"active": False, "reason": "not_found"}
    if challenge.consumed_at is not None or challenge.invalidated_at is not None:
        return {"active": False, "reason": "invalidated"}
    now = datetime.now(timezone.utc)
    exp = challenge.expires_at if challenge.expires_at.tzinfo else challenge.expires_at.replace(tzinfo=timezone.utc)
    remaining = int((exp - now).total_seconds())
    if remaining <= 0:
        return {"active": False, "reason": "expired"}
    policy = get_security_policy(db)
    return {
        "active": True,
        "remaining_seconds": remaining,
        "code_length": int(policy.otp_length),
        "attempts_remaining": max(0, int(challenge.max_attempts) - int(challenge.attempts)),
    }


def create_otp_challenge(
    db: Session,
    settings: Settings,
    completion: GoogleOAuthCompletionResult,
) -> tuple[AuthOtpChallenge, str, str]:
    """Invalidate prior challenges for this user, mint a 60s 8-digit OTP, and return (row, pending_token, plaintext_code)."""
    policy = get_security_policy(db)
    now = datetime.now(timezone.utc)
    user = completion.user
    if not user.otp_email:
        raise AppError("User does not have an Outlook OTP delivery email configured.", 403)

    db.execute(
        update(AuthOtpChallenge)
        .where(
            AuthOtpChallenge.user_id == user.id,
            AuthOtpChallenge.consumed_at.is_(None),
            AuthOtpChallenge.invalidated_at.is_(None),
        )
        .values(invalidated_at=now, attempt_alert_sent_at=now)
    )

    pending_token = secrets.token_urlsafe(36)
    plaintext_code = generate_numeric_otp(policy.otp_length)
    pending_hash = hash_session_token(pending_token)
    otp_hash = keyed_hash(f"otp:{pending_token}:{plaintext_code}", settings.auth_hash_secret)
    gps_address = getattr(completion, "gps_address", None)
    clean_gps_address = gps_address[:320] if isinstance(gps_address, str) and gps_address.strip() else None

    challenge = AuthOtpChallenge(
        user_id=user.id,
        pending_token_hash=pending_hash,
        otp_hash=otp_hash,
        google_sub=completion.google_sub,
        google_email=completion.google_email,
        otp_sent_to=user.otp_email,
        redirect_to=completion.redirect_to,
        ip_address=completion.ip_address[:64],
        transport_fingerprint=completion.transport_fingerprint,
        device_fingerprint=completion.device_fingerprint,
        gps_address=clean_gps_address,
        telemetry_json={
            "network_prefix": completion.network_prefix,
            "device_token_hash": completion.device_token_hash,
            "user_agent": completion.user_agent,
            "browser_geo_lat": completion.browser_geo_lat,
            "browser_geo_lng": completion.browser_geo_lng,
            "browser_geo_accuracy_m": completion.browser_geo_accuracy_m,
            "gps_address": clean_gps_address,
            "gps_ip_distance_km": completion.gps_ip_distance_km,
            "ip_geo": {
                k: (float(v) if hasattr(v, "as_tuple") else v)
                for k, v in (completion.ip_geo or {}).items()
            },
            "anomalies": list(completion.anomalies),
        },
        attempts=0,
        max_attempts=int(policy.otp_max_attempts),
        expires_at=now + timedelta(seconds=int(policy.otp_ttl_seconds)),
    )
    db.add(challenge)
    db.commit()
    db.refresh(challenge)
    return challenge, pending_token, plaintext_code


def verify_otp_challenge(
    db: Session,
    settings: Settings,
    *,
    pending_token: str,
    code: str,
    client_ip: str,
    headers: Mapping[str, str] | None,
    device_token_hash: str | None = None,
) -> tuple[User, AuthSession, str, dict[str, Any]]:
    """Verify the 8-digit OTP within TTL & attempt limits; issue a 12h session on success."""
    if not pending_token:
        raise OtpChallengeTerminatedError("OTP session not found. Start login again from Google sign-in.")
    clean_code = "".join(ch for ch in str(code or "") if ch.isdigit())

    pending_hash = hash_session_token(pending_token)
    stmt = select(AuthOtpChallenge).where(AuthOtpChallenge.pending_token_hash == pending_hash)
    dialect_name = db.bind.dialect.name if db.bind is not None else ""
    if dialect_name == "postgresql":
        stmt = stmt.with_for_update()

    challenge = db.scalar(stmt)
    now = datetime.now(timezone.utc)
    if challenge is None:
        raise OtpChallengeTerminatedError("OTP session invalid or expired. Restart login from the beginning.")

    exp = challenge.expires_at if challenge.expires_at.tzinfo else challenge.expires_at.replace(tzinfo=timezone.utc)
    if challenge.consumed_at is not None or challenge.invalidated_at is not None:
        raise OtpChallengeTerminatedError("OTP session has already been used or invalidated. Restart login.")
    lowered_headers = {str(k).lower(): str(v) for k, v in (headers or {}).items()}
    user_agent = lowered_headers.get("user-agent") or (challenge.telemetry_json or {}).get("user_agent")

    if exp <= now:
        attempt_info = _build_attempt_info(
            db,
            challenge,
            client_ip=client_ip,
            user_agent=user_agent,
            failure_reason="Verification code expired before completion",
        )
        challenge.invalidated_at = now
        challenge.attempt_alert_sent_at = now
        db.commit()
        raise OtpChallengeTerminatedError(
            "Your verification code has expired. Please sign in again.",
            attempt_info=attempt_info,
        )

    if challenge.attempts >= challenge.max_attempts:
        challenge.invalidated_at = now
        db.commit()
        raise OtpChallengeTerminatedError("Maximum OTP attempts reached. Restart login from Google sign-in.")

    expected_hash = keyed_hash(f"otp:{pending_token}:{clean_code}", settings.auth_hash_secret)
    if not clean_code or not hmac.compare_digest(expected_hash, challenge.otp_hash):
        prev_attempts = int(challenge.attempts)
        if dialect_name == "postgresql":
            challenge.attempts = prev_attempts + 1
            new_attempts = challenge.attempts
        else:
            # Optimistic atomic guard for SQLite/other non-FOR-UPDATE engines
            res = db.execute(
                update(AuthOtpChallenge)
                .where(
                    AuthOtpChallenge.id == challenge.id,
                    AuthOtpChallenge.attempts == prev_attempts,
                    AuthOtpChallenge.consumed_at.is_(None),
                    AuthOtpChallenge.invalidated_at.is_(None),
                )
                .values(attempts=prev_attempts + 1)
            )
            if (res.rowcount or 0) == 0:
                raise OtpChallengeTerminatedError("Concurrent OTP verification detected. Restart login.")
            db.refresh(challenge)
            new_attempts = int(challenge.attempts)

        if new_attempts >= int(challenge.max_attempts):
            attempt_info = _build_attempt_info(
                db,
                challenge,
                client_ip=client_ip,
                user_agent=user_agent,
                failure_reason="Maximum verification attempts exceeded",
            )
            challenge.invalidated_at = now
            challenge.attempt_alert_sent_at = now
            threat_aggregator.record(
                category="otp_bruteforce",
                severity="high",
                owasp_code="A07:2021",
                rule_id="otp_max_attempts_exhausted",
                ip_address=client_ip,
                method="POST",
                path="/api/auth/otp/verify",
                attempted_email=challenge.google_email,
                google_sub=challenge.google_sub,
                user_id=challenge.user_id,
                user_agent=user_agent,
                action_taken="otp_invalidated_restart_required",
                evidence={"attempts": new_attempts},
            )
            db.commit()
            raise OtpChallengeTerminatedError(
                "3 incorrect verification attempts. Please start login again from the beginning.",
                attempt_info=attempt_info,
            )

        db.commit()
        remaining = max(0, int(challenge.max_attempts) - new_attempts)
        raise AppError(
            f"Incorrect verification code. {remaining} attempt(s) remaining before restart.",
            401,
            extra={"attempts_remaining": remaining},
        )

    user = db.get(User, challenge.user_id)
    if user is None or user.status != AccountStatus.ACTIVE.value:
        challenge.invalidated_at = now
        db.commit()
        raise OtpChallengeTerminatedError("This staff account is inactive. Contact an Admin or Dev.")

    challenge.consumed_at = now
    tel = dict(challenge.telemetry_json or {})
    ip_geo = tel.get("ip_geo") or {}
    eff_device_hash = device_token_hash or tel.get("device_token_hash")

    from app.services.auth_service import create_session
    from app.services.security_telemetry_service import parse_user_agent

    if headers is not None:
        session_transport_fp = compute_transport_fingerprint(
            user_agent,
            accept_language=lowered_headers.get("accept-language"),
            sec_ch_ua_platform=lowered_headers.get("sec-ch-ua-platform"),
            device_token_hash=eff_device_hash,
        )
    else:
        session_transport_fp = challenge.transport_fingerprint

    parsed_ua = parse_user_agent(user_agent)
    session, raw_token = create_session(
        db,
        settings,
        user.id,
        user_agent,
        client_ip,
        telemetry={
            "parsed_ua": parsed_ua,
            "geo": ip_geo,
            "device_fingerprint": challenge.device_fingerprint,
            "auth_method": "google_oauth_otp",
            "transport_fingerprint": session_transport_fp,
            "device_token_hash": eff_device_hash,
            "browser_geo_lat": tel.get("browser_geo_lat"),
            "browser_geo_lng": tel.get("browser_geo_lng"),
            "browser_geo_accuracy_m": tel.get("browser_geo_accuracy_m"),
            "gps_address": challenge.gps_address or tel.get("gps_address"),
            "gps_ip_distance_km": tel.get("gps_ip_distance_km"),
            "login_telemetry_json": {
                "google_email": challenge.google_email,
                "otp_sent_to": challenge.otp_sent_to,
                "anomalies": tel.get("anomalies") or [],
                "ip_geo": ip_geo,
            },
            "otp_verified_at": now,
        },
    )

    db.add(
        AuditEvent(
            actor_id=user.id,
            action="login_google_otp_verified",
            entity_type="auth_session",
            entity_id=session.id,
            details={
                "google_email": challenge.google_email,
                "otp_sent_to": challenge.otp_sent_to,
                "gps_ip_distance_km": tel.get("gps_ip_distance_km"),
                "anomalies": tel.get("anomalies") or [],
            },
            session_id=session.id,
            ip_address=client_ip[:64],
            geo_city=ip_geo.get("city"),
            geo_country=ip_geo.get("country"),
            user_agent=user_agent[:500] if user_agent else None,
        )
    )
    db.commit()

    return user, session, raw_token, {
        "redirect_to": challenge.redirect_to,
        "google_email": challenge.google_email,
        "otp_sent_to": challenge.otp_sent_to,
        "ip_geo": ip_geo,
        "parsed_ua": parsed_ua,
        "browser_geo_lat": tel.get("browser_geo_lat"),
        "browser_geo_lng": tel.get("browser_geo_lng"),
        "gps_address": challenge.gps_address or tel.get("gps_address"),
        "gps_ip_distance_km": tel.get("gps_ip_distance_km"),
        "anomalies": tel.get("anomalies") or [],
    }


def sweep_abandoned_otp_challenges(db: Session, settings: Settings) -> int:
    """Dispatch a single incomplete-attempt alert for OTP challenges that expired without being submitted."""
    from app.services.reverse_geocoding_service import resolve_location_label
    from app.services.security_notification_service import (
        collect_login_alert_recipients,
        collect_privileged_alert_recipients,
        send_signin_attempt_alert_batch,
    )
    from app.services.security_telemetry_service import parse_user_agent

    now = datetime.now(timezone.utc)
    stmt = (
        select(AuthOtpChallenge)
        .where(
            AuthOtpChallenge.consumed_at.is_(None),
            AuthOtpChallenge.attempt_alert_sent_at.is_(None),
            AuthOtpChallenge.expires_at <= now,
        )
        .order_by(AuthOtpChallenge.expires_at.asc())
        .limit(25)
    )
    dialect_name = db.bind.dialect.name if db.bind is not None else ""
    if dialect_name == "postgresql":
        stmt = stmt.with_for_update(skip_locked=True)

    rows = list(db.scalars(stmt).all())
    if not rows:
        return 0

    pending_dispatches: list[dict[str, Any]] = []
    for ch in rows:
        tel = dict(ch.telemetry_json or {})
        actor = db.get(User, ch.user_id)
        recipients = (
            collect_login_alert_recipients(db, actor)
            if actor is not None
            else collect_privileged_alert_recipients(db)
        )
        ch.invalidated_at = ch.invalidated_at or now
        ch.attempt_alert_sent_at = now
        if not recipients:
            continue
        ip_geo = dict(tel.get("ip_geo") or {})
        ua = tel.get("user_agent")
        parsed_ua = parse_user_agent(ua)
        gps_addr = ch.gps_address or tel.get("gps_address")
        pending_dispatches.append(
            {
                "recipients": recipients,
                "actor_name": actor.name if actor is not None else None,
                "actor_email": (actor.email if actor is not None else None) or ch.otp_sent_to,
                "actor_role": actor.role if actor is not None else "staff",
                "google_email": ch.google_email,
                "ip_address": ch.ip_address,
                "location_label": resolve_location_label(gps_addr, ip_geo),
                "isp": ip_geo.get("isp"),
                "device_summary": parsed_ua.get("summary"),
                "user_agent": ua,
                "gps_lat": tel.get("browser_geo_lat"),
                "gps_lng": tel.get("browser_geo_lng"),
                "gps_ip_distance_km": tel.get("gps_ip_distance_km"),
                "anomalies": list(tel.get("anomalies") or []),
                "failure_reason": "Verification code expired without being entered",
                "attempt_time_utc": now,
            }
        )

    db.commit()

    dispatched = 0
    for item in pending_dispatches:
        try:
            if send_signin_attempt_alert_batch(settings, **item):
                dispatched += 1
        except Exception as exc:
            logger.warning("Abandoned OTP attempt alert dispatch failed: %s", exc)
    return dispatched
