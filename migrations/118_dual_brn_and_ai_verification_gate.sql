-- 118_dual_brn_and_ai_verification_gate.sql
-- Adds dual SSM BRN columns (new_brn, old_brn) on customer_accounts and creates
-- persistent ai_verification_findings and ai_purity_audit_runs tables.

BEGIN;

ALTER TABLE public.customer_accounts
    ADD COLUMN IF NOT EXISTS new_brn VARCHAR(30),
    ADD COLUMN IF NOT EXISTS old_brn VARCHAR(30);

WITH unique_new AS (
    SELECT id, UPPER(REGEXP_REPLACE(id_number, '[^A-Za-z0-9]', '', 'g')) AS norm_id,
           COUNT(*) OVER (PARTITION BY UPPER(REGEXP_REPLACE(id_number, '[^A-Za-z0-9]', '', 'g'))) AS cnt
    FROM public.customer_accounts
    WHERE id_type = 'brn_new'
      AND id_number IS NOT NULL
      AND REGEXP_REPLACE(id_number, '[^A-Za-z0-9]', '', 'g') ~ '^\d{12}$'
)
UPDATE public.customer_accounts ca
SET new_brn = un.norm_id
FROM unique_new un
WHERE ca.id = un.id
  AND un.cnt = 1
  AND ca.new_brn IS NULL;

WITH unique_old AS (
    SELECT id, UPPER(REGEXP_REPLACE(id_number, '[^A-Za-z0-9]', '', 'g')) AS norm_id,
           COUNT(*) OVER (PARTITION BY UPPER(REGEXP_REPLACE(id_number, '[^A-Za-z0-9]', '', 'g'))) AS cnt
    FROM public.customer_accounts
    WHERE id_type = 'brn_old'
      AND id_number IS NOT NULL
      AND UPPER(REGEXP_REPLACE(id_number, '[^A-Za-z0-9]', '', 'g')) ~ '^(\d{5,9}[A-Z]|(AS|BT|CA|CT|IP|JM|JR|KC|KL|KT|LA|MA|NS|PC|PG|RA|SA|SB|SW|TR|UT)\d{7}[A-Z])$'
)
UPDATE public.customer_accounts ca
SET old_brn = uo.norm_id
FROM unique_old uo
WHERE ca.id = uo.id
  AND uo.cnt = 1
  AND ca.old_brn IS NULL;

CREATE UNIQUE INDEX IF NOT EXISTS uq_customer_accounts_new_brn
    ON public.customer_accounts (UPPER(new_brn))
    WHERE new_brn IS NOT NULL AND new_brn <> '';

CREATE UNIQUE INDEX IF NOT EXISTS uq_customer_accounts_old_brn
    ON public.customer_accounts (UPPER(old_brn))
    WHERE old_brn IS NOT NULL AND old_brn <> '';

CREATE INDEX IF NOT EXISTS ix_customer_accounts_new_brn
    ON public.customer_accounts (new_brn);

CREATE INDEX IF NOT EXISTS ix_customer_accounts_old_brn
    ON public.customer_accounts (old_brn);

CREATE TABLE IF NOT EXISTS public.ai_purity_audit_runs (
    id UUID PRIMARY KEY,
    mode VARCHAR(30) NOT NULL DEFAULT 'readonly_full',
    status VARCHAR(30) NOT NULL DEFAULT 'queued',
    total_targets INTEGER NOT NULL DEFAULT 0,
    processed_count INTEGER NOT NULL DEFAULT 0,
    verified_clean_count INTEGER NOT NULL DEFAULT 0,
    findings_count INTEGER NOT NULL DEFAULT 0,
    error_count INTEGER NOT NULL DEFAULT 0,
    cursor_session_id UUID NULL,
    last_error TEXT NULL,
    started_by_id UUID NULL REFERENCES public.users(id) ON DELETE SET NULL,
    started_at TIMESTAMPTZ NULL,
    finished_at TIMESTAMPTZ NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

ALTER TABLE public.ai_purity_audit_runs ENABLE ROW LEVEL SECURITY;

CREATE TABLE IF NOT EXISTS public.ai_verification_findings (
    id UUID PRIMARY KEY,
    scope VARCHAR(30) NOT NULL DEFAULT 'upload_gate',
    status VARCHAR(30) NOT NULL DEFAULT 'open',
    severity VARCHAR(20) NOT NULL DEFAULT 'blocking',
    conflict_type VARCHAR(60) NOT NULL,
    session_id UUID NULL REFERENCES public.sessions(id) ON DELETE CASCADE,
    tenure_id UUID NULL REFERENCES public.insurance_tenures(id) ON DELETE SET NULL,
    customer_id UUID NULL REFERENCES public.customer_accounts(id) ON DELETE SET NULL,
    candidate_customer_id UUID NULL REFERENCES public.customer_accounts(id) ON DELETE SET NULL,
    tracked_vehicle_id UUID NULL REFERENCES public.tracked_vehicles(id) ON DELETE SET NULL,
    audit_run_id UUID NULL REFERENCES public.ai_purity_audit_runs(id) ON DELETE SET NULL,
    summary TEXT NOT NULL,
    evidence_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    resolution_action VARCHAR(60) NULL,
    resolution_note TEXT NULL,
    resolved_by_id UUID NULL REFERENCES public.users(id) ON DELETE SET NULL,
    resolved_at TIMESTAMPTZ NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS ix_ai_verification_findings_status_scope_created
    ON public.ai_verification_findings (status, scope, created_at DESC);

CREATE INDEX IF NOT EXISTS ix_ai_verification_findings_session_id
    ON public.ai_verification_findings (session_id);

CREATE INDEX IF NOT EXISTS ix_ai_verification_findings_tenure_id
    ON public.ai_verification_findings (tenure_id);

CREATE INDEX IF NOT EXISTS ix_ai_verification_findings_customer_id
    ON public.ai_verification_findings (customer_id);

CREATE INDEX IF NOT EXISTS ix_ai_verification_findings_audit_run_id
    ON public.ai_verification_findings (audit_run_id);

ALTER TABLE public.ai_verification_findings ENABLE ROW LEVEL SECURITY;

COMMIT;
