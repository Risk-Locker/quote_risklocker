-- Migration 122: Reverse-geocoded GPS street addresses, abandoned OTP attempt alert tracking,
-- coordinate address cache, and safe cleanup of legacy non-active pre-GPS login sessions.

BEGIN;

-- 1. Store exact reverse-geocoded street addresses on sessions, OTP challenges, and threats
ALTER TABLE public.auth_sessions
    ADD COLUMN IF NOT EXISTS gps_address VARCHAR(320);

ALTER TABLE public.auth_otp_challenges
    ADD COLUMN IF NOT EXISTS gps_address VARCHAR(320),
    ADD COLUMN IF NOT EXISTS attempt_alert_sent_at TIMESTAMPTZ;

ALTER TABLE public.security_threat_events
    ADD COLUMN IF NOT EXISTS gps_address VARCHAR(320);

CREATE INDEX IF NOT EXISTS idx_otp_challenges_pending_attempt_alert
    ON public.auth_otp_challenges (expires_at)
    WHERE consumed_at IS NULL AND attempt_alert_sent_at IS NULL;

-- 2. Persistent coordinate-to-street-address cache (4-decimal grid ~11m)
CREATE TABLE IF NOT EXISTS public.geo_address_cache (
    coord_key VARCHAR(32) PRIMARY KEY,
    latitude NUMERIC(9, 6) NOT NULL,
    longitude NUMERIC(9, 6) NOT NULL,
    formatted_address VARCHAR(320) NOT NULL,
    area VARCHAR(120),
    city VARCHAR(120),
    state VARCHAR(120),
    postcode VARCHAR(24),
    country VARCHAR(80),
    provider VARCHAR(32) NOT NULL,
    fetched_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

DO $$
BEGIN
    REVOKE ALL ON TABLE public.geo_address_cache FROM anon, authenticated;
EXCEPTION
    WHEN undefined_object THEN NULL;
END $$;

ALTER TABLE public.geo_address_cache ENABLE ROW LEVEL SECURITY;

-- 3. Remove legacy non-active pre-GPS login sessions (preserves users, audit_events via ON DELETE SET NULL, and all GPS/active sessions)
DELETE FROM public.auth_sessions
WHERE browser_geo_lat IS NULL
  AND (
      revoked_at IS NOT NULL
      OR absolute_expires_at <= NOW()
      OR idle_expires_at <= NOW()
  );

COMMIT;
