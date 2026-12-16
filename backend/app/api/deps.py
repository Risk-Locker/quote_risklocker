"""FastAPI authentication and request dependencies."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from fastapi import Depends, Request, Response
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)

from app.auth.cookies import read_verified_device_token_hash, set_session_cookies
from app.auth.rbac import has_portal_admin, require_portal_access, require_role
from app.core.client_address import resolve_request_client_ip
from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.core.http_security import is_trusted_request_origin
from app.db.session import get_db
from app.models.enums import Role
from app.models.tables import AuthSession, User
from app.services.auth_service import authenticate_session


@dataclass(frozen=True)
class AuthContext:
    user: User
    session: AuthSession
    raw_token: str


def settings_dep() -> Settings:
    return get_settings()


def primary_db_dep(db: Session = Depends(get_db)) -> Session:
    return db


def ensure_trusted_origin(request: Request, settings: Settings) -> None:
    if request.method.upper() in {"GET", "HEAD", "OPTIONS"}:
        return
    trusted_ok, reject_msg = is_trusted_request_origin(request.headers, settings)
    if not trusted_ok:
        origin = (request.headers.get("origin") or "").rstrip("/")
        sec_fetch_site = (request.headers.get("sec-fetch-site") or "").strip().lower()
        logger.warning(
            "Rejected untrusted origin=%r sec_fetch_site=%r; allowed=%s",
            origin,
            sec_fetch_site,
            settings.cors_origins,
        )
        raise AppError(reject_msg, 403)


def _remaining_session_seconds(session: AuthSession) -> int:
    return max(0, int((session.absolute_expires_at - session.last_activity_at).total_seconds()))


def current_auth(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    settings: Settings = Depends(settings_dep),
) -> AuthContext:
    ensure_trusted_origin(request, settings)
    raw_token = (
        request.cookies.get(getattr(settings, "effective_session_cookie_name", settings.session_cookie_name), "")
        or request.cookies.get(settings.session_cookie_name, "")
    )
    if not raw_token:
        raise AppError("Please log in.", 401)
    client_ip = resolve_request_client_ip(
        request,
        getattr(settings, "trusted_proxy_ips", ()) or (),
        trust_cloudflare_headers=getattr(settings, "trust_cloudflare_headers", False),
    )
    user_agent = request.headers.get("user-agent")
    device_hash = read_verified_device_token_hash(request, settings)
    user, session = authenticate_session(
        db,
        settings,
        raw_token,
        ip_address=client_ip,
        user_agent=user_agent,
        headers=dict(request.headers),
        device_token_hash=device_hash,
    )
    set_session_cookies(response, settings, raw_token, _remaining_session_seconds(session))
    return AuthContext(user=user, session=session, raw_token=raw_token)


def current_user(auth: AuthContext = Depends(current_auth)) -> User:
    return auth.user


def require_motor_portal_user(user: User = Depends(current_user)) -> User:
    require_portal_access(user, "motor")
    return user


def require_motor_portal_admin(user: User = Depends(current_user)) -> User:
    require_portal_access(user, "motor")
    if not has_portal_admin(user, "motor"):
        raise AppError("Motor Admin access required.", 403)
    return user


def require_nonmotor_portal_user(user: User = Depends(current_user)) -> User:
    require_portal_access(user, "non_motor")
    return user


def require_nonmotor_portal_admin(user: User = Depends(current_user)) -> User:
    require_portal_access(user, "non_motor")
    if not has_portal_admin(user, "non_motor"):
        raise AppError("Non-Motor Admin access required.", 403)
    return user


def require_nonmotor_operator(user: User = Depends(current_user)) -> User:
    require_portal_access(user, "non_motor")
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    return user


def current_auth_optional(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    settings: Settings = Depends(settings_dep),
) -> AuthContext | None:
    """Return the current session if one exists, otherwise None."""
    ensure_trusted_origin(request, settings)
    raw_token = (
        request.cookies.get(getattr(settings, "effective_session_cookie_name", settings.session_cookie_name), "")
        or request.cookies.get(settings.session_cookie_name, "")
    )
    if not raw_token:
        return None
    client_ip = resolve_request_client_ip(
        request,
        getattr(settings, "trusted_proxy_ips", ()) or (),
        trust_cloudflare_headers=getattr(settings, "trust_cloudflare_headers", False),
    )
    user_agent = request.headers.get("user-agent")
    device_hash = read_verified_device_token_hash(request, settings)
    try:
        user, session = authenticate_session(
            db,
            settings,
            raw_token,
            ip_address=client_ip,
            user_agent=user_agent,
            headers=dict(request.headers),
            device_token_hash=device_hash,
        )
    except AppError:
        return None
    set_session_cookies(response, settings, raw_token, _remaining_session_seconds(session))
    return AuthContext(user=user, session=session, raw_token=raw_token)

