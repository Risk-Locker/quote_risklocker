-- 115_tenure_coverage_type.sql
-- Persist canonical ledger-shared coverage_type (Comprehensive / Third Party Fire & Theft / Third Party)
-- on insurance_tenures so Comparison Workspace and all linked Quotations stay 1:1 synced.

BEGIN;

ALTER TABLE public.insurance_tenures
    ADD COLUMN IF NOT EXISTS coverage_type VARCHAR(100) NULL;

COMMIT;
