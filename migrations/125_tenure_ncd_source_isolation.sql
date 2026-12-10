-- 125_tenure_ncd_source_isolation.sql
-- Track per-tenure NCD provenance ('covernote' | 'quotation' | 'manual' | NULL).
-- Ensures strict per-tenure NCD isolation without auto-step-up guessing or cross-year mutations.

ALTER TABLE public.insurance_tenures
    ADD COLUMN IF NOT EXISTS ncd_source VARCHAR(30) DEFAULT NULL;
