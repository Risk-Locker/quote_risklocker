"""Resend transactional email engine: synchronous Outlook OTP, batch login alerts, and throttled intrusion alerts."""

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
from app.models.enums import AccountStatus, Role
from app.models.tables import User

logger = logging.getLogger(__name__)

_MYT_TZ = timezone(timedelta(hours=8))
_DEFAULT_FROM = "RiskLocker Security <no-reply@quote.risklocker.com>"
_BRAND_LOGO_URL = "https://quote.risklocker.com/assets/brand/logo-black.png"
_BRAND_LOGO_CID = "risklocker-logo"
_BRAND_LOGO_CACHE: dict[str, str] | None = None
_BRAND_LOGO_CHECKED = False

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


def _format_myt_and_utc(dt: datetime | None = None) -> tuple[str, str]:
    now = dt or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    myt = now.astimezone(_MYT_TZ).strftime("%d/%m/%Y, %H:%M:%S MYT (UTC+8)")
    utc = now.astimezone(timezone.utc).strftime("%d/%m/%Y, %H:%M:%S UTC")
    return myt, utc


def _load_brand_logo_attachment() -> dict[str, str] | None:
    """Load the RiskLocker PNG logo once as a Resend inline CID attachment so Outlook renders it immediately."""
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


def _render_branded_email(
    *,
    section_label: str,
    accent_color: str,
    title: str,
    intro_html: str,
    body_html: str,
    footer_note: str,
    divider_color: str = "#111827",
) -> tuple[str, list[dict[str, str]]]:
    """Render a clean flat corporate RiskLocker email with inline CID logo and zero pills or boxes."""
    logo_att = _load_brand_logo_attachment()
    logo_src = f"cid:{_BRAND_LOGO_CID}" if logo_att else _BRAND_LOGO_URL
    attachments = [logo_att] if logo_att else []
    html_doc = f"""
    <div style="background-color: #ffffff; padding: 24px 16px; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Arial, sans-serif; color: #111827;">
      <div style="max-width: 600px; margin: 0 auto; background-color: #ffffff;">
        <div style="padding: 0 0 14px 0; border-bottom: 2px solid {divider_color};">
          <img src="{logo_src}" alt="RiskLocker" height="28" style="display: block; height: 28px; width: auto; border: 0;" />
        </div>
        <div style="padding: 20px 0;">
          <p style="margin: 0 0 6px 0; font-size: 11px; font-weight: 700; letter-spacing: 0.08em; text-transform: uppercase; color: {accent_color};">{html.escape(section_label, quote=True)}</p>
          <h2 style="margin: 0 0 12px 0; font-size: 19px; font-weight: 700; line-height: 1.3; color: #111827;">{html.escape(title, quote=True)}</h2>
          <p style="margin: 0 0 18px 0; font-size: 14px; line-height: 1.55; color: #374151;">{intro_html}</p>
          {body_html}
          <p style="margin: 18px 0 0 0; font-size: 12.5px; line-height: 1.5; color: #4b5563;">{html.escape(footer_note, quote=True)}</p>
        </div>
        <div style="padding: 14px 0 0 0; border-top: 1px solid #e5e7eb; font-size: 11px; line-height: 1.5; color: #6b7280;">
          RiskLocker Sdn Bhd · 202301041962 (1535879-U) · Internal Portal: quote.risklocker.com · Asia/Kuala_Lumpur (MYT)
        </div>
      </div>
    </div>
    """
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
    """Return active Dev and Admin Outlook alert emails as plain strings (detach-safe)."""
    rows = db.scalars(
        select(User).where(
            User.status == AccountStatus.ACTIVE.value,
            User.role.in_([Role.DEV.value, Role.ADMIN.value]),
        )
    ).all()
    return _dedupe_emails(
        (getattr(u, "alert_email", None) or getattr(u, "otp_email", None) or u.email)
        for u in rows
    )


def collect_login_alert_recipients(db: Session, actor: User) -> list[str]:
    """Return [actor alert/otp/email] + [all active Dev & Admin alert emails], deduplicated."""
    actor_email = getattr(actor, "alert_email", None) or getattr(actor, "otp_email", None) or actor.email
    return _dedupe_emails([actor_email, *collect_privileged_alert_recipients(db)])


def _post_resend_single(api_key: str, payload: dict[str, Any]) -> tuple[bool, int, str]:
    with httpx.Client(timeout=10.0) as client:
        resp = client.post(
            "https://api.resend.com/emails",
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json=payload,
        )
    if resp.status_code in {429, 402}:
        _trip_circuit_breaker(300.0)
    return resp.status_code in {200, 201}, resp.status_code, getattr(resp, "text", "")


def _post_resend_batch(api_key: str, payloads: list[dict[str, Any]]) -> bool:
    if not payloads:
        return False
    if _circuit_open():
        logger.warning("Resend circuit breaker is open; skipping batch dispatch of %d alert(s).", len(payloads))
        return False
    success = True
    try:
        with httpx.Client(timeout=12.0) as client:
            for i in range(0, len(payloads), 100):
                chunk = payloads[i : i + 100]
                resp = client.post(
                    "https://api.resend.com/emails/batch",
                    headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                    json=chunk,
                )
                if resp.status_code in {429, 402}:
                    _trip_circuit_breaker(300.0)
                    logger.warning("Resend quota/rate limit (%s); tripped 300s circuit breaker.", resp.status_code)
                    return False
                if resp.status_code not in {200, 201}:
                    logger.warning("Resend batch API returned %s: %s", resp.status_code, resp.text)
                    success = False
        return success
    except Exception as exc:
        logger.error("Failed to dispatch Resend batch email: %s", exc)
        return False


def _post_resend_group(api_key: str, payload: dict[str, Any]) -> bool:
    """Send one alert to internal targets via /emails so inline CID logo attachments are supported."""
    if not payload.get("to"):
        return False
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
    ttl_seconds: int = 60,
    ip_address: str | None = None,
    location_label: str | None = None,
    device_summary: str | None = None,
) -> tuple[bool, str | None]:
    """Synchronously send the 8-digit OTP code strictly to the user's Outlook otp_email."""
    api_key, from_email = _resolve_resend_credentials(settings)
    if not api_key:
        logger.warning("RESEND_API_KEY missing; cannot deliver Outlook OTP to %s.", recipient_email)
        return False, "Email delivery service is not configured (RESEND_API_KEY missing)."
    if _circuit_open():
        return False, "Email delivery is temporarily throttled. Please retry shortly."

    safe_name = html.escape(user_name or "Team Member", quote=True)
    safe_code = html.escape(otp_code, quote=True)
    safe_ip = html.escape(ip_address or "Unknown IP", quote=True)
    safe_loc = html.escape(location_label or "Unknown Location", quote=True)
    safe_dev = html.escape(device_summary or "Unknown Device", quote=True)
    myt_str, utc_str = _format_myt_and_utc()

    body_html = f"""
      <div style="margin: 18px 0; padding: 16px 0; border-top: 1px solid #e5e7eb; border-bottom: 1px solid #e5e7eb; text-align: left;">
        <div style="font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.08em; color: #6b7280; margin-bottom: 6px;">Verification Code</div>
        <div style="font-family: 'Courier New', monospace; font-size: 30px; font-weight: 700; letter-spacing: 6px; color: #111827;">{safe_code}</div>
      </div>
      <table style="width: 100%; border-collapse: collapse; font-size: 13px; color: #374151; margin-top: 8px;">
        <tr><td style="padding: 7px 0; font-weight: 600; color: #4b5563; width: 150px; border-bottom: 1px solid #f3f4f6;">Time (MYT):</td><td style="padding: 7px 0; border-bottom: 1px solid #f3f4f6;">{html.escape(myt_str, quote=True)}</td></tr>
        <tr><td style="padding: 7px 0; font-weight: 600; color: #4b5563; border-bottom: 1px solid #f3f4f6;">Time (UTC):</td><td style="padding: 7px 0; border-bottom: 1px solid #f3f4f6;">{html.escape(utc_str, quote=True)}</td></tr>
        <tr><td style="padding: 7px 0; font-weight: 600; color: #4b5563; border-bottom: 1px solid #f3f4f6;">IP Address:</td><td style="padding: 7px 0; font-family: monospace; border-bottom: 1px solid #f3f4f6;">{safe_ip}</td></tr>
        <tr><td style="padding: 7px 0; font-weight: 600; color: #4b5563; border-bottom: 1px solid #f3f4f6;">Location:</td><td style="padding: 7px 0; border-bottom: 1px solid #f3f4f6;">{safe_loc}</td></tr>
        <tr><td style="padding: 7px 0; font-weight: 600; color: #4b5563;">Device:</td><td style="padding: 7px 0;">{safe_dev}</td></tr>
      </table>
    """
    html_body, attachments = _render_branded_email(
        section_label="Verification Code",
        accent_color="#b91c1c",
        title="Sign-In Verification Code",
        intro_html=(
            f"Hello <strong>{safe_name}</strong>, enter this code within "
            f"<strong>{int(ttl_seconds)} seconds</strong> to complete your sign-in. Do not share it with anyone."
        ),
        body_html=body_html,
        footer_note="If you did not try to sign in, close the window and notify RiskLocker Admin/Dev immediately.",
    )

    payload: dict[str, Any] = {
        "from": from_email,
        "to": [recipient_email],
        "subject": f"RiskLocker Verification Code ({otp_code}) — Expires in {int(ttl_seconds)}s",
        "html": html_body,
    }
    if attachments:
        payload["attachments"] = attachments
    try:
        ok, status_code, err_text = _post_resend_single(api_key, payload)
        if ok:
            logger.info("Outlook OTP delivered to %s", recipient_email)
            return True, None
        logger.warning("Resend OTP delivery returned status %s: %s", status_code, err_text)
        return False, "Failed to deliver Outlook OTP code."
    except Exception as exc:
        logger.error("Exception delivering Outlook OTP to %s: %s", recipient_email, exc)
        return False, "Email delivery error while sending verification code."


def _build_gps_pin_row(
    gps_lat: float | None,
    gps_lng: float | None,
    gps_ip_distance_km: float | None = None,
) -> str:
    if gps_lat is None or gps_lng is None:
        return ""
    maps_url = f"https://maps.google.com/?q={gps_lat:.6f},{gps_lng:.6f}"
    dist_note = f" (GPS/IP distance: {gps_ip_distance_km:.1f} km)" if gps_ip_distance_km is not None else ""
    return (
        f'<tr><td style="padding: 8px; font-weight: bold; color: #475569; border-bottom: 1px solid #f1f5f9;">Live GPS Pin:</td>'
        f'<td style="padding: 8px; border-bottom: 1px solid #f1f5f9;"><a href="{html.escape(maps_url, quote=True)}" style="color: #b91c1c; font-weight: 600;">{gps_lat:.5f}, {gps_lng:.5f}</a>{html.escape(dist_note, quote=True)}</td></tr>'
    )


def send_oauth_signin_notice_batch(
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
    otp_ttl_seconds: int = 60,
    login_time_utc: datetime | None = None,
) -> bool:
    """Email #1: Notify actor + all active Admins & Devs right after Google OAuth passes and OTP is issued."""
    api_key, from_email = _resolve_resend_credentials(settings)
    targets = _dedupe_emails(recipients)
    if not api_key or not targets:
        return False

    myt_str, utc_str = _format_myt_and_utc(login_time_utc)
    anomaly_list = [str(a) for a in (anomalies or []) if a]
    maps_row = _build_gps_pin_row(gps_lat, gps_lng, gps_ip_distance_km)
    anomaly_banner = ""
    if anomaly_list:
        items_html = "".join(f"<li>{html.escape(a, quote=True)}</li>" for a in anomaly_list)
        anomaly_banner = (
            '<div style="margin: 0 0 16px 0; padding: 2px 0 2px 12px; border-left: 3px solid #dc2626; color: #991b1b; font-size: 13px;">'
            f"<strong>Risk Signals Detected:</strong><ul style='margin: 4px 0 0 18px; padding: 0;'>{items_html}</ul></div>"
        )

    body_html = f"""
      {anomaly_banner}
      <table style="width: 100%; border-collapse: collapse; font-size: 13px; color: #111827;">
        <tr><td style="padding: 8px 0; font-weight: 600; color: #4b5563; width: 150px; border-bottom: 1px solid #e5e7eb;">Staff Member:</td><td style="padding: 8px 0; border-bottom: 1px solid #e5e7eb;">{html.escape(actor_name or actor_email, quote=True)} ({html.escape(actor_role, quote=True)})</td></tr>
        <tr><td style="padding: 8px 0; font-weight: 600; color: #4b5563; border-bottom: 1px solid #e5e7eb;">Account / Google:</td><td style="padding: 8px 0; border-bottom: 1px solid #e5e7eb;">{html.escape(actor_email, quote=True)}{(" · " + html.escape(google_email, quote=True)) if google_email else ""}</td></tr>
        <tr><td style="padding: 8px 0; font-weight: 600; color: #4b5563; border-bottom: 1px solid #e5e7eb;">Client IP / ISP:</td><td style="padding: 8px 0; font-family: monospace; border-bottom: 1px solid #e5e7eb;">{html.escape(ip_address or "Unknown", quote=True)} · {html.escape(isp or "Unknown ISP", quote=True)}</td></tr>
        <tr><td style="padding: 8px 0; font-weight: 600; color: #4b5563; border-bottom: 1px solid #e5e7eb;">City / Region:</td><td style="padding: 8px 0; border-bottom: 1px solid #e5e7eb;">{html.escape(location_label or "Unknown", quote=True)}</td></tr>
        {maps_row}
        <tr><td style="padding: 8px 0; font-weight: 600; color: #4b5563; border-bottom: 1px solid #e5e7eb;">Device:</td><td style="padding: 8px 0; border-bottom: 1px solid #e5e7eb;">{html.escape(device_summary or "Unknown", quote=True)}</td></tr>
        <tr><td style="padding: 8px 0; font-weight: 600; color: #4b5563; border-bottom: 1px solid #e5e7eb;">Attempt Time (MYT):</td><td style="padding: 8px 0; border-bottom: 1px solid #e5e7eb;">{html.escape(myt_str, quote=True)}</td></tr>
        <tr><td style="padding: 8px 0; font-weight: 600; color: #4b5563; border-bottom: 1px solid #e5e7eb;">Attempt Time (UTC):</td><td style="padding: 8px 0; border-bottom: 1px solid #e5e7eb;">{html.escape(utc_str, quote=True)}</td></tr>
        <tr><td style="padding: 8px 0; font-weight: 600; color: #4b5563;">User-Agent:</td><td style="padding: 8px 0; font-size: 11px; font-family: monospace; word-break: break-all;">{html.escape(user_agent or "Unknown", quote=True)}</td></tr>
      </table>
    """
    html_body, attachments = _render_branded_email(
        section_label="Sign-In Notice · Awaiting OTP",
        accent_color="#b45309",
        title="Staff Google Sign-In Initiated",
        intro_html=(
            f"<strong>{html.escape(actor_name or actor_email, quote=True)}</strong> passed Google verification and received a "
            f"{int(otp_ttl_seconds)}-second Outlook verification code. A separate confirmation notice is sent only after OTP entry."
        ),
        body_html=body_html,
        footer_note="If unexpected, revoke active sessions or block the IP in Security & Access Monitor (/settings/security).",
        divider_color="#b45309" if anomaly_list else "#111827",
    )
    prefix = "[HIGH RISK Sign-In Notice]" if anomaly_list else "[Sign-In Notice]"
    subject = f"{prefix} Google Verified (Awaiting OTP): {actor_name or actor_email} ({ip_address or 'Unknown IP'})"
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
    """Email #3: Dispatch individualized login confirmed audit emails after OTP succeeds."""
    api_key, from_email = _resolve_resend_credentials(settings)
    targets = _dedupe_emails(recipients)
    if not api_key or not targets:
        return False

    myt_str, utc_str = _format_myt_and_utc(login_time_utc)
    anomaly_list = [str(a) for a in (anomalies or []) if a]
    subject_prefix = "[HIGH RISK Login Confirmed]" if anomaly_list else "[Login Confirmed]"
    maps_row = _build_gps_pin_row(gps_lat, gps_lng, gps_ip_distance_km)
    anomaly_banner = ""
    if anomaly_list:
        items_html = "".join(f"<li>{html.escape(a, quote=True)}</li>" for a in anomaly_list)
        anomaly_banner = (
            '<div style="margin: 0 0 16px 0; padding: 2px 0 2px 12px; border-left: 3px solid #dc2626; color: #991b1b; font-size: 13px;">'
            f"<strong>Risk Signals Detected:</strong><ul style='margin: 4px 0 0 18px; padding: 0;'>{items_html}</ul></div>"
        )

    body_html = f"""
      {anomaly_banner}
      <table style="width: 100%; border-collapse: collapse; font-size: 13px; color: #111827;">
        <tr><td style="padding: 8px 0; font-weight: 600; color: #4b5563; width: 150px; border-bottom: 1px solid #e5e7eb;">Staff Member:</td><td style="padding: 8px 0; border-bottom: 1px solid #e5e7eb;">{html.escape(actor_name or actor_email, quote=True)} ({html.escape(actor_role, quote=True)})</td></tr>
        <tr><td style="padding: 8px 0; font-weight: 600; color: #4b5563; border-bottom: 1px solid #e5e7eb;">Account / Google:</td><td style="padding: 8px 0; border-bottom: 1px solid #e5e7eb;">{html.escape(actor_email, quote=True)}{(" · " + html.escape(google_email, quote=True)) if google_email else ""}</td></tr>
        <tr><td style="padding: 8px 0; font-weight: 600; color: #4b5563; border-bottom: 1px solid #e5e7eb;">Client IP / ISP:</td><td style="padding: 8px 0; font-family: monospace; border-bottom: 1px solid #e5e7eb;">{html.escape(ip_address or "Unknown", quote=True)} · {html.escape(isp or "Unknown ISP", quote=True)}</td></tr>
        <tr><td style="padding: 8px 0; font-weight: 600; color: #4b5563; border-bottom: 1px solid #e5e7eb;">City / Region:</td><td style="padding: 8px 0; border-bottom: 1px solid #e5e7eb;">{html.escape(location_label or "Unknown", quote=True)}</td></tr>
        {maps_row}
        <tr><td style="padding: 8px 0; font-weight: 600; color: #4b5563; border-bottom: 1px solid #e5e7eb;">Device:</td><td style="padding: 8px 0; border-bottom: 1px solid #e5e7eb;">{html.escape(device_summary or "Unknown", quote=True)}</td></tr>
        <tr><td style="padding: 8px 0; font-weight: 600; color: #4b5563; border-bottom: 1px solid #e5e7eb;">Login Time (MYT):</td><td style="padding: 8px 0; border-bottom: 1px solid #e5e7eb;">{html.escape(myt_str, quote=True)}</td></tr>
        <tr><td style="padding: 8px 0; font-weight: 600; color: #4b5563; border-bottom: 1px solid #e5e7eb;">Login Time (UTC):</td><td style="padding: 8px 0; border-bottom: 1px solid #e5e7eb;">{html.escape(utc_str, quote=True)}</td></tr>
        <tr><td style="padding: 8px 0; font-weight: 600; color: #4b5563;">User-Agent:</td><td style="padding: 8px 0; font-size: 11px; font-family: monospace; word-break: break-all;">{html.escape(user_agent or "Unknown", quote=True)}</td></tr>
      </table>
    """
    html_body, attachments = _render_branded_email(
        section_label="Login Confirmed",
        accent_color="#065f46" if not anomaly_list else "#991b1b",
        title="Staff Sign-In Confirmed",
        intro_html=(
            f"<strong>{html.escape(actor_name or actor_email, quote=True)}</strong> completed Google + Outlook OTP verification "
            f"and started an active portal session."
        ),
        body_html=body_html,
        footer_note="If this sign-in was unauthorized, revoke the session immediately in Security & Access Monitor (/settings/security).",
        divider_color="#111827" if not anomaly_list else "#dc2626",
    )

    subject = f"{subject_prefix} Staff Login: {actor_name or actor_email} ({ip_address or 'Unknown IP'})"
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
    """Dispatch throttled critical intrusion / hijack / unauthorized Google alert to Dev & Admin."""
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

    myt_str, utc_str = _format_myt_and_utc()
    maps_row = _build_gps_pin_row(gps_lat, gps_lng)
    body_html = f"""
      <table style="width: 100%; border-collapse: collapse; font-size: 13px; color: #111827;">
        <tr><td style="padding: 8px 0; font-weight: 600; color: #4b5563; width: 150px; border-bottom: 1px solid #e5e7eb;">Attempted Email:</td><td style="padding: 8px 0; font-weight: 700; color: #991b1b; border-bottom: 1px solid #e5e7eb;">{html.escape(attempted_email or "N/A", quote=True)}</td></tr>
        <tr><td style="padding: 8px 0; font-weight: 600; color: #4b5563; border-bottom: 1px solid #e5e7eb;">Source IP / ISP:</td><td style="padding: 8px 0; font-family: monospace; border-bottom: 1px solid #e5e7eb;">{html.escape(ip_address or "Unknown", quote=True)} · {html.escape(isp or "Unknown ISP", quote=True)}</td></tr>
        <tr><td style="padding: 8px 0; font-weight: 600; color: #4b5563; border-bottom: 1px solid #e5e7eb;">City / Location:</td><td style="padding: 8px 0; border-bottom: 1px solid #e5e7eb;">{html.escape(location_label or "Unknown", quote=True)}</td></tr>
        {maps_row}
        <tr><td style="padding: 8px 0; font-weight: 600; color: #4b5563; border-bottom: 1px solid #e5e7eb;">Device:</td><td style="padding: 8px 0; border-bottom: 1px solid #e5e7eb;">{html.escape(device_summary or "Unknown", quote=True)}</td></tr>
        <tr><td style="padding: 8px 0; font-weight: 600; color: #4b5563; border-bottom: 1px solid #e5e7eb;">Time (MYT):</td><td style="padding: 8px 0; border-bottom: 1px solid #e5e7eb;">{html.escape(myt_str, quote=True)}</td></tr>
        <tr><td style="padding: 8px 0; font-weight: 600; color: #4b5563; border-bottom: 1px solid #e5e7eb;">Time (UTC):</td><td style="padding: 8px 0; border-bottom: 1px solid #e5e7eb;">{html.escape(utc_str, quote=True)}</td></tr>
        <tr><td style="padding: 8px 0; font-weight: 600; color: #4b5563;">User-Agent:</td><td style="padding: 8px 0; font-size: 11px; font-family: monospace; word-break: break-all;">{html.escape(user_agent or "Unknown", quote=True)}</td></tr>
      </table>
    """
    html_body, attachments = _render_branded_email(
        section_label="Security Alert · Access Blocked",
        accent_color="#991b1b",
        title=f"Blocked Access Attempt ({event_type})",
        intro_html=html.escape(details or "An unauthorized or suspicious access attempt was blocked. No OTP code was issued.", quote=True),
        body_html=body_html,
        footer_note="Forensic IP, device, and location details are recorded in Security & Access Monitor (/settings/security).",
        divider_color="#dc2626",
    )
    subject = f"[CRITICAL Security Alert] {event_type}: {attempted_email or ip_address or 'Unknown'}"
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
    """Notify an approved staff member of their assigned Google OAuth account and Outlook OTP email."""
    api_key, from_email = _resolve_resend_credentials(settings)
    if not api_key:
        return False, "RESEND_API_KEY is not configured."
    safe_name = html.escape(user_name or "Team Member", quote=True)
    body_html = f"""
      <table style="width: 100%; border-collapse: collapse; font-size: 13px; margin: 12px 0; color: #111827;">
        <tr><td style="padding: 8px 0; font-weight: 600; color: #4b5563; width: 170px; border-bottom: 1px solid #e5e7eb;">Portal URL:</td><td style="padding: 8px 0; border-bottom: 1px solid #e5e7eb;"><a href="{html.escape(login_url, quote=True)}" style="color: #b91c1c; font-weight: 600;">{html.escape(login_url, quote=True)}</a></td></tr>
        <tr><td style="padding: 8px 0; font-weight: 600; color: #4b5563; border-bottom: 1px solid #e5e7eb;">1. Google Sign-In Email:</td><td style="padding: 8px 0; font-weight: 600; border-bottom: 1px solid #e5e7eb;">{html.escape(google_email, quote=True)}</td></tr>
        <tr><td style="padding: 8px 0; font-weight: 600; color: #4b5563;">2. Outlook OTP Email:</td><td style="padding: 8px 0; font-weight: 600;">{html.escape(otp_email, quote=True)}</td></tr>
      </table>
    """
    html_body, attachments = _render_branded_email(
        section_label="Staff Access Notice",
        accent_color="#111827",
        title="RiskLocker Portal Sign-In Details",
        intro_html=f"Hello <strong>{safe_name}</strong>, your RiskLocker account ({html.escape(role, quote=True)}) is enabled for Google sign-in and 8-digit Outlook verification:",
        body_html=body_html,
        footer_note="When clicking Continue with Google, allow browser location access and sign in using the Google email listed above.",
    )
    payload: dict[str, Any] = {
        "from": from_email,
        "to": [recipient_email],
        "subject": "RiskLocker Portal Sign-In Details",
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
    """Backwards-compatible single-recipient login security alert wrapper."""
    api_key = os.getenv("RESEND_API_KEY", "").strip()
    recipient = os.getenv("SECURITY_ALERT_EMAIL", "system@risklocker.com").strip()
    from_email = os.getenv("RESEND_FROM_EMAIL", _DEFAULT_FROM).strip()

    if not api_key:
        logger.info(
            "RESEND_API_KEY is not configured. Security login alert for %s (IP: %s) skipped.",
            user_email,
            ip_address,
        )
        return False

    ts = timestamp or datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    safe_email = html.escape(str(user_email or "Unknown"), quote=True)
    safe_ip = html.escape(str(ip_address or "Unknown IP"), quote=True)
    safe_ua = html.escape(str(user_agent or "Unknown Agent"), quote=True)
    safe_ts = html.escape(str(ts), quote=True)
    safe_location = html.escape(str(location or "Unknown Location"), quote=True)
    safe_isp = html.escape(str(isp or "Unknown Network"), quote=True)
    safe_device = html.escape(str(device_summary or "Unknown Device"), quote=True)

    anomaly_list = [str(a) for a in (anomalies or []) if a]
    subject_prefix = "[HIGH RISK Login Alert]" if anomaly_list else "[Security Alert]"
    anomaly_banner = ""
    if anomaly_list:
        items_html = "".join(f"<li>{html.escape(a, quote=True)}</li>" for a in anomaly_list)
        anomaly_banner = (
            f'<div style="margin-top: 14px; padding: 12px; border-radius: 6px; background-color: #fef2e2; border: 1px solid #fecaca; color: #991b1b; font-size: 13px;">'
            f'<strong>Risk Signals Detected:</strong><ul style="margin: 6px 0 0 18px; padding: 0;">{items_html}</ul></div>'
        )

    html_body = f"""
    <div style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Arial, sans-serif; max-width: 580px; margin: 0 auto; padding: 24px; border: 1px solid #e2e8f0; border-radius: 8px; background-color: #ffffff;">
      <h2 style="color: #0f172a; margin: 0 0 8px 0;">Successful Login Detected</h2>
      {anomaly_banner}
      <p>Account: {safe_email} · IP: {safe_ip} · Location: {safe_location} · ISP: {safe_isp} · Device: {safe_device} · Time: {safe_ts} · UA: {safe_ua}</p>
    </div>
    """
    payload = {
        "from": from_email,
        "to": [recipient],
        "subject": f"{subject_prefix} Successful Login Detected - {user_email}",
        "html": html_body,
    }
    try:
        ok, status_code, err_text = _post_resend_single(api_key, payload)
        if ok:
            return True
        logger.warning("Resend API returned status %s: %s", status_code, err_text)
        return False
    except Exception as exc:
        logger.error("Failed to dispatch Resend login alert: %s", exc)
        return False
