# RiskLocker Enterprise Authentication, Zero-Trust Defense & Map-Based SOC Implementation Plan (v2 — Final)

> **Version:** `v2.0` (Audit-Hardened Final Blueprint — resolves all P0/P1/P2 codebase audit findings + 4 CI/PM2 production deploy landmines + owner inline comments).
> **Skills Applied:** `writing-plans`, `software-architecture`, `postgres-ledger-migrations`, `supabase-postgres-best-practices`, `product-and-system-impact-gate`, `designing-beautiful-websites`, `receiving-code-review`, `brainstorming`.
> **Execution Rule:** Do **not** begin implementing Tasks 1–14 until the owner confirms this v2 blueprint. Steps use `- [ ]` checkboxes for disciplined TDD execution.

**Goal:** Transition `quote.risklocker.com` from static email/password login to an enterprise, DB-configurable Zero-Trust staff portal powered by **Mandatory Live Geolocation -> Google OAuth 2.0 (Authorization Code + PKCE + OIDC) -> 8-Digit 60-Second Outlook OTP -> 12-Hour Single-Session Enforcement**, unified 3-role RBAC (`dev` / `admin` / `staff`, keeping `system@risklocker.com` email intact while changing its display name from `"Master Admin"` to `"Sadik"` and its role from `super_admin` to `dev`), pilot identity seeding (`1 dev, 1 admin, 2 staff` initially, rest configured via UI), an **O(1) Bot/Scanner Honeypot + OWASP Top 10 WAF Shield**, and a **Pure Map-Based Live Security Operations Center (SOC)** — with **100% preservation of all existing user UUIDs and all 38 foreign-key record relationships**.

**Architecture:** Clean Architecture / DDD separation across Nginx edge trap routing + FastAPI pure ASGI middleware (strict Starlette LIFO order: `SecurityHeaders` -> `TrustedHost` -> `ThreatShield` -> `RateLimit` -> `RequestSecurity`), dedicated domain services (`security_policy_service`, `security_ban_service`, `threat_aggregator_service`, `google_oauth_service`, `otp_service`, `security_notification_service`), append-only PostgreSQL schema (`migrations/120_enterprise_auth_soc_and_policies.sql`) with single-connection `LISTEN/NOTIFY` cross-worker cache coherence + scheduled retention pruning, and modular React 19 / Next.js 15 UI slices (`< 400L` per file) strictly honoring RiskLocker's `--rl-*` Design System plus a native `leaflet` street-zoomable SOC map.

**Tech Stack:** FastAPI 0.115 + SQLAlchemy 2.0 + PostgreSQL 16/18 (Supabase Session Pooler) + `PyJWT==2.15.1` (`RS256` JWKS) + `cryptography==50.0.0` + `httpx==0.28.1` + optional offline `geoip2` `.mmdb` + Resend Batch API (`no-reply@quote.risklocker.com`) + Next.js 15.1 / React 19 + `leaflet==1.9.4` (CartoDB Positron tiles) + Phosphor Icons + Radix UI + PM2 (`ecosystem.config.cjs`) + Nginx.

---

## Global Constraints (Non-Negotiable Invariants)

1. **Zero Data Loss / Constant User UUIDs:** NEVER delete, truncate, or recreate any row in `public.users`. All 38 foreign keys across `batches`, `sessions`, `insurance_tenures`, `quotation_drafts`, `generated_pdf_versions`, `audit_events`, `copilot_threads`, `ledger_invoices`, and `render_snapshots` remain 100% intact.
2. **Identity & Display Name Rule (`system@risklocker.com`):** Do **NOT** rename the existing `users.email` (`system@risklocker.com`). Update ONLY its display `name` from `"Master Admin"` to `"Sadik"` and its `role` from `"super_admin"` to `"dev"`. Remove `"super_admin"`, `"Super Admin"`, `"Master Admin"`, and `"Primary Admin"` from the entire codebase, UI, emails, and docs.
3. **Dual-Email Identity Model & Initial Pilot Seeding:**
   - **Existing Users:** Keep existing `users.email` untouched; assign their authorized Gmail in `users.google_email` (pinned to immutable `google_sub` on first verified login) and their private Outlook address in `users.otp_email` (plus optional `alert_email`, defaulting to `otp_email`).
   - **New Users Created Post-Cutover:** Main `users.email` is their Gmail (`google_email` mirrors it), and `users.otp_email` is their private individual Outlook address for OTPs and alerts.
   - **Pilot Seeding Support:** Provide an idempotent seeding CLI (`commands/seed_auth_identities.py`) plus `/settings/users` onboarding controls so the owner can seed the initial **4 pilot accounts (`1 dev, 1 admin, 2 staff`)** immediately after migration `120`, test end-to-end, and assign the remaining staff afterwards in the UI.
4. **Resend Sender Address & OTP Isolation:** All website/security emails send from **`RiskLocker Security <no-reply@quote.risklocker.com>`** (`Enforced TLS`, Click/Open Tracking OFF). The 8-digit CSPRNG OTP (`60s` expiry, max `3` tries, zero Resend button — restart from scratch on expiry/exhaustion) goes **exclusively to that user's individual Outlook `otp_email`**. Post-login security notifications go via Resend Batch API (MYT + UTC timestamps, GPS map pin, IP/ISP, device profile, anomalies) to `[logged-in user's alert_email] + [all active dev & admin alert_emails]` — never to Gmail.
5. **Zero Hardcoded Security Rules:** Every operational security toggle, session lifetime, OTP parameter, IP drift rule, auto-ban switch, optional geofence, bot-trap threshold, retention window, and `auth_mode` lives in PostgreSQL (`public.security_policies`), editable live in `/settings/security` with self-lockout guardrails.
6. **Mandatory Live Coordinates Before Login:** Unauthenticated visitors land on `/` (Restricted Staff Gate redirecting accidental public customers to `https://risklocker.com` and `https://track.risklocker.com`). Proceeding to `/login` and starting Google OAuth requires explicit live browser Geolocation (`lat`, `lng`, `accuracy_m`) when `require_live_geolocation=true`.
7. **Strict Session Hygiene (Policy-Driven Defaults):** Default `12h` idle / `12h` absolute max session (read from `security_policies`, not rigid env constants), `max_active_sessions_per_user = 1` (new login revokes older sessions), `auto_revoke_on_ip_change = true`, `auto_revoke_on_device_change = true` (evaluated strictly on the **Transport-Binding Fingerprint**, never on login-only headers!).
8. **Zero Client Token Storage & Canonical `__Host-` Cookies:** Zero tokens in `localStorage`/`sessionStorage`. Only 384-bit CSPRNG opaque tokens in `HttpOnly`, `Secure`, `SameSite=Lax`, `__Host-`-prefixed (when HTTPS) cookies resolved via a single canonical `Settings` helper, with `frontend/src/middleware.ts` accepting both `__Host-risklocker_session` and `risklocker_session` (safe on PM2 where standalone Next.js does not load root `.env`).
9. **Zero Self-DDoS & Zero Quota Starvation:** O(1) RAM `BanCache` + bounded RAM `ThreatAggregator` (`MAX_BUFFER_KEYS = 4096`, 5s async flush) protect Postgres; offline `.mmdb` GeoIP (with rate-capped HTTPS fallback for logins only) prevents GeoIP bans; per-IP/5-min alert throttling + OTP quota circuit-breaker prevent email-bomb DoS from starving staff OTPs.
10. **Nginx / Proxy / CI Parity:** Nginx routes honeypot paths (`/wp-admin`, `/.env`, `/.git`, `/phpmyadmin`, etc.) directly to FastAPI `:8100`; both Nginx (via per-location include) and Next.js `app/api/[...path]/route.ts` strip untrusted `CF-*`/`X-Geo-*` headers; clickjacking `DENY` is scoped strictly to `/` and `/login*` in `frontend/next.config.mjs` (never breaking authenticated PDF preview iframes or clobbered by `deploy.yml` `sed`); `/api/health` and `127.0.0.1` remain exempt for PM2/CI health gates; all CI checks (`pytest -q` in `APP_ENV=production`, `RL_TEST_POSTGRES_URL` Postgres 16 tests, `update-code-map.py --check`, `a11y-and-responsive.spec.ts`) remain green.

---

## Review Focus (Top High-Risk Failure Modes Pinned by Automated Tests)

1. **Burp Suite `CF-Connecting-IP` & `X-Forwarded-For` Spoofing (Both Nginx & Next.js Proxy):** Spoofed `CF-Connecting-IP: 8.8.8.8` when `TRUST_CLOUDFLARE_HEADERS=false` MUST be ignored in `client_address.py` and stripped in `app/api/[...path]/route.ts` and Nginx.
2. **Transport Fingerprint vs Login Telemetry Split:** Subsequent `GET /api/auth/me` and `EventSource /api/realtime/events` (which send NO `X-Client-Tz`/`X-Client-Screen`/`GPU` headers) MUST succeed without false device-change revocation, while replaying the cookie from another browser/OS or without the signed `__Host-rl_dev` cookie MUST auto-revoke immediately.
3. **Real PostgreSQL `SELECT ... FOR UPDATE` OTP Race & Partial Unique Indexes:** Tested against real Postgres (`RL_TEST_POSTGRES_URL` in CI) — 20 concurrent `POST /api/auth/otp/verify` calls serialize cleanly; after 3 wrong guesses, challenge burns permanently; duplicate `LOWER(google_email)` or duplicate active `LOWER(otp_email)` raises clean `409`.
4. **Instant Multi-Tab & Cross-Process SSE Revocation:** Revoking a session emits `event: session_revoked` before closing SSE, propagates via `pg_notify`, triggers `BroadcastChannel` logout across all tabs in `useRealtimeSync.ts`, and stops reconnect loops.
5. **Honeypot Path Canonicalization + Malaysian Name WAF Safety:** `/WP-ADMIN`, `//wp-admin`, `/%2eenv`, and `sqlmap` hit `403` and aggregate cleanly (1,000 hits -> 1 DB row); legitimate searches containing `Dato' Seri`, `Tan's`, `Union Assurance`, and multipart PDF uploads to `/api/uploads` pass with zero false positives.
6. **Self-Lockout & Cutover Safety:** `POST /api/auth/login` AND `POST /api/auth/change-password` both return `410 Gone` in `google_otp_only`; Dev cannot flip `auth_mode` without own `google_email` + `otp_email` + Google/Resend creds; Admin cannot ban own IP or a `dev` user; CIDR ban rejects `< /16` IPv4 or `< /32` IPv6.

---

## 1. System Architecture, Diagrams & Algorithmic Design

### 1.1 High-Level Defense-in-Depth Architecture (PM2 + Nginx + FastAPI + Postgres)

```mermaid
flowchart TD
    Visitor["Browser / Staff / Public Client / Bot / Burp Suite"] --> Edge["Cloudflare DNS (Mode A: Grey Direct | Mode B: Orange Proxied + UFW Lock)"]
    Edge --> Nginx["Nginx Edge Proxy (TLS 1.3, Per-Location Header Include, conf.d limit_req_zone)"]
    Nginx -->|"Honeypot Trap Regex (/wp-admin, /.env, /.git, /phpmyadmin, ...)"| ASGI
    Nginx -->|"/api/* & /api/realtime/events"| ASGI
    Nginx -->|"/* (Next.js 15 Standalone PM2 :3000)"| NextUI["Next.js: / Gate, /login, /login/verify-otp, /settings/security SOC Map"]
    NextUI -->|"Internal /api/* proxy (headers stripped)"| ASGI

    subgraph ASGI["FastAPI Pure ASGI Stack (Exact Execution Order = Reverse of add_middleware Registration)"]
        direction TB
        M1["1. SecurityHeadersMiddleware (HSTS, Permissions-Policy, X-Robots-Tag, Cache-Control: no-store on /api/auth|security|users)"]
        M2["2. TrustedHostMiddleware (quote.risklocker.com + localhost/127.0.0.1 for PM2 healthcheck)"]
        M3["3. ThreatShieldMiddleware (Exempt /api/health loopback -> O(1) BanCache -> Canonicalized Honeypot -> Multi-Token OWASP WAF -> Bounded RAM Aggregator)"]
        M4["4. RateLimitMiddleware (Postgres-backed fixed-window per IP/route)"]
        M5["5. RequestSecurityMiddleware (Origin + Sec-Fetch-Site + HMAC-SHA256 Session CSRF + OTP Pending CSRF)"]
        M6["6. CORSMiddleware + RequestLoggingMiddleware -> Routers"]
        M1 --> M2 --> M3 --> M4 --> M5 --> M6
    end

    M3 -.->|"5s async flush (bounded 4096 keys)"| PG[(PostgreSQL / Supabase Session Pooler :5432)]
    M6 --> Services["Domain Services: GoogleOAuth, OTP, Policy, Ban, Telemetry, ResendNotifier"]
    Services --> PG
    PG <-->|"Single psycopg conn: LISTEN risklocker_realtime + risklocker_security_sync"| Workers["PM2 rl-quote-api + RealtimeHub SSE"]
    Services -->|"Backchannel HTTPS (PKCE + RS256 JWKS)"| Google["Google OAuth2 / OIDC"]
    Services -->|"Enforced TLS Batch API (no-reply@quote.risklocker.com)"| Resend["Resend -> Outlook M365"]
    Services -->|"O(1) Local .mmdb (Bots/Threats) + Capped HTTPS ipwho.is (Logins)"| Geo["Offline GeoLite2/DB-IP .mmdb + ip_geo_cache"]
```

### 1.2 End-to-End 6-Step Authentication & Intrusion Sequence

```mermaid
sequenceDiagram
    autonumber
    actor User as Staff / Intruder
    participant UI as Next.js (/ & /login)
    participant API as FastAPI Auth & Shield
    participant DB as PostgreSQL
    participant Google as Google OIDC
    participant Resend as Resend (no-reply@quote.risklocker.com)

    User->>UI: Open https://quote.risklocker.com/
    alt Active Valid Session Cookie (__Host-risklocker_session or risklocker_session)
        UI-->>User: Redirect to /upload/marketing-comparison
    else Unauthenticated
        UI-->>User: Render Restricted Staff Gate + risklocker.com & track.risklocker.com links
    end

    User->>UI: Click "Proceed to Staff Login" (/login)
    UI->>User: Prompt explicit Live Location (navigator.geolocation.getCurrentPosition)
    User-->>UI: Grants exact GPS (lat, lng, accuracy_m)
    UI->>API: POST /api/auth/google/init {lat, lng, accuracy_m, geo_ts, tz, screen, gpu, redirect_to}
    API->>DB: O(1) BanCache check (IP, device_cookie, transport_fp) + validate GPS bounds (reject 0,0) + Policy check
    alt Banned
        API-->>UI: 403 Blocked + Increment hit_count
    else Allowed
        API->>DB: Resolve IP GeoIP (mmdb/cache), Haversine(GPS, IP), encrypt PKCE code_verifier, insert 3m auth_oauth_challenges
        API-->>UI: Set HttpOnly SameSite=Lax __Host-rl_oauth_tx + __Host-rl_dev + return authorize_url (prompt=select_account)
    end

    UI->>Google: Browser redirects to Google Consent
    alt User clicks Cancel on Google
        Google-->>API: GET /api/auth/google/callback?error=access_denied&state=...
        API-->>User: Clear tx cookie -> 302 /login?error=oauth_cancelled
    else User approves
        Google-->>API: GET /api/auth/google/callback?code=...&state=...
        API->>DB: SELECT ... FOR UPDATE auth_oauth_challenges; verify state + tx cookie + expiry; mark used_at=NOW(); flag dual-stack IP shift as anomaly (no false block)
        API->>Google: Backchannel POST /token (client_secret + decrypted PKCE code_verifier)
        Google-->>API: id_token (RS256)
        API->>API: Verify RS256 JWKS (leeway=15s), iss, aud, exp, nonce, email_verified=true; discard Google tokens
        API->>DB: Check security_bans (google_sub, email, IP, device) & users allowlist (active + google_email + google_sub pin)
    end

    alt Unauthorized / Unassigned Account
        API->>DB: Insert security_bans (google_sub, email, device [+ IP if policy enabled & non-trusted]) + security_threat_events
        API->>Resend: Throttled Critical Intrusion Alert (plain dicts in BackgroundTasks) -> ALL active Dev & Admin alert_emails
        API-->>User: 302 Redirect -> /login?status=blocked
    else Authorized Staff
        API->>DB: Revoke prior OTPs; generate CSPRNG 8-digit OTP; store HMAC-SHA256 hash in auth_otp_challenges (TTL=60s, max_attempts=3)
        API->>Resend: Synchronous 10s send of OTP STRICTLY to user.otp_email ONLY (fail-closed if delivery fails!)
        API-->>User: Set HttpOnly SameSite=Lax __Host-rl_otp_pending (65s) + rl_otp_csrf -> 302 /login/verify-otp
    end

    User->>UI: Enter 8-digit OTP within 60s
    UI->>API: POST /api/auth/otp/verify {code} (+ Origin + Sec-Fetch-Site + X-CSRF-Token: rl_otp_csrf)
    API->>DB: SELECT ... FOR UPDATE auth_otp_challenges; verify expiry + attempts < 3 + constant-time HMAC
    alt Expired or 3 Wrong Attempts
        API->>DB: Mark invalidated_at=NOW(); clear pending cookies
        API-->>UI: 410/401 -> Force restart from /login
    else Valid OTP
        API->>DB: Mark consumed_at=NOW(); pin user.google_sub if first login; enforce max_active_sessions_per_user (revoke prior + pg_notify SSE); mint 384-bit opaque token in auth_sessions (policy 12h cap + transport_fingerprint + GPS telemetry)
        API->>Resend: Batch Login Notification (plain dicts in BackgroundTasks; MYT+UTC, Google Maps pin, IP/ISP, device, anomalies) -> [User] + [All active Dev & Admin] alert_emails
        API-->>UI: Set __Host-risklocker_session + risklocker_csrf; emit SSE soc_map_event -> Redirect to workspace
    end
```

### 1.3 Exact Starlette Middleware Registration Order (`backend/app/main.py`)

Starlette executes `app.add_middleware()` in **LIFO (reverse registration) order** — the **last** middleware added runs **outermost** (first on incoming requests, last on outgoing responses). We pin this exact registration sequence in `backend/app/main.py`:

```python
# Executed INNERMOST -> OUTERMOST (reverse of registration below):
app.add_middleware(CORSMiddleware, ...)                    # 6. Innermost (handles CORS headers around routers)
app.add_middleware(RequestLoggingMiddleware)               # 5. Logs final status & duration
app.add_middleware(RequestSecurityMiddleware, ...)         # 4. Origin + Sec-Fetch-Site + Session CSRF + OTP Pending CSRF
app.add_middleware(RateLimitMiddleware, ...)               # 3. Postgres per-IP/route rate limits
app.add_middleware(ThreatShieldMiddleware, ...)            # 2. O(1) BanCache + Canonicalized Honeypot + OWASP WAF (exempts /api/health loopback)
app.add_middleware(TrustedHostMiddleware, ...)             # 1. Host header validation (quote.risklocker.com + localhost/127.0.0.1)
app.add_middleware(SecurityHeadersMiddleware, ...)         # 0. Outermost (guarantees headers on ALL responses including 400/403/429)
```

### 1.4 Algorithmic, Fingerprint & Infrastructure Engineering Decisions

| Subsystem | Design & Algorithm | Complexity / Guarantee | Why This Prevents Production Bugs |
| :--- | :--- | :--- | :--- |
| **Two-Layer Device Fingerprinting** | **Layer 1 (`transport_fingerprint`):** `SHA-256(ua_browser_family \| ua_os_family \| primary_accept_lang \| sec_ch_ua_platform \| device_token_hash)[:24]` — ONLY headers/cookies sent natively by browsers on *every* `fetch`, `EventSource` SSE, `<img>`, and PDF download.<br>**Layer 2 (`login_telemetry_json`):** `tz`, `screen`, WebGL GPU, full UA, GPS `lat/lng/accuracy`. | `O(1)` per request; **0% false-positive kickouts** | Solves P0-2: comparing login-only custom JS headers (`X-Client-Tz`/`X-Client-Screen`) against `GET /auth/me` or `EventSource` would have revoked 100% of legitimate staff 1 second after login! |
| **Canonical Cookie Resolution** | Single helper properties on `Settings` (`effective_session_cookie_name`, `effective_csrf_cookie_name`, `effective_oauth_tx_cookie_name`, `effective_otp_pending_cookie_name`, `effective_otp_csrf_cookie_name`, `effective_device_cookie_name`) adding `__Host-` iff `session_cookie_secure=True`. Frontend `middleware.ts` checks BOTH `__Host-risklocker_session` and `risklocker_session`. | Zero env-var drift between FastAPI & PM2 standalone Next.js | Solves P0-3 & PM2 `ecosystem.config.cjs` standalone env isolation. |
| **O(1) BanCache + Single-Conn PG Listener** | In-process `BanCache` (`dict[(ban_type, canonical_value), BanEntry]` + CIDR list) + `PolicyCache` synchronized by reusing the **single** `psycopg` connection in `realtime_pg_bridge.py` (`LISTEN risklocker_realtime; LISTEN risklocker_security_sync;`) + 30s TTL safety refresh. Canonical IPv6 normalization via `str(ip_address(val))`. | `O(1)` exact lookup (`< 0.05ms`); zero extra Supabase pool connections | Avoids exhausting Supabase Session Pooler connections while keeping bans/policies coherent across API, worker, and SSH break-glass CLI. |
| **Bounded Bot Aggregator + Offline `.mmdb` GeoIP** | RAM map keyed by `(ip, category, rule_id, path_bucket)` capped at `MAX_BUFFER_KEYS=4096` (LRU eviction + `threat_buffer_dropped_total` counter), flushed every 5s. Bot/threat GeoIP resolved **strictly from local offline `.mmdb` (`geoip2`) or existing `ip_geo_cache`** (zero external HTTP calls during bot floods!). External HTTPS `ipwho.is` (unencrypted `http://ip-api.com` removed!) is rate-capped (`<= 20/min`) and used for staff logins only. | `O(1)` per probe (`< 4 MB` RAM cap); immune to GeoIP API bans | Solves P1-11: bot scans from 500 IPs can never burn free GeoIP caps or stall flush threads. |
| **Path Canonicalization & Malaysian-Safe WAF** | Bounded 2-pass `urllib.parse.unquote` -> lowercase -> collapse `//+` -> strip trailing `/` before O(1) `frozenset` honeypot match. Tier 2 OWASP SQLi regex requires multi-token SQL syntax (`UNION\s+(ALL\s+)?SELECT`, `'\s*(OR\|AND)\s+\d+=\d+`, `SLEEP\s*\(`, `PG_SLEEP\s*\(`, `INFORMATION_SCHEMA`, `WAITFOR\s+DELAY`, `;\s*DROP\s+TABLE`), never single apostrophes or standalone words. Never scans multipart binary upload bodies; never auto-bans authenticated valid sessions or `trusted_ips_json`. | `O(N)` linear (ReDoS-safe, bounded slices `<= 2048` chars) | Solves P1-13: catches `/WP-ADMIN` and `/%2eenv` evasion without ever blocking `"Dato' Seri"` or `"Union Assurance"`. |
| **Resend Quota Shield & Detach-Safe BackgroundTasks** | OTP emails run synchronously (10s timeout, fail-closed) with highest priority. Intrusion/hijack alert emails are throttled (max 1 per `(ip, category)` per 5 min) + circuit-breaker stops non-OTP alerts if Resend returns `429`. All `BackgroundTasks` receive **plain pre-serialized dicts/strings** (zero ORM instances). | Zero OTP starvation; zero `DetachedInstanceError` | Solves P1-10. |
| **PKCE `code_verifier` Encryption at Rest** | Encrypt `code_verifier` in `auth_oauth_challenges` using Fernet key derived via `HKDF-SHA256(AUTH_HASH_SECRET, info=b"rl-oauth-pkce-v1")`. | Zero plaintext OAuth secrets in DB | Satisfies Global Constraint 8 completely. |
| **Nginx Dual-Mode Topology (Grey vs Orange Cloud)** | Per-location include `/etc/nginx/snippets/risklocker-proxy-headers.conf` + honeypot trap `location` block to `:8100` + `/etc/nginx/conf.d/risklocker-ratelimit.conf` (`http {}`). Supports **Mode A (Grey Cloud Direct)** and **Mode B (Orange Cloud Proxied + `set_real_ip_from` + UFW lock)**. | Zero Nginx header-inheritance bugs; passes `nginx -t` | Solves P0-1 & P1-9 cleanly regardless of Cloudflare proxy mode. |

---

## 2. Stakeholder Matrix & Complete Use-Case Catalog

### 2.1 Stakeholders

| Stakeholder | Count / Role | Core Goals | Permissions / Boundaries | Key Risks / Friction |
| :--- | :--- | :--- | :--- | :--- |
| **Dev (`Sadik`, `system@risklocker.com`)** | 1 (`role='dev'`) | Full system administration, security policy control, SOC map oversight, unbanning, pilot seeding, auth cutover | Highest authority across all 16 routers; manages `dev`, `admin`, `staff`; sole authority to flip `auth_mode`; cannot delete self | Self-lockout if misconfiguring own emails/policies -> prevented by pre-flight guardrails + rollback SQL + SSH break-glass CLI |
| **Admin** | 2 (`role='admin'`; 1 seeded in pilot) | Onboard staff dual emails, monitor Live SOC Map & active staff, revoke sessions, lift accidental bans, receive login/intrusion alerts | Manages `staff` & `admin` (cannot edit/delete/revoke `dev`); can tune operational security toggles (cannot flip `auth_mode`) | Needs safe UI toggles if staff hit mobile IP drift or temporary GPS issues |
| **Staff** | 8 (`role='staff'`; 2 seeded in pilot) | Fast daily Google + OTP login to process motor quotes, comparisons, and renewal ledger | Operational pages only; zero access to `/settings/*`, `/builder/*`, `/extraction/*` | Accidental personal Gmail click; 4G/5G hotspot IP shifts; Outlook OTP delay; Windows Location Services toggle |
| **Accidental Public Customer** | External | Looking for RiskLocker info or road tax tracking | Unauthenticated -> `/` Gate only (`https://risklocker.com`, `https://track.risklocker.com`); zero API data access | Never falsely banned just for landing on `/` |
| **Automated Bot / Scanner** | External | Probing `/wp-admin`, `/.env`, `/.git`, SQLi, XSS, `sqlmap`, `nuclei`, `nikto` | Routed by Nginx trap -> blocked `403` by `ThreatShieldMiddleware`, logged via bounded RAM aggregator + offline `.mmdb` coordinates -> SOC Map | Volume floods -> neutralized by Nginx `limit_req` + bounded aggregator |
| **Active Attacker (Burp Suite)** | External / Rogue Insider | Bypassing UI gates, spoofing `CF-Connecting-IP` or GPS, racing OTPs with Turbo Intruder, replaying OAuth codes or stolen cookies | Blocked by server-only PKCE/state/nonce, Postgres `FOR UPDATE` 3-try burn, stripped proxy headers, transport fingerprint + IP auto-revoke | Covered across OWASP `A01–A10` |

### 2.2 Use-Case Catalog (`UC-01` – `UC-24`)

- **UC-01 / UC-02 (Entry Gate `/`):** Unauthenticated visitors see the Restricted Staff Notice + customer cards (`https://risklocker.com`, `https://track.risklocker.com`) + Staff Login CTA. Authenticated staff redirect directly to `/upload/marketing-comparison`.
- **UC-03 / UC-04 (Live Location Gate `/login`):** Explicit live GPS (`getCurrentPosition({enableHighAccuracy: true, timeout: 12000, maximumAge: 0})`) unlocks "Continue with Google". Denying shows OS/browser enablement instructions and server rejects `/api/auth/google/init` (`400`) while `require_live_geolocation=true`.
- **UC-05 / UC-06 / UC-07 (Google OIDC + 8-Digit 60s Outlook OTP):** Authorized Gmail -> 8-digit CSPRNG OTP sent ONLY to `user.otp_email` from `no-reply@quote.risklocker.com` -> verified within 60s (max 3 tries, no Resend button; expiry/3rd failure burns challenge and restarts from `/login`) -> revokes prior sessions (`max_active_sessions_per_user=1`) -> mints 12h session -> Batch Login Alert emailed to `[actor] + [all active dev & admin]` -> live green GPS pin pushed to SOC Map.
- **UC-08 / UC-09 (Unauthorized Gmail Auto-Ban & Return Hit):** Unassigned Gmail -> permanently bans `google_sub`, `google_email`, `device_token` (+ `ip` if `auto_ban_unauthorized_ip=true` and IP not trusted) -> logs forensic dossier -> throttled Critical Intrusion Email to all Dev & Admin -> red SOC Map pin -> `/login?status=blocked`. Return visits hit O(1) `BanCache` (`403`).
- **UC-10 / UC-11 / UC-12 / UC-13 (Session Auto-Revoke & Instant Multi-Tab Eviction):** Mid-session IP change (`auto_revoke_on_ip_change=true`), transport fingerprint mismatch (`auto_revoke_on_device_change=true`), concurrent new login, or manual Logout revokes session -> `pg_notify` -> `realtime.py` emits `session_revoked` SSE frame -> `useRealtimeSync.ts` logs out ALL browser tabs via `BroadcastChannel` within `< 1s`.
- **UC-14 / UC-15 / UC-16 (Pilot Seeding, User Dual-Email Setup & Cutover):** Seed initial `1 dev, 1 admin, 2 staff` via CLI or `/settings/users`; remaining staff onboarded anytime via UI with **"Save & Notify Staff"**; updating `google_email` resets `google_sub`, revokes sessions, audits diff, and alerts Dev/Admin; Dev flips `auth_mode` to `google_otp_only` -> both `/api/auth/login` and `/api/auth/change-password` return `410 Gone`.
- **UC-17 – UC-24 (Pure Map-Based SOC, Honeypot/OWASP, Policies, Geofence, GPS Spoof & SSH Break-Glass):** Interactive Leaflet map (`Live | 24h | 7d | 30d`, layer toggles, street-zoomable Johor Bahru / Malaysia / World views, exact GPS accuracy circles, GPS-to-IP drift arcs, red `/wp-admin` & OWASP Top 10 pins, 1-click Revoke/Ban/Lift Ban, DB-driven policy controls, optional admin-configured geofence, and VPS SSH `commands/auth_breakglass.py`).

---

## 3. Scenario, Failure-Mode & Misconfiguration Playbook (28 Scenarios)

1. **Wired Office PC (`POSITION_UNAVAILABLE`):** Clear Chrome/Edge/Windows Location Service guide on `/login`; Dev/Admin can add office IP to `trusted_ips_json` or toggle `require_live_geolocation` live in DB policy if needed.
2. **Malaysian 4G/5G Mobile Hotspot IP Rotation:** Default `auto_revoke_on_ip_change=true` revokes cleanly and prompts fresh login; Admin/Dev can switch `ip_drift_match_mode` to `subnet_24` or toggle off live in `/settings/security` if mobile staff experience friction.
3. **Staff Misclicks Personal Gmail on Office Wi-Fi:** Personal `google_sub` + `email` + device banned & alerted; `auto_ban_unauthorized_ip` defaults `false` (and respects `trusted_ips_json`), so the other staff in the office are NOT locked out.
4. **Outlook M365 Greylisting Delay:** `no-reply@quote.risklocker.com` with Enforced TLS, Tracking OFF, SPF/DKIM/DMARC, and Exchange Online Tenant Allow List delivers in 2–5s; Dev can adjust `otp_ttl_seconds` in DB policy without code deploys if M365 lags.
5. **Accidental Shared Group Assigned to `otp_email`:** DB partial unique index `uq_users_active_otp_email_lower` + UI warning mathematically prevents two active staff sharing one OTP inbox.
6. **User Clicks "Cancel" on Google Consent:** `/callback?error=access_denied` handled cleanly -> clears tx cookie, redirects to `/login?error=oauth_cancelled` (no 422 crash, no false ban).
7. **Dual-Stack IPv4↔IPv6 Shift During Google Redirect:** Callback validates HttpOnly `__Host-rl_oauth_tx` + PKCE + state; IP shift during the 10s redirect logs an anomaly instead of falsely breaking mobile/IPv6 logins.
8. **Two Login Tabs Open Simultaneously:** Overwritten `__Host-rl_oauth_tx` returns calm `"Login session superseded by another tab — please click Continue again"` (no false intrusion ban).
9. **Dev Tries Cutover Before Pilot/Self Ready:** Pre-flight validator blocks `auth_mode='google_otp_only'` unless Google creds, Resend creds, and acting `dev`'s `google_email` + `otp_email` are configured; remaining unconfigured staff show as an explicit warning count so the `1 dev, 1 admin, 2 staff` pilot can proceed safely.
10. **Admin Tries to Ban Own IP, a `dev` Account, or `0.0.0.0/0`:** Rejected (`400`) by `security_ban_service` + CIDR floor (`>= /16` IPv4, `>= /32` IPv6).
11. **Resend Down During OTP Send:** Synchronous 10s timeout -> invalidates OTP challenge, logs `otp_delivery_failed`, redirects cleanly to `/login?error=otp_delivery_failed`.
12. **Resend Quota Starvation (Intrusion Email Bomb):** Per-`(ip, category)` 5-min email throttle + circuit breaker pauses non-OTP alerts on `429`, preserving OTP delivery.
13. **PM2 Rollback After Migration `120`:** Runbook includes mandatory pre-migration `pg_dump` + exact rollback SQL (`UPDATE public.users SET role='super_admin' WHERE role='dev'`) so reverting to old backend code never locks Sadik out!
14. **Cloudflare Orange vs Grey Cloud Mismatch:** Pre-deploy `dig +short quote.risklocker.com` determines Mode A (Grey/Direct) vs Mode B (Orange/Proxied + UFW Cloudflare-only lock) — zero risk of banning Cloudflare edge IPs.
15. **Bot Flood Exhausting GeoIP APIs or Postgres Disk:** Offline `.mmdb` GeoIP + bounded RAM aggregator (`4096` keys) + 6h retention pruning job keep RAM `< 4 MB` and DB size bounded indefinitely.
16. **Burp Suite `CF-Connecting-IP` / `XFF` Spoofing:** Blocked across Nginx (per-location include), Next.js `app/api/[...path]/route.ts`, and `client_address.py`.
17. **Burp Turbo Intruder Parallel OTP Race:** Serialized by real Postgres `SELECT ... FOR UPDATE` + 3-try burn + 60s expiry + 8-digit keyspace (`10^8`).
18. **Burp Skipping UI / Location / Forging Responses / Replaying OAuth or Stolen Cookies:** Server-minted challenges, encrypted PKCE `code_verifier`, RS256 JWKS + `nonce` + `email_verified=true`, `google_sub` pin, Haversine GPS/IP spoofing check (`reject (0,0)`), transport fingerprint + IP auto-revoke, and `410 Gone` on legacy password endpoints.
19. **Clickjacking Login vs Embedded PDF Preview Conflict:** `frontend/next.config.mjs` `headers()` sets `X-Frame-Options: DENY` and `frame-ancestors 'none'` strictly on `/` and `/login*`, while authenticated workspace routes keep `SAMEORIGIN` / `frame-ancestors 'self'`, and `deploy.yml:385-391` no longer clobbers them via `sed`.
20. **CI / Playwright / PM2 Healthcheck Breakage:** `config.py` never crashes CI `APP_ENV=production` pytest when OAuth/Resend secrets are absent; `/api/health` and loopback exempt from `curl/*` WAF rules; `/login` returns HTTP `200` for `deploy.yml:373`; `a11y-and-responsive.spec.ts` updated for new `/` and `/login`; `test_security_boundaries.py` documents `/api/auth/google/init` and `/api/auth/otp/verify`.

---

## 4. OWASP Top 10 (2021) & ASVS Level 3 Control Matrix

| OWASP Category | RiskLocker Control Implemented | Exact Code Location |
| :--- | :--- | :--- |
| **A01: Broken Access Control** | Explicit `require_role` (`dev`/`admin`/`staff`); `dev > admin > staff` hierarchy; Next.js middleware accepting `__Host-` + plain cookie; HMAC-SHA256 CSRF on BOTH active sessions AND pending OTP verify; `Origin` + `Sec-Fetch-Site`. | `rbac.py`, `http_security.py`, `middleware.ts`, `auth_service.py` |
| **A02: Cryptographic Failures** | Enforced TLS on Resend; `HSTS`, `HttpOnly`, `Secure`, `__Host-` cookies; 384-bit CSPRNG opaque tokens (SHA-256 in DB); 8-digit CSPRNG OTP (HMAC-SHA256 in DB); Fernet-encrypted PKCE `code_verifier`; RS256 JWKS verification. | `security.py`, `cookies.py`, `google_oauth_service.py`, `otp_service.py` |
| **A03: Injection** | Parameterized SQLAlchemy queries; `StrictRequest` Pydantic schemas; `html.escape(..., quote=True)` in all emails; Malaysian-safe multi-token SQLi/XSS/CmdInj/XXE WAF detection. | `threat_shield.py`, `schemas.py`, `security_notification_service.py` |
| **A04: Insecure Design** | Zero-Trust Google OIDC + Out-of-Band Outlook OTP; DB-driven policy engine with self-lockout guardrails; Resend OTP quota shield; bounded RAM aggregator + offline `.mmdb` GeoIP; SSH break-glass CLI. | `security_policy_service.py`, `threat_aggregator_service.py`, `commands/auth_breakglass.py` |
| **A05: Security Misconfiguration** | `CF-Connecting-IP` fix across Nginx + Next.js proxy + FastAPI; canonicalized honeypot routed in Nginx; scoped clickjacking `DENY` on `/` & `/login*` in `next.config.mjs`; `robots.ts` `Disallow: /`; `Permissions-Policy: geolocation=(self)`; security self-observability in `/api/security/runtime`. | `client_address.py`, `nginx-quote-risklocker.conf`, `route.ts`, `next.config.mjs`, `robots.ts`, `deploy.yml` |
| **A06: Vulnerable Components** | Pin `PyJWT==2.15.1`, `cryptography==50.0.0`, `geoip2==5.0.1`, `leaflet==1.9.4`; zero unmaintained React-18 wrappers; zero client Google JS SDKs. | `requirements.txt`, `frontend/package.json` |
| **A07: Identification & Auth Failures** | Password login & change-password hard-disabled (`410 Gone`) post-cutover; PKCE + state + nonce + `email_verified=true` + `google_sub` pin; 60s 8-digit OTP (`FOR UPDATE` 3-try burn); 12h session cap; max 1 session; IP & transport-fingerprint auto-revoke + instant multi-tab SSE logout. | `google_oauth_service.py`, `otp_service.py`, `auth_service.py`, `realtime.py`, `useRealtimeSync.ts` |
| **A08: Software & Data Integrity Failures** | Checksummed forward-only migration `120` (`verify_schema_version()`); immutable `audit_events` diffs; email alerts on any user/role/policy mutation; pre-migration backup & rollback runbook. | `migrations/120_*.sql`, `auth_service.py`, `security_policy_service.py` |
| **A09: Security Logging & Monitoring Failures** | Pure Map-Based Live SOC (`LeafletSocMap.tsx`), `security_threat_events`, live SSE threat push, MYT+UTC Resend alerts, scheduled retention pruning + PDPA GPS expiry. | `security.py`, `SecurityMapTab.tsx`, `ThreatsAndBansTab.tsx` |
| **A10: Server-Side Request Forgery (SSRF)** | Hardcoded Google OIDC & Resend endpoints; strict `ipaddress` public-IP filter before GeoIP lookup (skipping RFC1918/loopback/`169.254.169.254`); `ThreatShieldMiddleware` blocks SSRF cloud-metadata probes; plaintext `http://ip-api.com` removed. | `google_oauth_service.py`, `security_telemetry_service.py`, `threat_shield.py` |

---

## 5. Database Schema (`migrations/120_enterprise_auth_soc_and_policies.sql`) & Exact API Contracts

### 5A. Exact PostgreSQL DDL (Zero Data Loss, All 38 FKs Preserved)

1. **`public.users` (In-Place Upgrade):**
   - Add: `google_email VARCHAR(255)`, `google_sub VARCHAR(255)`, `otp_email VARCHAR(255)`, `alert_email VARCHAR(255)`, `google_linked_at TIMESTAMPTZ`, `auth_notified_at TIMESTAMPTZ`.
   - Data updates (preserving exact `id` UUID and `email`):
     - `UPDATE public.users SET role = 'dev' WHERE role = 'super_admin';`
     - `UPDATE public.users SET name = 'Sadik' WHERE LOWER(email) = 'system@risklocker.com';`
   - Constraint: replace `users_role_check` with `CHECK (role IN ('dev', 'admin', 'staff'))`.
   - Partial unique indexes:
     - `uq_users_google_email_lower ON public.users (LOWER(google_email)) WHERE google_email IS NOT NULL`
     - `uq_users_google_sub ON public.users (google_sub) WHERE google_sub IS NOT NULL`
     - `uq_users_active_otp_email_lower ON public.users (LOWER(otp_email)) WHERE otp_email IS NOT NULL AND status = 'active'`
2. **`public.auth_sessions` Alterations:**
   - Add: `auth_method VARCHAR(32) NOT NULL DEFAULT 'password'`, `transport_fingerprint VARCHAR(64)`, `browser_geo_lat NUMERIC(9, 6)`, `browser_geo_lng NUMERIC(9, 6)`, `browser_geo_accuracy_m NUMERIC(10, 2)`, `gps_ip_distance_km NUMERIC(10, 2)`, `login_telemetry_json JSONB NOT NULL DEFAULT '{}'::jsonb`, `otp_verified_at TIMESTAMPTZ`, `revocation_reason VARCHAR(80)`.
3. **`public.ip_geo_cache` Alterations:**
   - Add: `latitude NUMERIC(9, 6)`, `longitude NUMERIC(9, 6)`, `is_proxy BOOLEAN NOT NULL DEFAULT FALSE`, `is_hosting BOOLEAN NOT NULL DEFAULT FALSE`.
4. **`public.security_policies` (Singleton `id = 1` with Cross-Column `CHECK` Constraints):**
   - Columns: `id SMALLINT PRIMARY KEY DEFAULT 1 CHECK (id = 1)`, `auth_mode VARCHAR(32) DEFAULT 'transition' CHECK (auth_mode IN ('transition', 'google_otp_only'))`, `require_live_geolocation BOOLEAN DEFAULT TRUE`, `geolocation_max_age_seconds INTEGER DEFAULT 180 CHECK (geolocation_max_age_seconds BETWEEN 30 AND 900)`, `otp_length SMALLINT DEFAULT 8 CHECK (otp_length IN (6, 8))`, `otp_ttl_seconds INTEGER DEFAULT 60 CHECK (otp_ttl_seconds BETWEEN 30 AND 300)`, `otp_max_attempts SMALLINT DEFAULT 3 CHECK (otp_max_attempts BETWEEN 1 AND 10)`, `session_idle_hours SMALLINT DEFAULT 12 CHECK (session_idle_hours BETWEEN 1 AND 72)`, `session_max_hours SMALLINT DEFAULT 12 CHECK (session_max_hours BETWEEN 1 AND 720)`, `max_active_sessions_per_user SMALLINT DEFAULT 1 CHECK (max_active_sessions_per_user BETWEEN 1 AND 10)`, `auto_revoke_on_ip_change BOOLEAN DEFAULT TRUE`, `ip_drift_match_mode VARCHAR(16) DEFAULT 'exact' CHECK (ip_drift_match_mode IN ('exact', 'subnet_24'))`, `auto_revoke_on_device_change BOOLEAN DEFAULT TRUE`, `auto_ban_unauthorized_google BOOLEAN DEFAULT TRUE`, `auto_ban_unauthorized_ip BOOLEAN DEFAULT FALSE`, `gps_ip_mismatch_alert_km NUMERIC(10, 2) DEFAULT 250.00`, `geofence_enabled BOOLEAN DEFAULT FALSE`, `geofence_label VARCHAR(120)`, `geofence_center_lat NUMERIC(9, 6)`, `geofence_center_lng NUMERIC(9, 6)`, `geofence_radius_km NUMERIC(10, 2)`, `geofence_action VARCHAR(16) DEFAULT 'alert_only' CHECK (geofence_action IN ('alert_only', 'block'))`, `bot_trap_enabled BOOLEAN DEFAULT TRUE`, `bot_trap_auto_ban_enabled BOOLEAN DEFAULT TRUE`, `bot_trap_ban_threshold SMALLINT DEFAULT 3 CHECK (bot_trap_ban_threshold BETWEEN 1 AND 50)`, `bot_trap_window_seconds INTEGER DEFAULT 600 CHECK (bot_trap_window_seconds BETWEEN 60 AND 86400)`, `threat_retention_days SMALLINT DEFAULT 90 CHECK (threat_retention_days BETWEEN 7 AND 365)`, `gps_retention_days SMALLINT DEFAULT 90 CHECK (gps_retention_days BETWEEN 7 AND 365)`, `trusted_ips_json JSONB NOT NULL DEFAULT '[]'::jsonb`, `updated_by UUID REFERENCES public.users(id) ON DELETE SET NULL`, `updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()`.
   - Cross-column checks:
     - `CONSTRAINT chk_policy_idle_le_max CHECK (session_idle_hours <= session_max_hours)`
     - `CONSTRAINT chk_policy_geofence_complete CHECK (NOT geofence_enabled OR (geofence_center_lat IS NOT NULL AND geofence_center_lng IS NOT NULL AND geofence_radius_km IS NOT NULL AND geofence_radius_km > 0))`
   - Seed singleton row: `INSERT INTO public.security_policies (id) VALUES (1) ON CONFLICT (id) DO NOTHING;`
5. **`public.auth_oauth_challenges`:** `id`, `state_hash` (UNIQUE), `nonce_hash`, `binding_cookie_hash`, `code_verifier_enc TEXT NOT NULL`, `redirect_to`, `ip_address`, `network_prefix`, `transport_fingerprint`, `device_fingerprint`, `device_token_hash`, `user_agent`, `browser_geo_lat`, `browser_geo_lng`, `browser_geo_accuracy_m`, `geo_telemetry_json`, `expires_at`, `used_at`, `created_at`.
6. **`public.auth_otp_challenges`:** `id`, `user_id` (`ON DELETE CASCADE`), `pending_token_hash` (UNIQUE), `otp_hash`, `google_sub`, `google_email`, `otp_sent_to`, `redirect_to`, `ip_address`, `transport_fingerprint`, `device_fingerprint`, `telemetry_json`, `attempts`, `max_attempts`, `expires_at`, `consumed_at`, `invalidated_at`, `created_at`.
7. **`public.security_bans`:** `id`, `ban_type` (`google_sub|email|ip|subnet|device_token|device_fingerprint`), `ban_value`, `is_active`, `source` (`auto_intrusion|auto_bot_trap|manual`), `reason`, `evidence_json`, `hit_count`, `last_hit_at`, `banned_by`, `banned_at`, `lifted_by`, `lifted_at`, `lift_reason`; partial unique index `uq_security_bans_active_target ON (ban_type, LOWER(ban_value)) WHERE is_active = TRUE`.
8. **`public.security_threat_events`:** `id`, `category`, `severity`, `owasp_code`, `rule_id`, `ip_address`, `network_prefix`, `method`, `path`, `attempted_email`, `google_sub`, `user_id`, `geo_city`, `geo_region`, `geo_country`, `geo_country_code`, `geo_isp`, `geo_asn`, `latitude`, `longitude`, `browser_geo_lat`, `browser_geo_lng`, `gps_ip_distance_km`, `device_type`, `device_os`, `device_browser`, `device_fingerprint`, `user_agent`, `action_taken`, `hit_count`, `evidence_json`, `first_seen_at`, `last_seen_at`; indexed by `last_seen_at`, `(category, last_seen_at)`, `(ip_address, last_seen_at)`, and partial coords index.
9. **Supabase RLS Hardening:** `REVOKE ALL ON TABLE ... FROM anon, authenticated;` and `ALTER TABLE ... ENABLE ROW LEVEL SECURITY;` on all 5 new tables.

### 5B. Exact JSON API Contracts & Coordinate Validation Bounds

- **`GET /api/auth/public-config`** (`200`):
  `{ auth_mode: "transition" | "google_otp_only", require_live_geolocation: boolean, otp_length: 6 | 8, otp_ttl_seconds: number, google_enabled: boolean }`
- **`POST /api/auth/google/init`** (Request `StrictRequest`):
  `{ lat: number | null (-90..90), lng: number | null (-180..180), accuracy_m: number | null (0..50000), geo_timestamp_ms: number | null, client_tz: string | null (<=80), client_screen: string | null (<=40), client_gpu: string | null (<=160), redirect_to: string (default "/upload/marketing-comparison", regex ^/[a-zA-Z0-9/_?&=%.-]*$, rejects // and \) }`
  - Reject `(lat == 0 and lng == 0)` (Null Island) with `400`.
  - Response (`200`): `{ authorize_url: string, expires_in_seconds: 180 }` (+ sets `HttpOnly SameSite=Lax` `__Host-rl_oauth_tx` & `__Host-rl_dev`).
- **`GET /api/auth/otp/status`** (`200`):
  `{ masked_email: string, expires_at: string, seconds_remaining: number, attempts_remaining: number, otp_length: 6 | 8 }` (`401/410` if missing/expired).
- **`POST /api/auth/otp/verify`** (Request: `{ code: string (regex ^[0-9]{6,8}$) }`, requires `X-CSRF-Token` matching `rl_otp_csrf`):
  - Response (`200`): `{ user: SerializedUser, redirect_to: string }` (+ sets `__Host-risklocker_session` & `risklocker_csrf`, clears OTP pending cookies).
- **`GET /api/security/map-feed?window=live|24h|7d|30d&layers=staff,logins,threats,intrusions`** (`200`):
  `{ generated_at: string, active_staff_pins: MapStaffPin[], historical_login_pins: MapLoginPin[], threat_pins: MapThreatPin[], gps_ip_drift_arcs: MapDriftArc[], geofence_overlay: { enabled: boolean, label: string | null, lat: number | null, lng: number | null, radius_km: number | null } }`
- **`GET /api/security/runtime`** adds `security_engine`:
  `{ ban_cache_size: number, ban_cache_last_sync_at: string | null, pg_listener_connected: boolean, threat_buffer_depth: number, threat_buffer_dropped_total: number, jwks_last_refresh_at: string | null, resend_last_error: string | null, mmdb_loaded: boolean }`

---

## 6. File-by-File, Line-by-Line Engineering Implementation Plan (14 TDD Tasks)

### Complete File Inventory
- **New Backend & CLI (9 files):** `migrations/120_enterprise_auth_soc_and_policies.sql`, `backend/app/services/security_policy_service.py`, `backend/app/services/security_ban_service.py`, `backend/app/services/threat_aggregator_service.py`, `backend/app/core/threat_shield.py`, `backend/app/services/google_oauth_service.py`, `backend/app/services/otp_service.py`, `commands/auth_breakglass.py`, `commands/seed_auth_identities.py`.
- **New Frontend (11 files):** `frontend/src/lib/roles.ts`, `frontend/src/app/robots.ts`, `frontend/src/app/login/verify-otp/page.tsx`, `frontend/src/components/auth/RestrictedGateView.tsx`, `LocationPermissionStep.tsx`, `BlockedAccessCard.tsx`, `frontend/src/components/settings/EditUserIdentityDialog.tsx`, `frontend/src/components/security/SocMapCanvas.tsx` (originally `LeafletSocMap.tsx`), `SecurityMapTab.tsx`, `ThreatsAndBansTab.tsx`, `SecurityPoliciesTab.tsx`.
- **Modified Infra / Deploy / Config (10 files):** `requirements.txt`, `frontend/package.json`, `.env.example`, `deploy/nginx-quote-risklocker.conf`, `deploy/nginx-risklocker-proxy-headers.conf` (new snippet), `deploy/nginx-risklocker-ratelimit.conf` (new conf.d), `.github/workflows/deploy.yml`, `ecosystem.config.cjs`, `docker-compose.yml`, `frontend/next.config.mjs`.
- **Modified Core Backend & Role Unification (38 backend files + 12 frontend files + 12 test files + `tests/security/test_google_oauth_otp_soc.py` + `frontend/e2e/a11y-and-responsive.spec.ts`).**

---

### Task 1: Dependencies, Config, P0 Proxy Header Hardening, Nginx Traps & Deploy Parity
- **Files:** `requirements.txt`, `.env.example`, `backend/app/core/config.py:21-337`, `backend/app/core/client_address.py:60-104`, `backend/app/services/security_telemetry_service.py:123-317`, `frontend/src/app/api/[...path]/route.ts:29-57`, `deploy/nginx-quote-risklocker.conf`, `deploy/nginx-risklocker-proxy-headers.conf` (new), `deploy/nginx-risklocker-ratelimit.conf` (new), `frontend/next.config.mjs`, `.github/workflows/deploy.yml:383-398`, `ecosystem.config.cjs:66-76`, `docker-compose.yml:57-61`.
- [ ] **Step 1:** Write failing tests in `tests/security/test_security_boundaries.py` verifying: `CF-Connecting-IP` & `cf-ipcity` ignored when `trust_cloudflare_headers=False`; `Settings` loads cleanly in `APP_ENV=production` even without `GOOGLE_CLIENT_ID`/`RESEND_API_KEY` (CI pytest compatibility); flexible `SESSION_IDLE_HOURS` accepted; `compute_transport_fingerprint` depends strictly on browser-native headers + `device_token_hash` (invariant across `X-Client-Tz`/`X-Client-Screen` presence/absence).
- [ ] **Step 2:** Run pytest -> verify FAIL.
- [ ] **Step 3:** Implement:
  - Pin `PyJWT==2.15.1`, `cryptography==50.0.0`, `geoip2==5.0.1` in `requirements.txt`.
  - Add canonical cookie name properties + `google_*`, `resend_*` (default `no-reply@quote.risklocker.com`), `trust_cloudflare_headers=False`, `geoip_mmdb_path` to `config.py`; remove rigid `session_idle_hours != 8` crash.
  - Guard `CF-*` headers in `client_address.py` & `security_telemetry_service.py`; add `compute_transport_fingerprint()`; add local `.mmdb` reader (`geoip2.database.Reader` if file exists) + rate-capped HTTPS `ipwho.is` fallback (remove plaintext `http://ip-api.com`!).
  - Strip `cf-connecting-ip`, `cf-ip*`, `cf-region`, `cf-asn`, `x-geo-*` in `frontend/src/app/api/[...path]/route.ts`.
  - Update Nginx config with: honeypot trap `location` block to `127.0.0.1:8100`, shared per-location proxy-headers include snippet (documenting Mode A Direct vs Mode B Cloudflare Proxied), `conf.d` `limit_req_zone`, `X-Robots-Tag: noindex`, `Permissions-Policy: geolocation=(self)`, and CartoDB tile CSP (`https://*.basemaps.cartocdn.com`).
  - Add route-scoped `headers()` in `frontend/next.config.mjs` setting `X-Frame-Options: DENY` and `frame-ancestors 'none'` strictly on `/` and `/login*`, and update `deploy.yml:383-398` so CI deploys preserve Leaflet CSP and do not overwrite per-route headers.
- [ ] **Step 4:** Re-run pytest -> verify PASS.

### Task 2: Forward Migration `120` & SQLAlchemy ORM Models
- **Files:** Create `migrations/120_enterprise_auth_soc_and_policies.sql`; modify `backend/app/models/enums.py:8-13`, `backend/app/models/tables.py:55-110, 1849-1864`; test `tests/security/test_google_oauth_otp_soc.py`.
- [ ] **Step 1:** Write failing SQLite + Postgres (`RL_TEST_POSTGRES_URL`) tests verifying migration `120` discovery, `Base.metadata.create_all`, `UPDATE users SET name='Sadik' WHERE email='system@risklocker.com'` (keeping email untouched!), `role='dev'`, cross-column `CHECK` constraints, partial unique indexes, and RLS enabled.
- [ ] **Step 2:** Run pytest -> verify FAIL.
- [ ] **Step 3:** Author `migrations/120_enterprise_auth_soc_and_policies.sql` per Section 5A and mirror in `tables.py` & `enums.py` (`DEV`, `ADMIN`, `STAFF`).
- [ ] **Step 4:** Re-run pytest -> verify PASS.

### Task 3: Complete 3-Role Unification (`dev > admin > staff`) Across 38 BE / 12 FE / 12 Test Files
- **Files:** `backend/app/auth/rbac.py`, `backend/app/services/auth_service.py`, all 36 remaining backend files, new `frontend/src/lib/roles.ts`, all 12 frontend files, and all 12 test files (`test_rbac_and_staff_isolation.py`, `test_security.py`, `test_auth_lockout_and_resend.py`, etc.).
- [ ] **Step 1:** Write/update failing tests enforcing `dev > admin > staff`: `dev` allowed in `APP_ENV=production`, `dev` manages `admin` & `staff` (not self-delete), `admin` manages `staff` & `admin` only (cannot see/edit/revoke `dev`), `staff` manages none, and grep assertion confirming zero `"super_admin"`/`"Master Admin"`/`"Primary Admin"` remain in `backend/app` or `frontend/src`.
- [ ] **Step 2:** Run pytest -> verify FAIL.
- [ ] **Step 3:** Rewrite every role check explicitly (paying special attention to formerly-inverted `dev` restrictions in `auth.py:508-509`, `auth_service.py:289, 414-420, 516, 632, 681`, `security.py`, `settings/users/page.tsx`, `AdminFollowProvider.tsx`, `RealtimePresenceBanner.tsx`, `comparison-matrix.tsx:2226`).
- [ ] **Step 4:** Run full pytest + `cd frontend; npx tsc --noEmit` -> verify PASS.

### Task 4: DB-Driven Security Policy Engine & Single-Connection `LISTEN/NOTIFY` Sync
- **Files:** Create `backend/app/services/security_policy_service.py`; modify `backend/app/services/realtime_pg_bridge.py:24-117`.
- [ ] **Step 1:** Write failing tests for policy defaults, `dev`-only `auth_mode` cutover guardrails (allows pilot group `1 dev, 1 admin, 2 staff` with warning count for remaining unconfigured staff; hard-blocks if acting `dev` or Google/Resend creds are missing), cross-column validation (`session_idle_hours <= session_max_hours`), and cache invalidation.
- [ ] **Step 2:** Run pytest -> verify FAIL.
- [ ] **Step 3:** Implement `security_policy_service.py` and extend `realtime_pg_bridge.py` to execute `LISTEN risklocker_security_sync` on the **same single `psycopg` connection**, dispatching invalidation callbacks to `PolicyCache` and `BanCache` plus cross-process SSE disconnect envelopes to `realtime_hub`.
- [ ] **Step 4:** Run pytest -> verify PASS.

### Task 5: O(1) BanCache, Bounded Threat Aggregator, Honeypot/OWASP Shield & Exact LIFO Middleware Stack
- **Files:** Create `backend/app/services/security_ban_service.py`, `backend/app/services/threat_aggregator_service.py`, `backend/app/core/threat_shield.py`; modify `backend/app/core/http_security.py:17-96`, `backend/app/main.py:150-206`.
- [ ] **Step 1:** Write failing tests: `/WP-ADMIN`, `//wp-admin`, `/%2eenv` return `403` and collapse 1,000 hits into 1 DB row; `?q=' UNION SELECT 1,2--` and `UA: sqlmap/1.7` return `403`; `?search=Dato' Seri Union` and multipart PDF `/api/uploads` pass cleanly; `/api/health` with `curl/8.0` on `127.0.0.1` returns `200`; manual ban rejects caller's own IP, any `dev`, and CIDRs `< /16`; OTP pending CSRF enforced on `/api/auth/otp/verify`; `Cache-Control: no-store` set on `/api/auth/*`, `/api/security/*`, `/api/users/*`.
- [ ] **Step 2:** Run pytest -> verify FAIL.
- [ ] **Step 3:** Implement `security_ban_service.py`, `threat_aggregator_service.py`, `threat_shield.py`; update `http_security.py` (OTP pending CSRF + `Sec-Fetch-Site` + `no-store`); wire exact LIFO middleware order + 5s aggregator flush task + 6h retention/PDPA pruning loop in `main.py` lifespan.
- [ ] **Step 4:** Run pytest -> verify PASS.

### Task 6: Google OAuth 2.0 + PKCE (Encrypted Verifier) + RS256 JWKS Verification & Canonical Cookies
- **Files:** Create `backend/app/services/google_oauth_service.py`; modify `backend/app/auth/cookies.py:14-51`.
- [ ] **Step 1:** Write failing tests (ephemeral RSA-2048 JWKS mock): GPS validation (rejects missing/stale/`(0,0)`), open-redirect rejection, `?error=access_denied` graceful redirect, dual-stack IP shift anomaly (not hard block), encrypted `code_verifier` in DB, Login CSRF (`binding_cookie` mismatch), replayed `state`, wrong `nonce`, `email_verified=False`, `google_sub` mismatch, unauthorized Gmail auto-ban + GPS-vs-IP Haversine mismatch flag.
- [ ] **Step 2:** Run pytest -> verify FAIL.
- [ ] **Step 3:** Implement `google_oauth_service.py` and canonical `__Host-`/`SameSite=Lax` helpers in `cookies.py`.
- [ ] **Step 4:** Run pytest -> verify PASS.

### Task 7: 8-Digit 60-Second OTP Service, Policy-Driven 12h Single-Session & Auto-Revocation
- **Files:** Create `backend/app/services/otp_service.py`; modify `backend/app/services/auth_service.py:174-769`, `backend/app/api/deps.py:48-88`, `backend/app/core/rate_limit.py:36-53`.
- [ ] **Step 1:** Write failing unit tests (SQLite) + Postgres concurrency test (`RL_TEST_POSTGRES_URL`): 8-digit OTP HMAC-only storage, 61s expiry (`410`), 3rd wrong try burns challenge, 20 parallel Postgres `FOR UPDATE` attempts serialize strictly, valid OTP pins `google_sub`, enforces `max_active_sessions_per_user=1`, mints policy-driven `12h` session; mid-session IP change or `transport_fingerprint` change immediately revokes (`401`) + emits cross-process SSE kill; normal `GET /auth/me` without `X-Client-Tz`/`X-Client-Screen` succeeds; `/api/auth/login` AND `/api/auth/change-password` return `410 Gone` in `google_otp_only`.
- [ ] **Step 2:** Run pytest -> verify FAIL.
- [ ] **Step 3:** Implement `otp_service.py`; update `deps.py` (pass full request headers & `__Host-rl_dev` cookie into `authenticate_session`, read canonical cookie name); update `auth_service.py` and `rate_limit.py`.
- [ ] **Step 4:** Run pytest -> verify PASS.

### Task 8: Resend Transactional Email Engine (`no-reply@quote.risklocker.com`) & Quota Shield
- **Files:** Modify `backend/app/services/security_notification_service.py:1-130`.
- [ ] **Step 1:** Write failing tests: OTP sent synchronously ONLY to `user.otp_email` from `no-reply@quote.risklocker.com`; Batch login alert goes to `[actor] + [all active dev & admin]` Outlook `alert_email`s (MYT+UTC, Google Maps link, HTML-escaped); intrusion email throttling (5m dedupe per `(ip, category)`) + `429` circuit breaker preserves OTP delivery; `BackgroundTasks` payloads are plain dicts (no ORM instances).
- [ ] **Step 2:** Run pytest -> verify FAIL.
- [ ] **Step 3:** Implement upgraded `security_notification_service.py`.
- [ ] **Step 4:** Run pytest -> verify PASS.

### Task 9: Auth, Dual-Email Users, SOC Map/Threat/Ban/Policy Routers & Instant SSE Eviction
- **Files:** Modify `backend/app/api/schemas.py:15-39`, `backend/app/api/routers/auth.py:385-602`, `backend/app/api/routers/security.py:27-531`, `backend/app/api/routers/realtime.py:72-125`, `backend/app/services/realtime_hub.py:17, 165-210`, `backend/app/services/security_telemetry_service.py:532-623` (add `security_engine` self-observability), `tests/security/test_security_boundaries.py:114-118` (add `/api/auth/google/init` and `/api/auth/otp/verify` to `DOCUMENTED_EXEMPTIONS`).
- [ ] **Step 1:** Write failing HTTP integration tests for all Section 5B endpoints, RBAC boundaries (`staff` -> `403`, `admin` -> `403` on `auth_mode`), `session_revoked` SSE frame emission, and route reflection test passing.
- [ ] **Step 2:** Run pytest -> verify FAIL.
- [ ] **Step 3:** Implement schemas, endpoints, `session_revoked` SSE frame + `pg_notify` disconnect broadcast, and `security_engine` runtime diagnostics.
- [ ] **Step 4:** Run pytest -> verify PASS.

### Task 10: Pilot Seeding CLI (`commands/seed_auth_identities.py`) & SSH Break-Glass CLI (`commands/auth_breakglass.py`)
- **Files:** Create `commands/seed_auth_identities.py`, `commands/auth_breakglass.py`; modify `backend/app/cli.py:1-84`.
- [ ] **Step 1:** Write failing tests verifying: `seed_auth_identities.py` updates existing users in-place by `email` (preserving UUIDs!) for the initial `1 dev, 1 admin, 2 staff` pilot (assigning `google_email`, `otp_email`, optional `alert_email`, `name='Sadik'` on `system@risklocker.com`) idempotently; `auth_breakglass.py` `status`, `set-user-emails`, `unban`, and `set-auth-mode` work cleanly and broadcast `pg_notify` SSE eviction.
- [ ] **Step 2:** Run pytest -> verify FAIL.
- [ ] **Step 3:** Implement both CLIs and update `backend/app/cli.py`.
- [ ] **Step 4:** Run pytest -> verify PASS.

### Task 11: Frontend Public Gate (`/`), Location-Gated Login (`/login`), 60s OTP (`/login/verify-otp`) & Multi-Tab SSE Logout
- **Files:** Create `frontend/src/app/robots.ts`, `frontend/src/components/auth/RestrictedGateView.tsx`, `LocationPermissionStep.tsx`, `BlockedAccessCard.tsx`, `frontend/src/app/login/verify-otp/page.tsx`; modify `frontend/src/app/page.tsx`, `frontend/src/app/login/page.tsx`, `frontend/src/middleware.ts`, `frontend/src/lib/auth.ts`, `frontend/src/lib/api.ts`, `frontend/src/hooks/useRealtimeSync.ts:140-260`, `frontend/e2e/a11y-and-responsive.spec.ts`.
- [ ] **Step 1:** Implement `/` Gate (`risklocker.com` + `track.risklocker.com` cards + Staff Login button), `/login` (live GPS step + "Continue with Google" + graceful `?error=oauth_cancelled` & `?status=blocked` + collapsible legacy login during `transition` only, always HTTP `200` SSR), `/login/verify-otp` (60s server-synced countdown, 8-digit segmented paste-ready input, zero Resend button), dual-cookie `middleware.ts` (`__Host-risklocker_session` OR `risklocker_session`), `rl_otp_csrf` in `api.ts`, and `session_revoked` SSE + `BroadcastChannel` multi-tab instant logout in `useRealtimeSync.ts`.
- [ ] **Step 2:** Update `frontend/e2e/a11y-and-responsive.spec.ts` to cover `/` Gate + `/login` with Axe WCAG 2.2 AA and run `cd frontend; npx tsc --noEmit; npm run lint`.

### Task 12: Frontend Dual-Email User Management & Pilot Onboarding Center (`/settings/users`)
- **Files:** Create `frontend/src/components/settings/EditUserIdentityDialog.tsx`; modify `frontend/src/app/settings/users/page.tsx`.
- [ ] **Step 1:** Implement readiness banner (`X / Y users configured`), dual-email columns (Approved Gmail + `Google Linked` badge, Individual Outlook OTP Email with private-inbox warning, optional Alert Email), `Dev / Admin / Staff` roles via `frontend/src/lib/roles.ts`, **"Save & Notify Staff"**, **"Reset Google Link"**, and hide password inputs once `auth_mode === 'google_otp_only'`.
- [ ] **Step 2:** Run `cd frontend; npx tsc --noEmit; npm run lint`.

### Task 13: Frontend Pure Map-Based Live SOC, Bot/OWASP Threats & DB Policies (`/settings/security`)
- **Files:** Modify `frontend/package.json` (`npm install leaflet @types/leaflet`), `frontend/src/components/security/types.ts`, `frontend/src/app/settings/security/page.tsx`, `ActiveSessionsTab.tsx`, `ContainerRuntimeTab.tsx`; create `LeafletSocMap.tsx` (explicit `leaflet/dist/leaflet.css`, custom CSS `L.divIcon` markers, CartoDB Positron + fallback tile error handler, GPS accuracy circles, drift arcs, geofence ring, World/Malaysia/JB/Fit-All quick zooms), `SecurityMapTab.tsx`, `ThreatsAndBansTab.tsx`, `SecurityPoliciesTab.tsx`.
- [ ] **Step 1:** Install `leaflet` & `@types/leaflet`, build all 4 modular SOC components (`< 350L` each), make **Live SOC Map** the default 1st tab on `/settings/security`, and surface `security_engine` self-observability in `ContainerRuntimeTab.tsx`.
- [ ] **Step 2:** Run `cd frontend; npx tsc --noEmit; npm run lint; npm run build`.

### Task 14: Full CI/Security Gate Verification & Living Docs Auto-Sync
- **Files:** Modify `docs/testing/00-SYSTEM-MAP-AND-DOMINO-CHAINS.md`, `docs/testing/01-SUPER-ADMIN-AND-STAFF-USE-CASES.md`, `docs/testing/04-DATABASE-CONSTRAINTS-AND-INTEGRITY-CATALOG.md`, `docs/core/STATE.md` (`<= 80` lines), regenerated `docs/generated/CODEBASE-MAP.md`.
- [ ] **Step 1:** Run backend suite (`APP_ENV=production` & local, plus Postgres tests if `RL_TEST_POSTGRES_URL` active): `$env:PYTHONPATH="backend"; .\.venv\Scripts\python.exe -m pytest -q`.
- [ ] **Step 2:** Run frontend checks: `cd frontend; npx tsc --noEmit; npm run lint; npm run build; npx playwright test e2e/a11y-and-responsive.spec.ts --project=chromium`.
- [ ] **Step 3:** Run all RiskLocker CI integrity gates: `python commands/update-code-map.py`, `python commands/verify-brain.py`, `python commands/security-audit.py`, `python commands/sync-agent-bridges.py --check`.

---

## 7. Zero-Lockout Production Cutover & Rollback Runbook

1. **Pre-Deploy Preparation (Before Merging to `main`):**
   - **Check Cloudflare DNS Proxy Status:** Run `dig +short quote.risklocker.com`.
     - If IP matches your VPS -> deploy **Nginx Mode A** (strip `CF-*`/`X-Geo-*`, `TRUST_CLOUDFLARE_HEADERS=false`).
     - If IP is Cloudflare (`104.x`/`172.64–71.x`) -> deploy **Nginx Mode B** (`set_real_ip_from <Cloudflare CIDRs>`, `real_ip_header CF-Connecting-IP`, UFW restrict ports 80/443 strictly to Cloudflare IPs, `TRUST_CLOUDFLARE_HEADERS=true`).
   - Rotate Google OAuth Client Secret and Resend API Key shared in chat; place fresh keys in VPS `/var/www/html/quote_risklocker/.env` with `GOOGLE_REDIRECT_URI=https://quote.risklocker.com/api/auth/google/callback` and `RESEND_FROM_EMAIL="RiskLocker Security <no-reply@quote.risklocker.com>"`.
   - Optionally download DB-IP/GeoLite2 City `.mmdb` to `/var/www/html/quote_risklocker/storage/GeoLite2-City.mmdb` and set `GEOIP_MMDB_PATH`.
   - In Resend: enable **Enforced TLS**, disable **Click/Open Tracking**. In Microsoft 365 Exchange Admin Center: whitelist `quote.risklocker.com`.
   - Install `deploy/nginx-risklocker-ratelimit.conf` -> `/etc/nginx/conf.d/`, `deploy/nginx-risklocker-proxy-headers.conf` -> `/etc/nginx/snippets/`, and `deploy/nginx-quote-risklocker.conf` -> `/etc/nginx/sites-available/quote-risklocker`; run `sudo nginx -t && sudo systemctl reload nginx`.
2. **Pre-Migration Safety Backup & Rollback Script:**
   - Take snapshot before deploying: `pg_dump "$DATABASE_URL" -t public.users -Fc -f /tmp/pre_120_users.dump`.
   - **Emergency Rollback SQL (if ever reverting code to pre-120 release):**
     ```sql
     ALTER TABLE public.users DROP CONSTRAINT IF EXISTS users_role_check;
     ALTER TABLE public.users ADD CONSTRAINT users_role_check CHECK (role IN ('super_admin', 'admin', 'staff', 'dev'));
     UPDATE public.users SET role = 'super_admin' WHERE LOWER(email) = 'system@risklocker.com' AND role = 'dev';
     ```
3. **Phase 1 Deploy (`auth_mode = 'transition'`) & Pilot Seeding (`1 dev, 1 admin, 2 staff`):**
   - Deploy runs migration `120` (preserves all user UUIDs, keeps `system@risklocker.com` email intact, sets `name = 'Sadik'`, sets `role = 'dev'`).
   - Seed the initial 4 pilot accounts (`1 dev`, `1 admin`, `2 staff`) via `python commands/seed_auth_identities.py` or `/settings/users` (setting each user's Gmail `google_email` and individual Outlook `otp_email`) and send onboarding notices from `no-reply@quote.risklocker.com`.
   - Test full **Location -> Google -> 8-Digit Outlook OTP -> Dashboard** login, verify Live SOC Map GPS pin, multi-recipient Outlook login alerts, and `/wp-admin` honeypot red pin.
4. **Phase 2 Cutover (`auth_mode = 'google_otp_only'`):**
   - Once pilot (or full team) is verified, Sadik opens `/settings/security` -> **Policies & Controls**, flips `auth_mode` to `Google + OTP Only`, and revokes legacy sessions. Both `/api/auth/login` and `/api/auth/change-password` now return `410 Gone`; remaining staff can be assigned anytime in `/settings/users`.
