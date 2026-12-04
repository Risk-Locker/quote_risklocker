-- 114_tenure_checked_stage_metadata.sql
-- Add Checked stage review metadata on insurance_tenures so staff can see
-- who verified a quotation, from which session, and when, before sending to client.

BEGIN;

ALTER TABLE public.insurance_tenures
    ADD COLUMN IF NOT EXISTS checked_at TIMESTAMPTZ NULL,
    ADD COLUMN IF NOT EXISTS checked_by_id UUID NULL REFERENCES public.users(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS checked_session_id UUID NULL REFERENCES public.sessions(id) ON DELETE SET NULL;

CREATE INDEX IF NOT EXISTS idx_insurance_tenures_checked_by_id
    ON public.insurance_tenures(checked_by_id)
    WHERE checked_by_id IS NOT NULL;

COMMIT;
