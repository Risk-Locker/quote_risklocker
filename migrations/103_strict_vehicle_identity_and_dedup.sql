-- 103_strict_vehicle_identity_and_dedup.sql
-- Enforce strict uppercase alphanumeric vehicle fingerprints (^[A-Z0-9]+$),
-- merge pre-existing split/duplicate tracked_vehicles rows (e.g. T/WC811 + TWC811),
-- and enforce partial unique indexes on all 3 vehicle fingerprints (plate, chassis, engine).

BEGIN;

-- 1. Drop old indexes and constraints prior to data canonicalization & deduplication
DROP INDEX IF EXISTS public.uq_tracked_vehicles_real_plate;
DROP INDEX IF EXISTS public.idx_tracked_vehicles_chassis;
DROP INDEX IF EXISTS public.idx_tracked_vehicles_engine;
DROP INDEX IF EXISTS public.uq_tracked_vehicles_chassis;
DROP INDEX IF EXISTS public.uq_tracked_vehicles_engine;

ALTER TABLE public.tracked_vehicles
    DROP CONSTRAINT IF EXISTS chk_tracked_vehicles_vehicle_no_alnum,
    DROP CONSTRAINT IF EXISTS chk_tracked_vehicles_chassis_no_alnum,
    DROP CONSTRAINT IF EXISTS chk_tracked_vehicles_engine_no_alnum;

-- 2. Canonicalize vehicle_no, chassis_no, and engine_no to strict uppercase alphanumeric (^[A-Z0-9]+$)
UPDATE public.tracked_vehicles
SET
    vehicle_no = NULLIF(REGEXP_REPLACE(UPPER(TRIM(COALESCE(vehicle_no, ''))), '[^A-Z0-9]', '', 'g'), ''),
    chassis_no = NULLIF(REGEXP_REPLACE(UPPER(TRIM(COALESCE(chassis_no, ''))), '[^A-Z0-9]', '', 'g'), ''),
    engine_no  = NULLIF(REGEXP_REPLACE(UPPER(TRIM(COALESCE(engine_no, ''))), '[^A-Z0-9]', '', 'g'), ''),
    updated_at = NOW();

-- Clear placeholder/hallucinated chassis_no and engine_no strings
UPDATE public.tracked_vehicles
SET
    chassis_no = NULL,
    updated_at = NOW()
WHERE chassis_no IS NOT NULL
  AND (
      LENGTH(chassis_no) < 5
      OR chassis_no IN (
          'NA', 'NONE', 'NIL', 'UNKNOWN', 'NOTSTATED',
          'CHASSIS', 'CHASSISNO', 'CHASSISNUMBER', 'UNREGISTERED'
      )
  );

UPDATE public.tracked_vehicles
SET
    engine_no = NULL,
    updated_at = NOW()
WHERE engine_no IS NOT NULL
  AND (
      LENGTH(engine_no) < 3
      OR engine_no IN (
          'NA', 'NONE', 'NIL', 'UNKNOWN', 'NOTSTATED',
          'ENGINE', 'ENGINENO', 'ENGINENUMBER', 'UNREGISTERED'
      )
  );

-- Synchronize is_provisional flag consistently
UPDATE public.tracked_vehicles
SET
    is_provisional = CASE
        WHEN vehicle_no IS NULL
          OR vehicle_no LIKE 'UNPLATED%'
          OR vehicle_no IN ('UNKNOWN', 'NEW', 'NONE', 'NA', 'UNREGISTERED', 'NOTSTATED', 'PENDING')
        THEN TRUE
        ELSE FALSE
    END,
    updated_at = NOW();

-- 3. Deterministic PL/pgSQL deduplication across chassis_no, engine_no, and vehicle_no
DO $$
DECLARE
    v_group RECORD;
    v_surv RECORD;
    v_dup RECORD;
    v_fallback_vno TEXT;
BEGIN
    -- Helper pattern repeated cleanly across Phases A, B, C:
    -- Rank survivor rows: has chassis -> has engine -> has customer -> most recently updated -> oldest created.

    -- Phase A: Merge rows sharing the exact same valid chassis_no (length >= 8)
    FOR v_group IN
        SELECT chassis_no
        FROM public.tracked_vehicles
        WHERE chassis_no IS NOT NULL AND LENGTH(chassis_no) >= 8
        GROUP BY chassis_no
        HAVING COUNT(*) > 1
    LOOP
        SELECT * INTO v_surv
        FROM public.tracked_vehicles
        WHERE chassis_no = v_group.chassis_no
        ORDER BY
            (is_provisional = FALSE) DESC,
            (engine_no IS NOT NULL) DESC,
            (customer_id IS NOT NULL) DESC,
            updated_at DESC NULLS LAST,
            created_at ASC NULLS LAST,
            id ASC
        LIMIT 1;

        FOR v_dup IN
            SELECT *
            FROM public.tracked_vehicles
            WHERE chassis_no = v_group.chassis_no AND id <> v_surv.id
            ORDER BY updated_at DESC NULLS LAST, created_at ASC NULLS LAST
        LOOP
            UPDATE public.sessions SET tracked_vehicle_id = v_surv.id WHERE tracked_vehicle_id = v_dup.id;
            UPDATE public.insurance_tenures SET tracked_vehicle_id = v_surv.id WHERE tracked_vehicle_id = v_dup.id;
            UPDATE public.vehicle_plate_history SET tracked_vehicle_id = v_surv.id WHERE tracked_vehicle_id = v_dup.id;
            UPDATE public.vehicle_ownerships SET vehicle_id = v_surv.id WHERE vehicle_id = v_dup.id;

            DELETE FROM public.tracked_vehicles WHERE id = v_dup.id;

            UPDATE public.tracked_vehicles
            SET
                engine_no = COALESCE(engine_no, v_dup.engine_no),
                car_brand = COALESCE(car_brand, v_dup.car_brand),
                car_model = COALESCE(car_model, v_dup.car_model),
                engine_cc = COALESCE(engine_cc, v_dup.engine_cc),
                manufacture_year = COALESCE(manufacture_year, v_dup.manufacture_year),
                vehicle_type = COALESCE(vehicle_type, v_dup.vehicle_type),
                customer_id = COALESCE(customer_id, v_dup.customer_id),
                subagent_id = COALESCE(subagent_id, v_dup.subagent_id),
                subagent_mode = CASE WHEN subagent_id IS NULL AND v_dup.subagent_id IS NOT NULL THEN v_dup.subagent_mode ELSE subagent_mode END,
                vehicle_no = CASE
                    WHEN (is_provisional = TRUE OR vehicle_no IS NULL OR vehicle_no = chassis_no)
                         AND v_dup.is_provisional = FALSE
                         AND v_dup.vehicle_no IS NOT NULL
                         AND v_dup.vehicle_no ~ '^[A-Z]{1,3}[0-9]{1,4}[A-Z]?$'
                    THEN v_dup.vehicle_no
                    ELSE vehicle_no
                END,
                is_provisional = CASE
                    WHEN (is_provisional = TRUE OR vehicle_no IS NULL OR vehicle_no = chassis_no)
                         AND v_dup.is_provisional = FALSE
                         AND v_dup.vehicle_no IS NOT NULL
                         AND v_dup.vehicle_no ~ '^[A-Z]{1,3}[0-9]{1,4}[A-Z]?$'
                    THEN FALSE
                    ELSE is_provisional
                END,
                updated_at = NOW()
            WHERE id = v_surv.id
            RETURNING * INTO v_surv;
        END LOOP;
    END LOOP;

    -- Phase B: Merge or resolve rows sharing the exact same valid engine_no (length >= 5)
    FOR v_group IN
        SELECT engine_no
        FROM public.tracked_vehicles
        WHERE engine_no IS NOT NULL AND LENGTH(engine_no) >= 5
        GROUP BY engine_no
        HAVING COUNT(*) > 1
    LOOP
        SELECT * INTO v_surv
        FROM public.tracked_vehicles
        WHERE engine_no = v_group.engine_no
        ORDER BY
            (chassis_no IS NOT NULL AND LENGTH(chassis_no) >= 8) DESC,
            (is_provisional = FALSE) DESC,
            (customer_id IS NOT NULL) DESC,
            updated_at DESC NULLS LAST,
            created_at ASC NULLS LAST,
            id ASC
        LIMIT 1;

        FOR v_dup IN
            SELECT *
            FROM public.tracked_vehicles
            WHERE engine_no = v_group.engine_no AND id <> v_surv.id
            ORDER BY updated_at DESC NULLS LAST, created_at ASC NULLS LAST
        LOOP
            IF v_dup.chassis_no IS NULL
               OR LENGTH(v_dup.chassis_no) < 8
               OR v_surv.chassis_no IS NULL
               OR LENGTH(v_surv.chassis_no) < 8
               OR v_dup.chassis_no = v_surv.chassis_no
            THEN
                UPDATE public.sessions SET tracked_vehicle_id = v_surv.id WHERE tracked_vehicle_id = v_dup.id;
                UPDATE public.insurance_tenures SET tracked_vehicle_id = v_surv.id WHERE tracked_vehicle_id = v_dup.id;
                UPDATE public.vehicle_plate_history SET tracked_vehicle_id = v_surv.id WHERE tracked_vehicle_id = v_dup.id;
                UPDATE public.vehicle_ownerships SET vehicle_id = v_surv.id WHERE vehicle_id = v_dup.id;

                DELETE FROM public.tracked_vehicles WHERE id = v_dup.id;

                UPDATE public.tracked_vehicles
                SET
                    chassis_no = COALESCE(chassis_no, v_dup.chassis_no),
                    car_brand = COALESCE(car_brand, v_dup.car_brand),
                    car_model = COALESCE(car_model, v_dup.car_model),
                    engine_cc = COALESCE(engine_cc, v_dup.engine_cc),
                    manufacture_year = COALESCE(manufacture_year, v_dup.manufacture_year),
                    vehicle_type = COALESCE(vehicle_type, v_dup.vehicle_type),
                    customer_id = COALESCE(customer_id, v_dup.customer_id),
                    subagent_id = COALESCE(subagent_id, v_dup.subagent_id),
                    subagent_mode = CASE WHEN subagent_id IS NULL AND v_dup.subagent_id IS NOT NULL THEN v_dup.subagent_mode ELSE subagent_mode END,
                    vehicle_no = CASE
                        WHEN (is_provisional = TRUE OR vehicle_no IS NULL OR vehicle_no = engine_no)
                             AND v_dup.is_provisional = FALSE
                             AND v_dup.vehicle_no IS NOT NULL
                             AND v_dup.vehicle_no ~ '^[A-Z]{1,3}[0-9]{1,4}[A-Z]?$'
                        THEN v_dup.vehicle_no
                        ELSE vehicle_no
                    END,
                    is_provisional = CASE
                        WHEN (is_provisional = TRUE OR vehicle_no IS NULL OR vehicle_no = engine_no)
                             AND v_dup.is_provisional = FALSE
                             AND v_dup.vehicle_no IS NOT NULL
                             AND v_dup.vehicle_no ~ '^[A-Z]{1,3}[0-9]{1,4}[A-Z]?$'
                        THEN FALSE
                        ELSE is_provisional
                    END,
                    updated_at = NOW()
                WHERE id = v_surv.id
                RETURNING * INTO v_surv;
            ELSE
                -- Different physical chassis sharing an engine_no (engine swap): keep on survivor, clear older
                UPDATE public.tracked_vehicles
                SET engine_no = NULL, updated_at = NOW()
                WHERE id = v_dup.id;
            END IF;
        END LOOP;
    END LOOP;

    -- Phase C: Merge or resolve rows sharing the same non-provisional vehicle_no (e.g. T/WC811 + TWC811)
    FOR v_group IN
        SELECT vehicle_no
        FROM public.tracked_vehicles
        WHERE vehicle_no IS NOT NULL
          AND is_provisional = FALSE
          AND vehicle_no NOT LIKE 'UNPLATED%'
          AND vehicle_no NOT IN ('UNKNOWN', 'NEW', 'NONE', 'NA', 'UNREGISTERED', 'NOTSTATED', 'PENDING')
        GROUP BY vehicle_no
        HAVING COUNT(*) > 1
    LOOP
        SELECT * INTO v_surv
        FROM public.tracked_vehicles
        WHERE vehicle_no = v_group.vehicle_no
          AND is_provisional = FALSE
        ORDER BY
            (chassis_no IS NOT NULL AND LENGTH(chassis_no) >= 8) DESC,
            (engine_no IS NOT NULL AND LENGTH(engine_no) >= 5) DESC,
            (customer_id IS NOT NULL) DESC,
            updated_at DESC NULLS LAST,
            created_at ASC NULLS LAST,
            id ASC
        LIMIT 1;

        FOR v_dup IN
            SELECT *
            FROM public.tracked_vehicles
            WHERE vehicle_no = v_group.vehicle_no
              AND is_provisional = FALSE
              AND id <> v_surv.id
            ORDER BY updated_at DESC NULLS LAST, created_at ASC NULLS LAST
        LOOP
            IF v_dup.chassis_no IS NULL
               OR LENGTH(v_dup.chassis_no) < 8
               OR v_surv.chassis_no IS NULL
               OR LENGTH(v_surv.chassis_no) < 8
               OR v_dup.chassis_no = v_surv.chassis_no
            THEN
                UPDATE public.sessions SET tracked_vehicle_id = v_surv.id WHERE tracked_vehicle_id = v_dup.id;
                UPDATE public.insurance_tenures SET tracked_vehicle_id = v_surv.id WHERE tracked_vehicle_id = v_dup.id;
                UPDATE public.vehicle_plate_history SET tracked_vehicle_id = v_surv.id WHERE tracked_vehicle_id = v_dup.id;
                UPDATE public.vehicle_ownerships SET vehicle_id = v_surv.id WHERE vehicle_id = v_dup.id;

                DELETE FROM public.tracked_vehicles WHERE id = v_dup.id;

                UPDATE public.tracked_vehicles
                SET
                    chassis_no = COALESCE(chassis_no, v_dup.chassis_no),
                    engine_no = COALESCE(engine_no, v_dup.engine_no),
                    car_brand = COALESCE(car_brand, v_dup.car_brand),
                    car_model = COALESCE(car_model, v_dup.car_model),
                    engine_cc = COALESCE(engine_cc, v_dup.engine_cc),
                    manufacture_year = COALESCE(manufacture_year, v_dup.manufacture_year),
                    vehicle_type = COALESCE(vehicle_type, v_dup.vehicle_type),
                    customer_id = COALESCE(customer_id, v_dup.customer_id),
                    subagent_id = COALESCE(subagent_id, v_dup.subagent_id),
                    subagent_mode = CASE WHEN subagent_id IS NULL AND v_dup.subagent_id IS NOT NULL THEN v_dup.subagent_mode ELSE subagent_mode END,
                    updated_at = NOW()
                WHERE id = v_surv.id
                RETURNING * INTO v_surv;
            ELSE
                -- Genuine plate interchange between two different physical chassis: detach plate from older car
                INSERT INTO public.vehicle_plate_history (
                    id, tracked_vehicle_id, chassis_no, plate_no, effective_from, effective_to, created_at
                )
                SELECT
                    gen_random_uuid(),
                    v_dup.id,
                    v_dup.chassis_no,
                    v_dup.vehicle_no,
                    COALESCE(v_dup.created_at, NOW()),
                    NOW(),
                    NOW()
                WHERE NOT EXISTS (
                    SELECT 1
                    FROM public.vehicle_plate_history vph
                    WHERE vph.tracked_vehicle_id = v_dup.id
                      AND REGEXP_REPLACE(UPPER(TRIM(vph.plate_no)), '[^A-Z0-9]', '', 'g') = v_dup.vehicle_no
                );

                IF NOT EXISTS (
                    SELECT 1 FROM public.tracked_vehicles o
                    WHERE o.id <> v_dup.id AND o.vehicle_no = v_dup.chassis_no
                ) THEN
                    UPDATE public.tracked_vehicles
                    SET vehicle_no = v_dup.chassis_no, is_provisional = FALSE, updated_at = NOW()
                    WHERE id = v_dup.id;
                ELSE
                    v_fallback_vno := 'UNPLATED' || UPPER(SUBSTRING(REPLACE(v_dup.id::text, '-', ''), 1, 6));
                    UPDATE public.tracked_vehicles
                    SET vehicle_no = v_fallback_vno, is_provisional = TRUE, updated_at = NOW()
                    WHERE id = v_dup.id;
                END IF;
            END IF;
        END LOOP;
    END LOOP;

    -- Ensure at most one active (is_current = TRUE) ownership row per tracked vehicle
    WITH ranked_owners AS (
        SELECT
            id,
            ROW_NUMBER() OVER (
                PARTITION BY vehicle_id
                ORDER BY sequence_order DESC NULLS LAST, created_at DESC NULLS LAST, id DESC
            ) AS rn
        FROM public.vehicle_ownerships
        WHERE is_current = TRUE
    )
    UPDATE public.vehicle_ownerships vo
    SET is_current = FALSE
    FROM ranked_owners ro
    WHERE vo.id = ro.id AND ro.rn > 1;
END $$;

-- 4. Normalize related plate/chassis values in vehicle_plate_history and active open tenures
UPDATE public.vehicle_plate_history
SET
    plate_no = REGEXP_REPLACE(UPPER(TRIM(plate_no)), '[^A-Z0-9]', '', 'g'),
    chassis_no = NULLIF(REGEXP_REPLACE(UPPER(TRIM(COALESCE(chassis_no, ''))), '[^A-Z0-9]', '', 'g'), '')
WHERE plate_no ~ '[^A-Z0-9]'
   OR (chassis_no IS NOT NULL AND chassis_no ~ '[^A-Z0-9]');

UPDATE public.insurance_tenures it
SET
    vehicle_no = tv.vehicle_no,
    updated_at = NOW()
FROM public.tracked_vehicles tv
WHERE it.tracked_vehicle_id = tv.id
  AND tv.vehicle_no IS NOT NULL
  AND tv.is_provisional = FALSE
  AND it.deleted_at IS NULL
  AND it.covernote_session_id IS NULL
  AND REGEXP_REPLACE(UPPER(TRIM(COALESCE(it.vehicle_no, ''))), '[^A-Z0-9]', '', 'g') = tv.vehicle_no
  AND it.vehicle_no <> tv.vehicle_no;

-- 5. Enforce strict alphanumeric CHECK constraints and 3 partial UNIQUE indexes
ALTER TABLE public.tracked_vehicles
    ADD CONSTRAINT chk_tracked_vehicles_vehicle_no_alnum CHECK (vehicle_no IS NULL OR vehicle_no ~ '^[A-Z0-9]+$'),
    ADD CONSTRAINT chk_tracked_vehicles_chassis_no_alnum CHECK (chassis_no IS NULL OR chassis_no ~ '^[A-Z0-9]+$'),
    ADD CONSTRAINT chk_tracked_vehicles_engine_no_alnum  CHECK (engine_no IS NULL OR engine_no ~ '^[A-Z0-9]+$');

CREATE UNIQUE INDEX uq_tracked_vehicles_real_plate
    ON public.tracked_vehicles (vehicle_no)
    WHERE vehicle_no IS NOT NULL
      AND is_provisional = FALSE
      AND vehicle_no NOT LIKE 'UNPLATED%'
      AND vehicle_no NOT IN ('UNKNOWN', 'NEW', 'NONE', 'NA', 'UNREGISTERED', 'NOTSTATED', 'PENDING');

CREATE UNIQUE INDEX uq_tracked_vehicles_chassis
    ON public.tracked_vehicles (chassis_no)
    WHERE chassis_no IS NOT NULL AND LENGTH(chassis_no) >= 8;

CREATE UNIQUE INDEX uq_tracked_vehicles_engine
    ON public.tracked_vehicles (engine_no)
    WHERE engine_no IS NOT NULL AND LENGTH(engine_no) >= 5;

COMMIT;
