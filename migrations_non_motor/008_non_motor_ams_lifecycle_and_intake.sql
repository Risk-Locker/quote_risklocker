-- Migration 008: Non-Motor AMS Lifecycle (Clients, Policy Programs, Historical Archive, Bulk Intake)
-- Plus Plain-English Studio row types/modes and Insurer matching fix (must match across renewal).
-- Strictly isolated inside `rl_nonmotor`. Idempotent & RLS-hardened matching migration 007.

-- 1. Extend nm_template_rows value_type & compare_mode checks for Plain-English Studio
ALTER TABLE public.nm_template_rows
    DROP CONSTRAINT IF EXISTS nm_template_rows_value_type_check;
ALTER TABLE public.nm_template_rows
    ADD CONSTRAINT nm_template_rows_value_type_check
    CHECK (value_type IN ('text', 'money', 'date_period', 'percentage', 'address', 'list', 'clauses_perils'));

ALTER TABLE public.nm_template_rows
    DROP CONSTRAINT IF EXISTS nm_template_rows_compare_mode_check;
ALTER TABLE public.nm_template_rows
    ADD CONSTRAINT nm_template_rows_compare_mode_check
    CHECK (compare_mode IN ('semantic', 'money_delta', 'period_continuity', 'address', 'party', 'expected_diff', 'exact', 'info_only'));

-- Owner rule: Insurer Name MUST match across renewal (not expected_diff)
UPDATE public.nm_template_rows
SET compare_mode = 'party',
    is_must_check = TRUE,
    ai_extraction_hint = 'Extract insurer or Takaful operator name; renewal must match existing insurer unless explicitly switched.',
    updated_at = NOW()
WHERE field_key = 'insurer'
  AND compare_mode = 'expected_diff';

-- 2. Commercial AMS Client Accounts
CREATE TABLE IF NOT EXISTS public.nm_clients (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    display_name VARCHAR(255) NOT NULL,
    normalized_name VARCHAR(255) NOT NULL,
    brn_or_nric VARCHAR(64),
    primary_contact_name VARCHAR(160),
    primary_contact_email VARCHAR(255),
    primary_contact_phone VARCHAR(60),
    notes TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at TIMESTAMPTZ
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_nm_clients_norm_name
    ON public.nm_clients (normalized_name)
    WHERE deleted_at IS NULL;

CREATE INDEX IF NOT EXISTS idx_nm_clients_brn
    ON public.nm_clients (brn_or_nric)
    WHERE deleted_at IS NULL AND brn_or_nric IS NOT NULL;

-- 3. Ongoing Policy Programs per Client (Risk / Class / Location)
CREATE TABLE IF NOT EXISTS public.nm_policy_programs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    client_id UUID REFERENCES public.nm_clients(id) ON DELETE SET NULL,
    class_slug VARCHAR(64),
    program_name VARCHAR(220) NOT NULL,
    master_policy_no_norm VARCHAR(120),
    insurer_name VARCHAR(160),
    risk_location_short VARCHAR(300),
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_nm_policy_programs_client_id
    ON public.nm_policy_programs (client_id)
    WHERE deleted_at IS NULL;

CREATE INDEX IF NOT EXISTS idx_nm_policy_programs_master_policy
    ON public.nm_policy_programs (master_policy_no_norm)
    WHERE deleted_at IS NULL AND master_policy_no_norm IS NOT NULL;

-- 4. Link nm_sessions to Clients, Programs, Cycle Year & Historical Archive
ALTER TABLE public.nm_sessions
    ADD COLUMN IF NOT EXISTS client_id UUID REFERENCES public.nm_clients(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS program_id UUID REFERENCES public.nm_policy_programs(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS cycle_year SMALLINT,
    ADD COLUMN IF NOT EXISTS is_historical_archive BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN IF NOT EXISTS archive_reason VARCHAR(40),
    ADD COLUMN IF NOT EXISTS archived_at TIMESTAMPTZ;

ALTER TABLE public.nm_sessions
    DROP CONSTRAINT IF EXISTS nm_sessions_archive_reason_check;
ALTER TABLE public.nm_sessions
    ADD CONSTRAINT nm_sessions_archive_reason_check
    CHECK (archive_reason IS NULL OR archive_reason IN ('expired_past_year', 'superseded_by_renewal', 'manual_archive'));

CREATE INDEX IF NOT EXISTS idx_nm_sessions_client_id
    ON public.nm_sessions (client_id)
    WHERE deleted_at IS NULL AND client_id IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_nm_sessions_program_id
    ON public.nm_sessions (program_id)
    WHERE deleted_at IS NULL AND program_id IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_nm_sessions_historical_archive
    ON public.nm_sessions (is_historical_archive)
    WHERE deleted_at IS NULL;

-- 5. Bulk Mixed-PDF Smart Upload Batches & Paced Intake Queue
CREATE TABLE IF NOT EXISTS public.nm_intake_batches (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    label VARCHAR(200) NOT NULL DEFAULT 'Bulk Upload',
    archive_fast_mode BOOLEAN NOT NULL DEFAULT FALSE,
    status VARCHAR(24) NOT NULL DEFAULT 'staging'
        CHECK (status IN ('staging', 'processing', 'needs_review', 'completed', 'cancelled')),
    total_files INT NOT NULL DEFAULT 0,
    duplicate_count INT NOT NULL DEFAULT 0,
    processed_count INT NOT NULL DEFAULT 0,
    needs_review_count INT NOT NULL DEFAULT 0,
    archive_routed_count INT NOT NULL DEFAULT 0,
    active_routed_count INT NOT NULL DEFAULT 0,
    rejected_count INT NOT NULL DEFAULT 0,
    created_by_user_id VARCHAR(64),
    created_by_email VARCHAR(255),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    completed_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS public.nm_intake_items (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    batch_id UUID NOT NULL REFERENCES public.nm_intake_batches(id) ON DELETE CASCADE,
    original_filename VARCHAR(255) NOT NULL,
    sha256 VARCHAR(64) NOT NULL,
    file_size_bytes INT NOT NULL DEFAULT 0,
    page_count INT NOT NULL DEFAULT 0,
    storage_bucket VARCHAR(120),
    object_key VARCHAR(512),
    item_status VARCHAR(28) NOT NULL DEFAULT 'queued'
        CHECK (item_status IN ('queued', 'duplicate_skipped', 'classifying', 'auto_routed', 'needs_verification', 'rejected_non_scope', 'failed')),
    detected_doc_role VARCHAR(36) NOT NULL DEFAULT 'unknown'
        CHECK (detected_doc_role IN ('past_policy', 'active_existing_policy', 'renewal_quote', 'issued_renewal_policy', 'endorsement', 'receipt_or_invoice', 'misfiled_motor', 'unknown')),
    detected_insured_name VARCHAR(255),
    detected_policy_no VARCHAR(120),
    detected_insurer_name VARCHAR(160),
    detected_class_slug VARCHAR(64),
    detected_period_from DATE,
    detected_period_to DATE,
    match_confidence VARCHAR(16) NOT NULL DEFAULT 'low'
        CHECK (match_confidence IN ('high', 'medium', 'low')),
    match_reason TEXT NOT NULL DEFAULT '',
    matched_client_id UUID REFERENCES public.nm_clients(id) ON DELETE SET NULL,
    matched_program_id UUID REFERENCES public.nm_policy_programs(id) ON DELETE SET NULL,
    matched_session_id UUID REFERENCES public.nm_sessions(id) ON DELETE SET NULL,
    target_slot VARCHAR(32),
    error_message TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_nm_intake_items_batch_status
    ON public.nm_intake_items (batch_id, item_status);

CREATE INDEX IF NOT EXISTS idx_nm_intake_items_sha256
    ON public.nm_intake_items (sha256);

-- 6. Bump portal schema stage
UPDATE public.non_motor_portal_meta
SET schema_stage = 'ams_v8',
    updated_at = NOW()
WHERE id = 1;

-- 7. Lock down direct PostgREST access matching prior Non-Motor migrations (vanilla PG + Supabase safe)
ALTER TABLE public.nm_clients ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.nm_policy_programs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.nm_intake_batches ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.nm_intake_items ENABLE ROW LEVEL SECURITY;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        REVOKE ALL PRIVILEGES ON TABLE public.nm_clients, public.nm_policy_programs, public.nm_intake_batches, public.nm_intake_items FROM anon;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        REVOKE ALL PRIVILEGES ON TABLE public.nm_clients, public.nm_policy_programs, public.nm_intake_batches, public.nm_intake_items FROM authenticated;
    END IF;
END
$$;
