-- 108_etiqa_dpp_repair_extraction_and_comparison_sync.sql
-- Idempotent forward migration:
-- 1. Repair Etiqa extraction_benefit_lines.candidate_mappings and extraction_records.benefit_lines
--    that stored STMB's `motor-pa-plus` on `DRIVER PASSENGER` lines -> remap to `driver-passenger-protector`.
-- 2. Re-activate Etiqa DPP selections falsely deactivated by comparison sync when no manual towing
--    override exists on the linked TenureComparisonEntry, and sync `towing_limit` / `draft.fields`
--    back to `Unlimited`.

BEGIN;

DO $$
DECLARE
    v_etiqa_id UUID;
    v_dpp_cid UUID;
    v_motor_pa_cid UUID;
    v_dpp_bundle_id UUID;
    v_plan1_tier_id UUID;
    v_plan2_tier_id UUID;
    v_plan3_tier_id UUID;
    v_rec RECORD;
    v_tier_hint TEXT;
    v_target_tier_id UUID;
    v_prem_cost TEXT;
    v_new_ev JSONB;
BEGIN
    SELECT id INTO v_etiqa_id
    FROM public.insurance_companies
    WHERE LOWER(COALESCE(slug, '')) = 'etiqa'
    LIMIT 1;

    SELECT id INTO v_dpp_cid
    FROM public.benefit_concepts
    WHERE concept_key = 'driver-passenger-protector'
    LIMIT 1;

    SELECT id INTO v_motor_pa_cid
    FROM public.benefit_concepts
    WHERE concept_key = 'motor-pa-plus'
    LIMIT 1;

    IF v_etiqa_id IS NULL OR v_dpp_cid IS NULL THEN
        RETURN;
    END IF;

    SELECT id INTO v_dpp_bundle_id
    FROM public.company_benefit_bundles
    WHERE company_id = v_etiqa_id
      AND bundle_key = 'etiqa-driver-passenger-protection'
      AND is_active IS TRUE
    ORDER BY updated_at DESC
    LIMIT 1;

    IF v_dpp_bundle_id IS NOT NULL THEN
        SELECT id INTO v_plan1_tier_id FROM public.company_benefit_bundle_tiers WHERE bundle_id = v_dpp_bundle_id AND tier_key = 'plan_1' LIMIT 1;
        SELECT id INTO v_plan2_tier_id FROM public.company_benefit_bundle_tiers WHERE bundle_id = v_dpp_bundle_id AND tier_key = 'plan_2' LIMIT 1;
        SELECT id INTO v_plan3_tier_id FROM public.company_benefit_bundle_tiers WHERE bundle_id = v_dpp_bundle_id AND tier_key = 'plan_3' LIMIT 1;
    END IF;

    -- 1. Repair extraction_benefit_lines.candidate_mappings for Etiqa DRIVER PASSENGER lines
    UPDATE public.extraction_benefit_lines ebl
    SET candidate_mappings = COALESCE(
            (
                SELECT jsonb_agg(
                    CASE
                        WHEN (m->>'concept_key') = 'motor-pa-plus'
                             OR (v_motor_pa_cid IS NOT NULL AND (m->>'concept_id') = v_motor_pa_cid::text)
                        THEN jsonb_set(
                            jsonb_set(m, '{concept_key}', to_jsonb('driver-passenger-protector'::text), true),
                            '{concept_id}',
                            to_jsonb(v_dpp_cid::text),
                            true
                        )
                        ELSE m
                    END
                )
                FROM jsonb_array_elements(
                    CASE
                        WHEN jsonb_typeof(ebl.candidate_mappings) = 'array' THEN ebl.candidate_mappings
                        ELSE '[]'::jsonb
                    END
                ) AS m
            ),
            '[]'::jsonb
        ),
        updated_at = NOW()
    FROM public.extraction_records er,
         public.quotation_drafts qd
    WHERE ebl.extraction_record_id = er.id
      AND qd.uploaded_file_id = er.uploaded_file_id
      AND qd.company_id = v_etiqa_id
      AND ebl.raw_label ILIKE '%driver%passenger%'
      AND ebl.candidate_mappings::text ILIKE '%motor-pa-plus%';

    -- 2. Repair extraction_records.benefit_lines JSONB for Etiqa DRIVER PASSENGER lines
    UPDATE public.extraction_records er
    SET benefit_lines = COALESCE(
            (
                SELECT jsonb_agg(
                    CASE
                        WHEN COALESCE(elem->>'raw_label', elem->>'raw_text', '') ILIKE '%driver%passenger%'
                             AND jsonb_typeof(elem->'candidate_mappings') = 'array'
                        THEN jsonb_set(
                            elem,
                            '{candidate_mappings}',
                            COALESCE(
                                (
                                    SELECT jsonb_agg(
                                        CASE
                                            WHEN (m->>'concept_key') = 'motor-pa-plus'
                                                 OR (v_motor_pa_cid IS NOT NULL AND (m->>'concept_id') = v_motor_pa_cid::text)
                                            THEN jsonb_set(
                                                jsonb_set(m, '{concept_key}', to_jsonb('driver-passenger-protector'::text), true),
                                                '{concept_id}',
                                                to_jsonb(v_dpp_cid::text),
                                                true
                                            )
                                            ELSE m
                                        END
                                    )
                                    FROM jsonb_array_elements(elem->'candidate_mappings') AS m
                                ),
                                '[]'::jsonb
                            ),
                            true
                        )
                        ELSE elem
                    END
                )
                FROM jsonb_array_elements(
                    CASE
                        WHEN jsonb_typeof(er.benefit_lines) = 'array' THEN er.benefit_lines
                        ELSE '[]'::jsonb
                    END
                ) AS elem
            ),
            '[]'::jsonb
        ),
        updated_at = NOW()
    FROM public.quotation_drafts qd
    WHERE qd.uploaded_file_id = er.uploaded_file_id
      AND qd.company_id = v_etiqa_id
      AND er.benefit_lines::text ILIKE '%motor-pa-plus%'
      AND er.benefit_lines::text ILIKE '%driver%passenger%';

    -- 3. Re-activate Etiqa DPP selections falsely deactivated by comparison sync
    FOR v_rec IN
        SELECT dbs.id AS sel_id,
               dbs.draft_id,
               dbs.evidence_snapshot
        FROM public.draft_benefit_selections dbs
        JOIN public.quotation_drafts qd ON qd.id = dbs.draft_id
        WHERE qd.company_id = v_etiqa_id
          AND dbs.concept_id = v_dpp_cid
          AND dbs.state = 'available_addon'
          AND COALESCE(dbs.evidence_snapshot->>'deactivated_by_comparison_sync', '') = 'true'
          AND COALESCE(dbs.evidence_snapshot->>'raw_text', '') ILIKE '%driver%passenger%'
          AND NOT EXISTS (
              SELECT 1
              FROM public.draft_benefit_selections cur
              WHERE cur.draft_id = dbs.draft_id
                AND cur.concept_id = v_dpp_cid
                AND cur.state = 'current'
          )
          AND NOT EXISTS (
              SELECT 1
              FROM public.sessions s
              JOIN public.tenure_comparison_entries tce ON tce.session_id = s.id
              WHERE s.draft_id = dbs.draft_id
                AND COALESCE(tce.manual_overrides, '[]'::jsonb) ? 'towing_limit'
          )
    LOOP
        v_tier_hint := LOWER(
            COALESCE(v_rec.evidence_snapshot->>'plan_tier', '') || ' ' ||
            COALESCE(v_rec.evidence_snapshot->>'raw_text', '')
        );
        v_target_tier_id := CASE
            WHEN v_tier_hint ~ '(plan\s*3|pelan\s*3|\bp3\b)' AND v_plan3_tier_id IS NOT NULL THEN v_plan3_tier_id
            WHEN v_tier_hint ~ '(plan\s*2|pelan\s*2|\bp2\b)' AND v_plan2_tier_id IS NOT NULL THEN v_plan2_tier_id
            ELSE v_plan1_tier_id
        END;

        v_prem_cost := COALESCE(NULLIF(BTRIM(v_rec.evidence_snapshot->>'premium_cost'), ''), '0.00');
        v_new_ev := (COALESCE(v_rec.evidence_snapshot, '{}'::jsonb) - 'deactivated_by_comparison_sync')
            || jsonb_build_object('applied_to_premium', v_prem_cost);

        UPDATE public.draft_benefit_selections
        SET state = 'current',
            superseded_by_id = NULL,
            bundle_tier_id = COALESCE(v_target_tier_id, bundle_tier_id),
            evidence_snapshot = v_new_ev,
            updated_at = NOW()
        WHERE id = v_rec.sel_id;
    END LOOP;

    -- 4. Sync stale '200 km' towing on Etiqa comparison entries & draft fields where DPP is current
    UPDATE public.tenure_comparison_entries tce
    SET towing_limit = 'Unlimited',
        towing_km = 'Unlimited',
        updated_at = NOW()
    FROM public.sessions s,
         public.quotation_drafts qd
    WHERE tce.session_id = s.id
      AND s.draft_id = qd.id
      AND qd.company_id = v_etiqa_id
      AND COALESCE(tce.towing_limit, '') IN ('', '200 km')
      AND NOT (COALESCE(tce.manual_overrides, '[]'::jsonb) ? 'towing_limit')
      AND EXISTS (
          SELECT 1
          FROM public.draft_benefit_selections dbs
          WHERE dbs.draft_id = qd.id
            AND dbs.concept_id = v_dpp_cid
            AND dbs.state = 'current'
      );

    UPDATE public.quotation_drafts qd
    SET fields = jsonb_set(
            jsonb_set(
                COALESCE(qd.fields, '{}'::jsonb),
                '{towing}',
                '{"value": "Unlimited", "status": "ready"}'::jsonb,
                true
            ),
            '{towing_limit}',
            '{"value": "Unlimited", "status": "ready"}'::jsonb,
            true
        ),
        updated_at = NOW()
    WHERE qd.company_id = v_etiqa_id
      AND EXISTS (
          SELECT 1
          FROM public.draft_benefit_selections dbs
          WHERE dbs.draft_id = qd.id
            AND dbs.concept_id = v_dpp_cid
            AND dbs.state = 'current'
      )
      AND COALESCE(qd.fields->'towing'->>'status', '') <> 'manual_override'
      AND COALESCE(qd.fields->'towing_limit'->>'status', '') <> 'manual_override'
      AND (
          COALESCE(qd.fields->'towing'->>'value', '') IN ('', '200 km')
          OR COALESCE(qd.fields->'towing_limit'->>'value', '') IN ('', '200 km')
      );
END $$;

COMMIT;
