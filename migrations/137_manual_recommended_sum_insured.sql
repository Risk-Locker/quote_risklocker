-- 137_manual_recommended_sum_insured.sql
-- Add dedicated manual Recommended Sum Insured storage on insurance_tenures:
--   - manual_recommended_si_single: single RM amount for commercial vehicles (Lorry / EVCommercial)
--   - manual_recommended_si_by_insurer: per-insurer RM map keyed by insurance_companies.id UUID for non-commercial vehicles
-- Keeps legacy recommended_sum_insured_json untouched for internal metadata (_ledger_source, _sync_warnings, current_ncd).

BEGIN;

ALTER TABLE public.insurance_tenures
    ADD COLUMN IF NOT EXISTS manual_recommended_si_single NUMERIC(12, 2) NULL;

ALTER TABLE public.insurance_tenures
    ADD COLUMN IF NOT EXISTS manual_recommended_si_by_insurer JSONB NOT NULL DEFAULT '{}'::jsonb;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conname = 'chk_insurance_tenures_manual_rec_si_single_nonneg'
          AND conrelid = 'public.insurance_tenures'::regclass
    ) THEN
        ALTER TABLE public.insurance_tenures
            ADD CONSTRAINT chk_insurance_tenures_manual_rec_si_single_nonneg
            CHECK (manual_recommended_si_single IS NULL OR manual_recommended_si_single >= 0);
    END IF;
END $$;

COMMIT;
