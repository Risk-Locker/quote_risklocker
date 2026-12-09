"""Pure ASGI ThreatShieldMiddleware: O(1) ban enforcement + honeypot + Malaysian-safe OWASP Top 10 WAF."""

from __future__ import annotations

import posixpath
import re
from urllib.parse import unquote

from fastapi.responses import JSONResponse
from starlette.datastructures import Headers
from starlette.requests import cookie_parser

from app.auth.cookies import read_verified_device_token_hash_from_cookies
from app.core.client_address import compute_network_prefix, resolve_client_ip_from_headers
from app.services.security_ban_service import ban_cache
from app.services.security_policy_service import get_cached_policy_snapshot
from app.services.threat_aggregator_service import threat_aggregator

# 60 high-confidence internet scanner / exploit probe paths (zero overlap with legitimate app routes)
HONEYPOT_PREFIXES: tuple[str, ...] = (
    "/wp-admin",
    "/wp-login.php",
    "/wp-content",
    "/wp-includes",
    "/wp-config.php",
    "/wordpress",
    "/xmlrpc.php",
    "/.env",
    "/.git",
    "/.svn",
    "/.hg",
    "/.bzr",
    "/.ds_store",
    "/.htaccess",
    "/.htpasswd",
    "/.aws",
    "/.ssh",
    "/.dockerenv",
    "/phpmyadmin",
    "/pma",
    "/myadmin",
    "/mysql",
    "/adminer",
    "/cgi-bin",
    "/actuator",
    "/server-status",
    "/server-info",
    "/vendor/phpunit",
    "/phpunit",
    "/eval-stdin.php",
    "/boaform",
    "/config.php",
    "/setup-config.php",
    "/install.php",
    "/info.php",
    "/phpinfo.php",
    "/shell.php",
    "/c99.php",
    "/r57.php",
    "/solr/admin",
    "/hudson",
    "/jenkins",
    "/manager/html",
    "/host-manager/html",
    "/autodiscover/autodiscover.xml",
    "/ecp/",
    "/owa/auth",
    "/remote/fgt_lang",
    "/dana-na",
    "/+cscoe+/",
    "/telescope/requests",
    "/_profiler",
    "/debug/default/view",
    "/sftp-config.json",
    "/id_rsa",
    "/docker-compose.yml",
    "/backup.sql",
    "/dump.sql",
    "/db.sql",
    "/etc/passwd",
)

_HONEYPOT_EXTENSIONS = (".php", ".asp", ".aspx", ".jsp", ".jspx", ".cgi", ".pl")

_SCANNER_UA_RE = re.compile(
    r"(?:sqlmap|nikto|nuclei|acunetix|netsparker|nessus|masscan|zgrab|gobuster|dirbuster|wfuzz|ffuf|hydra|wpscan|havij|nessus|openvas)",
    re.IGNORECASE,
)

# Multi-token OWASP patterns intentionally avoiding single-apostrophe / common English/Malay word false positives
_WAF_RULES: tuple[tuple[str, str, str, re.Pattern[str]], ...] = (
    (
        "A03:2021",
        "owasp_a03_sqli",
        "SQL injection multi-token payload",
        re.compile(
            r"(?:\bunion\b\s+(?:all\s+)?\bselect\b|\bselect\b.+\bfrom\b\s+(?:information_schema|pg_catalog|pg_tables|mysql\.user)|(?:'|\")\s*(?:or|and)\s+\d+\s*=\s*\d+|\b(?:sleep|benchmark)\s*\(\s*\d+\s*\)|\bwaitfor\s+delay\b|\bpg_sleep\s*\()",
            re.IGNORECASE,
        ),
    ),
    (
        "A03:2021",
        "owasp_a03_xss",
        "Reflected XSS payload",
        re.compile(
            r"(?:<\s*script\b|</\s*script\s*>|\bon(?:error|load|mouseover|focus)\s*=\s*[\"']?\w+|\bjavascript\s*:)",
            re.IGNORECASE,
        ),
    ),
    (
        "A01:2021",
        "owasp_a01_path_traversal",
        "Path traversal or null-byte probe",
        re.compile(
            r"(?:\.\./|\.\.\\|%2e%2e%2f|%2e%2e/|\.\.%2f|/etc/passwd|/etc/shadow|win\.ini|boot\.ini|\x00)",
            re.IGNORECASE,
        ),
    ),
    (
        "A10:2021",
        "owasp_a10_ssrf",
        "Cloud metadata or local-file SSRF probe",
        re.compile(
            r"(?:169\.254\.169\.254|metadata\.google\.internal|100\.100\.100\.200|file:///)",
            re.IGNORECASE,
        ),
    ),
    (
        "A03:2021",
        "owasp_a03_jndi_cmd",
        "JNDI Log4Shell or shell injection payload",
        re.compile(
            r"(?:\$\{\s*jndi\s*:|(?:;|\|\||&&)\s*(?:cat|wget|curl|nc|bash|sh|powershell)\s+[-/\w])",
            re.IGNORECASE,
        ),
    ),
)


def canonicalize_probe_path(raw_path: str) -> str:
    decoded = unquote(unquote(raw_path or "/"))
    decoded = decoded.replace("\\", "/").replace("\x00", "")
    collapsed = re.sub(r"/+", "/", decoded).strip()
    if not collapsed.startswith("/"):
        collapsed = "/" + collapsed
    norm = posixpath.normpath(collapsed).lower()
    if not norm.startswith("/"):
        norm = "/" + norm
    return norm


def _is_honeypot_path(raw_path: str, canon_path: str) -> bool:
    raw_lower = (raw_path or "").lower()
    for candidate in (raw_lower, canon_path):
        for prefix in HONEYPOT_PREFIXES:
            if candidate == prefix or candidate.startswith(prefix + "/") or candidate.startswith(prefix + "?"):
                return True
    if canon_path.endswith(_HONEYPOT_EXTENSIONS) and not canon_path.startswith("/api/"):
        return True
    return False


class ThreatShieldMiddleware:
    """ASGI perimeter enforcing O(1) bans, honeypot traps, and safe multi-token WAF rules."""

    def __init__(self, app, *, settings):
        self.app = app
        self.settings = settings

    @staticmethod
    def _blocked_response(message: str, code: str = "security_blocked") -> JSONResponse:
        return JSONResponse(
            status_code=403,
            content={"error": {"code": code, "message": message}},
            headers={"Cache-Control": "no-store, private"},
        )

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = Headers(scope=scope)
        peer = scope.get("client")
        peer_ip = peer[0] if isinstance(peer, (tuple, list)) and peer else None
        client_ip = resolve_client_ip_from_headers(
            peer_ip,
            headers,
            self.settings.trusted_proxy_ips,
            trust_cloudflare_headers=getattr(self.settings, "trust_cloudflare_headers", False),
        )
        prefix = compute_network_prefix(client_ip)
        cookies = cookie_parser(headers.get("cookie", ""))
        device_hash = read_verified_device_token_hash_from_cookies(cookies, self.settings)

        ban_hit = ban_cache.match_request(
            ip_address=client_ip,
            network_prefix=prefix,
            device_token_hash=device_hash,
        )
        raw_path = scope.get("path", "/") or "/"
        method = (scope.get("method") or "GET").upper()
        user_agent = headers.get("user-agent", "")

        if ban_hit is not None:
            threat_aggregator.record(
                category="banned_ip_probe",
                severity="high",
                rule_id=f"ban_hit:{ban_hit.ban_type}",
                ip_address=client_ip,
                method=method,
                path=raw_path,
                user_agent=user_agent,
                action_taken="blocked_banned_403",
                evidence={"ban_id": ban_hit.id, "ban_type": ban_hit.ban_type},
            )
            resp = self._blocked_response(
                "Access blocked permanently by RiskLocker Security Shield.",
                code="access_banned",
            )
            await resp(scope, receive, send)
            return

        policy = get_cached_policy_snapshot()
        canon_path = canonicalize_probe_path(raw_path)
        query_str = unquote((scope.get("query_string") or b"").decode("utf-8", errors="ignore"))

        # Skip deep bot/WAF scanning only for non-auth health endpoint
        if canon_path == "/api/health" and not query_str:
            await self.app(scope, receive, send)
            return

        if policy.bot_trap_enabled and _is_honeypot_path(raw_path, canon_path):
            threat_aggregator.record(
                category="honeypot",
                severity="high",
                owasp_code="A05:2021",
                rule_id="honeypot_probe_path",
                ip_address=client_ip,
                method=method,
                path=raw_path,
                user_agent=user_agent,
                action_taken="blocked_403",
                evidence={"canonical_path": canon_path},
                count_towards_bot_ban=True,
                policy=policy,
            )
            resp = self._blocked_response("Forbidden.", code="forbidden")
            await resp(scope, receive, send)
            return

        if policy.bot_trap_enabled and user_agent and _SCANNER_UA_RE.search(user_agent):
            threat_aggregator.record(
                category="scanner_ua",
                severity="high",
                owasp_code="A05:2021",
                rule_id="known_scanner_user_agent",
                ip_address=client_ip,
                method=method,
                path=raw_path,
                user_agent=user_agent,
                action_taken="blocked_403",
                count_towards_bot_ban=True,
                policy=policy,
            )
            resp = self._blocked_response("Automated security scanner blocked.", code="scanner_blocked")
            await resp(scope, receive, send)
            return

        inspect_surface = f"{raw_path}\n{unquote(raw_path)}\n{query_str}"
        if "\x00" in raw_path or "\x00" in query_str or "\x00" in inspect_surface:
            threat_aggregator.record(
                category="owasp_waf",
                severity="critical",
                owasp_code="A01:2021",
                rule_id="owasp_a01_null_byte",
                ip_address=client_ip,
                method=method,
                path=raw_path,
                user_agent=user_agent,
                action_taken="blocked_403",
                count_towards_bot_ban=True,
                policy=policy,
            )
            resp = self._blocked_response("Malformed request blocked by RiskLocker WAF.", code="waf_blocked")
            await resp(scope, receive, send)
            return

        for owasp_code, rule_id, desc, pattern in _WAF_RULES:
            if pattern.search(inspect_surface):
                threat_aggregator.record(
                    category="owasp_waf",
                    severity="high",
                    owasp_code=owasp_code,
                    rule_id=rule_id,
                    ip_address=client_ip,
                    method=method,
                    path=raw_path,
                    user_agent=user_agent,
                    action_taken="blocked_403",
                    evidence={"rule": desc, "query": query_str[:300]},
                    count_towards_bot_ban=True,
                    policy=policy,
                )
                resp = self._blocked_response("Request blocked by RiskLocker WAF.", code="waf_blocked")
                await resp(scope, receive, send)
                return

        await self.app(scope, receive, send)
