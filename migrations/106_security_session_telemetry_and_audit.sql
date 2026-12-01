-- 106_security_session_telemetry_and_audit.sql
-- Add session telemetry (network prefix, GeoIP city/region/country/ISP/ASN, device fingerprint, IP drift),
-- forensic audit context columns (session_id, ip_address, geo_city, geo_country, user_agent),
-- and ip_geo_cache table for cached city-level IP geolocation.

ALTER TABLE public.auth_sessions
    ADD COLUMN IF NOT EXISTS last_ip VARCHAR(64),
    ADD COLUMN IF NOT EXISTS network_prefix VARCHAR(64),
    ADD COLUMN IF NOT EXISTS geo_city VARCHAR(120),
    ADD COLUMN IF NOT EXISTS geo_region VARCHAR(120),
    ADD COLUMN IF NOT EXISTS geo_country VARCHAR(80),
    ADD COLUMN IF NOT EXISTS geo_country_code VARCHAR(8),
    ADD COLUMN IF NOT EXISTS geo_isp VARCHAR(180),
    ADD COLUMN IF NOT EXISTS geo_asn VARCHAR(80),
    ADD COLUMN IF NOT EXISTS device_type VARCHAR(32),
    ADD COLUMN IF NOT EXISTS device_os VARCHAR(80),
    ADD COLUMN IF NOT EXISTS device_browser VARCHAR(80),
    ADD COLUMN IF NOT EXISTS device_fingerprint VARCHAR(64),
    ADD COLUMN IF NOT EXISTS ip_drift_count INTEGER NOT NULL DEFAULT 0;

ALTER TABLE public.audit_events
    ADD COLUMN IF NOT EXISTS session_id UUID REFERENCES public.auth_sessions(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS ip_address VARCHAR(64),
    ADD COLUMN IF NOT EXISTS geo_city VARCHAR(120),
    ADD COLUMN IF NOT EXISTS geo_country VARCHAR(80),
    ADD COLUMN IF NOT EXISTS user_agent VARCHAR(500);

CREATE TABLE IF NOT EXISTS public.ip_geo_cache (
    ip_address VARCHAR(64) PRIMARY KEY,
    network_prefix VARCHAR(64),
    city VARCHAR(120),
    region VARCHAR(120),
    country VARCHAR(80),
    country_code VARCHAR(8),
    isp VARCHAR(180),
    asn VARCHAR(80),
    is_private BOOLEAN NOT NULL DEFAULT FALSE,
    source VARCHAR(40) NOT NULL DEFAULT 'lookup',
    fetched_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_auth_sessions_active_activity
    ON public.auth_sessions (revoked_at, last_activity_at DESC);

CREATE INDEX IF NOT EXISTS idx_auth_sessions_ip
    ON public.auth_sessions (ip_address);

CREATE INDEX IF NOT EXISTS idx_audit_events_created_at
    ON public.audit_events (created_at DESC);

CREATE INDEX IF NOT EXISTS idx_audit_events_action_created
    ON public.audit_events (action, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_audit_events_actor_created
    ON public.audit_events (actor_id, created_at DESC);
