"""Authentication, OAuth transaction, OTP challenge, CSRF, and signed device cookie helpers."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from typing import TYPE_CHECKING, Mapping

from app.core.security import csrf_token_for_session, keyed_hash

if TYPE_CHECKING:
    from fastapi import Request, Response
    from app.core.config import Settings


def _sign_device_id(device_id: str, secret: str) -> str:
    return hmac.new(
        secret.encode("utf-8"),
        f"device:{device_id}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def read_verified_device_token_hash_from_cookies(
    cookies: Mapping[str, str],
    settings: Settings,
) -> str | None:
    """Verify HMAC-signed persistent device cookie and return its salted hash, or None."""
    primary_name = getattr(settings, "effective_device_cookie_name", "rl_dev")
    raw_val = (cookies.get(primary_name) or cookies.get("rl_dev") or "").strip()
    if not raw_val or "." not in raw_val:
        return None
    device_id, sig = raw_val.split(".", 1)
    if not device_id or not sig:
        return None
    expected_sig = _sign_device_id(device_id, settings.auth_hash_secret)
    if not hmac.compare_digest(sig, expected_sig):
        return None
    return keyed_hash(device_id, settings.auth_hash_secret)


def read_verified_device_token_hash(request: Request, settings: Settings) -> str | None:
    return read_verified_device_token_hash_from_cookies(request.cookies, settings)


def ensure_device_token_cookie(
    request: Request,
    response: Response,
    settings: Settings,
) -> str:
    """Read verified device token cookie or issue a persistent 1-year HMAC-signed one."""
    existing_hash = read_verified_device_token_hash(request, settings)
    if existing_hash:
        return existing_hash
    device_id = secrets.token_urlsafe(24)
    signed_val = f"{device_id}.{_sign_device_id(device_id, settings.auth_hash_secret)}"
    response.set_cookie(
        key=getattr(settings, "effective_device_cookie_name", "rl_dev"),
        value=signed_val,
        max_age=365 * 24 * 3600,
        httponly=True,
        secure=settings.session_cookie_secure,
        samesite="lax",
        path="/",
    )
    return keyed_hash(device_id, settings.auth_hash_secret)


def set_session_cookies(response: Response, settings: Settings, raw_token: str, max_age: int) -> None:
    """Set canonical __Host- session cookie (in HTTPS) and double-submit CSRF cookie."""
    sess_name = getattr(settings, "effective_session_cookie_name", settings.session_cookie_name)
    csrf_name = getattr(settings, "effective_csrf_cookie_name", getattr(settings, "csrf_cookie_name", "risklocker_csrf"))
    response.set_cookie(
        key=sess_name,
        value=raw_token,
        max_age=max_age,
        httponly=True,
        secure=settings.session_cookie_secure,
        samesite="lax",
        path="/",
    )
    response.set_cookie(
        key=csrf_name,
        value=csrf_token_for_session(raw_token, settings.auth_hash_secret),
        max_age=max_age,
        httponly=False,
        secure=settings.session_cookie_secure,
        samesite="lax",
        path="/",
    )


def clear_session_cookies(response: Response, settings: Settings) -> None:
    """Clear both canonical and fallback session/CSRF cookies."""
    sess_names = {
        settings.session_cookie_name,
        getattr(settings, "effective_session_cookie_name", settings.session_cookie_name),
    }
    csrf_names = {
        getattr(settings, "csrf_cookie_name", "risklocker_csrf"),
        getattr(settings, "effective_csrf_cookie_name", "risklocker_csrf"),
    }
    for name in sess_names:
        response.delete_cookie(name, path="/", secure=settings.session_cookie_secure, httponly=True, samesite="lax")
    for name in csrf_names:
        response.delete_cookie(name, path="/", secure=settings.session_cookie_secure, httponly=False, samesite="lax")


def set_auth_cookies(response: Response, settings: Settings, raw_token: str, max_age: int) -> None:
    """Backwards-compatible alias for set_session_cookies."""
    set_session_cookies(response, settings, raw_token, max_age)


def clear_auth_cookies(response: Response, settings: Settings) -> None:
    """Backwards-compatible alias for clear_session_cookies."""
    clear_session_cookies(response, settings)


def set_oauth_tx_cookie(response: Response, settings: Settings, binding_cookie: str, *, max_age: int = 300) -> None:
    response.set_cookie(
        key=getattr(settings, "effective_oauth_tx_cookie_name", "rl_oauth_tx"),
        value=binding_cookie,
        max_age=max_age,
        httponly=True,
        secure=settings.session_cookie_secure,
        samesite="lax",
        path="/",
    )


def clear_oauth_tx_cookie(response: Response, settings: Settings) -> None:
    names = {
        "rl_oauth_tx",
        getattr(settings, "effective_oauth_tx_cookie_name", "rl_oauth_tx"),
    }
    for name in names:
        response.delete_cookie(
            name,
            path="/",
            secure=settings.session_cookie_secure,
            httponly=True,
            samesite="lax",
        )


def set_otp_pending_cookies(response: Response, settings: Settings, pending_token: str, *, max_age: int = 120) -> None:
    """Set short-lived HttpOnly OTP challenge cookie + bound CSRF cookie."""
    response.set_cookie(
        key=getattr(settings, "effective_otp_pending_cookie_name", "rl_otp_pending"),
        value=pending_token,
        max_age=max_age,
        httponly=True,
        secure=settings.session_cookie_secure,
        samesite="lax",
        path="/",
    )
    response.set_cookie(
        key=getattr(settings, "effective_otp_csrf_cookie_name", "rl_otp_csrf"),
        value=csrf_token_for_session(pending_token, settings.auth_hash_secret),
        max_age=max_age,
        httponly=False,
        secure=settings.session_cookie_secure,
        samesite="lax",
        path="/",
    )


def clear_otp_pending_cookies(response: Response, settings: Settings) -> None:
    pending_names = {
        "rl_otp_pending",
        getattr(settings, "effective_otp_pending_cookie_name", "rl_otp_pending"),
    }
    csrf_names = {
        "rl_otp_csrf",
        getattr(settings, "effective_otp_csrf_cookie_name", "rl_otp_csrf"),
    }
    for name in pending_names:
        response.delete_cookie(
            name,
            path="/",
            secure=settings.session_cookie_secure,
            httponly=True,
            samesite="lax",
        )
    for name in csrf_names:
        response.delete_cookie(
            name,
            path="/",
            secure=settings.session_cookie_secure,
            httponly=False,
            samesite="lax",
        )
