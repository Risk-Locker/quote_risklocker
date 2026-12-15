-- 004_non_motor_ledger_rules_and_verification.sql
-- Policy-No-anchored Non-Motor Renewal Ledger, DB-driven Chargeable Perils catalog,
-- configurable renewal thresholds, and verification warnings inside rl_nonmotor.

UPDATE public.non_motor_portal_meta
SET schema_stage = 'ledger_v3',
    updated_at = NOW(),
    notes = 'Policy-No-anchored Non-Motor Renewal Ledger, chargeable peril rules & verification warnings active.'
WHERE id = 1;

ALTER TABLE public.nm_sessions
    ADD COLUMN IF NOT EXISTS existing_policy_no VARCHAR(120) NULL,
    ADD COLUMN IF NOT EXISTS existing_policy_no_norm VARCHAR(120) NULL,
    ADD COLUMN IF NOT EXISTS renewal_quote_no VARCHAR(120) NULL,
    ADD COLUMN IF NOT EXISTS renewal_policy_no VARCHAR(120) NULL,
    ADD COLUMN IF NOT EXISTS insured_name VARCHAR(255) NULL,
    ADD COLUMN IF NOT EXISTS insurer_name VARCHAR(160) NULL,
    ADD COLUMN IF NOT EXISTS location_no VARCHAR(80) NULL,
    ADD COLUMN IF NOT EXISTS risk_location_short VARCHAR(300) NULL,
    ADD COLUMN IF NOT EXISTS occupied_as VARCHAR(200) NULL,
    ADD COLUMN IF NOT EXISTS piam_code VARCHAR(60) NULL,
    ADD COLUMN IF NOT EXISTS existing_period_from DATE NULL,
    ADD COLUMN IF NOT EXISTS existing_period_to DATE NULL,
    ADD COLUMN IF NOT EXISTS renewal_period_from DATE NULL,
    ADD COLUMN IF NOT EXISTS renewal_period_to DATE NULL,
    ADD COLUMN IF NOT EXISTS existing_total_sum_insured NUMERIC(14, 2) NULL,
    ADD COLUMN IF NOT EXISTS renewal_total_sum_insured NUMERIC(14, 2) NULL,
    ADD COLUMN IF NOT EXISTS existing_gross_premium NUMERIC(12, 2) NULL,
    ADD COLUMN IF NOT EXISTS renewal_gross_premium NUMERIC(12, 2) NULL,
    ADD COLUMN IF NOT EXISTS existing_total_due NUMERIC(12, 2) NULL,
    ADD COLUMN IF NOT EXISTS renewal_total_due NUMERIC(12, 2) NULL,
    ADD COLUMN IF NOT EXISTS workflow_stage VARCHAR(32) NOT NULL DEFAULT 'draft',
    ADD COLUMN IF NOT EXISTS mismatch_count INTEGER NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS critical_alert_count INTEGER NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS assigned_pic_user_id VARCHAR(64) NULL,
    ADD COLUMN IF NOT EXISTS assigned_pic_name VARCHAR(160) NULL,
    ADD COLUMN IF NOT EXISTS quote_verified_by VARCHAR(160) NULL,
    ADD COLUMN IF NOT EXISTS quote_verified_at TIMESTAMPTZ NULL,
    ADD COLUMN IF NOT EXISTS policy_verified_by VARCHAR(160) NULL,
    ADD COLUMN IF NOT EXISTS policy_verified_at TIMESTAMPTZ NULL,
    ADD COLUMN IF NOT EXISTS previous_session_id UUID NULL REFERENCES public.nm_sessions(id) ON DELETE SET NULL;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conname = 'nm_sessions_workflow_stage_check'
          AND conrelid = 'public.nm_sessions'::regclass
    ) THEN
        ALTER TABLE public.nm_sessions
            ADD CONSTRAINT nm_sessions_workflow_stage_check
            CHECK (workflow_stage IN (
                'draft',
                'baseline_ready',
                'quote_uploaded',
                'quote_verified',
                'policy_uploaded',
                'verified_complete',
                'not_renewing'
            ));
    END IF;
END
$$;

CREATE UNIQUE INDEX IF NOT EXISTS uq_nm_sessions_existing_policy_no_norm
    ON public.nm_sessions (existing_policy_no_norm)
    WHERE deleted_at IS NULL AND existing_policy_no_norm IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_nm_sessions_existing_period_to
    ON public.nm_sessions (existing_period_to)
    WHERE deleted_at IS NULL;

CREATE INDEX IF NOT EXISTS idx_nm_sessions_workflow_stage
    ON public.nm_sessions (workflow_stage)
    WHERE deleted_at IS NULL;

CREATE TABLE IF NOT EXISTS public.nm_clause_rules (
    id UUID PRIMARY KEY,
    code VARCHAR(40) NOT NULL,
    normalized_code VARCHAR(40) NOT NULL,
    aliases JSONB NOT NULL DEFAULT '[]'::jsonb,
    title VARCHAR(200) NOT NULL DEFAULT '',
    charge_type VARCHAR(24) NOT NULL DEFAULT 'chargeable'
        CHECK (charge_type IN ('chargeable', 'free', 'warranty', 'exclusion')),
    match_base_prefix BOOLEAN NOT NULL DEFAULT FALSE,
    notes TEXT NOT NULL DEFAULT '',
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_nm_clause_rules_norm_code
    ON public.nm_clause_rules (normalized_code);

INSERT INTO public.nm_clause_rules (id, code, normalized_code, aliases, title, charge_type, match_base_prefix, notes)
VALUES
    ('10000000-0000-4000-8000-000000000001', 'FP003',  'FP003',  '[]'::jsonb,       'Explosion / Fire Peril FP003',                  'chargeable', FALSE, 'Seeded chargeable peril'),
    ('10000000-0000-4000-8000-000000000002', 'FP005A', 'FP005A', '[]'::jsonb,       'Riot, Strike & Malicious Damage (FP005A)',      'chargeable', FALSE, 'Seeded chargeable peril'),
    ('10000000-0000-4000-8000-000000000003', 'FP006B', 'FP006B', '[]'::jsonb,       'Impact Damage (FP006B)',                        'chargeable', FALSE, 'Seeded chargeable peril'),
    ('10000000-0000-4000-8000-000000000004', 'FP008V', 'FP008V', '[]'::jsonb,       'Bursting or Overflowing of Water Tanks (FP008V)', 'chargeable', FALSE, 'Seeded chargeable peril'),
    ('10000000-0000-4000-8000-000000000005', 'FP008B', 'FP008B', '[]'::jsonb,       'Water Tanks / Apparatus Extension (FP008B)',    'chargeable', FALSE, 'Seeded chargeable peril'),
    ('10000000-0000-4000-8000-000000000006', 'FP012B', 'FP012B', '["FPO12B"]'::jsonb, 'Flood / Storm & Tempest Peril (FP012B)',       'chargeable', FALSE, 'Seeded chargeable peril (includes OCR alias FPO12B)'),
    ('10000000-0000-4000-8000-000000000007', 'FP013',  'FP013',  '[]'::jsonb,       'Bush / Lalang Fire or Subsidence Peril (FP013)', 'chargeable', FALSE, 'Seeded chargeable peril'),
    ('10000000-0000-4000-8000-000000000008', 'FEA01',  'FEA01',  '[]'::jsonb,       'Fire Extra / Extension Benefit (FEA01)',        'chargeable', FALSE, 'Seeded chargeable benefit')
ON CONFLICT (normalized_code) DO NOTHING;

CREATE TABLE IF NOT EXISTS public.nm_settings (
    key VARCHAR(80) PRIMARY KEY,
    value JSONB NOT NULL DEFAULT '{}'::jsonb,
    updated_by_email VARCHAR(255) NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

INSERT INTO public.nm_settings (key, value)
VALUES
    ('renewal_thresholds', '{"prepare_days": 90, "issue_window_days": 60, "urgent_days": 30}'::jsonb),
    ('must_check_policy', '{"strict_char_diff_fields": ["location_no", "risk_location", "piam_code", "occupied_as", "total_sum_insured", "gross_premium", "total_payable"]}'::jsonb)
ON CONFLICT (key) DO NOTHING;

CREATE TABLE IF NOT EXISTS public.nm_verification_warnings (
    id UUID PRIMARY KEY,
    session_id UUID NOT NULL REFERENCES public.nm_sessions(id) ON DELETE CASCADE,
    document_id UUID NULL REFERENCES public.nm_session_documents(id) ON DELETE CASCADE,
    warning_type VARCHAR(48) NOT NULL,
    severity VARCHAR(16) NOT NULL CHECK (severity IN ('critical', 'warning', 'info')),
    title VARCHAR(220) NOT NULL,
    detail TEXT NOT NULL DEFAULT '',
    conflicting_session_id UUID NULL,
    payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    status VARCHAR(24) NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'resolved', 'dismissed')),
    resolved_by_email VARCHAR(255) NULL,
    resolved_at TIMESTAMPTZ NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_nm_verification_warnings_session_status
    ON public.nm_verification_warnings (session_id, status, created_at DESC);

ALTER TABLE public.nm_clause_rules ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.nm_settings ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.nm_verification_warnings ENABLE ROW LEVEL SECURITY;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        REVOKE ALL PRIVILEGES ON TABLE public.nm_clause_rules FROM anon;
        REVOKE ALL PRIVILEGES ON TABLE public.nm_settings FROM anon;
        REVOKE ALL PRIVILEGES ON TABLE public.nm_verification_warnings FROM anon;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        REVOKE ALL PRIVILEGES ON TABLE public.nm_clause_rules FROM authenticated;
        REVOKE ALL PRIVILEGES ON TABLE public.nm_settings FROM authenticated;
        REVOKE ALL PRIVILEGES ON TABLE public.nm_verification_warnings FROM authenticated;
    END IF;
END
$$;
