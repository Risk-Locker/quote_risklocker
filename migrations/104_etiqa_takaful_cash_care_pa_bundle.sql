-- 104_etiqa_takaful_cash_care_pa_bundle.sql
-- Idempotent enterprise migration:
-- 1. Create global benefit concept `takaful-cash-care-pa` + aliases, and expand `driver-passenger-protector`
--    aliases with official Etiqa naming (`Private Car Driver and Passenger Takaful`, `DPPP`).
-- 2. Enable `takaful-cash-care-pa` in Etiqa company_benefit_configs and add Box 2 optional offerings
--    across Etiqa Private Car Comprehensive catalogs (ICE & EV) where DPP is offered.
-- 3. Update Etiqa `policy_rules->'towing'` triggers (keeping Basic & Takaful Flexi PA at 200 km default,
--    and unlocking Unlimited Towing for DPP/DPPP and Takaful Cash Care PA).
-- 4. Expand `etiqa-driver-passenger-protection` match_aliases and create `etiqa-takaful-cash-care-pa`
--    5-tier Bundled Benefit (Bronze, Silver, Gold, Platinum, Diamond) promoting Unlimited Towing to Box 2.

BEGIN;

DO $$
DECLARE
    v_etiqa_id UUID;
    v_dpp_cid UUID;
    v_pa_asset_id UUID;
    v_cash_care_cid UUID;
    v_towing_cid UUID;
    v_active_prof_id UUID;
    v_bundle_id UUID;
    v_bronze_id UUID;
    v_silver_id UUID;
    v_gold_id UUID;
    v_platinum_id UUID;
    v_diamond_id UUID;
    v_rev_id UUID;
    v_off_key VARCHAR(160);
BEGIN
    SELECT id INTO v_etiqa_id
    FROM public.insurance_companies
    WHERE LOWER(COALESCE(slug, '')) = 'etiqa'
    LIMIT 1;

    SELECT id, default_asset_id INTO v_dpp_cid, v_pa_asset_id
    FROM public.benefit_concepts
    WHERE concept_key = 'driver-passenger-protector'
    LIMIT 1;

    SELECT id INTO v_towing_cid
    FROM public.benefit_concepts
    WHERE concept_key = 'towing'
    LIMIT 1;

    SELECT id INTO v_active_prof_id
    FROM public.benefit_profiles
    WHERE is_active IS TRUE
    ORDER BY created_at DESC
    LIMIT 1;

    -- 1. Upsert `takaful-cash-care-pa` concept
    INSERT INTO public.benefit_concepts (
        id, concept_key, label, value_schema, display_template,
        required_variables, optional_variables, validation_rules,
        default_asset_id, revision, status, description, match_dataset,
        sort_order, created_at, updated_at
    )
    VALUES (
        gen_random_uuid(),
        'takaful-cash-care-pa',
        'Takaful Cash Care PA',
        '{"category": "addon", "variants": ["Bronze Plan", "Silver Plan", "Gold Plan", "Platinum Plan", "Diamond Plan"], "coverage_format": "text"}'::jsonb,
        '{label}',
        '[]'::jsonb,
        '[]'::jsonb,
        '{}'::jsonb,
        v_pa_asset_id,
        1,
        'active',
        'Etiqa Takaful Cash Care Personal Accident protection (Bronze, Silver, Gold, Platinum and Diamond Plans) with 24/7 Unlimited Towing.',
        '["takaful cash care pa", "cash care pa", "takaful cash care", "cash care"]'::jsonb,
        76,
        NOW(),
        NOW()
    )
    ON CONFLICT (concept_key) DO UPDATE SET
        label = EXCLUDED.label,
        value_schema = EXCLUDED.value_schema,
        default_asset_id = COALESCE(EXCLUDED.default_asset_id, public.benefit_concepts.default_asset_id),
        description = EXCLUDED.description,
        match_dataset = EXCLUDED.match_dataset,
        status = 'active',
        updated_at = NOW();

    SELECT id INTO v_cash_care_cid
    FROM public.benefit_concepts
    WHERE concept_key = 'takaful-cash-care-pa'
    LIMIT 1;

    -- 2. Idempotent global benefit aliases for Takaful Cash Care PA & DPP/DPPP
    IF v_cash_care_cid IS NOT NULL THEN
        INSERT INTO public.benefit_aliases (
            id, benefit_id, phrase, normalized_phrase, scope, status, created_at, updated_at
        )
        SELECT gen_random_uuid(), v_cash_care_cid, v.phrase, v.norm_phrase, 'global', 'active', NOW(), NOW()
        FROM (
            VALUES
                ('Takaful Cash Care PA', 'takaful cash care pa'),
                ('Cash Care PA', 'cash care pa'),
                ('Takaful Cash Care', 'takaful cash care'),
                ('Cash Care', 'cash care')
        ) AS v(phrase, norm_phrase)
        WHERE NOT EXISTS (
            SELECT 1
            FROM public.benefit_aliases ba
            WHERE ba.benefit_id = v_cash_care_cid
              AND ba.normalized_phrase = v.norm_phrase
              AND ba.scope = 'global'
        );
    END IF;

    IF v_dpp_cid IS NOT NULL THEN
        INSERT INTO public.benefit_aliases (
            id, benefit_id, phrase, normalized_phrase, scope, status, created_at, updated_at
        )
        SELECT gen_random_uuid(), v_dpp_cid, v.phrase, v.norm_phrase, 'global', 'active', NOW(), NOW()
        FROM (
            VALUES
                ('Private Car Driver and Passenger Takaful', 'private car driver and passenger takaful'),
                ('Driver and Passenger Takaful', 'driver and passenger takaful'),
                ('DPPP', 'dppp')
        ) AS v(phrase, norm_phrase)
        WHERE NOT EXISTS (
            SELECT 1
            FROM public.benefit_aliases ba
            WHERE ba.benefit_id = v_dpp_cid
              AND ba.normalized_phrase = v.norm_phrase
              AND ba.scope = 'global'
        );
    END IF;

    IF v_etiqa_id IS NOT NULL THEN
        -- 3a. Update Etiqa policy_rules->'towing' (keep Basic & Takaful Flexi PA at 200 km)
        UPDATE public.insurance_companies
        SET policy_rules = jsonb_set(
                COALESCE(policy_rules, '{}'::jsonb),
                '{towing}',
                '{
                    "metric": "km",
                    "base_limit": "200 km",
                    "unlimited_label": "Unlimited",
                    "unlimited_triggers": [
                        "driver passenger protection",
                        "driver & passenger protection",
                        "driver and passenger protection",
                        "driver passenger protector",
                        "driver & passenger pa",
                        "private car driver and passenger takaful",
                        "private car driver & passenger takaful",
                        "driver and passenger takaful",
                        "driver & passenger takaful",
                        "driver passenger takaful",
                        "dppp",
                        "dpp",
                        "driver plan 1",
                        "driver plan 2",
                        "driver plan 3",
                        "takaful cash care pa",
                        "cash care pa",
                        "takaful cash care",
                        "cash care",
                        "oto 360",
                        "oto360",
                        "oto-360"
                    ],
                    "raw_ext_unlimited_triggers": [
                        "driver passenger",
                        "driver and passenger",
                        "dppp",
                        "dpp",
                        "driver plan",
                        "takaful cash care",
                        "cash care pa",
                        "cash care",
                        "oto 360",
                        "oto360"
                    ],
                    "respect_universal_unlimited": false
                }'::jsonb,
                true
            ),
            updated_at = NOW()
        WHERE id = v_etiqa_id;

        -- 3b. Enable `takaful-cash-care-pa` in Etiqa company_benefit_configs
        IF v_cash_care_cid IS NOT NULL THEN
            UPDATE public.company_benefit_configs
            SET is_enabled = TRUE,
                baseline_description = 'Personal accident protection (Bronze, Silver, Gold, Platinum & Diamond Plans) with 24/7 Unlimited Towing.',
                updated_at = NOW()
            WHERE company_id = v_etiqa_id
              AND concept_id = v_cash_care_cid;

            IF v_active_prof_id IS NOT NULL THEN
                INSERT INTO public.company_benefit_configs (
                    id, company_id, profile_id, concept_id, is_enabled, baseline_description, created_at, updated_at
                )
                SELECT
                    gen_random_uuid(),
                    v_etiqa_id,
                    v_active_prof_id,
                    v_cash_care_cid,
                    TRUE,
                    'Personal accident protection (Bronze, Silver, Gold, Platinum & Diamond Plans) with 24/7 Unlimited Towing.',
                    NOW(),
                    NOW()
                WHERE NOT EXISTS (
                    SELECT 1
                    FROM public.company_benefit_configs cbc
                    WHERE cbc.company_id = v_etiqa_id
                      AND cbc.profile_id = v_active_prof_id
                      AND cbc.concept_id = v_cash_care_cid
                );
            END IF;
        END IF;

        -- 3c. Add Box 2 optional offering in Etiqa Private Car Comprehensive catalogs (ICE & EV)
        IF v_cash_care_cid IS NOT NULL AND v_dpp_cid IS NOT NULL THEN
            FOR v_rev_id IN
                SELECT DISTINCT co.catalog_revision_id
                FROM public.catalog_offerings co
                JOIN public.benefit_catalog_revisions bcr ON bcr.id = co.catalog_revision_id
                JOIN public.benefit_catalogs bc ON bc.id = bcr.catalog_id
                WHERE bc.company_id = v_etiqa_id
                  AND co.concept_id = v_dpp_cid
                  AND NOT EXISTS (
                      SELECT 1
                      FROM public.catalog_offerings existing_cc
                      WHERE existing_cc.catalog_revision_id = co.catalog_revision_id
                        AND existing_cc.concept_id = v_cash_care_cid
                  )
            LOOP
                v_off_key := 'takaful-cash-care-pa';
                IF EXISTS (
                    SELECT 1
                    FROM public.catalog_offerings x
                    WHERE x.catalog_revision_id = v_rev_id
                      AND x.offering_key = v_off_key
                ) THEN
                    v_off_key := LEFT('takaful-cash-care-pa-' || gen_random_uuid()::text, 160);
                END IF;

                INSERT INTO public.catalog_offerings (
                    id, catalog_revision_id, offering_key, concept_id, offering_kind, role,
                    label_override, description_override, display_value, optional_price,
                    sort_order, status, created_at, updated_at
                )
                VALUES (
                    gen_random_uuid(),
                    v_rev_id,
                    v_off_key,
                    v_cash_care_cid,
                    'optional',
                    'addon_option',
                    'Takaful Cash Care PA',
                    'Death & Permanent Disability RM 10,000-150,000, Medical RM 500-3,000, Funeral RM 1,000 / Person + Unlimited Towing.',
                    NULL,
                    NULL,
                    17,
                    'active',
                    NOW(),
                    NOW()
                );
            END LOOP;
        END IF;

        -- 3d. Expand existing Etiqa DPP bundle match_aliases with official full name & DPPP
        UPDATE public.company_benefit_bundles
        SET match_aliases = '["driver passenger protection", "driver & passenger protection", "driver and passenger protection", "driver passenger protector", "driver & passenger pa", "private car driver and passenger takaful", "private car driver & passenger takaful", "driver and passenger takaful", "driver & passenger takaful", "driver passenger takaful", "dppp", "dpp", "driver plan 1", "driver plan 2", "driver plan 3"]'::jsonb,
            updated_at = NOW()
        WHERE company_id = v_etiqa_id
          AND bundle_key = 'etiqa-driver-passenger-protection';

        -- 3e. Upsert Etiqa Takaful Cash Care PA bundle (Bronze, Silver, Gold, Platinum, Diamond) + Unlimited Towing
        IF v_cash_care_cid IS NOT NULL AND v_towing_cid IS NOT NULL THEN
            SELECT id INTO v_bundle_id
            FROM public.company_benefit_bundles
            WHERE company_id = v_etiqa_id
              AND bundle_key = 'etiqa-takaful-cash-care-pa'
              AND (profile_id IS NOT DISTINCT FROM v_active_prof_id)
            LIMIT 1;

            IF v_bundle_id IS NULL THEN
                v_bundle_id := gen_random_uuid();
                INSERT INTO public.company_benefit_bundles (
                    id, company_id, profile_id, bundle_key, name, primary_concept_id,
                    trigger_concept_ids, match_aliases, catalog_scope,
                    force_box2, has_plan_tiers, is_active, sort_order, created_at, updated_at
                )
                VALUES (
                    v_bundle_id,
                    v_etiqa_id,
                    v_active_prof_id,
                    'etiqa-takaful-cash-care-pa',
                    'Takaful Cash Care PA',
                    v_cash_care_cid,
                    jsonb_build_array(v_cash_care_cid::text),
                    '["takaful cash care pa", "cash care pa", "takaful cash care", "cash care"]'::jsonb,
                    NULL,
                    TRUE,
                    TRUE,
                    TRUE,
                    20,
                    NOW(),
                    NOW()
                );
            ELSE
                UPDATE public.company_benefit_bundles
                SET name = 'Takaful Cash Care PA',
                    primary_concept_id = v_cash_care_cid,
                    trigger_concept_ids = jsonb_build_array(v_cash_care_cid::text),
                    match_aliases = '["takaful cash care pa", "cash care pa", "takaful cash care", "cash care"]'::jsonb,
                    catalog_scope = NULL,
                    force_box2 = TRUE,
                    has_plan_tiers = TRUE,
                    is_active = TRUE,
                    sort_order = 20,
                    updated_at = NOW()
                WHERE id = v_bundle_id;
            END IF;

            SELECT id INTO v_bronze_id FROM public.company_benefit_bundle_tiers WHERE bundle_id = v_bundle_id AND tier_key = 'bronze';
            IF v_bronze_id IS NULL THEN v_bronze_id := gen_random_uuid(); END IF;

            SELECT id INTO v_silver_id FROM public.company_benefit_bundle_tiers WHERE bundle_id = v_bundle_id AND tier_key = 'silver';
            IF v_silver_id IS NULL THEN v_silver_id := gen_random_uuid(); END IF;

            SELECT id INTO v_gold_id FROM public.company_benefit_bundle_tiers WHERE bundle_id = v_bundle_id AND tier_key = 'gold';
            IF v_gold_id IS NULL THEN v_gold_id := gen_random_uuid(); END IF;

            SELECT id INTO v_platinum_id FROM public.company_benefit_bundle_tiers WHERE bundle_id = v_bundle_id AND tier_key = 'platinum';
            IF v_platinum_id IS NULL THEN v_platinum_id := gen_random_uuid(); END IF;

            SELECT id INTO v_diamond_id FROM public.company_benefit_bundle_tiers WHERE bundle_id = v_bundle_id AND tier_key = 'diamond';
            IF v_diamond_id IS NULL THEN v_diamond_id := gen_random_uuid(); END IF;

            INSERT INTO public.company_benefit_bundle_tiers (
                id, bundle_id, tier_key, label, display_title, display_description,
                match_tokens, is_default_fallback, sort_order, created_at, updated_at
            )
            VALUES
            (
                v_bronze_id,
                v_bundle_id,
                'bronze',
                'Bronze Plan',
                'Takaful Cash Care PA (Bronze Plan)',
                E'• Death and Permanent Disability - RM 10,000 / Person\n• Medical Expenses - RM 500 / Person\n• Funeral Expenses - RM 1,000 / Person',
                '["bronze plan", "bronze", "pelan bronze", "gangsa"]'::jsonb,
                TRUE,
                10,
                NOW(),
                NOW()
            ),
            (
                v_silver_id,
                v_bundle_id,
                'silver',
                'Silver Plan',
                'Takaful Cash Care PA (Silver Plan)',
                E'• Death and Permanent Disability - RM 25,000 / Person\n• Medical Expenses - RM 500 / Person\n• Funeral Expenses - RM 1,000 / Person',
                '["silver plan", "silver", "pelan silver", "perak"]'::jsonb,
                FALSE,
                20,
                NOW(),
                NOW()
            ),
            (
                v_gold_id,
                v_bundle_id,
                'gold',
                'Gold Plan',
                'Takaful Cash Care PA (Gold Plan)',
                E'• Death and Permanent Disability - RM 50,000 / Person\n• Medical Expenses - RM 1,000 / Person\n• Funeral Expenses - RM 1,000 / Person',
                '["gold plan", "gold", "pelan gold", "emas"]'::jsonb,
                FALSE,
                30,
                NOW(),
                NOW()
            ),
            (
                v_platinum_id,
                v_bundle_id,
                'platinum',
                'Platinum Plan',
                'Takaful Cash Care PA (Platinum Plan)',
                E'• Death and Permanent Disability - RM 100,000 / Person\n• Medical Expenses - RM 2,000 / Person\n• Funeral Expenses - RM 1,000 / Person',
                '["platinum plan", "platinum", "pelan platinum", "plat"]'::jsonb,
                FALSE,
                40,
                NOW(),
                NOW()
            ),
            (
                v_diamond_id,
                v_bundle_id,
                'diamond',
                'Diamond Plan',
                'Takaful Cash Care PA (Diamond Plan)',
                E'• Death and Permanent Disability - RM 150,000 / Person\n• Medical Expenses - RM 3,000 / Person\n• Funeral Expenses - RM 1,000 / Person',
                '["diamond plan", "diamond", "pelan diamond", "berlian"]'::jsonb,
                FALSE,
                50,
                NOW(),
                NOW()
            )
            ON CONFLICT (bundle_id, tier_key) DO UPDATE SET
                label = EXCLUDED.label,
                display_title = EXCLUDED.display_title,
                display_description = EXCLUDED.display_description,
                match_tokens = EXCLUDED.match_tokens,
                is_default_fallback = EXCLUDED.is_default_fallback,
                sort_order = EXCLUDED.sort_order,
                updated_at = NOW();

            -- Replace effects for all 5 plans -> promote Unlimited Towing to Box 2 & remove Box 1 free towing
            DELETE FROM public.company_benefit_bundle_effects
            WHERE tier_id IN (v_bronze_id, v_silver_id, v_gold_id, v_platinum_id, v_diamond_id);

            INSERT INTO public.company_benefit_bundle_effects (
                id, tier_id, target_concept_id, effect_type, display_title, display_value,
                display_description, icon_hint, comparison_value, sort_order, created_at, updated_at
            )
            VALUES
            (
                gen_random_uuid(),
                v_bronze_id,
                v_towing_cid,
                'upgrade_to_box2',
                'Unlimited Towing Assistance',
                '',
                '24/7 emergency unlimited towing assistance nationwide (Takaful Cash Care PA - Bronze Plan).',
                'unlimited_towing',
                'Unlimited',
                10,
                NOW(),
                NOW()
            ),
            (
                gen_random_uuid(),
                v_silver_id,
                v_towing_cid,
                'upgrade_to_box2',
                'Unlimited Towing Assistance',
                '',
                '24/7 emergency unlimited towing assistance nationwide (Takaful Cash Care PA - Silver Plan).',
                'unlimited_towing',
                'Unlimited',
                10,
                NOW(),
                NOW()
            ),
            (
                gen_random_uuid(),
                v_gold_id,
                v_towing_cid,
                'upgrade_to_box2',
                'Unlimited Towing Assistance',
                '',
                '24/7 emergency unlimited towing assistance nationwide (Takaful Cash Care PA - Gold Plan).',
                'unlimited_towing',
                'Unlimited',
                10,
                NOW(),
                NOW()
            ),
            (
                gen_random_uuid(),
                v_platinum_id,
                v_towing_cid,
                'upgrade_to_box2',
                'Unlimited Towing Assistance',
                '',
                '24/7 emergency unlimited towing assistance nationwide (Takaful Cash Care PA - Platinum Plan).',
                'unlimited_towing',
                'Unlimited',
                10,
                NOW(),
                NOW()
            ),
            (
                gen_random_uuid(),
                v_diamond_id,
                v_towing_cid,
                'upgrade_to_box2',
                'Unlimited Towing Assistance',
                '',
                '24/7 emergency unlimited towing assistance nationwide (Takaful Cash Care PA - Diamond Plan).',
                'unlimited_towing',
                'Unlimited',
                10,
                NOW(),
                NOW()
            );
        END IF;
    END IF;
END $$;

COMMIT;
