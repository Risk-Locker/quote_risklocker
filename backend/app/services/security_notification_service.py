"""Resend transactional email engine: synchronous OTP, configurable alert recipients, and DESIGN-SYSTEM templates."""

from __future__ import annotations

import base64
import html
import logging
import os
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.models.enums import AccountStatus
from app.models.tables import User
from app.services.security_policy_service import get_security_policy

logger = logging.getLogger(__name__)

_MYT_TZ = timezone(timedelta(hours=8))
_DEFAULT_FROM = "RiskLocker Security <no-reply@quote.risklocker.com>"
_BRAND_LOGO_URL = "https://quote.risklocker.com/assets/brand/logo-black.png"
_BRAND_LOGO_CID = "risklocker-logo"
_BRAND_LOGO_CACHE: dict[str, str] | None = None
_BRAND_LOGO_CHECKED = False

_FONT_HEADING = "'Manrope', 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
_FONT_BODY = "'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
_FONT_MONO = "'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, Consolas, monospace"

_STATE_LOCK = threading.Lock()
_RESEND_COOLDOWN_UNTIL = 0.0
_INTRUSION_THROTTLE: dict[tuple[str, str, str], float] = {}
_INTRUSION_COOLDOWN_SECONDS = 600.0
_THROTTLE_MAX_KEYS = 1024


def reset_notification_state_for_tests() -> None:
    global _RESEND_COOLDOWN_UNTIL
    with _STATE_LOCK:
        _RESEND_COOLDOWN_UNTIL = 0.0
        _INTRUSION_THROTTLE.clear()


def _resolve_resend_credentials(settings: Settings | None = None) -> tuple[str, str]:
    api_key = os.getenv("RESEND_API_KEY", "").strip()
    from_email = os.getenv("RESEND_FROM_EMAIL", "").strip()
    if settings is not None:
        api_key = api_key or (getattr(settings, "resend_api_key", "") or "").strip()
        from_email = from_email or (getattr(settings, "resend_from_email", "") or "").strip()
    return api_key, (from_email or _DEFAULT_FROM)


def _circuit_open() -> bool:
    with _STATE_LOCK:
        return time.monotonic() < _RESEND_COOLDOWN_UNTIL


def _trip_circuit_breaker(seconds: float = 300.0) -> None:
    global _RESEND_COOLDOWN_UNTIL
    with _STATE_LOCK:
        _RESEND_COOLDOWN_UNTIL = max(_RESEND_COOLDOWN_UNTIL, time.monotonic() + seconds)


def _format_myt(dt: datetime | None = None) -> str:
    now = dt or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    return now.astimezone(_MYT_TZ).strftime("%d/%m/%Y, %H:%M:%S MYT")


def _load_brand_logo_attachment() -> dict[str, str] | None:
    """Load the RiskLocker PNG logo once as a Resend inline CID attachment."""
    global _BRAND_LOGO_CACHE, _BRAND_LOGO_CHECKED
    with _STATE_LOCK:
        if _BRAND_LOGO_CHECKED:
            return dict(_BRAND_LOGO_CACHE) if _BRAND_LOGO_CACHE else None
        candidates = (
            Path(__file__).resolve().parents[3] / "frontend" / "public" / "assets" / "brand" / "logo-black.png",
            Path("/var/www/html/quote_risklocker/frontend/public/assets/brand/logo-black.png"),
        )
        for cand in candidates:
            try:
                if cand.is_file():
                    encoded = base64.b64encode(cand.read_bytes()).decode("ascii")
                    _BRAND_LOGO_CACHE = {
                        "filename": "risklocker-logo.png",
                        "content": encoded,
                        "content_id": _BRAND_LOGO_CID,
                    }
                    break
            except Exception as exc:
                logger.debug("Could not read brand logo at %s: %s", cand, exc)
        _BRAND_LOGO_CHECKED = True
        return dict(_BRAND_LOGO_CACHE) if _BRAND_LOGO_CACHE else None


def _render_kv_table(rows: list[tuple[str, str, bool]]) -> str:
    """Render an institutional key-value table with identical padding and hairline rules."""
    filtered = [(label, val_html, is_mono) for label, val_html, is_mono in rows if val_html]
    if not filtered:
        return ""
    trs: list[str] = []
    last_idx = len(filtered) - 1
    for idx, (label, val_html, is_mono) in enumerate(filtered):
        border = "none" if idx == last_idx else "1px solid #e5e5ea"
        val_font = _FONT_MONO if is_mono else _FONT_BODY
        trs.append(
            "<tr>"
            f'<td style="padding: 9px 12px 9px 0; width: 148px; vertical-align: top; font-family: {_FONT_BODY}; font-size: 13px; font-weight: 400; color: #6e6e73; border-bottom: {border};">{html.escape(label, quote=True)}</td>'
            f'<td style="padding: 9px 0; vertical-align: top; font-family: {val_font}; font-size: 13px; font-weight: 500; color: #1b1717; border-bottom: {border}; word-break: break-word;">{val_html}</td>'
            "</tr>"
        )
    return f'<table style="width: 100%; border-collapse: collapse; margin: 0;">{"".join(trs)}</table>'


def _render_anomaly_list(anomalies: list[str] | None) -> str:
    items = [str(a).strip() for a in (anomalies or []) if str(a).strip()]
    if not items:
        return ""
    li_html = "".join(f'<li style="margin: 2px 0;">{html.escape(item, quote=True)}</li>' for item in items)
    return (
        f'<div style="margin: 0 0 18px 0; padding: 2px 0 2px 12px; border-left: 2px solid #ed1c24; font-family: {_FONT_BODY}; font-size: 13px; line-height: 1.5; color: #ed1c24;">'
        f'<div style="font-weight: 600;">Review signals</div>'
        f'<ul style="margin: 4px 0 0 16px; padding: 0; color: #454545;">{li_html}</ul>'
        "</div>"
    )


def _coords_html(gps_lat: float | None, gps_lng: float | None, gps_ip_distance_km: float | None = None) -> str:
    if gps_lat is None or gps_lng is None:
        return ""
    maps_url = f"https://maps.google.com/?q={gps_lat:.6f},{gps_lng:.6f}"
    note = f" ({gps_ip_distance_km:.1f} km from IP)" if gps_ip_distance_km is not None and gps_ip_distance_km > 25 else ""
    return (
        f'<a href="{html.escape(maps_url, quote=True)}" '
        'style="color: #1b1717; text-decoration: underline;">'
        f"{gps_lat:.5f}, {gps_lng:.5f}</a>{html.escape(note, quote=True)}"
    )


def _render_branded_email(
    *,
    title: str,
    intro_html: str,
    body_html: str,
    footer_note: str,
    critical: bool = False,
) -> tuple[str, list[dict[str, str]]]:
    """Render an executive RiskLocker transactional email using DESIGN-SYSTEM.md tokens."""
    logo_att = _load_brand_logo_attachment()
    logo_src = f"cid:{_BRAND_LOGO_CID}" if logo_att else _BRAND_LOGO_URL
    attachments = [logo_att] if logo_att else []
    top_border = "2px solid #ed1c24" if critical else "1px solid #e5e5ea"
    html_doc = (
        f'<div style="background-color: #f5f5f7; padding: 28px 16px; font-family: {_FONT_BODY}; color: #454545;">'
        f'<div style="max-width: 560px; margin: 0 auto; background-color: #ffffff; border: 1px solid #e5e5ea; border-top: {top_border}; border-radius: 8px; padding: 32px 32px 24px 32px;">'
        '<div style="padding: 0 0 18px 0; border-bottom: 1px solid #e5e5ea;">'
        f'<img src="{logo_src}" alt="RiskLocker" height="24" style="display: block; height: 24px; width: auto; border: 0;" />'
        "</div>"
        '<div style="padding: 22px 0 0 0;">'
        f'<h2 style="margin: 0 0 10px 0; font-family: {_FONT_HEADING}; font-size: 18px; font-weight: 600; letter-spacing: -0.015em; line-height: 1.3; color: #1b1717;">{html.escape(title, quote=True)}</h2>'
        f'<p style="margin: 0 0 18px 0; font-family: {_FONT_BODY}; font-size: 14px; font-weight: 400; line-height: 1.6; color: #454545;">{intro_html}</p>'
        f"{body_html}"
        f'<p style="margin: 20px 0 0 0; font-family: {_FONT_BODY}; font-size: 12.5px; line-height: 1.5; color: #6e6e73;">{html.escape(footer_note, quote=True)}</p>'
        "</div>"
        f'<div style="margin-top: 22px; padding-top: 14px; border-top: 1px solid #e5e5ea; font-family: {_FONT_BODY}; font-size: 11.5px; line-height: 1.5; color: #6e6e73;">'
        "RiskLocker Sdn Bhd · 202301041962 (1535879-U) · quote.risklocker.com"
        "</div>"
        "</div>"
        "</div>"
    )
    return html_doc, attachments


def _dedupe_emails(emails: Iterable[str | None]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for raw in emails:
        clean = (raw or "").strip()
        if not clean or "@" not in clean:
            continue
        low = clean.lower()
        if low not in seen:
            seen.add(low)
            out.append(clean)
    return out


def collect_privileged_alert_recipients(db: Session) -> list[str]:
    """Return configured active alert recipient emails from DB policy (supports any role, zero hardcoding)."""
    recipient_ids = list(get_security_policy(db).alert_recipient_user_ids or ())
    if not recipient_ids:
        return []
    rows = db.scalars(
        select(User).where(
            User.id.in_(recipient_ids),
            User.status == AccountStatus.ACTIVE.value,
        )
    ).all()
    return _dedupe_emails(
        (getattr(u, "alert_email", None) or getattr(u, "otp_email", None) or u.email)
        for u in rows
    )


def collect_login_alert_recipients(db: Session, actor: User) -> list[str]:
    """Return deduplicated [actor (if notify_user_on_login)] + [policy-configured alert recipients]."""
    policy = get_security_policy(db)
    targets: list[str | None] = []
    if policy.notify_user_on_login:
        targets.append(getattr(actor, "alert_email", None) or getattr(actor, "otp_email", None) or actor.email)
    targets.extend(collect_privileged_alert_recipients(db))
    return _dedupe_emails(targets)


def _outbound_emails_disabled(settings: Settings | None = None) -> bool:
    if os.getenv("DISABLE_OUTBOUND_EMAILS", "").strip().lower() in {"1", "true", "yes", "on"}:
        return True
    if settings is not None and getattr(settings, "disable_outbound_emails", False):
        return True
    return False


def _post_resend_single(api_key: str, payload: dict[str, Any]) -> tuple[bool, int, str]:
    if _outbound_emails_disabled():
        logger.info("[STAGING] Outbound email suppressed (to=%s subject=%s)", payload.get("to"), payload.get("subject"))
        return True, 200, "suppressed_by_staging_guard"
    with httpx.Client(timeout=10.0) as client:
        resp = client.post(
            "https://api.resend.com/emails",
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json=payload,
        )
    if resp.status_code in {429, 402}:
        _trip_circuit_breaker(300.0)
    return resp.status_code in {200, 201}, resp.status_code, getattr(resp, "text", "")


def _post_resend_group(api_key: str, payload: dict[str, Any]) -> bool:
    """Send one alert to configured targets via /emails so inline CID logo attachments are supported."""
    if not payload.get("to"):
        return False
    if _outbound_emails_disabled():
        logger.info("[STAGING] Outbound alert email suppressed (to=%s subject=%s)", payload.get("to"), payload.get("subject"))
        return True
    if _circuit_open():
        logger.warning("Resend circuit breaker is open; skipping security alert dispatch.")
        return False
    try:
        ok, status_code, err_text = _post_resend_single(api_key, payload)
        if not ok:
            logger.warning("Resend alert API returned %s: %s", status_code, err_text)
        return ok
    except Exception as exc:
        logger.error("Failed to dispatch Resend security alert email: %s", exc)
        return False


def send_otp_email(
    settings: Settings | None,
    *,
    recipient_email: str,
    user_name: str | None,
    otp_code: str,
    ttl_seconds: int = 120,
    ip_address: str | None = None,
    location_label: str | None = None,
    device_summary: str | None = None,
) -> tuple[bool, str | None]:
    """Synchronously send the verification code strictly to the staff user's registered inbox."""
    if _outbound_emails_disabled(settings):
        logger.info("[STAGING] Suppressed OTP email to %s", recipient_email)
        return True, None
    api_key, from_email = _resolve_resend_credentials(settings)
    if not api_key:
        logger.warning("RESEND_API_KEY missing; cannot deliver OTP to %s.", recipient_email)
        return False, "Email delivery service is not configured (RESEND_API_KEY missing)."
    if _circuit_open():
        return False, "Email delivery is temporarily throttled. Please retry shortly."

    safe_name = html.escape(user_name or "Team Member", quote=True)
    safe_code = html.escape(otp_code, quote=True)
    myt_str = _format_myt()
    table_html = _render_kv_table(
        [
            ("Time", html.escape(myt_str, quote=True), False),
            ("IP Address", html.escape(ip_address or "Unknown", quote=True), True),
            ("Location", html.escape(location_label or "Unknown", quote=True), False),
            ("Device", html.escape(device_summary or "Unknown", quote=True), False),
        ]
    )
    body_html = (
        '<div style="margin: 0 0 20px 0; padding: 18px 0; border-top: 1px solid #e5e5ea; border-bottom: 1px solid #e5e5ea;">'
        f'<div style="font-family: {_FONT_MONO}; font-size: 24px; font-weight: 600; letter-spacing: 0.2em; color: #1b1717;">{safe_code}</div>'
        "</div>"
        f"{table_html}"
    )
    ttl_int = max(1, int(ttl_seconds))
    if ttl_int % 60 == 0:
        mins = ttl_int // 60
        ttl_label = f"{mins} minute" if mins == 1 else f"{mins} minutes"
    else:
        ttl_label = f"{ttl_int} seconds"
    html_body, attachments = _render_branded_email(
        title="Verification code",
        intro_html=f"Hi {safe_name}, enter the code below to complete your sign-in. It expires in {ttl_label}.",
        body_html=body_html,
        footer_note="Do not share this code with anyone. If you did not request it, ignore this email and inform an administrator.",
    )
    payload: dict[str, Any] = {
        "from": from_email,
        "to": [recipient_email],
        "subject": f"RiskLocker verification code: {otp_code}",
        "html": html_body,
    }
    if attachments:
        payload["attachments"] = attachments
    try:
        ok, status_code, err_text = _post_resend_single(api_key, payload)
        if ok:
            logger.info("Verification code delivered to %s", recipient_email)
            return True, None
        logger.warning("Resend OTP delivery returned status %s: %s", status_code, err_text)
        return False, "Failed to deliver verification code."
    except Exception as exc:
        logger.error("Exception delivering verification code to %s: %s", recipient_email, exc)
        return False, "Email delivery error while sending verification code."


def send_signin_attempt_alert_batch(
    settings: Settings | None,
    *,
    recipients: list[str],
    actor_name: str | None,
    actor_email: str,
    actor_role: str,
    google_email: str | None = None,
    ip_address: str | None = None,
    location_label: str | None = None,
    isp: str | None = None,
    device_summary: str | None = None,
    user_agent: str | None = None,
    gps_lat: float | None = None,
    gps_lng: float | None = None,
    gps_ip_distance_km: float | None = None,
    anomalies: list[str] | None = None,
    failure_reason: str = "Verification was not completed",
    attempt_time_utc: datetime | None = None,
) -> bool:
    """Alert configured recipients + actor when Google sign-in does not complete OTP verification."""
    _ = user_agent
    api_key, from_email = _resolve_resend_credentials(settings)
    targets = _dedupe_emails(recipients)
    if not api_key or not targets:
        return False

    myt_str = _format_myt(attempt_time_utc)
    anomaly_list = [str(a) for a in (anomalies or []) if a]
    account_str = actor_email if not google_email else f"{actor_email} · {google_email}"
    ip_net = ip_address or "Unknown"
    if isp:
        ip_net = f"{ip_net} · {isp}"

    table_html = _render_kv_table(
        [
            ("User", html.escape(f"{actor_name or actor_email} ({actor_role})", quote=True), False),
            ("Account", html.escape(account_str, quote=True), False),
            ("Time", html.escape(myt_str, quote=True), False),
            ("IP & Network", html.escape(ip_net, quote=True), True),
            ("Location", html.escape(location_label or "Unknown", quote=True), False),
            ("Coordinates", _coords_html(gps_lat, gps_lng, gps_ip_distance_km), True),
            ("Device", html.escape(device_summary or "Unknown", quote=True), False),
        ]
    )
    body_html = f"{_render_anomaly_list(anomaly_list)}{table_html}"
    actor_label = html.escape(actor_name or actor_email, quote=True)
    html_body, attachments = _render_branded_email(
        title="Sign-in attempt not completed",
        intro_html=(
            f"{actor_label} started signing in but did not complete verification "
            f"({html.escape(failure_reason, quote=True)}). No session was created."
        ),
        body_html=body_html,
        footer_note="No action is required if this was expected. Otherwise, review recent activity in Security Settings.",
        critical=bool(anomaly_list),
    )
    prefix = "[Review Required] " if anomaly_list else ""
    subject = f"{prefix}Sign-in attempt not completed: {actor_name or actor_email}"
    payload: dict[str, Any] = {"from": from_email, "to": targets, "subject": subject, "html": html_body}
    if attachments:
        payload["attachments"] = attachments
    return _post_resend_group(api_key, payload)


def send_login_alert_batch(
    settings: Settings | None,
    *,
    recipients: list[str],
    actor_name: str | None,
    actor_email: str,
    actor_role: str,
    google_email: str | None = None,
    ip_address: str | None = None,
    location_label: str | None = None,
    isp: str | None = None,
    device_summary: str | None = None,
    user_agent: str | None = None,
    gps_lat: float | None = None,
    gps_lng: float | None = None,
    gps_ip_distance_km: float | None = None,
    anomalies: list[str] | None = None,
    login_time_utc: datetime | None = None,
) -> bool:
    """Dispatch single consolidated login notification to actor (if enabled) + configured recipients."""
    _ = user_agent
    api_key, from_email = _resolve_resend_credentials(settings)
    targets = _dedupe_emails(recipients)
    if not api_key or not targets:
        return False

    myt_str = _format_myt(login_time_utc)
    anomaly_list = [str(a) for a in (anomalies or []) if a]
    account_str = actor_email if not google_email else f"{actor_email} · {google_email}"
    ip_net = ip_address or "Unknown"
    if isp:
        ip_net = f"{ip_net} · {isp}"

    table_html = _render_kv_table(
        [
            ("User", html.escape(f"{actor_name or actor_email} ({actor_role})", quote=True), False),
            ("Account", html.escape(account_str, quote=True), False),
            ("Time", html.escape(myt_str, quote=True), False),
            ("IP & Network", html.escape(ip_net, quote=True), True),
            ("Location", html.escape(location_label or "Unknown", quote=True), False),
            ("Coordinates", _coords_html(gps_lat, gps_lng, gps_ip_distance_km), True),
            ("Device", html.escape(device_summary or "Unknown", quote=True), False),
        ]
    )
    body_html = f"{_render_anomaly_list(anomaly_list)}{table_html}"
    actor_label = html.escape(actor_name or actor_email, quote=True)
    html_body, attachments = _render_branded_email(
        title="New sign-in recorded",
        intro_html=f"{actor_label} signed in to the RiskLocker portal.",
        body_html=body_html,
        footer_note="If this sign-in is unrecognized, revoke the active session in Security Settings.",
        critical=bool(anomaly_list),
    )
    prefix = "[Review Required] " if anomaly_list else ""
    subject = f"{prefix}Sign-in recorded: {actor_name or actor_email}"
    payload: dict[str, Any] = {"from": from_email, "to": targets, "subject": subject, "html": html_body}
    if attachments:
        payload["attachments"] = attachments
    return _post_resend_group(api_key, payload)


def send_intrusion_alert(
    settings: Settings | None,
    *,
    recipients: list[str],
    event_type: str,
    attempted_email: str | None,
    ip_address: str | None,
    location_label: str | None = None,
    isp: str | None = None,
    device_summary: str | None = None,
    user_agent: str | None = None,
    gps_lat: float | None = None,
    gps_lng: float | None = None,
    details: str | None = None,
    bypass_throttle: bool = False,
) -> bool:
    """Dispatch throttled critical security alert to configured alert recipients."""
    api_key, from_email = _resolve_resend_credentials(settings)
    targets = _dedupe_emails(recipients)
    if not api_key or not targets:
        return False

    t_key = (str(event_type or "intrusion"), str(ip_address or "unknown"), str(attempted_email or "").lower())
    now_mono = time.monotonic()
    if not bypass_throttle:
        with _STATE_LOCK:
            last_sent = _INTRUSION_THROTTLE.get(t_key)
            if last_sent is not None and (now_mono - last_sent) < _INTRUSION_COOLDOWN_SECONDS:
                return False
            if len(_INTRUSION_THROTTLE) >= _THROTTLE_MAX_KEYS:
                _INTRUSION_THROTTLE.pop(next(iter(_INTRUSION_THROTTLE)), None)
            _INTRUSION_THROTTLE[t_key] = now_mono

    myt_str = _format_myt()
    ip_net = ip_address or "Unknown"
    if isp:
        ip_net = f"{ip_net} · {isp}"
    attempted_html = f'<span style="color: #ed1c24; font-weight: 600;">{html.escape(attempted_email or "N/A", quote=True)}</span>'
    table_html = _render_kv_table(
        [
            ("Attempted Account", attempted_html, False),
            ("Time", html.escape(myt_str, quote=True), False),
            ("IP & Network", html.escape(ip_net, quote=True), True),
            ("Location", html.escape(location_label or "Unknown", quote=True), False),
            ("Coordinates", _coords_html(gps_lat, gps_lng), True),
            ("Device", html.escape(device_summary or "Unknown", quote=True), False),
            ("User-Agent", html.escape(user_agent or "Unknown", quote=True), True),
        ]
    )
    is_unauth_google = event_type == "unauthorized_google_account"
    alert_title = "Unauthorized sign-in attempt blocked" if is_unauth_google else "Security alert"
    intro_text = (
        "An unrecognized account attempted to sign in and was blocked before verification."
        if is_unauth_google
        else html.escape(details or "An unauthorized or suspicious access attempt was blocked.", quote=True)
    )
    html_body, attachments = _render_branded_email(
        title=alert_title,
        intro_html=intro_text,
        body_html=table_html,
        footer_note="This event has been recorded in Security Settings.",
        critical=True,
    )
    subject = (
        f"Unauthorized sign-in attempt blocked: {attempted_email or ip_address or 'Unknown'}"
        if is_unauth_google
        else f"Security alert: {event_type} ({attempted_email or ip_address or 'Unknown'})"
    )
    payload: dict[str, Any] = {"from": from_email, "to": targets, "subject": subject, "html": html_body}
    if attachments:
        payload["attachments"] = attachments
    return _post_resend_group(api_key, payload)


def send_onboarding_notification(
    settings: Settings | None,
    *,
    recipient_email: str,
    user_name: str | None,
    google_email: str,
    otp_email: str,
    role: str,
    login_url: str,
) -> tuple[bool, str | None]:
    """Notify an approved staff member of their portal sign-in details."""
    _ = role
    api_key, from_email = _resolve_resend_credentials(settings)
    if not api_key:
        return False, "RESEND_API_KEY is not configured."
    safe_name = html.escape(user_name or "Team Member", quote=True)
    portal_link = (
        f'<a href="{html.escape(login_url, quote=True)}" style="color: #1b1717; text-decoration: underline;">'
        f"{html.escape(login_url, quote=True)}</a>"
    )
    table_html = _render_kv_table(
        [
            ("Portal", portal_link, False),
            ("Sign-in Account", html.escape(google_email, quote=True), False),
            ("Verification Inbox", html.escape(otp_email, quote=True), False),
        ]
    )
    html_body, attachments = _render_branded_email(
        title="Your portal access is ready",
        intro_html=f"Hi {safe_name}, your RiskLocker portal account is ready with the sign-in details below.",
        body_html=table_html,
        footer_note="Sign in using your assigned account above and allow location access when prompted.",
    )
    payload: dict[str, Any] = {
        "from": from_email,
        "to": [recipient_email],
        "subject": "Your RiskLocker portal access",
        "html": html_body,
    }
    if attachments:
        payload["attachments"] = attachments
    try:
        ok, status_code, err_text = _post_resend_single(api_key, payload)
        if ok:
            return True, None
        return False, f"Resend returned HTTP {status_code}: {err_text}"
    except Exception as exc:
        return False, str(exc)


def send_login_alert(
    user_email: str,
    ip_address: str | None,
    user_agent: str | None,
    timestamp: str | None = None,
    *,
    location: str | None = None,
    isp: str | None = None,
    device_summary: str | None = None,
    anomalies: list[str] | None = None,
) -> bool:
    """Backwards-compatible single-recipient login alert wrapper using DESIGN-SYSTEM.md formatting."""
    api_key = os.getenv("RESEND_API_KEY", "").strip()
    recipient = os.getenv("SECURITY_ALERT_EMAIL", "system@risklocker.com").strip()
    from_email = os.getenv("RESEND_FROM_EMAIL", _DEFAULT_FROM).strip()
    if not api_key:
        logger.info("RESEND_API_KEY is not configured. Security login alert for %s skipped.", user_email)
        return False

    myt_str = timestamp or _format_myt()
    anomaly_list = [str(a) for a in (anomalies or []) if a]
    ip_net = ip_address or "Unknown"
    if isp:
        ip_net = f"{ip_net} · {isp}"
    table_html = _render_kv_table(
        [
            ("Account", html.escape(str(user_email or "Unknown"), quote=True), False),
            ("Time", html.escape(str(myt_str), quote=True), False),
            ("IP & Network", html.escape(ip_net, quote=True), True),
            ("Location", html.escape(str(location or "Unknown"), quote=True), False),
            ("Device", html.escape(str(device_summary or "Unknown"), quote=True), False),
            ("User-Agent", html.escape(str(user_agent or "Unknown"), quote=True), True),
        ]
    )
    body_html = f"{_render_anomaly_list(anomaly_list)}{table_html}"
    html_body, attachments = _render_branded_email(
        title="New sign-in recorded",
        intro_html=f"{html.escape(str(user_email or 'Unknown'), quote=True)} signed in to the RiskLocker portal.",
        body_html=body_html,
        footer_note="If this sign-in is unrecognized, revoke the active session in Security Settings.",
        critical=bool(anomaly_list),
    )
    prefix = "[Review Required] " if anomaly_list else ""
    payload: dict[str, Any] = {
        "from": from_email,
        "to": [recipient],
        "subject": f"{prefix}Sign-in recorded: {user_email}",
        "html": html_body,
    }
    if attachments:
        payload["attachments"] = attachments
    try:
        ok, status_code, err_text = _post_resend_single(api_key, payload)
        if ok:
            return True
        logger.warning("Resend API returned status %s: %s", status_code, err_text)
        return False
    except Exception as exc:
        logger.error("Failed to dispatch Resend login alert: %s", exc)
        return False
