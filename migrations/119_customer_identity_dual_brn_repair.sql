-- Migration 119: Customer Identity & Dual-BRN Data Repair (Idempotent)
-- Safely repairs verified corporate dual-BRN records, entity classifications,
-- historical PENDING duplicate merges, and missing NRIC/DOB field corruptions
-- using strict NOT EXISTS uniqueness guards so execution is safe on both live/clone
-- databases and empty CI schemas.

-- 1. RAMACON ENGINEERING & CONSTRUCTION SDN BHD (200701029249 / 787273M)
DO $$
DECLARE
    v_cust_id uuid;
    v_prev_name text;
BEGIN
    SELECT id, canonical_name INTO v_cust_id, v_prev_name
    FROM public.customer_accounts
    WHERE id_number = '200701029249'
       OR new_brn = '200701029249'
       OR UPPER(canonical_name) IN ('RAMACON ENGINEERING CONSTRUCTION SDN BHD', 'RAMACON ENGINEERING & CONSTRUCTION SDN BHD')
    ORDER BY (CASE WHEN id_number = '200701029249' OR new_brn = '200701029249' THEN 0 ELSE 1 END), created_at ASC
    LIMIT 1;

    IF v_cust_id IS NOT NULL THEN
        UPDATE public.customer_accounts
        SET entity_type = 'corporate',
            is_fleet = true,
            id_type = 'brn_new',
            canonical_name = 'RAMACON ENGINEERING & CONSTRUCTION SDN BHD',
            name_aliases = CASE
                WHEN v_prev_name IS NOT NULL
                     AND BTRIM(v_prev_name) <> ''
                     AND UPPER(BTRIM(v_prev_name)) <> 'RAMACON ENGINEERING & CONSTRUCTION SDN BHD'
                     AND NOT (COALESCE(name_aliases, '[]'::jsonb) @> to_jsonb(ARRAY[BTRIM(v_prev_name)]))
                    THEN COALESCE(name_aliases, '[]'::jsonb) || to_jsonb(BTRIM(v_prev_name)::text)
                ELSE name_aliases
            END,
            id_number = CASE
                WHEN NOT EXISTS (
                    SELECT 1 FROM public.customer_accounts c2
                    WHERE c2.id <> v_cust_id AND c2.id_number = '200701029249'
                ) THEN '200701029249'
                ELSE id_number
            END,
            new_brn = CASE
                WHEN NOT EXISTS (
                    SELECT 1 FROM public.customer_accounts c2
                    WHERE c2.id <> v_cust_id AND c2.new_brn = '200701029249'
                ) THEN '200701029249'
                ELSE new_brn
            END,
            old_brn = CASE
                WHEN NOT EXISTS (
                    SELECT 1 FROM public.customer_accounts c2
                    WHERE c2.id <> v_cust_id AND (c2.old_brn = '787273M' OR c2.id_number = '787273M')
                ) THEN '787273M'
                ELSE old_brn
            END
        WHERE id = v_cust_id;

        UPDATE public.insurance_tenures
        SET customer_name = 'RAMACON ENGINEERING & CONSTRUCTION SDN BHD'
        WHERE customer_id = v_cust_id;
    END IF;
END $$;

-- 2. INNOVEX MEDICAL MALAYSIA SDN BHD (202401022695 / 1568544V)
DO $$
DECLARE
    v_cust_id uuid;
BEGIN
    SELECT id INTO v_cust_id
    FROM public.customer_accounts
    WHERE id_number = '202401022695'
       OR new_brn = '202401022695'
       OR UPPER(canonical_name) = 'INNOVEX MEDICAL MALAYSIA SDN BHD'
    ORDER BY (CASE WHEN id_number = '202401022695' OR new_brn = '202401022695' THEN 0 ELSE 1 END), created_at ASC
    LIMIT 1;

    IF v_cust_id IS NOT NULL THEN
        UPDATE public.customer_accounts
        SET entity_type = 'corporate',
            is_fleet = true,
            id_type = 'brn_new',
            id_number = CASE
                WHEN NOT EXISTS (
                    SELECT 1 FROM public.customer_accounts c2
                    WHERE c2.id <> v_cust_id AND c2.id_number = '202401022695'
                ) THEN '202401022695'
                ELSE id_number
            END,
            new_brn = CASE
                WHEN NOT EXISTS (
                    SELECT 1 FROM public.customer_accounts c2
                    WHERE c2.id <> v_cust_id AND c2.new_brn = '202401022695'
                ) THEN '202401022695'
                ELSE new_brn
            END,
            old_brn = CASE
                WHEN NOT EXISTS (
                    SELECT 1 FROM public.customer_accounts c2
                    WHERE c2.id <> v_cust_id AND (c2.old_brn = '1568544V' OR c2.id_number = '1568544V')
                ) THEN '1568544V'
                ELSE old_brn
            END
        WHERE id = v_cust_id;
    END IF;
END $$;

-- 3. MARKETMATE SDN BHD (202301049716 / 1543630V)
DO $$
DECLARE
    v_cust_id uuid;
BEGIN
    SELECT id INTO v_cust_id
    FROM public.customer_accounts
    WHERE id_number IN ('1543630V', '202301049716')
       OR old_brn = '1543630V'
       OR new_brn = '202301049716'
       OR UPPER(canonical_name) = 'MARKETMATE SDN BHD'
    ORDER BY (CASE WHEN id_number IN ('202301049716', '1543630V') THEN 0 ELSE 1 END), created_at ASC
    LIMIT 1;

    IF v_cust_id IS NOT NULL THEN
        UPDATE public.customer_accounts
        SET entity_type = 'corporate',
            is_fleet = true,
            old_brn = CASE
                WHEN NOT EXISTS (
                    SELECT 1 FROM public.customer_accounts c2
                    WHERE c2.id <> v_cust_id AND (c2.old_brn = '1543630V' OR c2.id_number = '1543630V')
                ) THEN '1543630V'
                ELSE old_brn
            END,
            id_type = CASE
                WHEN NOT EXISTS (
                    SELECT 1 FROM public.customer_accounts c2
                    WHERE c2.id <> v_cust_id AND c2.id_number = '202301049716'
                ) THEN 'brn_new'
                ELSE id_type
            END,
            id_number = CASE
                WHEN NOT EXISTS (
                    SELECT 1 FROM public.customer_accounts c2
                    WHERE c2.id <> v_cust_id AND c2.id_number = '202301049716'
                ) THEN '202301049716'
                ELSE id_number
            END,
            new_brn = CASE
                WHEN NOT EXISTS (
                    SELECT 1 FROM public.customer_accounts c2
                    WHERE c2.id <> v_cust_id AND c2.new_brn = '202301049716'
                ) THEN '202301049716'
                ELSE new_brn
            END
        WHERE id = v_cust_id;
    END IF;
END $$;

-- 4. CASACITI SDN. BHD. (590788U) & SUN WAH PROPERTY SDN BHD (851588X)
DO $$
DECLARE
    v_brn text;
    v_cust_id uuid;
BEGIN
    FOREACH v_brn IN ARRAY ARRAY['590788U', '851588X'] LOOP
        SELECT id INTO v_cust_id
        FROM public.customer_accounts
        WHERE id_number = v_brn OR old_brn = v_brn
        ORDER BY created_at ASC
        LIMIT 1;

        IF v_cust_id IS NOT NULL THEN
            UPDATE public.customer_accounts
            SET entity_type = 'corporate',
                is_fleet = true,
                id_type = 'brn_old',
                old_brn = CASE
                    WHEN NOT EXISTS (
                        SELECT 1 FROM public.customer_accounts c2
                        WHERE c2.id <> v_cust_id AND c2.old_brn = v_brn
                    ) THEN v_brn
                    ELSE old_brn
                END
            WHERE id = v_cust_id;
        END IF;
    END LOOP;
END $$;

-- 5. LITTLE FAIRY EVENT (201903166789)
DO $$
DECLARE
    v_cust_id uuid;
BEGIN
    SELECT id INTO v_cust_id
    FROM public.customer_accounts
    WHERE id_number = '201903166789' OR new_brn = '201903166789'
    ORDER BY created_at ASC
    LIMIT 1;

    IF v_cust_id IS NOT NULL THEN
        UPDATE public.customer_accounts
        SET entity_type = 'corporate',
            is_fleet = true,
            id_type = 'brn_new',
            new_brn = CASE
                WHEN NOT EXISTS (
                    SELECT 1 FROM public.customer_accounts c2
                    WHERE c2.id <> v_cust_id AND c2.new_brn = '201903166789'
                ) THEN '201903166789'
                ELSE new_brn
            END
        WHERE id = v_cust_id;
    END IF;
END $$;

-- 6. GINHUA PSN PRINTING (M) SDN BHD (merge PENDING-A078C570 into 173246X)
DO $$
DECLARE
    v_keeper_id uuid;
    v_dup_id uuid;
    v_keeper_subagent uuid;
    v_keeper_mode text;
    v_dup_subagent uuid;
    v_dup_mode text;
    v_dup_name text;
    v_keeper_prev_name text;
BEGIN
    SELECT id, subagent_id, subagent_mode, canonical_name
    INTO v_keeper_id, v_keeper_subagent, v_keeper_mode, v_keeper_prev_name
    FROM public.customer_accounts
    WHERE id_number = '173246X' OR old_brn = '173246X'
    ORDER BY created_at ASC
    LIMIT 1;

    SELECT id, subagent_id, subagent_mode, canonical_name
    INTO v_dup_id, v_dup_subagent, v_dup_mode, v_dup_name
    FROM public.customer_accounts
    WHERE id_number = 'PENDING-A078C570'
    ORDER BY created_at ASC
    LIMIT 1;

    IF v_keeper_id IS NOT NULL AND v_dup_id IS NOT NULL AND v_keeper_id <> v_dup_id THEN
        UPDATE public.insurance_tenures SET customer_id = v_keeper_id WHERE customer_id = v_dup_id;
        UPDATE public.tracked_vehicles SET customer_id = v_keeper_id WHERE customer_id = v_dup_id;
        UPDATE public.sessions SET customer_id = v_keeper_id WHERE customer_id = v_dup_id;
        UPDATE public.vehicle_ownerships SET customer_id = v_keeper_id WHERE customer_id = v_dup_id;
        UPDATE public.ai_verification_findings SET customer_id = v_keeper_id WHERE customer_id = v_dup_id;
        UPDATE public.ai_verification_findings SET candidate_customer_id = v_keeper_id WHERE candidate_customer_id = v_dup_id;

        IF v_keeper_subagent IS NULL AND v_dup_subagent IS NOT NULL THEN
            UPDATE public.customer_accounts
            SET subagent_id = v_dup_subagent,
                subagent_mode = COALESCE(NULLIF(v_dup_mode, ''), 'assigned')
            WHERE id = v_keeper_id;
        END IF;

        IF v_dup_name IS NOT NULL AND BTRIM(v_dup_name) <> '' THEN
            UPDATE public.customer_accounts
            SET name_aliases = CASE
                WHEN NOT (COALESCE(name_aliases, '[]'::jsonb) @> to_jsonb(ARRAY[BTRIM(v_dup_name)]))
                    THEN COALESCE(name_aliases, '[]'::jsonb) || to_jsonb(BTRIM(v_dup_name)::text)
                ELSE name_aliases
            END
            WHERE id = v_keeper_id;
        END IF;

        DELETE FROM public.customer_accounts WHERE id = v_dup_id;
    END IF;

    IF v_keeper_id IS NOT NULL THEN
        UPDATE public.customer_accounts
        SET entity_type = 'corporate',
            is_fleet = true,
            id_type = 'brn_old',
            canonical_name = 'GINHUA PSN PRINTING (M) SDN BHD',
            name_aliases = CASE
                WHEN v_keeper_prev_name IS NOT NULL
                     AND BTRIM(v_keeper_prev_name) <> ''
                     AND UPPER(BTRIM(v_keeper_prev_name)) <> 'GINHUA PSN PRINTING (M) SDN BHD'
                     AND NOT (COALESCE(name_aliases, '[]'::jsonb) @> to_jsonb(ARRAY[BTRIM(v_keeper_prev_name)]))
                    THEN COALESCE(name_aliases, '[]'::jsonb) || to_jsonb(BTRIM(v_keeper_prev_name)::text)
                ELSE name_aliases
            END,
            old_brn = CASE
                WHEN NOT EXISTS (
                    SELECT 1 FROM public.customer_accounts c2
                    WHERE c2.id <> v_keeper_id AND c2.old_brn = '173246X'
                ) THEN '173246X'
                ELSE old_brn
            END
        WHERE id = v_keeper_id;

        UPDATE public.insurance_tenures
        SET customer_name = 'GINHUA PSN PRINTING (M) SDN BHD'
        WHERE customer_id = v_keeper_id;
    END IF;
END $$;

-- 7. Restore individual NRICs from verified PDFs + clear CHUA TECK HOCK DOB issue_date
DO $$
DECLARE
    v_cust_id uuid;
BEGIN
    -- 7a. CHEONG SEK MUN: PENDING-147936E2 -> 541130015107
    SELECT id INTO v_cust_id
    FROM public.customer_accounts
    WHERE id_number = 'PENDING-147936E2'
    LIMIT 1;

    IF v_cust_id IS NOT NULL THEN
        UPDATE public.customer_accounts
        SET id_type = 'nric',
            id_number = CASE
                WHEN NOT EXISTS (
                    SELECT 1 FROM public.customer_accounts c2
                    WHERE c2.id <> v_cust_id AND c2.id_number = '541130015107'
                ) THEN '541130015107'
                ELSE id_number
            END
        WHERE id = v_cust_id;
    END IF;

    UPDATE public.quotation_drafts qd
    SET fields = (
        qd.fields || jsonb_build_object(
            'ic_or_brn',
            ((COALESCE(qd.fields->'ic_or_brn', '{}'::jsonb) - 'manual_override')
             || jsonb_build_object('value', '541130015107', 'detected_value', '541130015107'))
        )
    )
    WHERE qd.fields IS NOT NULL
      AND jsonb_typeof(qd.fields) = 'object'
      AND (
          qd.fields->'ic_or_brn'->>'value' = 'PENDING-147936E2'
          OR EXISTS (
              SELECT 1
              FROM public.sessions s
              JOIN public.uploaded_files uf ON uf.id = s.uploaded_file_id
              WHERE s.draft_id = qd.id
                AND uf.original_filename ILIKE '%JTS3448%'
                AND (
                    qd.fields->'ic_or_brn'->>'value' IS NULL
                    OR qd.fields->'ic_or_brn'->>'value' = ''
                    OR qd.fields->'ic_or_brn'->>'value' LIKE 'PENDING-%'
                )
          )
      );

    -- 7b. CHUA TECK HOCK: PENDING-32BF56D9 -> 541023106599 (account) / 541023-10-6599 (draft)
    SELECT id INTO v_cust_id
    FROM public.customer_accounts
    WHERE id_number = 'PENDING-32BF56D9'
    LIMIT 1;

    IF v_cust_id IS NOT NULL THEN
        UPDATE public.customer_accounts
        SET id_type = 'nric',
            id_number = CASE
                WHEN NOT EXISTS (
                    SELECT 1 FROM public.customer_accounts c2
                    WHERE c2.id <> v_cust_id AND c2.id_number = '541023106599'
                ) THEN '541023106599'
                ELSE id_number
            END
        WHERE id = v_cust_id;
    END IF;

    UPDATE public.quotation_drafts qd
    SET fields = (
        qd.fields || jsonb_build_object(
            'ic_or_brn',
            ((COALESCE(qd.fields->'ic_or_brn', '{}'::jsonb) - 'manual_override')
             || jsonb_build_object('value', '541023-10-6599', 'detected_value', '541023-10-6599'))
        )
    )
    WHERE qd.fields IS NOT NULL
      AND jsonb_typeof(qd.fields) = 'object'
      AND (
          qd.fields->'ic_or_brn'->>'value' = 'PENDING-32BF56D9'
          OR EXISTS (
              SELECT 1
              FROM public.sessions s
              JOIN public.uploaded_files uf ON uf.id = s.uploaded_file_id
              WHERE s.draft_id = qd.id
                AND uf.original_filename ILIKE '%PGR9641%'
                AND (
                    qd.fields->'ic_or_brn'->>'value' IS NULL
                    OR qd.fields->'ic_or_brn'->>'value' = ''
                    OR qd.fields->'ic_or_brn'->>'value' LIKE 'PENDING-%'
                )
          )
      );

    -- Clear 1954-10-23 DOB falsely extracted as issue_date on PGR9641 draft
    UPDATE public.quotation_drafts qd
    SET fields = (
        qd.fields || jsonb_build_object(
            'issue_date',
            ((COALESCE(qd.fields->'issue_date', '{}'::jsonb) - 'manual_override')
             || jsonb_build_object('value', NULL::text))
        )
    )
    FROM public.sessions s
    JOIN public.uploaded_files uf ON uf.id = s.uploaded_file_id
    WHERE s.draft_id = qd.id
      AND uf.original_filename ILIKE '%PGR9641%'
      AND qd.fields IS NOT NULL
      AND jsonb_typeof(qd.fields) = 'object'
      AND qd.fields->'issue_date'->>'value' = '1954-10-23';
END $$;

-- 8. Clean up legacy placeholder account NEW QUOTATION INTAKE (PENDING-A439D13D)
DO $$
DECLARE
    v_cust_id uuid;
BEGIN
    SELECT id INTO v_cust_id
    FROM public.customer_accounts
    WHERE id_number = 'PENDING-A439D13D'
    LIMIT 1;

    IF v_cust_id IS NOT NULL
       AND NOT EXISTS (SELECT 1 FROM public.sessions WHERE customer_id = v_cust_id) THEN
        DELETE FROM public.insurance_tenures
        WHERE customer_id = v_cust_id
          AND deleted_at IS NOT NULL
          AND vehicle_no = 'N/A'
          AND NOT EXISTS (SELECT 1 FROM public.sessions s WHERE s.tenure_id = insurance_tenures.id);

        DELETE FROM public.tracked_vehicles
        WHERE customer_id = v_cust_id
          AND vehicle_no IS NULL
          AND chassis_no IS NULL
          AND car_brand IS NULL
          AND car_model IS NULL
          AND NOT EXISTS (SELECT 1 FROM public.insurance_tenures t WHERE t.tracked_vehicle_id = tracked_vehicles.id)
          AND NOT EXISTS (SELECT 1 FROM public.sessions s WHERE s.tracked_vehicle_id = tracked_vehicles.id)
          AND NOT EXISTS (SELECT 1 FROM public.vehicle_ownerships vo WHERE vo.vehicle_id = tracked_vehicles.id);

        IF NOT EXISTS (SELECT 1 FROM public.insurance_tenures WHERE customer_id = v_cust_id)
           AND NOT EXISTS (SELECT 1 FROM public.tracked_vehicles WHERE customer_id = v_cust_id)
           AND NOT EXISTS (SELECT 1 FROM public.sessions WHERE customer_id = v_cust_id)
           AND NOT EXISTS (SELECT 1 FROM public.vehicle_ownerships WHERE customer_id = v_cust_id) THEN
            UPDATE public.ai_verification_findings SET customer_id = NULL WHERE customer_id = v_cust_id;
            UPDATE public.ai_verification_findings SET candidate_customer_id = NULL WHERE candidate_customer_id = v_cust_id;
            DELETE FROM public.customer_accounts WHERE id = v_cust_id;
        END IF;
    END IF;
END $$;

-- 9. Re-point stale ISSUED DATE (PENDING-DB9522E0) sessions to their tenure owners and drop placeholder
DO $$
DECLARE
    v_cust_id uuid;
BEGIN
    SELECT id INTO v_cust_id
    FROM public.customer_accounts
    WHERE id_number = 'PENDING-DB9522E0'
    LIMIT 1;

    IF v_cust_id IS NOT NULL THEN
        UPDATE public.sessions s
        SET customer_id = t.customer_id
        FROM public.insurance_tenures t
        WHERE s.customer_id = v_cust_id
          AND s.tenure_id = t.id
          AND t.customer_id IS NOT NULL
          AND t.customer_id <> v_cust_id;

        IF NOT EXISTS (SELECT 1 FROM public.sessions WHERE customer_id = v_cust_id)
           AND NOT EXISTS (SELECT 1 FROM public.tracked_vehicles WHERE customer_id = v_cust_id)
           AND NOT EXISTS (SELECT 1 FROM public.insurance_tenures WHERE customer_id = v_cust_id)
           AND NOT EXISTS (SELECT 1 FROM public.vehicle_ownerships WHERE customer_id = v_cust_id) THEN
            UPDATE public.ai_verification_findings SET customer_id = NULL WHERE customer_id = v_cust_id;
            UPDATE public.ai_verification_findings SET candidate_customer_id = NULL WHERE candidate_customer_id = v_cust_id;
            DELETE FROM public.customer_accounts WHERE id = v_cust_id;
        END IF;
    END IF;
END $$;

-- 10. Remove dummy SSSS (PENDING-984067D9) placeholder vehicle and account
DO $$
DECLARE
    v_cust_id uuid;
BEGIN
    SELECT id INTO v_cust_id
    FROM public.customer_accounts
    WHERE id_number = 'PENDING-984067D9'
    LIMIT 1;

    IF v_cust_id IS NOT NULL THEN
        DELETE FROM public.tracked_vehicles
        WHERE customer_id = v_cust_id
          AND vehicle_no = 'SSSSS'
          AND chassis_no IS NULL
          AND NOT EXISTS (SELECT 1 FROM public.insurance_tenures t WHERE t.tracked_vehicle_id = tracked_vehicles.id)
          AND NOT EXISTS (SELECT 1 FROM public.sessions s WHERE s.tracked_vehicle_id = tracked_vehicles.id)
          AND NOT EXISTS (SELECT 1 FROM public.vehicle_ownerships vo WHERE vo.vehicle_id = tracked_vehicles.id);

        IF NOT EXISTS (SELECT 1 FROM public.sessions WHERE customer_id = v_cust_id)
           AND NOT EXISTS (SELECT 1 FROM public.tracked_vehicles WHERE customer_id = v_cust_id)
           AND NOT EXISTS (SELECT 1 FROM public.insurance_tenures WHERE customer_id = v_cust_id)
           AND NOT EXISTS (SELECT 1 FROM public.vehicle_ownerships WHERE customer_id = v_cust_id) THEN
            UPDATE public.ai_verification_findings SET customer_id = NULL WHERE customer_id = v_cust_id;
            UPDATE public.ai_verification_findings SET candidate_customer_id = NULL WHERE candidate_customer_id = v_cust_id;
            DELETE FROM public.customer_accounts WHERE id = v_cust_id;
        END IF;
    END IF;
END $$;

-- 11. Repair TOP OCEAN MARITIME SDN BHD (201401040709 / 1116859T, clean polluted aliases) & BNQ1379 current ownership
DO $$
DECLARE
    v_top_id uuid;
    v_veh_id uuid;
BEGIN
    SELECT id INTO v_top_id
    FROM public.customer_accounts
    WHERE id_number IN ('1116859T', '201401040709')
       OR old_brn = '1116859T'
       OR new_brn = '201401040709'
    ORDER BY (CASE WHEN UPPER(canonical_name) = 'TOP OCEAN MARITIME SDN BHD' THEN 0 ELSE 1 END), created_at ASC
    LIMIT 1;

    IF v_top_id IS NOT NULL THEN
        UPDATE public.customer_accounts
        SET entity_type = 'corporate',
            is_fleet = true,
            canonical_name = 'TOP OCEAN MARITIME SDN BHD',
            name_aliases = '["TOP OCEAN MARITIME SDN BHD"]'::jsonb,
            old_brn = CASE
                WHEN NOT EXISTS (
                    SELECT 1 FROM public.customer_accounts c2
                    WHERE c2.id <> v_top_id AND (c2.old_brn = '1116859T' OR c2.id_number = '1116859T')
                ) THEN '1116859T'
                ELSE old_brn
            END,
            id_type = CASE
                WHEN NOT EXISTS (
                    SELECT 1 FROM public.customer_accounts c2
                    WHERE c2.id <> v_top_id AND c2.id_number = '201401040709'
                ) THEN 'brn_new'
                ELSE id_type
            END,
            id_number = CASE
                WHEN NOT EXISTS (
                    SELECT 1 FROM public.customer_accounts c2
                    WHERE c2.id <> v_top_id AND c2.id_number = '201401040709'
                ) THEN '201401040709'
                ELSE id_number
            END,
            new_brn = CASE
                WHEN NOT EXISTS (
                    SELECT 1 FROM public.customer_accounts c2
                    WHERE c2.id <> v_top_id AND c2.new_brn = '201401040709'
                ) THEN '201401040709'
                ELSE new_brn
            END
        WHERE id = v_top_id;

        SELECT id INTO v_veh_id
        FROM public.tracked_vehicles
        WHERE UPPER(REPLACE(vehicle_no, ' ', '')) = 'BNQ1379'
        LIMIT 1;

        IF v_veh_id IS NOT NULL AND EXISTS (
            SELECT 1 FROM public.insurance_tenures
            WHERE tracked_vehicle_id = v_veh_id
              AND customer_id = v_top_id
              AND deleted_at IS NULL
        ) THEN
            UPDATE public.tracked_vehicles
            SET customer_id = v_top_id
            WHERE id = v_veh_id
              AND customer_id IS DISTINCT FROM v_top_id;

            UPDATE public.sessions s
            SET customer_id = v_top_id
            FROM public.insurance_tenures t
            WHERE s.tenure_id = t.id
              AND t.tracked_vehicle_id = v_veh_id
              AND t.customer_id = v_top_id
              AND s.customer_id IS DISTINCT FROM v_top_id;

            UPDATE public.vehicle_ownerships
            SET is_current = false
            WHERE vehicle_id = v_veh_id
              AND customer_id IS DISTINCT FROM v_top_id
              AND is_current = true;

            IF NOT EXISTS (
                SELECT 1 FROM public.vehicle_ownerships
                WHERE vehicle_id = v_veh_id AND customer_id = v_top_id AND is_current = true
            ) THEN
                INSERT INTO public.vehicle_ownerships (
                    id, vehicle_id, customer_id, customer_name, is_current, sequence_order, created_at, updated_at
                )
                VALUES (
                    gen_random_uuid(),
                    v_veh_id,
                    v_top_id,
                    'TOP OCEAN MARITIME SDN BHD',
                    true,
                    COALESCE((SELECT MAX(sequence_order) FROM public.vehicle_ownerships WHERE vehicle_id = v_veh_id), 0) + 1,
                    NOW(),
                    NOW()
                );
            END IF;
        END IF;
    END IF;
END $$;

-- 12. Fix stale MRT GLOBAL TRADING (1514953V) session link sitting inside ZARIQ ZAKARIYA ENTERPRISE (202303016731) tenure
DO $$
DECLARE
    v_mrt_id uuid;
    v_zariq_id uuid;
BEGIN
    SELECT id INTO v_mrt_id FROM public.customer_accounts WHERE id_number = '1514953V' OR old_brn = '1514953V' LIMIT 1;
    SELECT id INTO v_zariq_id FROM public.customer_accounts WHERE id_number = '202303016731' OR new_brn = '202303016731' LIMIT 1;

    IF v_mrt_id IS NOT NULL AND v_zariq_id IS NOT NULL AND v_mrt_id <> v_zariq_id THEN
        UPDATE public.sessions s
        SET customer_id = t.customer_id
        FROM public.insurance_tenures t
        WHERE s.customer_id = v_mrt_id
          AND s.tenure_id = t.id
          AND t.customer_id = v_zariq_id;
    END IF;
END $$;

-- 13. Repair YONG SAY YOON 11-digit NRIC (94320015421 -> 940320015421 / 940320-01-5421)
DO $$
DECLARE
    v_cust_id uuid;
BEGIN
    SELECT id INTO v_cust_id
    FROM public.customer_accounts
    WHERE id_number = '94320015421'
    LIMIT 1;

    IF v_cust_id IS NOT NULL THEN
        UPDATE public.customer_accounts
        SET id_type = 'nric',
            id_number = CASE
                WHEN NOT EXISTS (
                    SELECT 1 FROM public.customer_accounts c2
                    WHERE c2.id <> v_cust_id AND c2.id_number = '940320015421'
                ) THEN '940320015421'
                ELSE id_number
            END
        WHERE id = v_cust_id;
    END IF;

    UPDATE public.quotation_drafts qd
    SET fields = (
        qd.fields || jsonb_build_object(
            'ic_or_brn',
            ((COALESCE(qd.fields->'ic_or_brn', '{}'::jsonb) - 'manual_override')
             || jsonb_build_object('value', '940320-01-5421', 'detected_value', '940320-01-5421'))
        )
    )
    WHERE qd.fields IS NOT NULL
      AND jsonb_typeof(qd.fields) = 'object'
      AND qd.fields->'ic_or_brn'->>'value' = '94320015421';
END $$;

-- 14. Demote stray duplicate/incomplete Cover Note sessions on JNW8773, JVP80, JRN47 (preserve all vehicles/files)
DO $$
BEGIN
    UPDATE public.sessions s
    SET document_type = 'unlinked_covernote',
        is_tenure_active = false
    FROM public.insurance_tenures t
    WHERE s.tenure_id = t.id
      AND UPPER(REPLACE(t.vehicle_no, ' ', '')) IN ('JNW8773', 'JVP80', 'JRN47')
      AND t.covernote_session_id IS NOT NULL
      AND s.id <> t.covernote_session_id
      AND s.document_type = 'covernote'
      AND s.status <> 'trash';

    UPDATE public.sessions s
    SET is_tenure_active = true
    FROM public.insurance_tenures t
    WHERE s.id = t.covernote_session_id
      AND UPPER(REPLACE(t.vehicle_no, ' ', '')) IN ('JNW8773', 'JVP80', 'JRN47')
      AND s.document_type = 'covernote'
      AND s.status <> 'trash'
      AND s.is_tenure_active = false;
END $$;
