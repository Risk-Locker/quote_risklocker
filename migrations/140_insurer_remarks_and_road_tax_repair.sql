-- 140_insurer_remarks_and_road_tax_repair.sql
-- 1. Additive per-insurer top-of-column remarks (for pending/yet-to-upload & uploaded insurers).
-- 2. Targeted idempotent repair for legacy "ora"-substring EV road-tax corruption
--    (JNG7817 Proton Exora, JQG888 Chevrolet Colorado) and KG-weight commercial lorries
--    mistakenly routed through passenger car CC slabs.

-- Part A: Schema additions (strictly additive, nullable)
ALTER TABLE public.tenure_quote_tasks
    ADD COLUMN IF NOT EXISTS remark TEXT NULL,
    ADD COLUMN IF NOT EXISTS remark_updated_by_id UUID NULL REFERENCES public.users(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS remark_updated_at TIMESTAMPTZ NULL;

ALTER TABLE public.tenure_comparison_entries
    ADD COLUMN IF NOT EXISTS insurer_remark TEXT NULL,
    ADD COLUMN IF NOT EXISTS insurer_remark_updated_by_id UUID NULL REFERENCES public.users(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS insurer_remark_updated_at TIMESTAMPTZ NULL;

COMMENT ON COLUMN public.tenure_quote_tasks.remark IS
    'Short top-of-column insurer status note visible before upload (e.g. insurer rejected, pending underwriting).';
COMMENT ON COLUMN public.tenure_comparison_entries.insurer_remark IS
    'Short top-of-column insurer status note mirrored from tenure_quote_tasks or stored directly for unlisted insurers.';

-- Part B: Idempotent repair of verified corrupted road_tax rows
-- B1. Proton Exora 1597 CC (matched 'ora' inside 'Exora' -> computed 1597 kW = RM 38,095.00 instead of RM 120.00)
UPDATE public.insurance_tenures t
SET road_tax = 120.00,
    updated_at = NOW()
FROM public.tracked_vehicles tv
WHERE t.tracked_vehicle_id = tv.id
  AND t.road_tax = 38095.00
  AND UPPER(COALESCE(t.vehicle_no, tv.vehicle_no, '')) = 'JNG7817'
  AND tv.engine_cc ILIKE '%1597%CC%';

UPDATE public.tenure_comparison_entries ce
SET road_tax = CASE WHEN ce.include_road_tax THEN 120.00 ELSE 0.00 END,
    total_payable = ce.motor_premium
        + CASE WHEN ce.include_road_tax THEN 120.00 ELSE 0.00 END
        + CASE WHEN ce.include_runner_fee THEN ce.runner_fee ELSE 0.00 END,
    updated_at = NOW()
FROM public.insurance_tenures t
WHERE ce.tenure_id = t.id
  AND UPPER(COALESCE(t.vehicle_no, '')) = 'JNG7817'
  AND ce.road_tax = 38095.00;

UPDATE public.quotation_drafts d
SET fields = jsonb_set(
        d.fields::jsonb,
        '{roadtax}',
        jsonb_build_object('value', '120.00', 'status', 'ready', 'message', ''),
        true
    ),
    updated_at = NOW()
FROM public.sessions s
JOIN public.insurance_tenures t ON s.tenure_id = t.id
WHERE s.draft_id = d.id
  AND UPPER(COALESCE(t.vehicle_no, '')) = 'JNG7817'
  AND CASE
        WHEN d.fields IS NOT NULL AND jsonb_typeof(d.fields::jsonb) = 'object'
        THEN (d.fields::jsonb -> 'roadtax' ->> 'value')
      END = '38095.00';

-- B2. Chevrolet Colorado 2776 CC (matched 'ora' inside 'Colorado' -> computed 2776 kW = RM 85,295.00 instead of RM 1,281.60)
UPDATE public.insurance_tenures t
SET road_tax = 1281.60,
    updated_at = NOW()
FROM public.tracked_vehicles tv
WHERE t.tracked_vehicle_id = tv.id
  AND t.road_tax = 85295.00
  AND UPPER(COALESCE(t.vehicle_no, tv.vehicle_no, '')) = 'JQG888'
  AND tv.engine_cc ILIKE '%2776%CC%';

UPDATE public.tenure_comparison_entries ce
SET road_tax = CASE WHEN ce.include_road_tax THEN 1281.60 ELSE 0.00 END,
    total_payable = ce.motor_premium
        + CASE WHEN ce.include_road_tax THEN 1281.60 ELSE 0.00 END
        + CASE WHEN ce.include_runner_fee THEN ce.runner_fee ELSE 0.00 END,
    updated_at = NOW()
FROM public.insurance_tenures t
WHERE ce.tenure_id = t.id
  AND UPPER(COALESCE(t.vehicle_no, '')) = 'JQG888'
  AND ce.road_tax = 85295.00;

UPDATE public.quotation_drafts d
SET fields = jsonb_set(
        d.fields::jsonb,
        '{roadtax}',
        jsonb_build_object('value', '1281.60', 'status', 'ready', 'message', ''),
        true
    ),
    updated_at = NOW()
FROM public.sessions s
JOIN public.insurance_tenures t ON s.tenure_id = t.id
WHERE s.draft_id = d.id
  AND UPPER(COALESCE(t.vehicle_no, '')) = 'JQG888'
  AND CASE
        WHEN d.fields IS NOT NULL AND jsonb_typeof(d.fields::jsonb) = 'object'
        THEN (d.fields::jsonb -> 'roadtax' ->> 'value')
      END = '85295.00';

-- B3. Commercial heavy vehicles (KG / TON capacity) wrongly given passenger CC road_tax > RM 5,000
UPDATE public.insurance_tenures t
SET road_tax = 0.00,
    include_road_tax = FALSE,
    include_runner_fee = FALSE,
    updated_at = NOW()
FROM public.tracked_vehicles tv
WHERE t.tracked_vehicle_id = tv.id
  AND t.deleted_at IS NULL
  AND t.road_tax > 5000.00
  AND COALESCE(tv.engine_cc, '') ~* '\y(kg|kgs|kgm|ton|tons|tonne|tonnes)\y';
