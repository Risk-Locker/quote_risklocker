-- 006_non_motor_revisions_and_ledger_enrichment.sql
-- Cycle-safe policy uniqueness index, slot PDF revision tracking, delete reasons,
-- and ledger enrichment (interested_parties, risk_locations_count) inside rl_nonmotor.

UPDATE public.non_motor_portal_meta
SET schema_stage = 'revisions_v4',
    updated_at = NOW(),
    notes = 'Cycle-safe policy index, slot PDF revisions, delete reasons, and ledger enrichment active.'
WHERE id = 1;

DROP INDEX IF EXISTS public.uq_nm_sessions_existing_policy_no_norm;

CREATE UNIQUE INDEX IF NOT EXISTS uq_nm_sessions_existing_policy_cycle
    ON public.nm_sessions (existing_policy_no_norm, COALESCE(existing_period_to, DATE '1900-01-01'))
    WHERE deleted_at IS NULL AND existing_policy_no_norm IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_nm_sessions_previous_session_id
    ON public.nm_sessions (previous_session_id)
    WHERE deleted_at IS NULL AND previous_session_id IS NOT NULL;

ALTER TABLE public.nm_sessions
    ADD COLUMN IF NOT EXISTS interested_parties VARCHAR(255) NULL,
    ADD COLUMN IF NOT EXISTS risk_locations_count INTEGER NOT NULL DEFAULT 1;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conname = 'nm_sessions_risk_locations_count_check'
          AND conrelid = 'public.nm_sessions'::regclass
    ) THEN
        ALTER TABLE public.nm_sessions
            ADD CONSTRAINT nm_sessions_risk_locations_count_check
            CHECK (risk_locations_count >= 1);
    END IF;
END
$$;

ALTER TABLE public.nm_session_documents
    ADD COLUMN IF NOT EXISTS revision_number INTEGER NOT NULL DEFAULT 1,
    ADD COLUMN IF NOT EXISTS delete_reason VARCHAR(32) NOT NULL DEFAULT 'manual';

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conname = 'nm_session_documents_revision_number_check'
          AND conrelid = 'public.nm_session_documents'::regclass
    ) THEN
        ALTER TABLE public.nm_session_documents
            ADD CONSTRAINT nm_session_documents_revision_number_check
            CHECK (revision_number >= 1);
    END IF;
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conname = 'nm_session_documents_delete_reason_check'
          AND conrelid = 'public.nm_session_documents'::regclass
    ) THEN
        ALTER TABLE public.nm_session_documents
            ADD CONSTRAINT nm_session_documents_delete_reason_check
            CHECK (delete_reason IN ('manual', 'replaced_revision', 'session_deleted', 'restored_swap'));
    END IF;
END
$$;
