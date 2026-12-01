"""Security notification service for dispatching asynchronous security alerts."""

from __future__ import annotations

import html
import logging
import os
from datetime import datetime, timezone

import httpx

logger = logging.getLogger(__name__)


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
    """Dispatches a login security alert via the Resend API to the Master Admin."""
    api_key = os.getenv("RESEND_API_KEY", "").strip()
    recipient = os.getenv("SECURITY_ALERT_EMAIL", "system@risklocker.com").strip()
    from_email = os.getenv("RESEND_FROM_EMAIL", "RiskLocker Security <security@risklocker.com>").strip()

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
    anomaly_banner = ""
    subject_prefix = "[Security Alert]"
    if anomaly_list:
        subject_prefix = "[HIGH RISK Login Alert]"
        items_html = "".join(f"<li>{html.escape(a, quote=True)}</li>" for a in anomaly_list)
        anomaly_banner = f"""
        <div style="margin-top: 14px; padding: 12px; border-radius: 6px; background-color: #fef2f2; border: 1px solid #fecaca; color: #991b1b; font-size: 13px;">
            <strong>Risk Signals Detected:</strong>
            <ul style="margin: 6px 0 0 18px; padding: 0;">{items_html}</ul>
        </div>
        """

    html_body = f"""
    <div style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; max-width: 580px; margin: 0 auto; padding: 24px; border: 1px solid #e2e8f0; border-radius: 8px; background-color: #ffffff;">
        <div style="margin-bottom: 20px;">
            <span style="background-color: #fee2e2; color: #b91c1c; font-size: 11px; font-weight: bold; padding: 3px 8px; border-radius: 4px; text-transform: uppercase; letter-spacing: 0.05em;">Security Notice</span>
            <h2 style="color: #0f172a; margin: 12px 0 4px 0; font-size: 20px;">Successful Login Detected</h2>
            <p style="color: #64748b; font-size: 14px; margin: 0;">An authenticated login to RiskLocker was completed successfully.</p>
        </div>
        {anomaly_banner}
        <table style="width: 100%; border-collapse: collapse; margin-top: 16px; font-size: 13px;">
            <tr>
                <td style="padding: 10px; font-weight: bold; color: #475569; width: 130px; border-bottom: 1px solid #f1f5f9; background-color: #f8fafc;">User Account:</td>
                <td style="padding: 10px; color: #0f172a; border-bottom: 1px solid #f1f5f9; font-weight: 600;">{safe_email}</td>
            </tr>
            <tr>
                <td style="padding: 10px; font-weight: bold; color: #475569; border-bottom: 1px solid #f1f5f9; background-color: #f8fafc;">Client IP:</td>
                <td style="padding: 10px; color: #0f172a; border-bottom: 1px solid #f1f5f9; font-family: monospace;">{safe_ip}</td>
            </tr>
            <tr>
                <td style="padding: 10px; font-weight: bold; color: #475569; border-bottom: 1px solid #f1f5f9; background-color: #f8fafc;">City / Area:</td>
                <td style="padding: 10px; color: #0f172a; border-bottom: 1px solid #f1f5f9;">{safe_location}</td>
            </tr>
            <tr>
                <td style="padding: 10px; font-weight: bold; color: #475569; border-bottom: 1px solid #f1f5f9; background-color: #f8fafc;">Network / ISP:</td>
                <td style="padding: 10px; color: #0f172a; border-bottom: 1px solid #f1f5f9;">{safe_isp}</td>
            </tr>
            <tr>
                <td style="padding: 10px; font-weight: bold; color: #475569; border-bottom: 1px solid #f1f5f9; background-color: #f8fafc;">Device Profile:</td>
                <td style="padding: 10px; color: #0f172a; border-bottom: 1px solid #f1f5f9;">{safe_device}</td>
            </tr>
            <tr>
                <td style="padding: 10px; font-weight: bold; color: #475569; border-bottom: 1px solid #f1f5f9; background-color: #f8fafc;">Timestamp:</td>
                <td style="padding: 10px; color: #0f172a; border-bottom: 1px solid #f1f5f9;">{safe_ts}</td>
            </tr>
            <tr>
                <td style="padding: 10px; font-weight: bold; color: #475569; border-bottom: 1px solid #f1f5f9; background-color: #f8fafc;">User-Agent:</td>
                <td style="padding: 10px; color: #334155; font-size: 12px; font-family: monospace; border-bottom: 1px solid #f1f5f9; word-break: break-all;">{safe_ua}</td>
            </tr>
        </table>
        <div style="margin-top: 24px; padding-top: 16px; border-top: 1px solid #e2e8f0; font-size: 12px; color: #94a3b8;">
            <p style="margin: 0;">If you did not authorize this login, immediately open RiskLocker Security Monitor (/settings/security) to revoke all active sessions and update credentials.</p>
        </div>
    </div>
    """

    payload = {
        "from": from_email,
        "to": [recipient],
        "subject": f"{subject_prefix} Successful Login Detected - {user_email}",
        "html": html_body,
    }

    try:
        with httpx.Client(timeout=10.0) as client:
            resp = client.post(
                "https://api.resend.com/emails",
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
                json=payload,
            )
            if resp.status_code in {200, 201}:
                logger.info("Resend login alert dispatched to %s for %s", recipient, user_email)
                return True
            else:
                logger.warning("Resend API returned status %s: %s", resp.status_code, resp.text)
                return False
    except Exception as exc:
        logger.error("Failed to dispatch Resend login alert: %s", exc)
        return False
