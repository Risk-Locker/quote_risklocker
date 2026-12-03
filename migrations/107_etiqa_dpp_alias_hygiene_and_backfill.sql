-- 107_etiqa_dpp_alias_hygiene_and_backfill.sql
-- Idempotent enterprise migration:
-- 1. Keep Etiqa Driver Passenger Protection (Plans 1-3) strictly English-only.
-- 2. Expand Etiqa DPP bundle match_aliases & policy_rules towing triggers with bare
--    "driver passenger" / "driver & passenger" so lines like
--    "Basic Contribution (DRIVER PASSENGER)" match Etiqa DPP deterministically.
-- 3. Remove cross-insurer alias pollution:
--    - Move 'Autobuddy Bundle' from driver-passenger-protector to auto-buddy-malaysia.
--    - Remove 'Basic Personal Accident (Non-Tariff)...' from driver-passenger-protector.
--    - Remove 'etiqa 365' from private-car-365 match_dataset.
-- 4. Update MMIP policy_rules->'towing'->>'base_limit' to 'Not Included'.
-- 5. Backfill any existing Etiqa drafts mis-mapped to STMB's motor-pa-plus onto Etiqa DPP.

BEGIN;

DO $$
DECLARE
    v_etiqa_id UUID;
    v_mmip_id UUID;
    v_dpp_cid UUID;
    v_motor_pa_cid UUID;
    v_autobuddy_cid UUID;
    v_dpp_bundle_id UUID;
    v_plan1_tier_id UUID;
    v_plan2_tier_id UUID;
    v_plan3_tier_id UUID;
    v_existing_triggers JSONB;
    v_new_triggers JSONB;
    v_rec RECORD;
    v_off_id UUID;
    v_off_key VARCHAR(160);
    v_target_tier_id UUID;
    v_new_sel_key VARCHAR(160);
    v_tier_hint TEXT;
BEGIN
    SELECT id INTO v_etiqa_id
    FROM public.insurance_companies
    WHERE LOWER(COALESCE(slug, '')) = 'etiqa'
    LIMIT 1;

    SELECT id INTO v_mmip_id
    FROM public.insurance_companies
    WHERE LOWER(COALESCE(slug, '')) = 'mmip'
    LIMIT 1;

    SELECT id INTO v_dpp_cid
    FROM public.benefit_concepts
    WHERE concept_key = 'driver-passenger-protector'
    LIMIT 1;

    SELECT id INTO v_motor_pa_cid
    FROM public.benefit_concepts
    WHERE concept_key = 'motor-pa-plus'
    LIMIT 1;

    SELECT id INTO v_autobuddy_cid
    FROM public.benefit_concepts
    WHERE concept_key = 'auto-buddy-malaysia'
    LIMIT 1;

    -- 1. Ensure Etiqa DPP catalog offerings & bundle tiers remain strictly English-only
    IF v_etiqa_id IS NOT NULL AND v_dpp_cid IS NOT NULL THEN
        UPDATE public.catalog_offerings co
        SET label_override = 'Driver Passenger Protection',
            updated_at = NOW()
        FROM public.benefit_catalog_revisions bcr,
             public.benefit_catalogs bc
        WHERE co.catalog_revision_id = bcr.id
          AND bcr.catalog_id = bc.id
          AND bc.company_id = v_etiqa_id
          AND co.concept_id = v_dpp_cid
          AND COALESCE(co.label_override, '') <> 'Driver Passenger Protection';
    END IF;

    IF v_etiqa_id IS NOT NULL THEN
        SELECT id INTO v_dpp_bundle_id
        FROM public.company_benefit_bundles
        WHERE company_id = v_etiqa_id
          AND bundle_key = 'etiqa-driver-passenger-protection'
          AND is_active IS TRUE
        ORDER BY updated_at DESC
        LIMIT 1;

        IF v_dpp_bundle_id IS NOT NULL THEN
            UPDATE public.company_benefit_bundle_tiers t
            SET display_title = CASE t.tier_key
                    WHEN 'plan_1' THEN 'Driver Passenger Protection Plan 1'
                    WHEN 'plan_2' THEN 'Driver Passenger Protection Plan 2'
                    WHEN 'plan_3' THEN 'Driver Passenger Protection Plan 3'
                    ELSE t.display_title
                END,
                display_description = CASE t.tier_key
                    WHEN 'plan_1' THEN E'Death and Disability - RM 15,000 / Passenger\nMedical Expenses - RM 500 / Passenger\nFuneral Expenses - RM 1,000 / Passenger'
                    WHEN 'plan_2' THEN E'Death and Disability - RM 30,000 / Passenger\nMedical Expenses - RM 1,000 / Passenger\nFuneral Expenses - RM 1,000 / Passenger'
                    WHEN 'plan_3' THEN E'Death and Disability - RM 50,000 / Passenger\nMedical Expenses - RM 1,500 / Passenger\nFuneral Expenses - RM 1,000 / Passenger'
                    ELSE t.display_description
                END,
                updated_at = NOW()
            WHERE t.bundle_id = v_dpp_bundle_id
              AND t.tier_key IN ('plan_1', 'plan_2', 'plan_3');

            -- 2a. Expand Etiqa DPP bundle match_aliases with bare "driver passenger" / "driver & passenger"
            UPDATE public.company_benefit_bundles
            SET match_aliases = '["driver passenger protection", "driver & passenger protection", "driver and passenger protection", "driver passenger protector", "driver & passenger pa", "private car driver and passenger takaful", "private car driver & passenger takaful", "driver and passenger takaful", "driver & passenger takaful", "driver passenger takaful", "driver passenger", "driver & passenger", "dppp", "dpp", "driver plan 1", "driver plan 2", "driver plan 3"]'::jsonb,
                updated_at = NOW()
            WHERE company_id = v_etiqa_id
              AND bundle_key = 'etiqa-driver-passenger-protection';
        END IF;

        -- 2b. Ensure Etiqa policy_rules->'towing'->'unlimited_triggers' includes "driver passenger" & "driver & passenger"
        SELECT COALESCE(policy_rules->'towing'->'unlimited_triggers', '[]'::jsonb)
        INTO v_existing_triggers
        FROM public.insurance_companies
        WHERE id = v_etiqa_id;

        SELECT COALESCE(jsonb_agg(DISTINCT val), '[]'::jsonb)
        INTO v_new_triggers
        FROM (
            SELECT jsonb_array_elements_text(v_existing_triggers) AS val
            UNION ALL
            SELECT 'driver passenger'
            UNION ALL
            SELECT 'driver & passenger'
        ) AS combined;

        UPDATE public.insurance_companies
        SET policy_rules = jsonb_set(
                COALESCE(policy_rules, '{}'::jsonb),
                '{towing,unlimited_triggers}',
                v_new_triggers,
                true
            ),
            updated_at = NOW()
        WHERE id = v_etiqa_id
          AND policy_rules ? 'towing';
    END IF;

    -- 3. Remove cross-insurer alias pollution
    IF v_dpp_cid IS NOT NULL THEN
        DELETE FROM public.benefit_aliases
        WHERE benefit_id = v_dpp_cid
          AND normalized_phrase IN (
              'autobuddy bundle',
              'basic personal accident non tariff',
              'basic personal accident non tariff 6 months'
          );
    END IF;

    IF v_autobuddy_cid IS NOT NULL THEN
        INSERT INTO public.benefit_aliases (
            id, benefit_id, phrase, normalized_phrase, scope, status, created_at, updated_at
        )
        SELECT gen_random_uuid(), v_autobuddy_cid, 'Autobuddy Bundle', 'autobuddy bundle', 'global', 'active', NOW(), NOW()
        WHERE NOT EXISTS (
            SELECT 1
            FROM public.benefit_aliases ba
            WHERE ba.benefit_id = v_autobuddy_cid
              AND ba.normalized_phrase = 'autobuddy bundle'
              AND ba.scope = 'global'
        );
    END IF;

    UPDATE public.benefit_concepts
    SET match_dataset = COALESCE(
            (
                SELECT jsonb_agg(elem)
                FROM jsonb_array_elements_text(
                    CASE
                        WHEN jsonb_typeof(match_dataset::jsonb) = 'array' THEN match_dataset::jsonb
                        ELSE '[]'::jsonb
                    END
                ) AS elem
                WHERE LOWER(elem) <> 'etiqa 365'
            ),
            '[]'::jsonb
        ),
        updated_at = NOW()
    WHERE concept_key = 'private-car-365'
      AND match_dataset::text ILIKE '%etiqa 365%';

    -- 4. Standardize MMIP base towing label to 'Not Included'
    IF v_mmip_id IS NOT NULL THEN
        UPDATE public.insurance_companies
        SET policy_rules = jsonb_set(
                COALESCE(policy_rules, '{}'::jsonb),
                '{towing,base_limit}',
                '"Not Included"'::jsonb,
                true
            ),
            updated_at = NOW()
        WHERE id = v_mmip_id
          AND policy_rules ? 'towing';
    END IF;

    -- 5. Backfill existing Etiqa drafts mis-mapped to STMB motor-pa-plus onto Etiqa DPP
    IF v_etiqa_id IS NOT NULL AND v_motor_pa_cid IS NOT NULL AND v_dpp_cid IS NOT NULL THEN
        IF v_dpp_bundle_id IS NOT NULL THEN
            SELECT id INTO v_plan1_tier_id FROM public.company_benefit_bundle_tiers WHERE bundle_id = v_dpp_bundle_id AND tier_key = 'plan_1' LIMIT 1;
            SELECT id INTO v_plan2_tier_id FROM public.company_benefit_bundle_tiers WHERE bundle_id = v_dpp_bundle_id AND tier_key = 'plan_2' LIMIT 1;
            SELECT id INTO v_plan3_tier_id FROM public.company_benefit_bundle_tiers WHERE bundle_id = v_dpp_bundle_id AND tier_key = 'plan_3' LIMIT 1;
        END IF;

        FOR v_rec IN
            SELECT dbs.id, dbs.draft_id, dbs.evidence_snapshot, qd.catalog_revision_id
            FROM public.draft_benefit_selections dbs
            JOIN public.quotation_drafts qd ON qd.id = dbs.draft_id
            WHERE qd.company_id = v_etiqa_id
              AND dbs.concept_id = v_motor_pa_cid
              AND dbs.state = 'current'
        LOOP
            IF EXISTS (
                SELECT 1
                FROM public.draft_benefit_selections ex
                WHERE ex.draft_id = v_rec.draft_id
                  AND ex.concept_id = v_dpp_cid
                  AND ex.state = 'current'
            ) THEN
                UPDATE public.draft_benefit_selections
                SET state = 'superseded',
                    updated_at = NOW()
                WHERE id = v_rec.id;
            ELSE
                v_tier_hint := LOWER(
                    COALESCE(v_rec.evidence_snapshot->>'plan_tier', '') || ' ' ||
                    COALESCE(v_rec.evidence_snapshot->>'raw_text', '')
                );
                v_target_tier_id := CASE
                    WHEN v_tier_hint ~ '(plan\s*3|pelan\s*3|\bp3\b)' AND v_plan3_tier_id IS NOT NULL THEN v_plan3_tier_id
                    WHEN v_tier_hint ~ '(plan\s*2|pelan\s*2|\bp2\b)' AND v_plan2_tier_id IS NOT NULL THEN v_plan2_tier_id
                    ELSE v_plan1_tier_id
                END;

                v_off_id := NULL;
                v_off_key := NULL;
                IF v_rec.catalog_revision_id IS NOT NULL THEN
                    SELECT co.id, co.offering_key
                    INTO v_off_id, v_off_key
                    FROM public.catalog_offerings co
                    WHERE co.catalog_revision_id = v_rec.catalog_revision_id
                      AND co.concept_id = v_dpp_cid
                      AND co.status = 'active'
                    LIMIT 1;
                END IF;

                IF v_off_id IS NOT NULL AND v_off_key IS NOT NULL THEN
                    v_new_sel_key := LEFT('catalog:' || v_off_key, 160);
                    DELETE FROM public.draft_benefit_selections
                    WHERE draft_id = v_rec.draft_id
                      AND selection_key = v_new_sel_key
                      AND id <> v_rec.id
                      AND state <> 'current';

                    UPDATE public.draft_benefit_selections
                    SET concept_id = v_dpp_cid,
                        catalog_offering_id = v_off_id,
                        item_kind = 'catalog',
                        selection_key = v_new_sel_key,
                        label_override = NULL,
                        bundle_tier_id = COALESCE(v_target_tier_id, bundle_tier_id),
                        updated_at = NOW()
                    WHERE id = v_rec.id;
                ELSE
                    UPDATE public.draft_benefit_selections
                    SET concept_id = v_dpp_cid,
                        label_override = NULL,
                        bundle_tier_id = COALESCE(v_target_tier_id, bundle_tier_id),
                        updated_at = NOW()
                    WHERE id = v_rec.id;
                END IF;
            END IF;
        END LOOP;
    END IF;
END $$;

COMMIT;
