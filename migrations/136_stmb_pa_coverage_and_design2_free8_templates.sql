-- 136_stmb_pa_coverage_and_design2_free8_templates.sql
-- 1. Seed global `pa-coverage` BenefitConcept and enable for STMB (Takaful Malaysia)
--    Private Car Comprehensive Box 1 (Complimentary RM15,000 PA Coverage).
-- 2. Add 2nd `upgrade_to_box2` bundle effect (`PA Coverage`) to STMB `stmb-motor-pa-plus`
--    Plans 1-4 (RM20,000 / RM30,000 / RM40,000 / RM85,000 in description).
-- 3. Seed `half_a4_free8` page profile (794x640) and 4 new separate Design 2 templates
--    supporting 8 Free Added Coverages + right-rail checkbox layout without touching
--    any existing Design 2 templates (...0002 .. ...0005).

BEGIN;

DO $$
DECLARE
    v_stmb_id UUID;
    v_pa_cov_cid UUID;
    v_pa_asset_id UUID;
    v_accidental_death_cid UUID;
    v_motor_pa_plus_cid UUID;
    v_towing_cid UUID;
    v_prof RECORD;
    v_rev RECORD;
    v_off_key TEXT;
    v_tier RECORD;
    v_eff_desc TEXT;
    v_a4_id UUID;
    v_half8_id UUID;
    v_base_cfg JSONB;
    v_spec RECORD;
    v_cfg JSONB;
    v_hash CHAR(64);
    v_rev_exists BOOLEAN;
BEGIN
    SELECT id INTO v_stmb_id
    FROM public.insurance_companies
    WHERE slug = 'takaful-malaysia'
    LIMIT 1;

    SELECT id, default_asset_id
    INTO v_motor_pa_plus_cid, v_pa_asset_id
    FROM public.benefit_concepts
    WHERE concept_key = 'motor-pa-plus'
    LIMIT 1;

    SELECT id INTO v_towing_cid
    FROM public.benefit_concepts
    WHERE concept_key = 'towing'
    LIMIT 1;

    SELECT id INTO v_accidental_death_cid
    FROM public.benefit_concepts
    WHERE concept_key = 'accidental-death'
    LIMIT 1;

    -- 1. Upsert global `pa-coverage` concept
    INSERT INTO public.benefit_concepts (
        id, concept_key, label, value_schema, display_template,
        required_variables, optional_variables, validation_rules,
        default_asset_id, revision, status, description, match_dataset,
        sort_order, created_at, updated_at
    )
    VALUES (
        md5('concept:136:pa-coverage')::uuid,
        'pa-coverage',
        'PA Coverage',
        '{"category": "default", "coverage_format": "text"}'::jsonb,
        '{label}',
        '[]'::jsonb,
        '[]'::jsonb,
        '{}'::jsonb,
        v_pa_asset_id,
        1,
        'active',
        'Complimentary RM15,000 PA cover per person for driver & passengers (death or disablement).',
        '["pa coverage", "personal accident cover", "personal accident coverage"]'::jsonb,
        15,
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

    SELECT id INTO v_pa_cov_cid
    FROM public.benefit_concepts
    WHERE concept_key = 'pa-coverage'
    LIMIT 1;

    -- 2. Enable `pa-coverage` in company_benefit_configs for STMB across all active profiles
    IF v_stmb_id IS NOT NULL AND v_pa_cov_cid IS NOT NULL THEN
        UPDATE public.company_benefit_configs
        SET is_enabled = TRUE,
            baseline_description = 'Complimentary RM15,000 PA cover per person for driver & passengers (death or disablement).',
            updated_at = NOW()
        WHERE company_id = v_stmb_id
          AND concept_id = v_pa_cov_cid;

        FOR v_prof IN
            SELECT id FROM public.benefit_profiles WHERE is_active IS TRUE
        LOOP
            INSERT INTO public.company_benefit_configs (
                id, company_id, profile_id, concept_id, is_enabled, baseline_description, created_at, updated_at
            )
            SELECT
                md5('cbc:136:' || v_stmb_id::text || ':' || v_prof.id::text || ':' || v_pa_cov_cid::text)::uuid,
                v_stmb_id,
                v_prof.id,
                v_pa_cov_cid,
                TRUE,
                'Complimentary RM15,000 PA cover per person for driver & passengers (death or disablement).',
                NOW(),
                NOW()
            WHERE NOT EXISTS (
                SELECT 1
                FROM public.company_benefit_configs cbc
                WHERE cbc.company_id = v_stmb_id
                  AND cbc.profile_id = v_prof.id
                  AND cbc.concept_id = v_pa_cov_cid
            );
        END LOOP;

        -- 3. Seed Box 1 base/included offering on STMB Private Car Comprehensive catalogs
        FOR v_rev IN
            SELECT DISTINCT bcr.id AS catalog_revision_id
            FROM public.benefit_catalog_revisions bcr
            JOIN public.benefit_catalogs bc ON bc.id = bcr.catalog_id
            JOIN public.coverage_types ct ON ct.id = bc.coverage_type_id
            WHERE bc.company_id = v_stmb_id
              AND ct.coverage_key = 'comprehensive'
              AND LOWER(COALESCE(bc.name, '')) NOT LIKE '%motorcycle%'
              AND LOWER(COALESCE(bc.name, '')) NOT LIKE '%lorry%'
              AND LOWER(COALESCE(bc.name, '')) NOT LIKE '%commercial%'
              AND LOWER(COALESCE(bc.name, '')) NOT LIKE '%goods%'
              AND EXISTS (
                  SELECT 1
                  FROM public.catalog_offerings co_req
                  WHERE co_req.catalog_revision_id = bcr.id
                    AND (
                        (v_motor_pa_plus_cid IS NOT NULL AND co_req.concept_id = v_motor_pa_plus_cid)
                        OR (v_towing_cid IS NOT NULL AND co_req.concept_id = v_towing_cid)
                    )
              )
              AND NOT EXISTS (
                  SELECT 1
                  FROM public.catalog_offerings existing_pa
                  WHERE existing_pa.catalog_revision_id = bcr.id
                    AND existing_pa.concept_id = v_pa_cov_cid
              )
        LOOP
            v_off_key := 'stmb-pa-coverage';
            IF EXISTS (
                SELECT 1
                FROM public.catalog_offerings x
                WHERE x.catalog_revision_id = v_rev.catalog_revision_id
                  AND x.offering_key = v_off_key
            ) THEN
                v_off_key := LEFT('stmb-pa-coverage-' || md5(v_rev.catalog_revision_id::text), 160);
            END IF;

            INSERT INTO public.catalog_offerings (
                id, catalog_revision_id, offering_key, concept_id, offering_kind, role,
                label_override, description_override, display_value, optional_price,
                sort_order, status, created_at, updated_at
            )
            VALUES (
                md5('off:136:' || v_rev.catalog_revision_id::text || ':stmb-pa-coverage')::uuid,
                v_rev.catalog_revision_id,
                v_off_key,
                v_pa_cov_cid,
                'base',
                'included',
                'PA Coverage',
                'Complimentary RM15,000 PA cover per person for driver & passengers (death or disablement).',
                NULL,
                NULL,
                15,
                'active',
                NOW(),
                NOW()
            );
        END LOOP;

        -- 3b. Deactivate legacy `accidental-death` base/included offerings ONLY on STMB
        --     Private Car Comprehensive revisions that carry `pa-coverage`
        --     (keeps STMB Motorcycle & Commercial EV `accidental-death` add-ons untouched).
        IF v_accidental_death_cid IS NOT NULL THEN
            UPDATE public.catalog_offerings co
            SET status = 'inactive',
                updated_at = NOW()
            FROM public.benefit_catalog_revisions bcr
            JOIN public.benefit_catalogs bc ON bc.id = bcr.catalog_id
            JOIN public.coverage_types ct ON ct.id = bc.coverage_type_id
            WHERE co.catalog_revision_id = bcr.id
              AND bc.company_id = v_stmb_id
              AND ct.coverage_key = 'comprehensive'
              AND LOWER(COALESCE(bc.name, '')) NOT LIKE '%motorcycle%'
              AND LOWER(COALESCE(bc.name, '')) NOT LIKE '%lorry%'
              AND LOWER(COALESCE(bc.name, '')) NOT LIKE '%commercial%'
              AND LOWER(COALESCE(bc.name, '')) NOT LIKE '%goods%'
              AND co.concept_id = v_accidental_death_cid
              AND co.offering_kind = 'base'
              AND co.role = 'included'
              AND co.status = 'active'
              AND EXISTS (
                  SELECT 1
                  FROM public.catalog_offerings pa_off
                  WHERE pa_off.catalog_revision_id = bcr.id
                    AND pa_off.concept_id = v_pa_cov_cid
                    AND pa_off.status = 'active'
              );
        END IF;

        -- 4. Add 2nd upgrade_to_box2 effect (`PA Coverage`) to STMB Motor PA Plus Plans 1-4
        FOR v_tier IN
            SELECT t.id AS tier_id, t.tier_key
            FROM public.company_benefit_bundle_tiers t
            JOIN public.company_benefit_bundles b ON b.id = t.bundle_id
            WHERE b.company_id = v_stmb_id
              AND b.bundle_key = 'stmb-motor-pa-plus'
              AND t.tier_key IN ('plan_1', 'plan_2', 'plan_3', 'plan_4')
        LOOP
            v_eff_desc := CASE v_tier.tier_key
                WHEN 'plan_1' THEN 'Upgraded RM20,000 PA cover per person for driver & passengers (death or disablement).'
                WHEN 'plan_2' THEN 'Upgraded RM30,000 PA cover per person for driver & passengers (death or disablement).'
                WHEN 'plan_3' THEN 'Upgraded RM40,000 PA cover per person for driver & passengers (death or disablement).'
                WHEN 'plan_4' THEN 'Upgraded RM85,000 PA cover per person for driver & passengers (death or disablement).'
                ELSE 'Upgraded PA cover per person for driver & passengers (death or disablement).'
            END;

            INSERT INTO public.company_benefit_bundle_effects (
                id, tier_id, target_concept_id, effect_type,
                display_title, display_value, display_description,
                icon_hint, comparison_value, show_unchecked_in_box2, sort_order,
                created_at, updated_at
            )
            VALUES (
                md5('eff:136:' || v_tier.tier_id::text || ':' || v_pa_cov_cid::text)::uuid,
                v_tier.tier_id,
                v_pa_cov_cid,
                'upgrade_to_box2',
                'PA Coverage',
                '',
                v_eff_desc,
                'pa',
                '',
                FALSE,
                20,
                NOW(),
                NOW()
            )
            ON CONFLICT (id) DO UPDATE SET
                effect_type = EXCLUDED.effect_type,
                display_title = EXCLUDED.display_title,
                display_value = EXCLUDED.display_value,
                display_description = EXCLUDED.display_description,
                icon_hint = EXCLUDED.icon_hint,
                comparison_value = EXCLUDED.comparison_value,
                show_unchecked_in_box2 = FALSE,
                sort_order = EXCLUDED.sort_order,
                updated_at = NOW();

            IF v_accidental_death_cid IS NOT NULL THEN
                INSERT INTO public.company_benefit_bundle_effects (
                    id, tier_id, target_concept_id, effect_type,
                    display_title, display_value, display_description,
                    icon_hint, comparison_value, show_unchecked_in_box2, sort_order,
                    created_at, updated_at
                )
                VALUES (
                    md5('eff:136:hide-ad:' || v_tier.tier_id::text || ':' || v_accidental_death_cid::text)::uuid,
                    v_tier.tier_id,
                    v_accidental_death_cid,
                    'hide_from_box1',
                    '',
                    '',
                    '',
                    'pa',
                    '',
                    FALSE,
                    30,
                    NOW(),
                    NOW()
                )
                ON CONFLICT (id) DO UPDATE SET
                    effect_type = EXCLUDED.effect_type,
                    display_title = EXCLUDED.display_title,
                    display_value = EXCLUDED.display_value,
                    display_description = EXCLUDED.display_description,
                    icon_hint = EXCLUDED.icon_hint,
                    comparison_value = EXCLUDED.comparison_value,
                    show_unchecked_in_box2 = FALSE,
                    sort_order = EXCLUDED.sort_order,
                    updated_at = NOW();
            END IF;
        END LOOP;
    END IF;

    -- 5. Seed `half_a4_free8` page profile (794 x 640 px) and 4 new separate Design 2 templates
    INSERT INTO public.template_page_profiles (
        id, profile_key, name, width, height, unit,
        safe_margins, bleed, background_behavior, revision, status,
        created_at, updated_at
    )
    VALUES (
        md5('profile:136:half_a4_free8')::uuid,
        'half_a4_free8',
        'Half A4 (8-Free Compact TPO)',
        794,
        640,
        'px',
        '{"top":16,"right":24,"bottom":16,"left":24}'::jsonb,
        '{}'::jsonb,
        'clip',
        1,
        'active',
        NOW(),
        NOW()
    )
    ON CONFLICT (profile_key) DO UPDATE SET
        name = EXCLUDED.name,
        width = 794,
        height = 640,
        updated_at = NOW();

    SELECT id INTO v_a4_id FROM public.template_page_profiles WHERE profile_key = 'a4' LIMIT 1;
    SELECT id INTO v_half8_id FROM public.template_page_profiles WHERE profile_key = 'half_a4_free8' LIMIT 1;

    IF v_a4_id IS NULL OR v_half8_id IS NULL THEN
        RETURN;
    END IF;

    SELECT fixed_fields INTO v_base_cfg
    FROM public.output_template_configs
    WHERE id = 'b78e2024-0002-4000-8000-000000000002'::uuid
    LIMIT 1;

    IF v_base_cfg IS NULL THEN
        v_base_cfg := '{
            "version": 7,
            "layout_engine": "design2",
            "is_default": false,
            "agency_account_name": "RISKLOCKER SDN. BHD.",
            "bank_name": "Hong Leong Bank",
            "bank_account_no": "12300318500",
            "locked": false,
            "assets": {
                "risklocker_logo": "e9685e1f-ac95-410c-a2e9-eccb7ca35d5f",
                "bank_logo": "2168eaee-3e56-4903-8c4f-841f01ff2407",
                "bank_qr": "c4003185-0000-4000-8000-000000000001"
            },
            "canvas": {"width": 794, "height": 1123, "elements": []}
        }'::jsonb;
    END IF;

    FOR v_spec IN
        SELECT * FROM (VALUES
            (
                'b78e2024-0002-4000-8000-000000000006'::uuid,
                'motor_modern_design_2_free8_addon16',
                'Design 2 (8 Free / 16 Add-Ons - Bilingual)',
                'bilingual',
                false,
                8,
                16,
                'right_rail',
                v_a4_id,
                'a4',
                'A4',
                1123
            ),
            (
                'b78e2024-0002-4000-8000-000000000007'::uuid,
                'motor_modern_design_2_free8_addon16_en',
                'Design 2 (8 Free / 16 Add-Ons - English Only)',
                'en',
                false,
                8,
                16,
                'right_rail',
                v_a4_id,
                'a4',
                'A4',
                1123
            ),
            (
                'b78e2024-0002-4000-8000-000000000008'::uuid,
                'motor_modern_design_2_free8_addon20',
                'Design 2 (8 Free / 20 Add-Ons - Bilingual)',
                'bilingual',
                false,
                8,
                20,
                'right_rail',
                v_a4_id,
                'a4',
                'A4',
                1123
            ),
            (
                'b78e2024-0002-4000-8000-000000000009'::uuid,
                'motor_modern_design_2_free8_tpo',
                'Design 2 (8 Free / TPO Half-Page - Bilingual)',
                'bilingual',
                true,
                8,
                0,
                'right_rail',
                v_half8_id,
                'half_a4_free8',
                'Half A4 (8-Free Compact TPO)',
                640
            )
        ) AS t(tid, tkey, tname, lang_mode, hide_addons, max_free, max_addons, cb_layout, pid, pkey, pname, ph)
    LOOP
        v_cfg := v_base_cfg || jsonb_build_object(
            'version', 7,
            'template_name', v_spec.tname,
            'v7_master_key', v_spec.tkey,
            'template_key', v_spec.tkey,
            'layout_engine', 'design2',
            'language_mode', v_spec.lang_mode,
            'hide_addon_upgrades', v_spec.hide_addons,
            'max_free_items', v_spec.max_free,
            'max_addon_slots', v_spec.max_addons,
            'checkbox_layout', v_spec.cb_layout,
            'is_default', false,
            'page_profile', jsonb_build_object(
                'profile_key', v_spec.pkey,
                'name', v_spec.pname,
                'width', 794,
                'height', v_spec.ph,
                'unit', 'px',
                'safe_margins', jsonb_build_object('top', CASE WHEN v_spec.hide_addons THEN 16 ELSE 24 END, 'right', 24, 'bottom', CASE WHEN v_spec.hide_addons THEN 16 ELSE 24 END, 'left', 24),
                'bleed', '{}'::jsonb,
                'background_behavior', 'clip'
            )
        );
        v_cfg := jsonb_set(v_cfg, '{canvas,height}', to_jsonb(v_spec.ph), true);
        v_cfg := jsonb_set(v_cfg, '{canvas,width}', to_jsonb(794), true);
        v_hash := (md5(v_spec.tkey || ':136:a') || md5(v_cfg::text))::char(64);

        INSERT INTO public.output_template_configs (
            id, revision, name, insurance_type, fixed_fields, status, created_at, updated_at
        )
        VALUES (
            v_spec.tid, 1, v_spec.tname, 'Motor', v_cfg, 'active', NOW(), NOW()
        )
        ON CONFLICT (id) DO NOTHING;

        SELECT EXISTS (
            SELECT 1 FROM public.template_revisions
            WHERE template_id = v_spec.tid AND state = 'published'
        ) INTO v_rev_exists;

        IF NOT v_rev_exists THEN
            INSERT INTO public.template_revisions (
                id, template_id, revision_number, state, page_profile_id,
                config, config_hash, published_at, created_at, updated_at
            )
            VALUES (
                md5('rev:136:' || v_spec.tkey)::uuid,
                v_spec.tid, 1, 'published', v_spec.pid,
                v_cfg, v_hash, NOW(), NOW(), NOW()
            )
            ON CONFLICT (template_id, revision_number) DO NOTHING;
        END IF;
    END LOOP;
END $$;

COMMIT;
