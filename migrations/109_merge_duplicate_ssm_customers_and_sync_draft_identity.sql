-- Migration 109: Merge duplicate SSM BRN / PENDING customer accounts and backfill
-- canonical Left Ledger customer & vehicle identity onto active quotation drafts.

-- 1. Safely merge duplicate customer_accounts that share the same non-placeholder
--    canonical_name and either (a) a PENDING-% placeholder ID with a verified real ID,
--    or (b) an older shorter BRN that is a strict suffix of a 12-digit+old SSM BRN
--    (e.g. 1116859T -> 2014010407091116859T).
DO $$
DECLARE
    rec RECORD;
    dup_row RECORD;
    merged_aliases JSONB;
BEGIN
    FOR rec IN
        SELECT DISTINCT ON (dup.id)
            keeper.id AS keeper_id,
            dup.id AS dup_id
        FROM customer_accounts dup
        JOIN customer_accounts keeper
          ON keeper.id <> dup.id
         AND UPPER(BTRIM(keeper.canonical_name)) = UPPER(BTRIM(dup.canonical_name))
        WHERE UPPER(BTRIM(keeper.canonical_name)) NOT IN (
            '', 'NOT PROVIDED', 'NOT STATED', 'NOT SPECIFIED',
            'DATE', 'YANG DIINSURANSKAN', 'VALUED CLIENT',
            'UNKNOWN', 'N/A', 'NA', 'NONE'
        )
          AND UPPER(COALESCE(keeper.id_number, '')) NOT LIKE 'PENDING-%'
          AND UPPER(COALESCE(keeper.id_number, '')) NOT LIKE 'AUTO-%'
          AND UPPER(COALESCE(keeper.id_number, '')) NOT LIKE 'TEMP-%'
          AND BTRIM(COALESCE(keeper.id_number, '')) <> ''
          AND (
              UPPER(COALESCE(dup.id_number, '')) LIKE 'PENDING-%'
              OR (
                  UPPER(COALESCE(dup.id_number, '')) NOT LIKE 'AUTO-%'
                  AND UPPER(COALESCE(dup.id_number, '')) NOT LIKE 'TEMP-%'
                  AND length(regexp_replace(UPPER(COALESCE(dup.id_number, '')), '[^A-Z0-9]', '', 'g')) >= 6
                  AND length(regexp_replace(UPPER(COALESCE(keeper.id_number, '')), '[^A-Z0-9]', '', 'g')) >= 12
                  AND length(regexp_replace(UPPER(COALESCE(keeper.id_number, '')), '[^A-Z0-9]', '', 'g'))
                      > length(regexp_replace(UPPER(COALESCE(dup.id_number, '')), '[^A-Z0-9]', '', 'g'))
                  AND right(
                      regexp_replace(UPPER(COALESCE(keeper.id_number, '')), '[^A-Z0-9]', '', 'g'),
                      length(regexp_replace(UPPER(COALESCE(dup.id_number, '')), '[^A-Z0-9]', '', 'g'))
                  ) = regexp_replace(UPPER(COALESCE(dup.id_number, '')), '[^A-Z0-9]', '', 'g')
              )
          )
        ORDER BY
            dup.id,
            length(regexp_replace(UPPER(COALESCE(keeper.id_number, '')), '[^A-Z0-9]', '', 'g')) DESC,
            keeper.id ASC
    LOOP
        IF NOT EXISTS (SELECT 1 FROM customer_accounts WHERE id = rec.dup_id)
           OR NOT EXISTS (SELECT 1 FROM customer_accounts WHERE id = rec.keeper_id) THEN
            CONTINUE;
        END IF;

        SELECT canonical_name, name_aliases, phone, email, address
        INTO dup_row
        FROM customer_accounts
        WHERE id = rec.dup_id;

        UPDATE insurance_tenures
        SET customer_id = rec.keeper_id
        WHERE customer_id = rec.dup_id;

        UPDATE tracked_vehicles
        SET customer_id = rec.keeper_id
        WHERE customer_id = rec.dup_id;

        UPDATE sessions
        SET customer_id = rec.keeper_id
        WHERE customer_id = rec.dup_id;

        UPDATE vehicle_ownerships
        SET customer_id = rec.keeper_id
        WHERE customer_id = rec.dup_id;

        SELECT COALESCE(
            (
                SELECT jsonb_agg(DISTINCT elem)
                FROM (
                    SELECT jsonb_array_elements_text(COALESCE(k.name_aliases, '[]'::jsonb)) AS elem
                    FROM customer_accounts k
                    WHERE k.id = rec.keeper_id
                    UNION
                    SELECT BTRIM(dup_row.canonical_name)
                    WHERE dup_row.canonical_name IS NOT NULL AND BTRIM(dup_row.canonical_name) <> ''
                    UNION
                    SELECT jsonb_array_elements_text(COALESCE(dup_row.name_aliases, '[]'::jsonb))
                ) AS combined
                WHERE BTRIM(elem) <> ''
            ),
            '[]'::jsonb
        )
        INTO merged_aliases;

        UPDATE customer_accounts
        SET name_aliases = merged_aliases,
            phone = COALESCE(NULLIF(BTRIM(phone), ''), dup_row.phone),
            email = COALESCE(NULLIF(BTRIM(email), ''), dup_row.email),
            address = COALESCE(NULLIF(BTRIM(address), ''), dup_row.address)
        WHERE id = rec.keeper_id;

        DELETE FROM customer_accounts
        WHERE id = rec.dup_id;
    END LOOP;
END $$;

-- 2. Backfill canonical Left Ledger constant customer & vehicle fields onto open
--    quotation drafts (never altering closed Close-Win tenures or mismatch-flagged drafts).
DO $$
DECLARE
    row_rec RECORD;
    next_fields JSONB;
    canon_cust_name TEXT;
    canon_ic TEXT;
    canon_plate TEXT;
    canon_brand TEXT;
    canon_model TEXT;
    canon_vtype TEXT;
    canon_yom TEXT;
    canon_cc TEXT;
    canon_eng TEXT;
    canon_chs TEXT;
    alias_key TEXT;
BEGIN
    FOR row_rec IN
        SELECT
            qd.id AS draft_id,
            COALESCE(qd.fields, '{}'::jsonb) AS cur_fields,
            t.customer_name AS tenure_cust_name,
            t.vehicle_no AS tenure_vehicle_no,
            ca.canonical_name AS acct_name,
            ca.id_number AS acct_ic,
            tv.vehicle_no AS tv_plate,
            tv.car_brand AS tv_brand,
            tv.car_model AS tv_model,
            tv.vehicle_type AS tv_type,
            tv.manufacture_year AS tv_yom,
            tv.engine_cc AS tv_cc,
            tv.engine_no AS tv_engine,
            tv.chassis_no AS tv_chassis
        FROM quotation_drafts qd
        JOIN sessions s ON s.draft_id = qd.id
        JOIN insurance_tenures t ON t.id = s.tenure_id
        LEFT JOIN tracked_vehicles tv ON tv.id = t.tracked_vehicle_id
        LEFT JOIN customer_accounts ca ON ca.id = t.customer_id
        WHERE t.deleted_at IS NULL
          AND COALESCE(t.is_discarded, FALSE) = FALSE
          AND COALESCE(t.stage, '') <> 'Close - Win'
          AND t.covernote_session_id IS NULL
          AND NOT COALESCE(qd.display_options ? 'ledger_plate_mismatch', FALSE)
    LOOP
        next_fields := row_rec.cur_fields;

        canon_cust_name := COALESCE(NULLIF(BTRIM(row_rec.acct_name), ''), NULLIF(BTRIM(row_rec.tenure_cust_name), ''));
        IF canon_cust_name IS NOT NULL
           AND UPPER(canon_cust_name) NOT IN (
               'NOT PROVIDED', 'NOT STATED', 'NOT SPECIFIED',
               'DATE', 'YANG DIINSURANSKAN', 'VALUED CLIENT', 'UNKNOWN', 'N/A', 'NA', 'NONE'
           ) THEN
            next_fields := jsonb_set(
                next_fields,
                '{customer_name}',
                jsonb_build_object('value', canon_cust_name, 'status', 'ready', 'message', ''),
                TRUE
            );
            FOREACH alias_key IN ARRAY ARRAY['insured_name', 'policyholder_name', 'client_name'] LOOP
                IF next_fields ? alias_key THEN
                    next_fields := jsonb_set(
                        next_fields,
                        ARRAY[alias_key],
                        jsonb_build_object('value', canon_cust_name, 'status', 'ready', 'message', ''),
                        TRUE
                    );
                END IF;
            END LOOP;
        END IF;

        canon_ic := NULLIF(BTRIM(COALESCE(row_rec.acct_ic, '')), '');
        IF canon_ic IS NOT NULL
           AND UPPER(canon_ic) NOT LIKE 'PENDING-%'
           AND UPPER(canon_ic) NOT LIKE 'AUTO-%'
           AND UPPER(canon_ic) NOT LIKE 'TEMP-%' THEN
            next_fields := jsonb_set(
                next_fields,
                '{ic_or_brn}',
                jsonb_build_object('value', canon_ic, 'status', 'ready', 'message', ''),
                TRUE
            );
            FOREACH alias_key IN ARRAY ARRAY['customer_ic_no', 'ic_no', 'nric_no', 'id_number'] LOOP
                IF next_fields ? alias_key THEN
                    next_fields := jsonb_set(
                        next_fields,
                        ARRAY[alias_key],
                        jsonb_build_object('value', canon_ic, 'status', 'ready', 'message', ''),
                        TRUE
                    );
                END IF;
            END LOOP;
        END IF;

        canon_plate := COALESCE(NULLIF(BTRIM(row_rec.tenure_vehicle_no), ''), NULLIF(BTRIM(row_rec.tv_plate), ''));
        IF canon_plate IS NOT NULL
           AND UPPER(canon_plate) NOT LIKE 'UNPLATED%'
           AND UPPER(canon_plate) NOT IN ('UNKNOWN', 'NEW', 'NONE', 'NA', 'N/A', 'PENDING', 'NOTSTATED') THEN
            next_fields := jsonb_set(
                next_fields,
                '{vehicle_no}',
                jsonb_build_object('value', canon_plate, 'status', 'ready', 'message', ''),
                TRUE
            );
            FOREACH alias_key IN ARRAY ARRAY['registration_no', 'veh_reg_no'] LOOP
                IF next_fields ? alias_key THEN
                    next_fields := jsonb_set(
                        next_fields,
                        ARRAY[alias_key],
                        jsonb_build_object('value', canon_plate, 'status', 'ready', 'message', ''),
                        TRUE
                    );
                END IF;
            END LOOP;
        END IF;

        canon_brand := NULLIF(BTRIM(COALESCE(row_rec.tv_brand, '')), '');
        IF canon_brand IS NOT NULL THEN
            next_fields := jsonb_set(
                next_fields,
                '{car_brand}',
                jsonb_build_object('value', canon_brand, 'status', 'ready', 'message', ''),
                TRUE
            );
            IF next_fields ? 'make' THEN
                next_fields := jsonb_set(
                    next_fields,
                    '{make}',
                    jsonb_build_object('value', canon_brand, 'status', 'ready', 'message', ''),
                    TRUE
                );
            END IF;
        END IF;

        canon_model := NULLIF(BTRIM(COALESCE(row_rec.tv_model, '')), '');
        IF canon_model IS NOT NULL THEN
            next_fields := jsonb_set(
                next_fields,
                '{car_model}',
                jsonb_build_object('value', canon_model, 'status', 'ready', 'message', ''),
                TRUE
            );
            IF next_fields ? 'vehicle_model' THEN
                next_fields := jsonb_set(
                    next_fields,
                    '{vehicle_model}',
                    jsonb_build_object('value', canon_model, 'status', 'ready', 'message', ''),
                    TRUE
                );
            END IF;
        END IF;

        canon_vtype := NULLIF(BTRIM(COALESCE(row_rec.tv_type, '')), '');
        IF canon_vtype IS NOT NULL THEN
            next_fields := jsonb_set(
                next_fields,
                '{vehicle_type}',
                jsonb_build_object('value', canon_vtype, 'status', 'ready', 'message', ''),
                TRUE
            );
        END IF;

        IF row_rec.tv_yom IS NOT NULL AND row_rec.tv_yom > 1900 THEN
            canon_yom := row_rec.tv_yom::TEXT;
            next_fields := jsonb_set(
                next_fields,
                '{vehicle_year}',
                jsonb_build_object('value', canon_yom, 'status', 'ready', 'message', ''),
                TRUE
            );
            IF next_fields ? 'manufacture_year' THEN
                next_fields := jsonb_set(
                    next_fields,
                    '{manufacture_year}',
                    jsonb_build_object('value', canon_yom, 'status', 'ready', 'message', ''),
                    TRUE
                );
            END IF;
        END IF;

        canon_cc := NULLIF(BTRIM(COALESCE(row_rec.tv_cc, '')), '');
        IF canon_cc IS NOT NULL THEN
            next_fields := jsonb_set(
                next_fields,
                '{engine_cc}',
                jsonb_build_object('value', canon_cc, 'status', 'ready', 'message', ''),
                TRUE
            );
        END IF;

        canon_eng := NULLIF(BTRIM(COALESCE(row_rec.tv_engine, '')), '');
        IF canon_eng IS NOT NULL THEN
            next_fields := jsonb_set(
                next_fields,
                '{engine_no}',
                jsonb_build_object('value', canon_eng, 'status', 'ready', 'message', ''),
                TRUE
            );
            IF next_fields ? 'engine_number' THEN
                next_fields := jsonb_set(
                    next_fields,
                    '{engine_number}',
                    jsonb_build_object('value', canon_eng, 'status', 'ready', 'message', ''),
                    TRUE
                );
            END IF;
        END IF;

        canon_chs := NULLIF(BTRIM(COALESCE(row_rec.tv_chassis, '')), '');
        IF canon_chs IS NOT NULL THEN
            next_fields := jsonb_set(
                next_fields,
                '{chassis_no}',
                jsonb_build_object('value', canon_chs, 'status', 'ready', 'message', ''),
                TRUE
            );
            IF next_fields ? 'chassis_number' THEN
                next_fields := jsonb_set(
                    next_fields,
                    '{chassis_number}',
                    jsonb_build_object('value', canon_chs, 'status', 'ready', 'message', ''),
                    TRUE
                );
            END IF;
        END IF;

        IF next_fields IS DISTINCT FROM row_rec.cur_fields THEN
            UPDATE quotation_drafts
            SET fields = next_fields
            WHERE id = row_rec.draft_id;
        END IF;
    END LOOP;
END $$;
