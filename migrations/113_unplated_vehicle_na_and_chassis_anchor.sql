-- 113_unplated_vehicle_na_and_chassis_anchor.sql
-- Decouple unplated/unregistered vehicle identity from chassis_no/engine_no:
-- 1) tracked_vehicles stores NULL (with is_provisional = TRUE) when a car has no plate yet,
--    anchoring identity by tracked_vehicles.id + chassis_no while obeying chk_tracked_vehicles_vehicle_no_alnum.
-- 2) insurance_tenures displays/stores 'N/A' for unplated cars.
-- 3) quotation_drafts.fields->'vehicle_no' previously auto-filled with chassis_no/engine_no/UNPLATED
--    are normalized to 'N/A' (linked via sessions.draft_id -> sessions.tracked_vehicle_id / tenure.tracked_vehicle_id).

BEGIN;

-- Promote 17-char VIN mistakenly placed in vehicle_no when chassis_no is blank and not already taken.
UPDATE public.tracked_vehicles AS tv
SET
    chassis_no = tv.vehicle_no,
    updated_at = NOW()
WHERE (tv.chassis_no IS NULL OR tv.chassis_no = '')
  AND tv.vehicle_no ~ '^[A-HJ-NPR-Z0-9]{17}$'
  AND NOT EXISTS (
      SELECT 1
      FROM public.tracked_vehicles AS other
      WHERE other.id <> tv.id
        AND other.chassis_no = tv.vehicle_no
  );

-- Clear synthetic/chassis/engine/placeholder tokens out of tracked_vehicles.vehicle_no.
UPDATE public.tracked_vehicles AS tv
SET
    vehicle_no = NULL,
    is_provisional = TRUE,
    updated_at = NOW()
WHERE tv.vehicle_no IS NOT NULL
  AND (
      (tv.chassis_no IS NOT NULL AND tv.chassis_no <> '' AND tv.vehicle_no = tv.chassis_no)
      OR (tv.engine_no IS NOT NULL AND tv.engine_no <> '' AND tv.vehicle_no = tv.engine_no)
      OR tv.vehicle_no LIKE 'UNPLATED%'
      OR tv.vehicle_no IN ('UNKNOWN', 'NEW', 'NONE', 'NA', 'UNREGISTERED', 'NOTSTATED', 'PENDING', 'TBD', 'MISSING')
      OR tv.vehicle_no ~ '^[A-HJ-NPR-Z0-9]{17}$'
  );

-- Normalize unplated tenures linked to provisional tracked_vehicles or holding placeholder/chassis strings.
UPDATE public.insurance_tenures AS t
SET
    vehicle_no = 'N/A',
    updated_at = NOW()
FROM public.tracked_vehicles AS tv
WHERE t.tracked_vehicle_id = tv.id
  AND (
      tv.vehicle_no IS NULL
      OR (tv.chassis_no IS NOT NULL AND tv.chassis_no <> '' AND UPPER(TRIM(t.vehicle_no)) = tv.chassis_no)
      OR (tv.engine_no IS NOT NULL AND tv.engine_no <> '' AND UPPER(TRIM(t.vehicle_no)) = tv.engine_no)
      OR UPPER(TRIM(t.vehicle_no)) LIKE 'UNPLATED%'
      OR UPPER(TRIM(t.vehicle_no)) IN ('', 'UNKNOWN', 'NEW', 'NONE', 'NA', 'N/A', 'UNREGISTERED', 'NOTSTATED', 'PENDING', 'TBD', 'MISSING')
  )
  AND t.vehicle_no IS DISTINCT FROM 'N/A';

-- Normalize any standalone/unlinked tenures still carrying placeholder strings.
UPDATE public.insurance_tenures AS t
SET
    vehicle_no = 'N/A',
    updated_at = NOW()
WHERE t.tracked_vehicle_id IS NULL
  AND (
      UPPER(TRIM(t.vehicle_no)) LIKE 'UNPLATED%'
      OR UPPER(TRIM(t.vehicle_no)) IN ('', 'UNKNOWN', 'NEW', 'NONE', 'NA', 'UNREGISTERED', 'NOTSTATED', 'PENDING', 'TBD', 'MISSING')
      OR UPPER(TRIM(t.vehicle_no)) ~ '^[A-HJ-NPR-Z0-9]{17}$'
  )
  AND t.vehicle_no IS DISTINCT FROM 'N/A';

-- Normalize quotation drafts whose vehicle_no currently holds the vehicle's chassis/engine/placeholder.
UPDATE public.quotation_drafts AS qd
SET
    fields = CASE
        WHEN jsonb_typeof(qd.fields -> 'vehicle_no') = 'object' THEN
            jsonb_set(qd.fields, '{vehicle_no,value}', '"N/A"'::jsonb, TRUE)
        ELSE
            jsonb_set(qd.fields, '{vehicle_no}', '"N/A"'::jsonb, TRUE)
    END,
    updated_at = NOW()
FROM public.sessions AS s
LEFT JOIN public.insurance_tenures AS t ON t.id = s.tenure_id
JOIN public.tracked_vehicles AS tv ON tv.id = COALESCE(s.tracked_vehicle_id, t.tracked_vehicle_id)
WHERE s.draft_id = qd.id
  AND qd.deleted_at IS NULL
  AND tv.vehicle_no IS NULL
  AND qd.fields ? 'vehicle_no'
  AND (
      (
          jsonb_typeof(qd.fields -> 'vehicle_no') = 'object'
          AND COALESCE(UPPER(REGEXP_REPLACE(qd.fields -> 'vehicle_no' ->> 'value', '[^A-Za-z0-9]', '', 'g')), '') <> ''
          AND (
              (tv.chassis_no IS NOT NULL AND tv.chassis_no <> '' AND UPPER(REGEXP_REPLACE(qd.fields -> 'vehicle_no' ->> 'value', '[^A-Za-z0-9]', '', 'g')) = tv.chassis_no)
              OR (tv.engine_no IS NOT NULL AND tv.engine_no <> '' AND UPPER(REGEXP_REPLACE(qd.fields -> 'vehicle_no' ->> 'value', '[^A-Za-z0-9]', '', 'g')) = tv.engine_no)
              OR UPPER(TRIM(qd.fields -> 'vehicle_no' ->> 'value')) LIKE 'UNPLATED%'
              OR UPPER(TRIM(qd.fields -> 'vehicle_no' ->> 'value')) IN ('UNKNOWN', 'NEW', 'NONE', 'NA', 'UNREGISTERED', 'NOTSTATED', 'PENDING', 'TBD', 'MISSING')
          )
      )
      OR (
          jsonb_typeof(qd.fields -> 'vehicle_no') = 'string'
          AND COALESCE(UPPER(REGEXP_REPLACE(qd.fields ->> 'vehicle_no', '[^A-Za-z0-9]', '', 'g')), '') <> ''
          AND (
              (tv.chassis_no IS NOT NULL AND tv.chassis_no <> '' AND UPPER(REGEXP_REPLACE(qd.fields ->> 'vehicle_no', '[^A-Za-z0-9]', '', 'g')) = tv.chassis_no)
              OR (tv.engine_no IS NOT NULL AND tv.engine_no <> '' AND UPPER(REGEXP_REPLACE(qd.fields ->> 'vehicle_no', '[^A-Za-z0-9]', '', 'g')) = tv.engine_no)
              OR UPPER(TRIM(qd.fields ->> 'vehicle_no')) LIKE 'UNPLATED%'
              OR UPPER(TRIM(qd.fields ->> 'vehicle_no')) IN ('UNKNOWN', 'NEW', 'NONE', 'NA', 'UNREGISTERED', 'NOTSTATED', 'PENDING', 'TBD', 'MISSING')
          )
      )
  );

-- Speed up unplated ledger filtering.
CREATE INDEX IF NOT EXISTS ix_tracked_vehicles_unplated_active
    ON public.tracked_vehicles (id)
    WHERE vehicle_no IS NULL;

COMMIT;
