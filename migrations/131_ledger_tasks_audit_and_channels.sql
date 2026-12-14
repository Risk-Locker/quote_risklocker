-- 131_ledger_tasks_audit_and_channels.sql
-- Expand subagent_mode to 3 explicit channels (+ unassigned), add pure basic_premium
-- on comparison entries, tenure last_edited_by attribution, insurer staff ownership,
-- forward-only quote task templates, per-tenure quote task tracking, and serious-only
-- workspace change logs.

-- 1. Expand 3-channel subagent_mode CHECK constraints on customer_accounts, tracked_vehicles, insurance_tenures
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'chk_customer_accounts_subagent_mode') THEN
        ALTER TABLE public.customer_accounts DROP CONSTRAINT chk_customer_accounts_subagent_mode;
    END IF;
    ALTER TABLE public.customer_accounts
        ADD CONSTRAINT chk_customer_accounts_subagent_mode
        CHECK (subagent_mode IN ('unassigned', 'subagent', 'individual', 'corporate'));

    IF EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'chk_tracked_vehicles_subagent_mode') THEN
        ALTER TABLE public.tracked_vehicles DROP CONSTRAINT chk_tracked_vehicles_subagent_mode;
    END IF;
    ALTER TABLE public.tracked_vehicles
        ADD CONSTRAINT chk_tracked_vehicles_subagent_mode
        CHECK (subagent_mode IN ('unassigned', 'subagent', 'individual', 'corporate'));

    IF EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'chk_insurance_tenures_subagent_mode') THEN
        ALTER TABLE public.insurance_tenures DROP CONSTRAINT chk_insurance_tenures_subagent_mode;
    END IF;
    ALTER TABLE public.insurance_tenures
        ADD CONSTRAINT chk_insurance_tenures_subagent_mode
        CHECK (subagent_mode IN ('unassigned', 'subagent', 'individual', 'corporate'));
END $$;

-- 2. Pure pre-NCD basic_premium on tenure_comparison_entries
ALTER TABLE public.tenure_comparison_entries
    ADD COLUMN IF NOT EXISTS basic_premium NUMERIC(12, 2);

-- 3. Last edited attribution on insurance_tenures
ALTER TABLE public.insurance_tenures
    ADD COLUMN IF NOT EXISTS last_edited_by_id UUID REFERENCES public.users(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS last_edited_at TIMESTAMPTZ;

CREATE INDEX IF NOT EXISTS idx_insurance_tenures_last_edited_by
    ON public.insurance_tenures (last_edited_by_id);

-- 4. Staff Insurer Ownership table
CREATE TABLE IF NOT EXISTS public.insurer_staff_assignments (
    id UUID PRIMARY KEY,
    insurance_company_id UUID NOT NULL UNIQUE REFERENCES public.insurance_companies(id) ON DELETE CASCADE,
    assigned_user_id UUID REFERENCES public.users(id) ON DELETE SET NULL,
    updated_by_id UUID REFERENCES public.users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS ix_insurer_staff_assignments_user
    ON public.insurer_staff_assignments (assigned_user_id);

-- 5. Quote Task Template Matrix (Renewal vs New x Vehicle Bucket, forward-only effective_from)
CREATE TABLE IF NOT EXISTS public.quote_task_templates (
    id UUID PRIMARY KEY,
    scenario VARCHAR(20) NOT NULL CHECK (scenario IN ('renewal', 'new')),
    vehicle_bucket VARCHAR(30) NOT NULL CHECK (vehicle_bucket IN ('private_car', 'private_motor', 'commercial')),
    company_ids JSONB NOT NULL DEFAULT '[]'::jsonb,
    effective_from TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_by_id UUID REFERENCES public.users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_quote_task_templates_scenario_bucket UNIQUE (scenario, vehicle_bucket)
);

-- 6. Per-Ledger Quote Task Checklist
CREATE TABLE IF NOT EXISTS public.tenure_quote_tasks (
    id UUID PRIMARY KEY,
    tenure_id UUID NOT NULL REFERENCES public.insurance_tenures(id) ON DELETE CASCADE,
    company_id UUID NOT NULL REFERENCES public.insurance_companies(id) ON DELETE CASCADE,
    assigned_user_id UUID REFERENCES public.users(id) ON DELETE SET NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'uploaded', 'skipped')),
    source VARCHAR(20) NOT NULL DEFAULT 'template' CHECK (source IN ('template', 'custom')),
    uploaded_session_id UUID REFERENCES public.sessions(id) ON DELETE SET NULL,
    uploaded_by_id UUID REFERENCES public.users(id) ON DELETE SET NULL,
    uploaded_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_tenure_quote_tasks_tenure_company UNIQUE (tenure_id, company_id)
);

CREATE INDEX IF NOT EXISTS ix_tenure_quote_tasks_tenure
    ON public.tenure_quote_tasks (tenure_id);

CREATE INDEX IF NOT EXISTS ix_tenure_quote_tasks_assigned_status
    ON public.tenure_quote_tasks (assigned_user_id, status);

-- 7. Noise-Free Serious Workspace Change Log
CREATE TABLE IF NOT EXISTS public.workspace_change_logs (
    id UUID PRIMARY KEY,
    tenure_id UUID NOT NULL REFERENCES public.insurance_tenures(id) ON DELETE CASCADE,
    session_id UUID REFERENCES public.sessions(id) ON DELETE SET NULL,
    entry_id UUID REFERENCES public.tenure_comparison_entries(id) ON DELETE SET NULL,
    actor_id UUID REFERENCES public.users(id) ON DELETE SET NULL,
    target_type VARCHAR(20) NOT NULL CHECK (target_type IN ('quotation', 'covernote', 'tenure')),
    company_name VARCHAR(120),
    field_key VARCHAR(80) NOT NULL,
    field_label VARCHAR(120) NOT NULL,
    before_value TEXT,
    after_value TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS ix_workspace_change_logs_tenure_created
    ON public.workspace_change_logs (tenure_id, created_at DESC);

CREATE INDEX IF NOT EXISTS ix_workspace_change_logs_session_created
    ON public.workspace_change_logs (session_id, created_at DESC);
