-- 101_subagents_and_assignment_hierarchy.sql
-- Pure Subagent entity, 3-state assignment hierarchy (CustomerAccount -> TrackedVehicle -> InsuranceTenure),
-- TrackedVehicle.vehicle_type for commercial vehicle classification, and ai_v_motor_ledger view update.

BEGIN;

-- ============================================================================
-- 1. Create dedicated subagents directory table
-- ============================================================================
CREATE TABLE IF NOT EXISTS public.subagents (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name VARCHAR(255) NOT NULL,
    whatsapp_number VARCHAR(50) NULL,
    phone VARCHAR(50) NULL,
    email VARCHAR(120) NULL,
    agency_group VARCHAR(100) NULL,
    commission_rate NUMERIC(5, 2) NOT NULL DEFAULT 0.00,
    notes TEXT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    deleted_at TIMESTAMPTZ NULL,
    purge_after TIMESTAMPTZ NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_subagents_norm_name
    ON public.subagents (LOWER(TRIM(name)))
    WHERE deleted_at IS NULL;

CREATE INDEX IF NOT EXISTS idx_subagents_whatsapp
    ON public.subagents (whatsapp_number);

CREATE INDEX IF NOT EXISTS idx_subagents_deleted_at
    ON public.subagents (deleted_at);

DO $$
BEGIN
    BEGIN
        REVOKE ALL PRIVILEGES ON TABLE public.subagents FROM anon, authenticated;
    EXCEPTION WHEN undefined_object THEN
        NULL;
    END;
    ALTER TABLE public.subagents ENABLE ROW LEVEL SECURITY;
END $$;

-- ============================================================================
-- 2. Add 3-state subagent assignment columns across Customer, Vehicle & Tenure
-- ============================================================================
ALTER TABLE public.customer_accounts
    ADD COLUMN IF NOT EXISTS subagent_id UUID NULL REFERENCES public.subagents(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS subagent_mode VARCHAR(20) NOT NULL DEFAULT 'unassigned';

ALTER TABLE public.tracked_vehicles
    ADD COLUMN IF NOT EXISTS vehicle_type VARCHAR(50) NULL,
    ADD COLUMN IF NOT EXISTS subagent_id UUID NULL REFERENCES public.subagents(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS subagent_mode VARCHAR(20) NOT NULL DEFAULT 'unassigned';

ALTER TABLE public.insurance_tenures
    ADD COLUMN IF NOT EXISTS subagent_id UUID NULL REFERENCES public.subagents(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS subagent_mode VARCHAR(20) NOT NULL DEFAULT 'unassigned';

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'chk_customer_accounts_subagent_mode'
    ) THEN
        ALTER TABLE public.customer_accounts
            ADD CONSTRAINT chk_customer_accounts_subagent_mode
            CHECK (subagent_mode IN ('unassigned', 'subagent', 'individual'));
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'chk_tracked_vehicles_subagent_mode'
    ) THEN
        ALTER TABLE public.tracked_vehicles
            ADD CONSTRAINT chk_tracked_vehicles_subagent_mode
            CHECK (subagent_mode IN ('unassigned', 'subagent', 'individual'));
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'chk_insurance_tenures_subagent_mode'
    ) THEN
        ALTER TABLE public.insurance_tenures
            ADD CONSTRAINT chk_insurance_tenures_subagent_mode
            CHECK (subagent_mode IN ('unassigned', 'subagent', 'individual'));
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS idx_customer_accounts_subagent_id
    ON public.customer_accounts (subagent_id);
CREATE INDEX IF NOT EXISTS idx_customer_accounts_subagent_mode
    ON public.customer_accounts (subagent_mode);

CREATE INDEX IF NOT EXISTS idx_tracked_vehicles_subagent_id
    ON public.tracked_vehicles (subagent_id);
CREATE INDEX IF NOT EXISTS idx_tracked_vehicles_subagent_mode
    ON public.tracked_vehicles (subagent_mode);

CREATE INDEX IF NOT EXISTS idx_insurance_tenures_subagent_id
    ON public.insurance_tenures (subagent_id);
CREATE INDEX IF NOT EXISTS idx_insurance_tenures_subagent_mode
    ON public.insurance_tenures (subagent_mode);

-- ============================================================================
-- 3. Idempotent backfill from legacy person_in_charge & sub_agent_name
-- ============================================================================
INSERT INTO public.subagents (
    id, name, whatsapp_number, phone, email, agency_group, commission_rate, notes, is_active, created_at, updated_at
)
SELECT
    p.id,
    TRIM(p.name),
    NULLIF(TRIM(COALESCE(p.whatsapp_number, p.phone, '')), ''),
    NULLIF(TRIM(COALESCE(p.phone, '')), ''),
    NULLIF(TRIM(COALESCE(p.email, '')), ''),
    NULLIF(TRIM(COALESCE(p.agency_group, '')), ''),
    COALESCE(p.commission_rate, 0.00),
    p.notes,
    TRUE,
    COALESCE(p.created_at, NOW()),
    COALESCE(p.updated_at, NOW())
FROM public.person_in_charge p
WHERE COALESCE(p.type, 'subagent') <> 'client_self'
  AND NULLIF(TRIM(p.name), '') IS NOT NULL
ON CONFLICT DO NOTHING;

-- Create subagent records for any non-empty free-text sub_agent_name on tenures
INSERT INTO public.subagents (id, name, is_active, created_at, updated_at)
SELECT
    gen_random_uuid(),
    MIN(TRIM(t.sub_agent_name)),
    TRUE,
    NOW(),
    NOW()
FROM public.insurance_tenures t
WHERE NULLIF(TRIM(COALESCE(t.sub_agent_name, '')), '') IS NOT NULL
  AND LOWER(TRIM(t.sub_agent_name)) NOT IN ('individual', 'direct', 'unassigned', 'none', '-')
  AND NOT EXISTS (
      SELECT 1 FROM public.subagents s
      WHERE s.deleted_at IS NULL
        AND LOWER(TRIM(s.name)) = LOWER(TRIM(t.sub_agent_name))
  )
GROUP BY LOWER(TRIM(t.sub_agent_name))
ON CONFLICT DO NOTHING;

-- Mark legacy client_self PIC rows as explicit 'individual'
UPDATE public.insurance_tenures t
SET subagent_mode = 'individual',
    subagent_id = NULL,
    sub_agent_name = NULL
FROM public.person_in_charge p
WHERE t.pic_id = p.id
  AND p.type = 'client_self'
  AND t.subagent_mode = 'unassigned';

-- Link tenures whose pic_id matches a migrated subagent
UPDATE public.insurance_tenures t
SET subagent_id = s.id,
    subagent_mode = 'subagent',
    sub_agent_name = s.name
FROM public.subagents s
WHERE t.pic_id = s.id
  AND s.deleted_at IS NULL
  AND t.subagent_id IS NULL;

-- Link tenures whose legacy pic_id pointed to a duplicate-named PIC row skipped on insert
UPDATE public.insurance_tenures t
SET subagent_id = s.id,
    subagent_mode = 'subagent',
    sub_agent_name = s.name
FROM public.person_in_charge p
JOIN public.subagents s
  ON s.deleted_at IS NULL
 AND LOWER(TRIM(s.name)) = LOWER(TRIM(p.name))
WHERE t.pic_id = p.id
  AND COALESCE(p.type, 'subagent') <> 'client_self'
  AND t.subagent_id IS NULL
  AND t.subagent_mode = 'unassigned';

-- Link tenures that had free-text sub_agent_name matching a subagent
UPDATE public.insurance_tenures t
SET subagent_id = s.id,
    subagent_mode = 'subagent',
    sub_agent_name = s.name
FROM public.subagents s
WHERE t.subagent_id IS NULL
  AND t.subagent_mode = 'unassigned'
  AND NULLIF(TRIM(COALESCE(t.sub_agent_name, '')), '') IS NOT NULL
  AND s.deleted_at IS NULL
  AND LOWER(TRIM(s.name)) = LOWER(TRIM(t.sub_agent_name));

-- Propagate latest tenure subagent assignment up to TrackedVehicle defaults
WITH latest_vehicle_subagent AS (
    SELECT DISTINCT ON (t.tracked_vehicle_id)
        t.tracked_vehicle_id,
        t.subagent_id,
        t.subagent_mode
    FROM public.insurance_tenures t
    WHERE t.deleted_at IS NULL
      AND t.is_discarded = FALSE
      AND t.subagent_mode IN ('subagent', 'individual')
    ORDER BY t.tracked_vehicle_id, t.coverage_end_date DESC, t.updated_at DESC
)
UPDATE public.tracked_vehicles v
SET subagent_id = lvs.subagent_id,
    subagent_mode = lvs.subagent_mode
FROM latest_vehicle_subagent lvs
WHERE v.id = lvs.tracked_vehicle_id
  AND v.subagent_mode = 'unassigned';

-- Propagate unanimous corporate subagent up to corporate CustomerAccount
WITH corp_subagents AS (
    SELECT
        ca.id AS customer_id,
        COUNT(DISTINCT COALESCE(v.subagent_id::text, v.subagent_mode)) AS distinct_assignments,
        MAX(v.subagent_id::text)::uuid AS only_subagent_id,
        MAX(v.subagent_mode) AS only_mode
    FROM public.customer_accounts ca
    JOIN public.tracked_vehicles v ON v.customer_id = ca.id
    WHERE (ca.entity_type = 'corporate' OR ca.is_fleet = TRUE OR ca.id_type IN ('brn_new', 'brn_old', 'llp'))
      AND v.subagent_mode IN ('subagent', 'individual')
    GROUP BY ca.id
    HAVING COUNT(DISTINCT COALESCE(v.subagent_id::text, v.subagent_mode)) = 1
)
UPDATE public.customer_accounts ca
SET subagent_id = cs.only_subagent_id,
    subagent_mode = cs.only_mode
FROM corp_subagents cs
WHERE ca.id = cs.customer_id
  AND ca.subagent_mode = 'unassigned';

-- ============================================================================
-- 4. Update ai_v_motor_ledger Semantic View (append new columns at the end)
-- ============================================================================
CREATE OR REPLACE VIEW public.ai_v_motor_ledger AS
SELECT
    t.id AS tenure_id,
    t.tracked_vehicle_id,
    COALESCE(NULLIF(TRIM(t.vehicle_no), ''), v.vehicle_no) AS vehicle_no,
    t.customer_id,
    t.customer_name,
    v.car_brand,
    v.car_model,
    v.engine_cc,
    v.manufacture_year,
    v.chassis_no,
    t.coverage_start_date,
    t.coverage_end_date,
    t.expiry_month,
    EXTRACT(YEAR FROM t.coverage_start_date)::integer AS policy_year,
    t.stage,
    t.status,
    t.business_type,
    ic.name AS winning_company,
    t.winning_quotation_ref,
    t.won_premium,
    t.road_tax,
    t.runner_fee,
    t.include_road_tax,
    t.include_runner_fee,
    t.ncd_percentage,
    t.motor_discount_pct,
    t.quotation_discount,
    pic.name AS pic_name,
    pic.type AS pic_type,
    pic.agency_group,
    t.sub_agent_name,
    t.loss_reason_category,
    t.miss_reason,
    t.policy_number,
    t.covernote_session_id,
    t.is_projected,
    t.is_hidden,
    t.client_payment_received,
    t.agency_payment_done,
    t.key_in_ucd,
    t.print_roadtax,
    t.comment,
    t.created_at,
    t.updated_at,
    t.subagent_id,
    t.subagent_mode,
    COALESCE(sa.name, t.sub_agent_name) AS subagent_name,
    sa.whatsapp_number AS subagent_whatsapp
FROM public.insurance_tenures t
LEFT JOIN public.tracked_vehicles v ON v.id = t.tracked_vehicle_id
LEFT JOIN public.person_in_charge pic ON pic.id = t.pic_id
LEFT JOIN public.subagents sa ON sa.id = t.subagent_id
LEFT JOIN public.insurance_companies ic ON ic.id = t.winning_company_id
WHERE t.deleted_at IS NULL
  AND t.is_discarded = FALSE;

COMMIT;
