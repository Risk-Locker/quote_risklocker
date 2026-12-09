-- Migration 121: Configurable security alert recipients, login self-notification toggle, and 2-minute (120s) OTP TTL default
ALTER TABLE public.security_policies
    ADD COLUMN IF NOT EXISTS notify_user_on_login BOOLEAN NOT NULL DEFAULT true,
    ADD COLUMN IF NOT EXISTS alert_recipient_user_ids_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    ALTER COLUMN otp_ttl_seconds SET DEFAULT 120;

UPDATE public.security_policies
SET otp_ttl_seconds = 120
WHERE id = 1 AND otp_ttl_seconds = 60;
