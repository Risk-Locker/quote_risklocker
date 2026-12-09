-- 120_enterprise_auth_soc_and_policies.sql
-- Enterprise Authentication (Google OAuth PKCE + 8-digit Outlook OTP + Mandatory GPS),
-- 3-Role Unification (dev / admin / staff; system@risklocker.com display name -> Sadik, email unchanged),
-- DB-Driven Security Policies, OAuth/OTP Challenge Tables, Permanent Bans, and Live Map SOC Threats.

-- 1. In-place upgrade of public.users (ZERO row deletions, all 38 FK UUIDs preserved)
ALTER TABLE public.users
    ADD COLUMN IF NOT EXISTS google_email VARCHAR(255),
    ADD COLUMN IF NOT EXISTS google_sub VARCHAR(255),
    ADD COLUMN IF NOT EXISTS otp_email VARCHAR(255),
    ADD COLUMN IF NOT EXISTS alert_email VARCHAR(255),
    ADD COLUMN IF NOT EXISTS google_linked_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS auth_notified_at TIMESTAMPTZ;

-- Consolidate super_admin -> dev in-place, and update system@risklocker.com display name to Sadik (email untouched)
UPDATE public.users
SET role = 'dev'
WHERE role = 'super_admin';

UPDATE public.users
SET name = 'Sadik'
WHERE LOWER(email) = 'system@risklocker.com';

ALTER TABLE public.users DROP CONSTRAINT IF EXISTS users_role_check;
ALTER TABLE public.users
    ADD CONSTRAINT users_role_check CHECK (role IN ('dev', 'admin', 'staff'));

CREATE UNIQUE INDEX IF NOT EXISTS uq_users_google_email_lower
    ON public.users (LOWER(google_email))
    WHERE google_email IS NOT NULL;

CREATE UNIQUE INDEX IF NOT EXISTS uq_users_google_sub
    ON public.users (google_sub)
    WHERE google_sub IS NOT NULL;

CREATE UNIQUE INDEX IF NOT EXISTS uq_users_active_otp_email_lower
    ON public.users (LOWER(otp_email))
    WHERE otp_email IS NOT NULL AND status = 'active';

-- 2. Extend public.auth_sessions for GPS, two-layer fingerprinting, and auto-revocation provenance
ALTER TABLE public.auth_sessions
    ADD COLUMN IF NOT EXISTS auth_method VARCHAR(32) NOT NULL DEFAULT 'password',
    ADD COLUMN IF NOT EXISTS transport_fingerprint VARCHAR(64),
    ADD COLUMN IF NOT EXISTS browser_geo_lat NUMERIC(9, 6),
    ADD COLUMN IF NOT EXISTS browser_geo_lng NUMERIC(9, 6),
    ADD COLUMN IF NOT EXISTS browser_geo_accuracy_m NUMERIC(10, 2),
    ADD COLUMN IF NOT EXISTS gps_ip_distance_km NUMERIC(10, 2),
    ADD COLUMN IF NOT EXISTS login_telemetry_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    ADD COLUMN IF NOT EXISTS otp_verified_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS revocation_reason VARCHAR(80);

-- 3. Extend public.ip_geo_cache with coordinates and proxy/hosting flags for Map SOC
ALTER TABLE public.ip_geo_cache
    ADD COLUMN IF NOT EXISTS latitude NUMERIC(9, 6),
    ADD COLUMN IF NOT EXISTS longitude NUMERIC(9, 6),
    ADD COLUMN IF NOT EXISTS is_proxy BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN IF NOT EXISTS is_hosting BOOLEAN NOT NULL DEFAULT FALSE;

-- 4. Singleton DB-driven security policy engine
CREATE TABLE IF NOT EXISTS public.security_policies (
    id SMALLINT PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    auth_mode VARCHAR(32) NOT NULL DEFAULT 'transition' CHECK (auth_mode IN ('transition', 'google_otp_only')),
    require_live_geolocation BOOLEAN NOT NULL DEFAULT TRUE,
    geolocation_max_age_seconds INTEGER NOT NULL DEFAULT 180 CHECK (geolocation_max_age_seconds BETWEEN 30 AND 900),
    otp_length SMALLINT NOT NULL DEFAULT 8 CHECK (otp_length IN (6, 8)),
    otp_ttl_seconds INTEGER NOT NULL DEFAULT 60 CHECK (otp_ttl_seconds BETWEEN 30 AND 300),
    otp_max_attempts SMALLINT NOT NULL DEFAULT 3 CHECK (otp_max_attempts BETWEEN 1 AND 10),
    session_idle_hours SMALLINT NOT NULL DEFAULT 12 CHECK (session_idle_hours BETWEEN 1 AND 72),
    session_max_hours SMALLINT NOT NULL DEFAULT 12 CHECK (session_max_hours BETWEEN 1 AND 720),
    max_active_sessions_per_user SMALLINT NOT NULL DEFAULT 1 CHECK (max_active_sessions_per_user BETWEEN 1 AND 10),
    auto_revoke_on_ip_change BOOLEAN NOT NULL DEFAULT TRUE,
    ip_drift_match_mode VARCHAR(16) NOT NULL DEFAULT 'exact' CHECK (ip_drift_match_mode IN ('exact', 'subnet_24')),
    auto_revoke_on_device_change BOOLEAN NOT NULL DEFAULT TRUE,
    auto_ban_unauthorized_google BOOLEAN NOT NULL DEFAULT TRUE,
    auto_ban_unauthorized_ip BOOLEAN NOT NULL DEFAULT FALSE,
    gps_ip_mismatch_alert_km NUMERIC(10, 2) NOT NULL DEFAULT 250.00,
    geofence_enabled BOOLEAN NOT NULL DEFAULT FALSE,
    geofence_label VARCHAR(120),
    geofence_center_lat NUMERIC(9, 6),
    geofence_center_lng NUMERIC(9, 6),
    geofence_radius_km NUMERIC(10, 2),
    geofence_action VARCHAR(16) NOT NULL DEFAULT 'alert_only' CHECK (geofence_action IN ('alert_only', 'block')),
    bot_trap_enabled BOOLEAN NOT NULL DEFAULT TRUE,
    bot_trap_auto_ban_enabled BOOLEAN NOT NULL DEFAULT TRUE,
    bot_trap_ban_threshold SMALLINT NOT NULL DEFAULT 3 CHECK (bot_trap_ban_threshold BETWEEN 1 AND 50),
    bot_trap_window_seconds INTEGER NOT NULL DEFAULT 600 CHECK (bot_trap_window_seconds BETWEEN 60 AND 86400),
    threat_retention_days SMALLINT NOT NULL DEFAULT 90 CHECK (threat_retention_days BETWEEN 7 AND 365),
    gps_retention_days SMALLINT NOT NULL DEFAULT 90 CHECK (gps_retention_days BETWEEN 7 AND 365),
    trusted_ips_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    updated_by UUID REFERENCES public.users(id) ON DELETE SET NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT chk_policy_idle_le_max CHECK (session_idle_hours <= session_max_hours),
    CONSTRAINT chk_policy_geofence_complete CHECK (
        NOT geofence_enabled
        OR (
            geofence_center_lat IS NOT NULL
            AND geofence_center_lng IS NOT NULL
            AND geofence_radius_km IS NOT NULL
            AND geofence_radius_km > 0
        )
    )
);

INSERT INTO public.security_policies (id)
VALUES (1)
ON CONFLICT (id) DO NOTHING;

-- 5. Single-use OAuth 2.0 + PKCE + OIDC challenge table
CREATE TABLE IF NOT EXISTS public.auth_oauth_challenges (
    id UUID PRIMARY KEY,
    state_hash VARCHAR(64) NOT NULL UNIQUE,
    nonce_hash VARCHAR(64) NOT NULL,
    binding_cookie_hash VARCHAR(64) NOT NULL,
    code_verifier_enc TEXT NOT NULL,
    redirect_to VARCHAR(300) NOT NULL DEFAULT '/upload/marketing-comparison',
    ip_address VARCHAR(64) NOT NULL,
    network_prefix VARCHAR(64),
    transport_fingerprint VARCHAR(64),
    device_fingerprint VARCHAR(64),
    device_token_hash VARCHAR(64),
    user_agent VARCHAR(500),
    browser_geo_lat NUMERIC(9, 6),
    browser_geo_lng NUMERIC(9, 6),
    browser_geo_accuracy_m NUMERIC(10, 2),
    geo_telemetry_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    expires_at TIMESTAMPTZ NOT NULL,
    used_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_oauth_challenges_expires
    ON public.auth_oauth_challenges (expires_at);

-- 6. Single-use 8-digit Outlook OTP challenge table
CREATE TABLE IF NOT EXISTS public.auth_otp_challenges (
    id UUID PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
    pending_token_hash VARCHAR(64) NOT NULL UNIQUE,
    otp_hash VARCHAR(64) NOT NULL,
    google_sub VARCHAR(255) NOT NULL,
    google_email VARCHAR(255) NOT NULL,
    otp_sent_to VARCHAR(255) NOT NULL,
    redirect_to VARCHAR(300) NOT NULL DEFAULT '/upload/marketing-comparison',
    ip_address VARCHAR(64) NOT NULL,
    transport_fingerprint VARCHAR(64),
    device_fingerprint VARCHAR(64),
    telemetry_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    attempts SMALLINT NOT NULL DEFAULT 0,
    max_attempts SMALLINT NOT NULL DEFAULT 3,
    expires_at TIMESTAMPTZ NOT NULL,
    consumed_at TIMESTAMPTZ,
    invalidated_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_otp_challenges_user_active
    ON public.auth_otp_challenges (user_id, created_at DESC)
    WHERE consumed_at IS NULL AND invalidated_at IS NULL;

CREATE INDEX IF NOT EXISTS idx_otp_challenges_expires
    ON public.auth_otp_challenges (expires_at);

-- 7. Permanent ban registry
CREATE TABLE IF NOT EXISTS public.security_bans (
    id UUID PRIMARY KEY,
    ban_type VARCHAR(32) NOT NULL CHECK (ban_type IN (
        'ip', 'network_prefix', 'google_email', 'device_token_hash',
        'google_sub', 'email', 'subnet', 'device_token', 'device_fingerprint'
    )),
    ban_value VARCHAR(255) NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    source VARCHAR(32) NOT NULL DEFAULT 'auto_intrusion' CHECK (source IN ('auto_intrusion', 'auto_bot_trap', 'manual')),
    reason VARCHAR(300) NOT NULL,
    evidence_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    hit_count INTEGER NOT NULL DEFAULT 1,
    last_hit_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    banned_by UUID REFERENCES public.users(id) ON DELETE SET NULL,
    banned_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    lifted_by UUID REFERENCES public.users(id) ON DELETE SET NULL,
    lifted_at TIMESTAMPTZ,
    lift_reason VARCHAR(300)
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_security_bans_active_target
    ON public.security_bans (ban_type, LOWER(ban_value))
    WHERE is_active = TRUE;

CREATE INDEX IF NOT EXISTS idx_security_bans_active_lookup
    ON public.security_bans (is_active, ban_type, banned_at DESC);

-- 8. Threat & SOC Map events table
CREATE TABLE IF NOT EXISTS public.security_threat_events (
    id UUID PRIMARY KEY,
    category VARCHAR(32) NOT NULL CHECK (category IN (
        'honeypot', 'owasp_waf', 'scanner_ua', 'banned_ip_probe',
        'unauthorized_oauth', 'google_sub_mismatch', 'geofence_violation',
        'otp_bruteforce', 'session_hijack_ip', 'session_hijack_device', 'overflow',
        'unauthorized_google', 'banned_hit', 'honeypot_probe', 'owasp_probe',
        'gps_spoof', 'session_hijack', 'geofence_alert', 'otp_abuse'
    )),
    severity VARCHAR(16) NOT NULL CHECK (severity IN ('low', 'medium', 'high', 'critical')),
    owasp_code VARCHAR(16),
    rule_id VARCHAR(80) NOT NULL,
    ip_address VARCHAR(64) NOT NULL,
    network_prefix VARCHAR(64),
    method VARCHAR(12),
    path VARCHAR(500),
    attempted_email VARCHAR(255),
    google_sub VARCHAR(255),
    user_id UUID REFERENCES public.users(id) ON DELETE SET NULL,
    geo_city VARCHAR(120),
    geo_region VARCHAR(120),
    geo_country VARCHAR(80),
    geo_country_code VARCHAR(8),
    geo_isp VARCHAR(180),
    geo_asn VARCHAR(80),
    latitude NUMERIC(9, 6),
    longitude NUMERIC(9, 6),
    browser_geo_lat NUMERIC(9, 6),
    browser_geo_lng NUMERIC(9, 6),
    gps_ip_distance_km NUMERIC(10, 2),
    device_type VARCHAR(32),
    device_os VARCHAR(80),
    device_browser VARCHAR(80),
    device_fingerprint VARCHAR(64),
    user_agent VARCHAR(500),
    action_taken VARCHAR(40) NOT NULL,
    hit_count INTEGER NOT NULL DEFAULT 1,
    evidence_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    first_seen_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_seen_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_threat_events_last_seen
    ON public.security_threat_events (last_seen_at DESC);

CREATE INDEX IF NOT EXISTS idx_threat_events_category_seen
    ON public.security_threat_events (category, last_seen_at DESC);

CREATE INDEX IF NOT EXISTS idx_threat_events_ip_seen
    ON public.security_threat_events (ip_address, last_seen_at DESC);

CREATE INDEX IF NOT EXISTS idx_threat_events_coords
    ON public.security_threat_events (latitude, longitude)
    WHERE latitude IS NOT NULL AND longitude IS NOT NULL;

-- 9. Supabase RLS & privilege lock on all new security tables
DO $$
BEGIN
    REVOKE ALL ON TABLE
        public.security_policies,
        public.auth_oauth_challenges,
        public.auth_otp_challenges,
        public.security_bans,
        public.security_threat_events
    FROM anon, authenticated;
EXCEPTION
    WHEN undefined_object THEN NULL;
END $$;

ALTER TABLE public.security_policies ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.auth_oauth_challenges ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.auth_otp_challenges ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.security_bans ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.security_threat_events ENABLE ROW LEVEL SECURITY;
