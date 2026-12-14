-- 132_quote_template_windows_and_special_rules.sql
-- Date-windowed quote template matrix (Policy Start Date from -> to),
-- special client/company insurer rules (e.g., CSH Bakery Commercial -> QBE & Kurnia),
-- and expanded per-tenure quote task lifecycle statuses/sources.

-- 1. Policy Start-Date Template Windows
CREATE TABLE IF NOT EXISTS public.quote_template_windows (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name VARCHAR(120) NOT NULL,
    policy_start_from DATE NOT NULL,
    policy_start_to DATE NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    notes TEXT,
    updated_by_id UUID REFERENCES public.users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT chk_qtw_date_range CHECK (policy_start_to >= policy_start_from)
);

CREATE INDEX IF NOT EXISTS ix_quote_template_windows_dates
    ON public.quote_template_windows (is_active, policy_start_from, policy_start_to);

-- 2. Bind quote_task_templates to quote_template_windows
ALTER TABLE public.quote_task_templates
    ADD COLUMN IF NOT EXISTS window_id UUID REFERENCES public.quote_template_windows(id) ON DELETE CASCADE;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'uq_quote_task_templates_scenario_bucket') THEN
        ALTER TABLE public.quote_task_templates DROP CONSTRAINT uq_quote_task_templates_scenario_bucket;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'uq_quote_task_templates_window_scenario_bucket') THEN
        ALTER TABLE public.quote_task_templates
            ADD CONSTRAINT uq_quote_task_templates_window_scenario_bucket
            UNIQUE (window_id, scenario, vehicle_bucket);
    END IF;
END $$;

-- 3. Special Client / Company Insurer Rules
CREATE TABLE IF NOT EXISTS public.quote_special_account_rules (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    window_id UUID REFERENCES public.quote_template_windows(id) ON DELETE CASCADE,
    customer_account_id UUID REFERENCES public.customer_accounts(id) ON DELETE CASCADE,
    customer_name_pattern VARCHAR(200) NOT NULL,
    scenario VARCHAR(20) NOT NULL DEFAULT 'all' CHECK (scenario IN ('all', 'renewal', 'new')),
    vehicle_bucket VARCHAR(30) NOT NULL CHECK (vehicle_bucket IN ('private_car', 'private_motor', 'commercial', 'all')),
    company_ids JSONB NOT NULL DEFAULT '[]'::jsonb,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    notes TEXT,
    updated_by_id UUID REFERENCES public.users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS ix_quote_special_rules_window_customer
    ON public.quote_special_account_rules (is_active, window_id, customer_account_id);

-- 4. Expand tenure_quote_tasks status & source check constraints
DO $$
DECLARE
    r RECORD;
BEGIN
    FOR r IN
        SELECT c.conname
        FROM pg_constraint c
        JOIN pg_class t ON t.oid = c.conrelid
        JOIN pg_namespace n ON n.oid = t.relnamespace
        WHERE n.nspname = 'public'
          AND t.relname = 'tenure_quote_tasks'
          AND c.contype = 'c'
    LOOP
        EXECUTE format('ALTER TABLE public.tenure_quote_tasks DROP CONSTRAINT IF EXISTS %I', r.conname);
    END LOOP;

    ALTER TABLE public.tenure_quote_tasks
        ADD CONSTRAINT chk_tenure_quote_tasks_status
        CHECK (status IN ('pending', 'uploaded', 'checked', 'policy_issued', 'skipped'));

    ALTER TABLE public.tenure_quote_tasks
        ADD CONSTRAINT chk_tenure_quote_tasks_source
        CHECK (source IN ('template', 'custom', 'seeded'));
END $$;

-- 5. Idempotent Initial Window + Default 6 Slots + CSH Bakery Special Rule Seed
DO $$
DECLARE
    v_win_id UUID;
    v_etiqa TEXT;
    v_stmb TEXT;
    v_liberty TEXT;
    v_qbe TEXT;
    v_kurnia TEXT;
    v_csh_id UUID;
    v_ren_car JSONB;
    v_ren_motor JSONB;
    v_ren_comm JSONB;
    v_new_all JSONB;
    v_csh_cids JSONB;
BEGIN
    SELECT id::text INTO v_etiqa FROM public.insurance_companies WHERE status = 'active' AND slug = 'etiqa' LIMIT 1;
    SELECT id::text INTO v_stmb FROM public.insurance_companies WHERE status = 'active' AND slug = 'takaful-malaysia' LIMIT 1;
    SELECT id::text INTO v_liberty FROM public.insurance_companies WHERE status = 'active' AND slug = 'liberty' LIMIT 1;
    SELECT id::text INTO v_qbe FROM public.insurance_companies WHERE status = 'active' AND slug = 'qbe' LIMIT 1;
    SELECT id::text INTO v_kurnia FROM public.insurance_companies WHERE status = 'active' AND slug = 'kurnia' LIMIT 1;

    IF NOT EXISTS (SELECT 1 FROM public.quote_template_windows)
       AND EXISTS (SELECT 1 FROM public.insurance_companies WHERE status = 'active') THEN
        v_win_id := gen_random_uuid();
        INSERT INTO public.quote_template_windows (
            id, name, policy_start_from, policy_start_to, is_active, notes
        ) VALUES (
            v_win_id,
            'Dec 2026 – Mar 2027',
            DATE '2026-12-14',
            DATE '2027-03-14',
            TRUE,
            'Default 3-month active quoting window'
        );

        UPDATE public.quote_task_templates
        SET window_id = v_win_id
        WHERE window_id IS NULL;

        SELECT COALESCE(jsonb_agg(x), '[]'::jsonb) INTO v_ren_car
        FROM unnest(ARRAY[v_etiqa, v_stmb, v_liberty]) AS x WHERE x IS NOT NULL;

        SELECT COALESCE(jsonb_agg(x), '[]'::jsonb) INTO v_ren_motor
        FROM unnest(ARRAY[v_stmb, v_liberty]) AS x WHERE x IS NOT NULL;

        SELECT COALESCE(jsonb_agg(x), '[]'::jsonb) INTO v_ren_comm
        FROM unnest(ARRAY[v_qbe, v_stmb, v_liberty]) AS x WHERE x IS NOT NULL;

        SELECT COALESCE(jsonb_agg(x), '[]'::jsonb) INTO v_new_all
        FROM unnest(ARRAY[v_stmb, v_liberty]) AS x WHERE x IS NOT NULL;

        INSERT INTO public.quote_task_templates (id, window_id, scenario, vehicle_bucket, company_ids)
        VALUES
            (gen_random_uuid(), v_win_id, 'renewal', 'private_car', v_ren_car),
            (gen_random_uuid(), v_win_id, 'renewal', 'private_motor', v_ren_motor),
            (gen_random_uuid(), v_win_id, 'renewal', 'commercial', v_ren_comm),
            (gen_random_uuid(), v_win_id, 'new', 'private_car', v_new_all),
            (gen_random_uuid(), v_win_id, 'new', 'private_motor', v_new_all),
            (gen_random_uuid(), v_win_id, 'new', 'commercial', v_new_all)
        ON CONFLICT (window_id, scenario, vehicle_bucket) DO NOTHING;
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM public.quote_special_account_rules
        WHERE upper(customer_name_pattern) LIKE '%CSH BAKERY%'
    ) THEN
        SELECT COALESCE(jsonb_agg(x), '[]'::jsonb) INTO v_csh_cids
        FROM unnest(ARRAY[v_qbe, v_kurnia]) AS x WHERE x IS NOT NULL;

        IF jsonb_array_length(v_csh_cids) > 0 THEN
            SELECT id INTO v_csh_id
            FROM public.customer_accounts
            WHERE canonical_name ILIKE '%CSH BAKERY%'
            ORDER BY created_at ASC
            LIMIT 1;

            INSERT INTO public.quote_special_account_rules (
                id, window_id, customer_account_id, customer_name_pattern,
                scenario, vehicle_bucket, company_ids, is_active, notes
            ) VALUES (
                gen_random_uuid(),
                NULL,
                v_csh_id,
                'CSH BAKERY',
                'all',
                'commercial',
                v_csh_cids,
                TRUE,
                'CSH Bakery commercial vehicles: QBE & Kurnia only'
            );
        END IF;
    END IF;
END $$;
