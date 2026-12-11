"""Google OAuth 2.0 + Encrypted PKCE + RS256 OIDC JWKS verification + Geo & Ban enforcement."""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import math
import secrets
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Mapping
from urllib.parse import urlencode

import httpx
import jwt
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from jwt.algorithms import RSAAlgorithm
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.client_address import compute_network_prefix
from app.core.config import Settings
from app.core.errors import AppError
from app.core.security import keyed_hash
from app.models.enums import AccountStatus
from app.models.tables import AuditEvent, AuthOAuthChallenge, User
from app.services.reverse_geocoding_service import resolve_location_label, reverse_geocode_gps
from app.services.security_ban_service import ban_cache, create_ban
from app.services.security_policy_service import SecurityPolicySnapshot, get_security_policy
from app.services.security_telemetry_service import (
    compute_device_fingerprint,
    compute_transport_fingerprint,
    format_location_label,
    resolve_ip_geo,
)
from app.services.threat_aggregator_service import threat_aggregator

logger = logging.getLogger(__name__)

_GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
_GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
_GOOGLE_JWKS_URL = "https://www.googleapis.com/oauth2/v3/certs"
_GOOGLE_ISSUERS = ("https://accounts.google.com", "accounts.google.com")

_JWKS_LOCK = threading.Lock()
_JWKS_CACHE: dict[str, Any] = {"keys": [], "expires_at": 0.0}


class GoogleOAuthBlockedError(AppError):
    """Raised when Google OAuth fails due to unauthorized identity, geofence, or ban."""

    def __init__(self, code: str, message: str, *, status_code: int = 403, extra: dict[str, Any] | None = None):
        super().__init__(message, status_code)
        self.block_code = code
        self.extra = dict(extra or {})


@dataclass(frozen=True)
class GoogleOAuthCompletionResult:
    user: User
    google_email: str
    google_sub: str
    redirect_to: str
    ip_address: str
    network_prefix: str | None
    transport_fingerprint: str | None
    device_fingerprint: str | None
    device_token_hash: str | None
    user_agent: str | None
    browser_geo_lat: float | None
    browser_geo_lng: float | None
    browser_geo_accuracy_m: float | None
    gps_ip_distance_km: float | None
    ip_geo: dict[str, Any]
    anomalies: tuple[str, ...]
    gps_address: str | None = None


def _pkce_fernet(secret: str) -> Fernet:
    hkdf = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=b"risklocker-oauth-pkce-v1",
        info=b"fernet-pkce-verifier",
    )
    raw_key = hkdf.derive(secret.encode("utf-8"))
    return Fernet(base64.urlsafe_b64encode(raw_key))


def encrypt_pkce_verifier(verifier: str, secret: str) -> str:
    return _pkce_fernet(secret).encrypt(verifier.encode("utf-8")).decode("ascii")


def decrypt_pkce_verifier(token_str: str, secret: str) -> str:
    return _pkce_fernet(secret).decrypt(token_str.encode("ascii")).decode("utf-8")


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Compute great-circle distance in kilometers between two WGS84 coordinates."""
    r = 6371.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lam = math.radians(lng2 - lng1)
    a = math.sin(d_phi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lam / 2.0) ** 2
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))
    return round(r * c, 2)


def sanitize_redirect_path(redirect_to: str | None) -> str:
    raw = (redirect_to or "").strip()
    if not raw or not raw.startswith("/") or raw.startswith("//") or "\\" in raw or "://" in raw:
        return "/upload/marketing-comparison"
    return raw[:300]


def _fetch_google_jwks(*, force_refresh: bool = False) -> list[dict[str, Any]]:
    now = time.monotonic()
    with _JWKS_LOCK:
        if not force_refresh and _JWKS_CACHE["keys"] and now < _JWKS_CACHE["expires_at"]:
            return list(_JWKS_CACHE["keys"])
    with httpx.Client(timeout=10.0) as client:
        resp = client.get(_GOOGLE_JWKS_URL)
        resp.raise_for_status()
        data = resp.json()
    keys = data.get("keys") if isinstance(data, dict) else None
    if not isinstance(keys, list) or not keys:
        raise AppError("Failed to fetch Google OIDC public keys.", 502)
    with _JWKS_LOCK:
        _JWKS_CACHE["keys"] = list(keys)
        _JWKS_CACHE["expires_at"] = time.monotonic() + 3600.0
    return keys


def verify_google_id_token(
    id_token: str,
    *,
    client_id: str,
    expected_nonce_hash: str,
    hash_secret: str,
) -> dict[str, Any]:
    """Verify RS256 signature via Google JWKS, audience, issuer, exp, verified email, and nonce."""
    try:
        header = jwt.get_unverified_header(id_token)
    except jwt.PyJWTError as exc:
        raise AppError("Invalid Google ID token header.", 401) from exc

    kid = header.get("kid")
    if not kid:
        raise AppError("Google ID token missing key id (kid).", 401)

    def _find_key(keys_list: list[dict[str, Any]]) -> dict[str, Any] | None:
        return next((k for k in keys_list if k.get("kid") == kid), None)

    keys = _fetch_google_jwks(force_refresh=False)
    jwk_dict = _find_key(keys)
    if jwk_dict is None:
        keys = _fetch_google_jwks(force_refresh=True)
        jwk_dict = _find_key(keys)
    if jwk_dict is None:
        raise AppError("Google signing key not recognized.", 401)

    try:
        public_key = RSAAlgorithm.from_jwk(jwk_dict)
        claims = jwt.decode(
            id_token,
            key=public_key,  # type: ignore[arg-type]
            algorithms=["RS256"],
            audience=client_id,
            issuer=list(_GOOGLE_ISSUERS),
            options={"require": ["exp", "iat", "sub", "email", "email_verified", "nonce"]},
        )
    except jwt.PyJWTError as exc:
        raise AppError(f"Google ID token verification failed: {exc}", 401) from exc

    if claims.get("email_verified") is not True:
        raise AppError("Google account email is not verified by Google.", 403)

    raw_nonce = str(claims.get("nonce") or "")
    if not raw_nonce or not hmac.compare_digest(
        keyed_hash(raw_nonce, hash_secret),
        expected_nonce_hash,
    ):
        raise AppError("OIDC nonce validation failed.", 401)

    return claims


def _evaluate_geography(
    *,
    policy: SecurityPolicySnapshot,
    ip_geo: Mapping[str, Any],
    gps_lat: float | None,
    gps_lng: float | None,
) -> tuple[float | None, list[str], bool]:
    anomalies: list[str] = []
    gps_ip_dist: float | None = None
    blocked_geofence = False

    ip_lat = ip_geo.get("latitude")
    ip_lng = ip_geo.get("longitude")
    if gps_lat is not None and gps_lng is not None and ip_lat is not None and ip_lng is not None:
        gps_ip_dist = haversine_km(gps_lat, gps_lng, float(ip_lat), float(ip_lng))
        if gps_ip_dist > float(policy.gps_ip_mismatch_alert_km):
            anomalies.append(f"GPS vs IP mismatch ({gps_ip_dist:.0f} km apart; VPN/proxy suspected)")

    if policy.geofence_enabled and policy.geofence_center_lat is not None and policy.geofence_center_lng is not None and policy.geofence_radius_km is not None:
        ref_lat = gps_lat if gps_lat is not None else (float(ip_lat) if ip_lat is not None else None)
        ref_lng = gps_lng if gps_lng is not None else (float(ip_lng) if ip_lng is not None else None)
        if ref_lat is None or ref_lng is None:
            anomalies.append("Location coordinates unavailable for active geofence")
            if policy.geofence_action == "block":
                blocked_geofence = True
        else:
            fence_dist = haversine_km(ref_lat, ref_lng, policy.geofence_center_lat, policy.geofence_center_lng)
            if fence_dist > policy.geofence_radius_km:
                label = policy.geofence_label or "Office Geofence"
                anomalies.append(f"Outside {label} ({fence_dist:.1f} km > {policy.geofence_radius_km:.1f} km limit)")
                if policy.geofence_action == "block":
                    blocked_geofence = True

    return gps_ip_dist, anomalies, blocked_geofence


def init_google_oauth(
    db: Session,
    settings: Settings,
    *,
    redirect_to: str | None,
    client_ip: str,
    headers: Mapping[str, str] | None,
    gps_lat: float | None,
    gps_lng: float | None,
    gps_accuracy_m: float | None,
    gps_captured_at: str | None,
    device_token_hash: str | None,
    browser_timezone: str | None = None,
    browser_screen: str | None = None,
) -> tuple[str, str]:
    """Validate geolocation policy, persist single-use PKCE challenge, and return (authorize_url, binding_cookie)."""
    if not (settings.google_client_id and settings.google_client_secret and settings.google_redirect_uri):
        raise AppError("Google OAuth is not configured on this server.", 503)

    policy = get_security_policy(db)
    now = datetime.now(timezone.utc)

    if policy.require_live_geolocation:
        if gps_lat is None or gps_lng is None:
            raise AppError("Live location permission is required before continuing with Google.", 400)
        if not (-90.0 <= float(gps_lat) <= 90.0 and -180.0 <= float(gps_lng) <= 180.0):
            raise AppError("Invalid GPS coordinates supplied.", 422)
        if gps_captured_at:
            try:
                parsed_ts = datetime.fromisoformat(gps_captured_at.replace("Z", "+00:00"))
                if parsed_ts.tzinfo is None:
                    parsed_ts = parsed_ts.replace(tzinfo=timezone.utc)
                age_sec = abs((now - parsed_ts).total_seconds())
                if age_sec > float(policy.geolocation_max_age_seconds):
                    raise AppError("Live GPS reading expired. Share your current location again.", 400)
            except ValueError:
                raise AppError("Invalid gps_captured_at timestamp.", 422)

    lowered_headers = {str(k).lower(): str(v) for k, v in (headers or {}).items()}
    user_agent = lowered_headers.get("user-agent")
    accept_lang = lowered_headers.get("accept-language")
    sec_ch_platform = lowered_headers.get("sec-ch-ua-platform")
    net_prefix = compute_network_prefix(client_ip)
    transport_fp = compute_transport_fingerprint(
        user_agent,
        accept_language=accept_lang,
        sec_ch_ua_platform=sec_ch_platform,
        device_token_hash=device_token_hash,
    )
    device_fp = compute_device_fingerprint(
        user_agent,
        accept_language=accept_lang,
        sec_ch_ua_platform=sec_ch_platform,
        client_tz=browser_timezone,
        client_screen=browser_screen,
    )

    state = secrets.token_urlsafe(32)
    nonce = secrets.token_urlsafe(32)
    binding_cookie = secrets.token_urlsafe(32)
    code_verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(code_verifier.encode("ascii")).digest()
    code_challenge = base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")

    safe_redirect = sanitize_redirect_path(redirect_to)
    challenge = AuthOAuthChallenge(
        state_hash=keyed_hash(state, settings.auth_hash_secret),
        nonce_hash=keyed_hash(nonce, settings.auth_hash_secret),
        binding_cookie_hash=keyed_hash(binding_cookie, settings.auth_hash_secret),
        code_verifier_enc=encrypt_pkce_verifier(code_verifier, settings.auth_hash_secret),
        redirect_to=safe_redirect,
        ip_address=client_ip[:64],
        network_prefix=net_prefix,
        transport_fingerprint=transport_fp,
        device_fingerprint=device_fp,
        device_token_hash=device_token_hash,
        user_agent=(user_agent[:500] if user_agent else None),
        browser_geo_lat=Decimal(str(round(float(gps_lat), 6))) if gps_lat is not None else None,
        browser_geo_lng=Decimal(str(round(float(gps_lng), 6))) if gps_lng is not None else None,
        browser_geo_accuracy_m=Decimal(str(round(float(gps_accuracy_m), 2))) if gps_accuracy_m is not None else None,
        geo_telemetry_json={
            "browser_timezone": browser_timezone,
            "browser_screen": browser_screen,
            "captured_at": gps_captured_at,
        },
        expires_at=now + timedelta(minutes=10),
    )
    db.add(challenge)
    db.commit()

    query = urlencode(
        {
            "client_id": settings.google_client_id,
            "redirect_uri": settings.google_redirect_uri,
            "response_type": "code",
            "scope": "openid email profile",
            "state": state,
            "nonce": nonce,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
            "prompt": "select_account",
        }
    )
    return f"{_GOOGLE_AUTH_URL}?{query}", binding_cookie


def _exchange_code_for_tokens(
    *,
    code: str,
    code_verifier: str,
    settings: Settings,
) -> dict[str, Any]:
    with httpx.Client(timeout=15.0) as client:
        resp = client.post(
            _GOOGLE_TOKEN_URL,
            data={
                "code": code,
                "client_id": settings.google_client_id,
                "client_secret": settings.google_client_secret,
                "redirect_uri": settings.google_redirect_uri,
                "grant_type": "authorization_code",
                "code_verifier": code_verifier,
            },
        )
    if resp.status_code >= 400:
        raise AppError("Google OAuth code exchange failed.", 401)
    payload = resp.json()
    if not isinstance(payload, dict) or not payload.get("id_token"):
        raise AppError("Google token response did not contain an id_token.", 401)
    return payload


def complete_google_oauth(
    db: Session,
    settings: Settings,
    *,
    code: str | None,
    state: str | None,
    binding_cookie: str | None,
    client_ip: str,
    headers: Mapping[str, str] | None,
    device_token_hash: str | None,
    error: str | None = None,
) -> GoogleOAuthCompletionResult:
    """Redeem Google OAuth callback, verify PKCE + RS256 ID token, check allowlist/geo/bans."""
    if error:
        raise GoogleOAuthBlockedError("google_oauth_cancelled", f"Google sign-in was cancelled or denied ({error}).", status_code=403)
    if not code or not state or not binding_cookie:
        raise AppError("Missing OAuth callback parameters or browser transaction cookie.", 400)

    state_hash = keyed_hash(state, settings.auth_hash_secret)
    challenge = db.scalar(select(AuthOAuthChallenge).where(AuthOAuthChallenge.state_hash == state_hash))
    now = datetime.now(timezone.utc)
    if challenge is None:
        raise AppError("OAuth login state is invalid or unknown. Please start login again.", 400)

    exp = challenge.expires_at if challenge.expires_at.tzinfo else challenge.expires_at.replace(tzinfo=timezone.utc)
    if challenge.used_at is not None or exp <= now:
        raise AppError("OAuth login session has expired or was already used. Restart login.", 400)

    binding_hash = keyed_hash(binding_cookie, settings.auth_hash_secret)
    if not hmac.compare_digest(binding_hash, challenge.binding_cookie_hash):
        raise AppError("OAuth browser binding mismatch. Possible CSRF attempt.", 403)

    # Mark single-use BEFORE calling Google token endpoint to prevent concurrent replay
    challenge.used_at = now
    db.commit()

    net_prefix = compute_network_prefix(client_ip)
    eff_device_hash = device_token_hash or challenge.device_token_hash
    if ban_cache.match_request(ip_address=client_ip, network_prefix=net_prefix, device_token_hash=eff_device_hash):
        raise GoogleOAuthBlockedError("banned", "Access permanently blocked by RiskLocker Security Shield.")

    verifier = decrypt_pkce_verifier(challenge.code_verifier_enc, settings.auth_hash_secret)
    token_data = _exchange_code_for_tokens(code=code, code_verifier=verifier, settings=settings)
    claims = verify_google_id_token(
        str(token_data["id_token"]),
        client_id=settings.google_client_id,
        expected_nonce_hash=challenge.nonce_hash,
        hash_secret=settings.auth_hash_secret,
    )

    google_email = str(claims["email"]).strip().lower()
    google_sub = str(claims["sub"]).strip()
    policy = get_security_policy(db)
    ip_geo = resolve_ip_geo(
        db,
        client_ip,
        headers=headers,
        trust_cloudflare_headers=getattr(settings, "trust_cloudflare_headers", False),
    )
    gps_lat = float(challenge.browser_geo_lat) if challenge.browser_geo_lat is not None else None
    gps_lng = float(challenge.browser_geo_lng) if challenge.browser_geo_lng is not None else None
    gps_acc = float(challenge.browser_geo_accuracy_m) if challenge.browser_geo_accuracy_m is not None else None
    geo_addr_info = reverse_geocode_gps(db, settings, gps_lat, gps_lng)
    gps_address = geo_addr_info.get("formatted_address") if geo_addr_info else None
    resolved_loc_label = resolve_location_label(gps_address, ip_geo)
    gps_ip_dist, anomalies, blocked_geofence = _evaluate_geography(
        policy=policy,
        ip_geo=ip_geo,
        gps_lat=gps_lat,
        gps_lng=gps_lng,
    )

    if ban_cache.match_request(google_email=google_email):
        raise GoogleOAuthBlockedError("banned", "This Google account is permanently banned from RiskLocker.")

    user = db.scalar(
        select(User).where(
            func.lower(User.google_email) == google_email,
            User.status == AccountStatus.ACTIVE.value,
        )
    )
    if user is None:
        if policy.auto_ban_unauthorized_google:
            create_ban(
                db,
                ban_type="google_email",
                ban_value=google_email,
                reason="Unauthorized Google account attempted staff login",
                source="auto_intrusion",
                evidence={"ip": client_ip, "google_sub": google_sub, "gps_lat": gps_lat, "gps_lng": gps_lng},
                auto_commit=False,
            )
            if eff_device_hash:
                create_ban(
                    db,
                    ban_type="device_token_hash",
                    ban_value=eff_device_hash,
                    reason=f"Device used by unauthorized Google account ({google_email})",
                    source="auto_intrusion",
                    evidence={"ip": client_ip, "google_email": google_email},
                    auto_commit=False,
                )
        if policy.auto_ban_unauthorized_ip:
            create_ban(
                db,
                ban_type="ip",
                ban_value=client_ip,
                reason=f"IP used by unauthorized Google login ({google_email})",
                source="auto_intrusion",
                evidence={"google_email": google_email},
                auto_commit=False,
            )
        threat_aggregator.record(
            category="unauthorized_oauth",
            severity="critical",
            owasp_code="A07:2021",
            rule_id="unauthorized_google_email",
            ip_address=client_ip,
            method="GET",
            path="/api/auth/google/callback",
            attempted_email=google_email,
            google_sub=google_sub,
            browser_geo_lat=gps_lat,
            browser_geo_lng=gps_lng,
            gps_address=gps_address,
            gps_ip_distance_km=gps_ip_dist,
            user_agent=challenge.user_agent,
            action_taken="banned_and_blocked" if policy.auto_ban_unauthorized_google else "blocked_403",
            evidence={"ip_geo": {k: str(v) for k, v in ip_geo.items() if v is not None}},
        )
        db.add(
            AuditEvent(
                actor_id=None,
                action="unauthorized_google_login_blocked",
                entity_type="auth_security",
                details={"google_email": google_email, "ip": client_ip, "google_sub": google_sub},
                ip_address=client_ip,
            )
        )
        db.commit()
        try:
            threat_aggregator.flush_to_db(db, settings)
        except Exception:
            pass
        blocked_extra = {
            "attempted_email": google_email,
            "location_label": resolved_loc_label,
            "gps_address": gps_address,
            "isp": ip_geo.get("isp"),
            "gps_lat": gps_lat,
            "gps_lng": gps_lng,
            "user_agent": challenge.user_agent,
        }
        raise GoogleOAuthBlockedError(
            "unauthorized_google_account",
            "Unauthorized Google account. Access is restricted to pre-registered staff only; this attempt has been logged and blocked.",
            extra=blocked_extra,
        )

    if user.google_sub is None:
        user.google_sub = google_sub
        user.google_linked_at = now
        db.commit()
    elif not hmac.compare_digest(user.google_sub, google_sub):
        threat_aggregator.record(
            category="google_sub_mismatch",
            severity="critical",
            owasp_code="A07:2021",
            rule_id="oidc_sub_hijack_mismatch",
            ip_address=client_ip,
            method="GET",
            path="/api/auth/google/callback",
            attempted_email=google_email,
            google_sub=google_sub,
            user_id=user.id,
            browser_geo_lat=gps_lat,
            browser_geo_lng=gps_lng,
            gps_address=gps_address,
            gps_ip_distance_km=gps_ip_dist,
            user_agent=challenge.user_agent,
            action_taken="blocked_403",
            evidence={"expected_sub": user.google_sub, "received_sub": google_sub},
        )
        db.commit()
        raise GoogleOAuthBlockedError(
            "google_sub_mismatch",
            "Google identity subject mismatch detected. Contact Dev or Admin to re-verify your identity.",
            extra={
                "attempted_email": google_email,
                "location_label": resolved_loc_label,
                "gps_address": gps_address,
                "isp": ip_geo.get("isp"),
                "gps_lat": gps_lat,
                "gps_lng": gps_lng,
                "user_agent": challenge.user_agent,
            },
        )

    if blocked_geofence:
        threat_aggregator.record(
            category="geofence_violation",
            severity="high",
            owasp_code="A01:2021",
            rule_id="geofence_block",
            ip_address=client_ip,
            method="GET",
            path="/api/auth/google/callback",
            attempted_email=google_email,
            google_sub=google_sub,
            user_id=user.id,
            browser_geo_lat=gps_lat,
            browser_geo_lng=gps_lng,
            gps_address=gps_address,
            gps_ip_distance_km=gps_ip_dist,
            user_agent=challenge.user_agent,
            action_taken="blocked_geofence_403",
        )
        db.commit()
        raise GoogleOAuthBlockedError(
            "geofence_blocked",
            "Login blocked: your location is outside the permitted RiskLocker office geofence.",
            extra={
                "attempted_email": google_email,
                "location_label": resolved_loc_label,
                "gps_address": gps_address,
                "isp": ip_geo.get("isp"),
                "gps_lat": gps_lat,
                "gps_lng": gps_lng,
                "user_agent": challenge.user_agent,
            },
        )

    if not user.otp_email:
        raise AppError(
            "Your account does not have an Outlook OTP delivery email configured. Contact an Admin or Dev.",
            403,
        )

    lowered_headers = {str(k).lower(): str(v) for k, v in (headers or {}).items()}
    eff_ua = lowered_headers.get("user-agent") or challenge.user_agent
    transport_fp = challenge.transport_fingerprint or compute_transport_fingerprint(
        eff_ua,
        accept_language=lowered_headers.get("accept-language"),
        sec_ch_ua_platform=lowered_headers.get("sec-ch-ua-platform"),
        device_token_hash=eff_device_hash,
    )

    return GoogleOAuthCompletionResult(
        user=user,
        google_email=google_email,
        google_sub=google_sub,
        redirect_to=challenge.redirect_to,
        ip_address=client_ip,
        network_prefix=net_prefix,
        transport_fingerprint=transport_fp,
        device_fingerprint=challenge.device_fingerprint,
        device_token_hash=eff_device_hash,
        user_agent=eff_ua,
        browser_geo_lat=gps_lat,
        browser_geo_lng=gps_lng,
        browser_geo_accuracy_m=gps_acc,
        gps_ip_distance_km=gps_ip_dist,
        ip_geo=ip_geo,
        anomalies=tuple(anomalies),
        gps_address=gps_address,
    )
