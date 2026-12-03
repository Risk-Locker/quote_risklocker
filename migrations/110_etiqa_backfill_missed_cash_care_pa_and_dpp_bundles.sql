-- Migration 110: Deterministic backfill for missed Etiqa bundled PA riders
-- (Takaful Cash Care PA & Driver Passenger Protection) from ExtractionRecord.raw_text,
-- activating Box 2 Unlimited Towing Assistance and syncing comparison towing_limit = 'Unlimited'.

DO $$
DECLARE
    v_etiqa_id UUID;
    b_rec RECORD;
    d_rec RECORD;
    off_rec RECORD;
    m_arr TEXT[];
    v_rider_label TEXT;
    v_price_raw TEXT;
    v_price_num NUMERIC;
    v_price_json JSONB;
    v_line_id UUID;
    v_str_line_id TEXT;
    v_line_json JSONB;
    v_sel_id UUID;
    v_sel_key TEXT;
    v_item_kind TEXT;
    v_sort_order INTEGER;
    v_ev_snap JSONB;
    v_next_fields JSONB;
BEGIN
    SELECT id INTO v_etiqa_id
    FROM insurance_companies
    WHERE LOWER(slug) = 'etiqa'
    LIMIT 1;

    IF v_etiqa_id IS NULL THEN
        RETURN;
    END IF;

    FOR b_rec IN
        SELECT
            cbb.id AS bundle_id,
            cbb.bundle_key,
            cbb.name AS bundle_name,
            cbb.primary_concept_id AS concept_id,
            bc.concept_key,
            (
                SELECT t.id
                FROM company_benefit_bundle_tiers t
                WHERE t.bundle_id = cbb.id
                ORDER BY t.is_default_fallback DESC, t.sort_order ASC
                LIMIT 1
            ) AS default_tier_id,
            (
                SELECT t.label
                FROM company_benefit_bundle_tiers t
                WHERE t.bundle_id = cbb.id
                ORDER BY t.is_default_fallback DESC, t.sort_order ASC
                LIMIT 1
            ) AS default_tier_label
        FROM company_benefit_bundles cbb
        JOIN benefit_concepts bc ON bc.id = cbb.primary_concept_id
        WHERE cbb.company_id = v_etiqa_id
          AND cbb.is_active = TRUE
          AND cbb.bundle_key IN ('etiqa-takaful-cash-care-pa', 'etiqa-driver-passenger-protection')
    LOOP
        FOR d_rec IN
            SELECT
                d.id AS draft_id,
                d.owner_id,
                d.catalog_revision_id,
                d.fields,
                s.tenure_id,
                er.id AS er_id,
                er.raw_text
            FROM quotation_drafts d
            JOIN sessions s ON s.draft_id = d.id
            JOIN extraction_records er ON er.uploaded_file_id = d.uploaded_file_id
            WHERE d.company_id = v_etiqa_id
              AND (
                  (b_rec.bundle_key = 'etiqa-takaful-cash-care-pa'
                   AND er.raw_text ~* 'Basic\s+Contribution\s*\([^)]*(?:TAKAFUL\s+CASH\s+CARE|CASH\s+CARE\s+PA)[^)]*\)')
                  OR
                  (b_rec.bundle_key = 'etiqa-driver-passenger-protection'
                   AND er.raw_text ~* 'Basic\s+Contribution\s*\([^)]*DRIVER\s*PASSENGER[^)]*\)')
              )
              AND NOT EXISTS (
                  SELECT 1
                  FROM draft_benefit_selections cur
                  WHERE cur.draft_id = d.id
                    AND cur.concept_id = b_rec.concept_id
                    AND cur.state = 'current'
              )
              AND NOT EXISTS (
                  SELECT 1
                  FROM draft_benefit_selections man
                  WHERE man.draft_id = d.id
                    AND man.concept_id = b_rec.concept_id
                    AND (
                        man.state = 'removed'
                        OR COALESCE(man.evidence_snapshot->>'manually_edited', 'false') = 'true'
                    )
              )
        LOOP
            IF b_rec.bundle_key = 'etiqa-takaful-cash-care-pa' THEN
                m_arr := regexp_match(
                    d_rec.raw_text,
                    '(Basic\s+Contribution\s*\([^)]*(?:TAKAFUL\s+CASH\s+CARE|CASH\s+CARE\s+PA)[^)]*\))(?:\s*(?:RM|MYR))?\s*(\d{1,3}(?:,\d{3})*\.\d{2})?',
                    'in'
                );
            ELSE
                m_arr := regexp_match(
                    d_rec.raw_text,
                    '(Basic\s+Contribution\s*\([^)]*DRIVER\s*PASSENGER[^)]*\))(?:\s*(?:RM|MYR))?\s*(\d{1,3}(?:,\d{3})*\.\d{2})?',
                    'in'
                );
            END IF;

            IF m_arr IS NULL THEN
                CONTINUE;
            END IF;

            v_rider_label := regexp_replace(BTRIM(m_arr[1]), '\s+', ' ', 'g');
            v_price_raw := NULLIF(REPLACE(BTRIM(COALESCE(m_arr[2], '')), ',', ''), '');
            v_price_num := NULL;
            v_price_json := NULL;
            IF v_price_raw IS NOT NULL THEN
                v_price_num := v_price_raw::NUMERIC;
                IF v_price_num > 0 AND v_price_num <= 1500 THEN
                    v_price_json := jsonb_build_object(
                        'type', 'money',
                        'value', to_char(v_price_num, 'FM999990.00'),
                        'amount', v_price_num,
                        'currency', 'MYR'
                    );
                ELSE
                    v_price_num := NULL;
                    v_price_raw := NULL;
                END IF;
            END IF;

            -- Ensure an ExtractionBenefitLine + DraftSourceLineDecision exists for this bundle concept
            SELECT ebl.id INTO v_line_id
            FROM extraction_benefit_lines ebl
            WHERE ebl.extraction_record_id = d_rec.er_id
              AND (
                  ebl.candidate_mappings::text ILIKE '%' || b_rec.concept_key || '%'
                  OR ebl.candidate_mappings::text ILIKE '%' || b_rec.concept_id::text || '%'
              )
            LIMIT 1;

            IF v_line_id IS NULL THEN
                v_line_id := gen_random_uuid();
                v_str_line_id := 'rescue_m110_' || substr(replace(v_line_id::text, '-', ''), 1, 16);
                v_line_json := jsonb_build_object(
                    'line_id', v_str_line_id,
                    'raw_label', v_rider_label,
                    'raw_text', CASE WHEN v_price_raw IS NOT NULL THEN v_rider_label || ' RM ' || to_char(v_price_num, 'FM999990.00') ELSE v_rider_label END,
                    'normalized_label', LOWER(v_rider_label),
                    'normalized_text', LOWER(v_rider_label),
                    'page_number', 1,
                    'page', 1,
                    'section', 'Contribution Summary',
                    'source_scope', 'selected',
                    'line_kind', 'benefit_candidate',
                    'inclusion_state', 'selected',
                    'is_detected', TRUE,
                    'is_optional_cover', TRUE,
                    'premium_cost', COALESCE(CASE WHEN v_price_num IS NOT NULL THEN to_char(v_price_num, 'FM999990.00') END, ''),
                    'plan_tier', COALESCE(b_rec.default_tier_label, ''),
                    'candidate_mappings', jsonb_build_array(
                        jsonb_build_object(
                            'concept_id', b_rec.concept_id::text,
                            'concept_key', b_rec.concept_key,
                            'name', v_rider_label,
                            'matched_alias', v_rider_label,
                            'score', 98,
                            'match_type', 'migration_110_backfill',
                            'evidence', COALESCE(CASE WHEN v_price_num IS NOT NULL THEN 'RM ' || to_char(v_price_num, 'FM999990.00') END, v_rider_label),
                            'premium_cost', COALESCE(CASE WHEN v_price_num IS NOT NULL THEN to_char(v_price_num, 'FM999990.00') END, ''),
                            'plan_tier', COALESCE(b_rec.default_tier_label, ''),
                            'is_detected', TRUE
                        )
                    )
                );

                INSERT INTO extraction_benefit_lines (
                    id, extraction_record_id, line_id, raw_label, normalized_label,
                    page_number, section, source_scope, line_kind, inclusion_state,
                    evidence, candidate_mappings, extracted_value, created_at, updated_at
                )
                VALUES (
                    v_line_id,
                    d_rec.er_id,
                    v_str_line_id,
                    v_rider_label,
                    LOWER(v_rider_label),
                    1,
                    'Contribution Summary',
                    'selected',
                    'benefit_candidate',
                    'selected',
                    jsonb_build_object(
                        'text', v_rider_label,
                        'premium_cost', COALESCE(CASE WHEN v_price_num IS NOT NULL THEN to_char(v_price_num, 'FM999990.00') END, '')
                    ),
                    v_line_json->'candidate_mappings',
                    CASE WHEN v_price_num IS NOT NULL THEN jsonb_build_object(
                        'type', 'money',
                        'value', to_char(v_price_num, 'FM999990.00'),
                        'currency', 'MYR',
                        'semantic_role', 'premium',
                        'display_text', 'RM ' || to_char(v_price_num, 'FM999990.00')
                    ) ELSE NULL END,
                    NOW(),
                    NOW()
                )
                ON CONFLICT (extraction_record_id, line_id) DO NOTHING;

                UPDATE extraction_records
                SET benefit_lines = COALESCE(benefit_lines, '[]'::jsonb) || jsonb_build_array(v_line_json)
                WHERE id = d_rec.er_id;

                INSERT INTO draft_source_line_decisions (
                    id, draft_id, source_line_id, disposition, created_at, updated_at
                )
                VALUES (
                    gen_random_uuid(), d_rec.draft_id, v_line_id, 'unresolved', NOW(), NOW()
                )
                ON CONFLICT (draft_id, source_line_id) DO NOTHING;
            END IF;

            -- Resolve matching CatalogOffering for this draft's pinned revision
            SELECT co.id, co.offering_key, co.sort_order INTO off_rec
            FROM catalog_offerings co
            WHERE co.catalog_revision_id = d_rec.catalog_revision_id
              AND co.concept_id = b_rec.concept_id
            ORDER BY
                CASE WHEN co.offering_kind IN ('optional', 'upgrade') OR co.role IN ('addon_option', 'bundle_component') THEN 0 ELSE 1 END,
                co.sort_order ASC
            LIMIT 1;

            IF off_rec.id IS NOT NULL THEN
                v_sel_key := LEFT('catalog:' || off_rec.offering_key, 160);
                v_item_kind := 'catalog';
                v_sort_order := COALESCE(off_rec.sort_order, 50);
            ELSE
                v_sel_key := LEFT('custom:' || v_line_id::text, 160);
                v_item_kind := 'custom';
                v_sort_order := 50;
            END IF;

            v_ev_snap := jsonb_build_object(
                'source_line_id', v_line_id::text,
                'source', 'extracted_addon',
                'is_detected', TRUE,
                'extracted_label', v_rider_label,
                'raw_text', v_rider_label,
                'premium_cost', COALESCE(CASE WHEN v_price_num IS NOT NULL THEN to_char(v_price_num, 'FM999990.00') END, ''),
                'bundle_id', b_rec.bundle_id::text,
                'plan_tier', COALESCE(b_rec.default_tier_label, ''),
                'plan_tier_uncertain', TRUE,
                'applied_to_premium', COALESCE(CASE WHEN v_price_num IS NOT NULL THEN to_char(v_price_num, 'FM999990.00') END, '0.00')
            );

            SELECT sbs.id INTO v_sel_id
            FROM draft_benefit_selections sbs
            WHERE sbs.draft_id = d_rec.draft_id
              AND (sbs.concept_id = b_rec.concept_id OR sbs.selection_key = v_sel_key)
            ORDER BY sbs.created_at DESC
            LIMIT 1;

            IF v_sel_id IS NOT NULL THEN
                UPDATE draft_benefit_selections
                SET state = 'current',
                    cost_status = 'paid',
                    catalog_offering_id = COALESCE(off_rec.id, catalog_offering_id),
                    concept_id = b_rec.concept_id,
                    source_line_id = v_line_id,
                    bundle_tier_id = COALESCE(b_rec.default_tier_id, bundle_tier_id),
                    price = COALESCE(v_price_json, price),
                    evidence_snapshot = COALESCE(evidence_snapshot, '{}'::jsonb) || v_ev_snap,
                    superseded_by_id = NULL,
                    updated_at = NOW()
                WHERE id = v_sel_id;
            ELSE
                v_sel_id := gen_random_uuid();
                INSERT INTO draft_benefit_selections (
                    id, draft_id, selection_key, catalog_offering_id, concept_id,
                    source_line_id, item_kind, state, cost_status, bundle_tier_id,
                    evidence_snapshot, sort_order, selected_by, price, created_at, updated_at
                )
                VALUES (
                    v_sel_id,
                    d_rec.draft_id,
                    v_sel_key,
                    off_rec.id,
                    b_rec.concept_id,
                    v_line_id,
                    v_item_kind,
                    'current',
                    'paid',
                    b_rec.default_tier_id,
                    v_ev_snap,
                    v_sort_order,
                    d_rec.owner_id,
                    v_price_json,
                    NOW(),
                    NOW()
                );
            END IF;

            UPDATE draft_source_line_decisions
            SET disposition = 'mapped',
                selection_id = v_sel_id,
                updated_at = NOW()
            WHERE draft_id = d_rec.draft_id
              AND source_line_id = v_line_id;

            -- Sync comparison towing_limit = 'Unlimited' unless manually overridden or 'Not Included'
            IF d_rec.tenure_id IS NOT NULL THEN
                UPDATE tenure_comparison_entries
                SET towing_limit = 'Unlimited',
                    updated_at = NOW()
                WHERE tenure_id = d_rec.tenure_id
                  AND company_id = v_etiqa_id
                  AND NOT (COALESCE(manual_overrides, '[]'::jsonb) ? 'towing_limit')
                  AND COALESCE(towing_limit, '') NOT IN ('Unlimited', 'Not Included');
            END IF;

            -- Sync quotation_drafts.fields towing keys if present and not manual override
            IF d_rec.fields IS NOT NULL AND (d_rec.fields ? 'towing' OR d_rec.fields ? 'towing_km') THEN
                v_next_fields := d_rec.fields;
                IF v_next_fields ? 'towing'
                   AND COALESCE(v_next_fields->'towing'->>'status', '') <> 'manual_override'
                   AND LOWER(COALESCE(v_next_fields->'towing'->>'value', v_next_fields->>'towing', '')) NOT IN ('unlimited', 'not included') THEN
                    v_next_fields := jsonb_set(
                        v_next_fields,
                        '{towing}',
                        jsonb_build_object('value', 'Unlimited', 'status', 'ready', 'message', ''),
                        TRUE
                    );
                END IF;
                IF v_next_fields ? 'towing_km'
                   AND COALESCE(v_next_fields->'towing_km'->>'status', '') <> 'manual_override'
                   AND LOWER(COALESCE(v_next_fields->'towing_km'->>'value', v_next_fields->>'towing_km', '')) NOT IN ('unlimited', 'not included') THEN
                    v_next_fields := jsonb_set(
                        v_next_fields,
                        '{towing_km}',
                        jsonb_build_object('value', 'Unlimited', 'status', 'ready', 'message', ''),
                        TRUE
                    );
                END IF;
                IF v_next_fields IS DISTINCT FROM d_rec.fields THEN
                    UPDATE quotation_drafts
                    SET fields = v_next_fields
                    WHERE id = d_rec.draft_id;
                END IF;
            END IF;
        END LOOP;
    END LOOP;
END $$;
