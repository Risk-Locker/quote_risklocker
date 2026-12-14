-- 133_rls_hardening_and_basic_premium_backfill.sql
-- Security, memory/latency backfill, and hot-path indexes for v34.1 ledger/clients/comparison:
-- 1. Enable Row Level Security + revoke anon/authenticated privileges on all 6 tables
--    introduced in migrations 131 & 132.
-- 2. Backfill NULL tenure_comparison_entries.basic_premium from linked quotation_drafts.fields
--    or sum_insured * rate_percentage / 100 so ledger Policy Analysis avoids loading 219MB
--    extraction_records.words blobs.
-- 3. Add composite/partial indexes for comparison entries, dossier sessions, and open tenures.

-- 1. RLS & privilege hardening on migrations 131 & 132 tables
DO $$
DECLARE
    tbl TEXT;
BEGIN
    FOREACH tbl IN ARRAY ARRAY[
        'insurer_staff_assignments',
        'quote_special_account_rules',
        'quote_task_templates',
        'quote_template_windows',
        'tenure_quote_tasks',
        'workspace_change_logs'
    ] LOOP
        IF to_regclass(format('public.%I', tbl)) IS NOT NULL THEN
            BEGIN
                EXECUTE format('REVOKE ALL PRIVILEGES ON TABLE public.%I FROM anon, authenticated', tbl);
            EXCEPTION WHEN undefined_object THEN
                NULL;
            END;
            EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY', tbl);
        END IF;
    END LOOP;
END $$;

-- 2a. Pass 1: Idempotent SQL backfill of tenure_comparison_entries.basic_premium
--     from linked sessions -> quotation_drafts.fields JSON
WITH key_order AS (
    SELECT ord, key_name
    FROM unnest(ARRAY[
        'basic_premium_vehicle',
        'basic_premium',
        'basic_contribution',
        'gross_basic_premium',
        'gross_basic_contribution',
        'premium_before_ncd',
        'contribution_before_ncd',
        'premium_asas',
        'sumbangan_asas',
        'coverage_premium',
        'base_tp_premium',
        'basic_premium_total'
    ]) WITH ORDINALITY AS u(key_name, ord)
),
draft_candidates AS (
    SELECT
        e.id AS entry_id,
        e.sum_insured AS sum_insured,
        ko.ord AS ord,
        CASE
            WHEN jsonb_typeof(f_json -> 'ncd_percent') = 'object'
                THEN regexp_replace(COALESCE(f_json -> 'ncd_percent' ->> 'value', ''), '(?:%|[,\s])+', '', 'g')
            ELSE regexp_replace(COALESCE(f_json ->> 'ncd_percent', ''), '(?:%|[,\s])+', '', 'g')
        END AS ncd_clean,
        CASE
            WHEN jsonb_typeof(f_json -> ko.key_name) = 'object' THEN
                CASE
                    WHEN jsonb_typeof(f_json -> ko.key_name -> 'value') IN ('number', 'string')
                        THEN btrim(f_json -> ko.key_name ->> 'value')
                    ELSE NULL
                END
            WHEN jsonb_typeof(f_json -> ko.key_name) IN ('number', 'string')
                THEN btrim(f_json ->> ko.key_name)
            ELSE NULL
        END AS raw_val
    FROM public.tenure_comparison_entries e
    JOIN public.sessions s ON s.id = e.session_id
    JOIN public.quotation_drafts d ON d.uploaded_file_id = s.uploaded_file_id
    CROSS JOIN LATERAL (
        SELECT CASE
            WHEN d.fields IS NOT NULL AND jsonb_typeof(d.fields::jsonb) = 'object'
                THEN d.fields::jsonb
            ELSE '{}'::jsonb
        END AS f_json
    ) fj
    CROSS JOIN key_order ko
    WHERE e.basic_premium IS NULL
      AND d.deleted_at IS NULL
      AND (f_json ? ko.key_name)
),
parsed_candidates AS (
    SELECT
        entry_id,
        sum_insured,
        ord,
        raw_val,
        CASE
            WHEN ncd_clean ~ '^[0-9]{1,3}(\.[0-9]{1,4})?$'
                THEN ROUND(ncd_clean::numeric, 2)
            ELSE NULL
        END AS ncd_num,
        CASE
            WHEN regexp_replace(raw_val, '(?:RM|MYR|[,\s])+', '', 'gi') ~ '^[0-9]{1,8}(\.[0-9]{1,4})?$'
                THEN ROUND(regexp_replace(raw_val, '(?:RM|MYR|[,\s])+', '', 'gi')::numeric, 2)
            ELSE NULL
        END AS val_num
    FROM draft_candidates
    WHERE raw_val IS NOT NULL
      AND raw_val <> ''
      AND position('-' IN raw_val) = 0
),
valid_candidates AS (
    SELECT
        entry_id,
        ord,
        val_num
    FROM parsed_candidates
    WHERE val_num IS NOT NULL
      AND val_num > 0
      AND val_num < 100000000
      AND (
          COALESCE(sum_insured, 0) < 10000
          OR val_num >= 50
      )
      AND (
          ncd_num IS NULL
          OR ncd_num <= 0
          OR COALESCE(sum_insured, 0) < 10000
          OR ABS(val_num - ncd_num) >= 0.01
      )
),
picked AS (
    SELECT DISTINCT ON (entry_id)
        entry_id,
        val_num
    FROM valid_candidates
    ORDER BY entry_id, ord ASC
)
UPDATE public.tenure_comparison_entries e
SET basic_premium = picked.val_num
FROM picked
WHERE e.id = picked.entry_id
  AND e.basic_premium IS NULL;

-- 2b. Pass 2: Fallback from sum_insured * rate_percentage / 100
UPDATE public.tenure_comparison_entries
SET basic_premium = ROUND(((sum_insured * rate_percentage) / 100.0)::numeric, 2)
WHERE basic_premium IS NULL
  AND sum_insured > 0
  AND rate_percentage IS NOT NULL
  AND rate_percentage > 0
  AND ((sum_insured * rate_percentage) / 100.0) < 100000000
  AND ROUND(((sum_insured * rate_percentage) / 100.0)::numeric, 2) > 0
  AND (
      sum_insured < 10000
      OR ROUND(((sum_insured * rate_percentage) / 100.0)::numeric, 2) >= 50
  );

-- 3. Hot-path indexes for Policy Analysis, Client Dossiers, and Quote Windows
CREATE INDEX IF NOT EXISTS ix_tenure_comp_tenure_hidden
    ON public.tenure_comparison_entries (tenure_id, is_hidden);

CREATE INDEX IF NOT EXISTS ix_sessions_is_test_created
    ON public.sessions (is_test, created_at DESC);

CREATE INDEX IF NOT EXISTS ix_sessions_tenure_status
    ON public.sessions (tenure_id, status);

CREATE INDEX IF NOT EXISTS ix_tenures_open_start_date
    ON public.insurance_tenures (coverage_start_date)
    WHERE deleted_at IS NULL AND is_discarded = FALSE;
