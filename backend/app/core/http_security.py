"""Central HTTP boundary protections for the API (pure ASGI for SSE/streaming safety)."""

from __future__ import annotations

import hmac

from fastapi.responses import JSONResponse
from starlette.datastructures import Headers, MutableHeaders
from starlette.requests import cookie_parser

from app.core.security import csrf_token_for_session


SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


class RequestSecurityMiddleware:
    """Enforce same-origin mutations and session-bound double-submit CSRF."""

    def __init__(self, app, *, settings, csrf_exempt_paths: set[str] | None = None):
        self.app = app
        self.settings = settings
        self.csrf_exempt_paths = frozenset(csrf_exempt_paths or set())

    @staticmethod
    def _reject(message: str) -> JSONResponse:
        return JSONResponse(status_code=403, content={"error": {"code": "forbidden", "message": message}})

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        method = (scope.get("method") or "GET").upper()
        if method not in SAFE_METHODS:
            headers = Headers(scope=scope)
            origin = (headers.get("origin") or "").rstrip("/")
            if origin:
                if origin not in self.settings.cors_origins:
                    resp = self._reject("This request origin is not allowed.")
                    await resp(scope, receive, send)
                    return
            elif self.settings.app_env == "production":
                resp = self._reject("This request origin is not allowed.")
                await resp(scope, receive, send)
                return

            sec_fetch_site = (headers.get("sec-fetch-site") or "").strip().lower()
            if sec_fetch_site == "cross-site":
                resp = self._reject("Cross-site mutation requests are blocked.")
                await resp(scope, receive, send)
                return

            cookies = cookie_parser(headers.get("cookie", ""))
            sess_primary = getattr(self.settings, "effective_session_cookie_name", None) or self.settings.session_cookie_name
            session_token = cookies.get(sess_primary, "") or cookies.get(self.settings.session_cookie_name, "")
            path = scope.get("path", "")

            if session_token and path not in self.csrf_exempt_paths:
                csrf_primary = getattr(self.settings, "effective_csrf_cookie_name", None) or getattr(
                    self.settings, "csrf_cookie_name", "risklocker_csrf"
                )
                csrf_fallback = getattr(self.settings, "csrf_cookie_name", "risklocker_csrf")
                cookie_token = cookies.get(csrf_primary, "") or cookies.get(csrf_fallback, "")
                header_token = headers.get("x-csrf-token", "")
                expected = csrf_token_for_session(session_token, self.settings.auth_hash_secret)
                if (
                    not cookie_token
                    or not header_token
                    or not hmac.compare_digest(cookie_token, header_token)
                    or not hmac.compare_digest(header_token, expected)
                ):
                    resp = self._reject("The security token is missing or invalid. Refresh and try again.")
                    await resp(scope, receive, send)
                    return

            if path in {"/api/auth/otp/verify", "/auth/otp/verify"}:
                otp_pending_primary = getattr(self.settings, "effective_otp_pending_cookie_name", None) or getattr(
                    self.settings, "otp_pending_cookie_name", "risklocker_otp_pending"
                )
                otp_pending_fallback = getattr(self.settings, "otp_pending_cookie_name", "risklocker_otp_pending")
                otp_token = cookies.get(otp_pending_primary, "") or cookies.get(otp_pending_fallback, "")
                if otp_token:
                    otp_csrf_primary = getattr(self.settings, "effective_otp_csrf_cookie_name", None) or getattr(
                        self.settings, "otp_csrf_cookie_name", "risklocker_otp_csrf"
                    )
                    otp_csrf_fallback = getattr(self.settings, "otp_csrf_cookie_name", "risklocker_otp_csrf")
                    otp_cookie_csrf = cookies.get(otp_csrf_primary, "") or cookies.get(otp_csrf_fallback, "")
                    header_token = headers.get("x-csrf-token", "")
                    expected_otp = csrf_token_for_session(otp_token, self.settings.auth_hash_secret)
                    if (
                        not otp_cookie_csrf
                        or not header_token
                        or not hmac.compare_digest(otp_cookie_csrf, header_token)
                        or not hmac.compare_digest(header_token, expected_otp)
                    ):
                        resp = self._reject("OTP security token is missing or invalid. Restart login and try again.")
                        await resp(scope, receive, send)
                        return

        await self.app(scope, receive, send)


class SecurityHeadersMiddleware:
    """Attach security headers to success and error responses without stream buffering."""

    def __init__(self, app, *, production: bool):
        self.app = app
        self.production = production

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        req_path = (scope.get("path", "") or "").lower()

        async def send_wrapper(message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["X-Content-Type-Options"] = "nosniff"
                headers["Referrer-Policy"] = "no-referrer"
                headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=(self), payment=()"
                if req_path.startswith("/api/auth") or req_path.startswith("/auth"):
                    headers["Cache-Control"] = "no-store, no-cache, must-revalidate, private"
                    headers["Pragma"] = "no-cache"
                    headers["X-Robots-Tag"] = "noindex, nofollow"
                if headers.get("content-type") != "application/pdf":
                    headers["X-Frame-Options"] = "SAMEORIGIN"
                    is_copilot_html_preview = (
                        req_path.startswith("/api/copilot/artifacts/")
                        and req_path.endswith("/preview")
                        and (headers.get("content-type") or "").startswith("text/html")
                    )
                    if not is_copilot_html_preview or "content-security-policy" not in headers:
                        headers["Content-Security-Policy"] = (
                            "default-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'self'"
                        )
                if self.production:
                    headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
            await send(message)

        await self.app(scope, receive, send_wrapper)
