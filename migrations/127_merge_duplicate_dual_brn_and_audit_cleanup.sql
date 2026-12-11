-- Migration 127: Merge Duplicate Dual-BRN Corporate Accounts & Clean Stale Verification Findings (Idempotent)
-- 1. Safely merges duplicate same-company CustomerAccount rows that hold complementary Old<->New SSM BRNs
--    (e.g. RAMACON ENGINEERING & CONSTRUCTION SDN BHD holding 787273M on one row and 200701029249 on another)
--    or a PENDING-* row alongside an active SSM row, without violating unique constraints on new_brn/old_brn/id_number.
-- 2. Re-points all CustomerAccount foreign keys (insurance_tenures, tracked_vehicles, sessions,
--    vehicle_ownerships, ai_verification_findings) and preserves subagent ownership, display '&' names, and aliases.
-- 3. Auto-resolves obsolete duplicate_company_candidate findings whose duplicates no longer exist, and resolves
--    false historical_audit plate_mismatch findings where the tenure plate is a recorded VehiclePlateHistory plate.

-- 1. General idempotent merge for complementary / PENDING same-company CustomerAccount duplicates
DO $$
DECLARE
    rec RECORD;
    v_keeper public.customer_accounts%ROWTYPE;
    v_dup public.customer_accounts%ROWTYPE;
    v_k_new text;
    v_k_old text;
    v_d_new text;
    v_d_old text;
    v_final_new text;
    v_final_old text;
    v_best_name text;
    v_alias text;
BEGIN
    LOOP
        -- Find one eligible duplicate pair where canonical company keys match cleanly
        -- and BRNs are compatible (no two different 12-digit new BRNs and no two different old BRNs).
        SELECT
            a.id AS id_a,
            b.id AS id_b
        INTO rec
        FROM public.customer_accounts a
        JOIN public.customer_accounts b
          ON a.id < b.id
        WHERE (LOWER(COALESCE(a.entity_type, '')) = 'corporate' OR a.canonical_name ~* '\m(SDN\.?\s*BHD\.?|BERHAD|PLT)\M')
          AND (LOWER(COALESCE(b.entity_type, '')) = 'corporate' OR b.canonical_name ~* '\m(SDN\.?\s*BHD\.?|BERHAD|PLT)\M')
          AND UPPER(REGEXP_REPLACE(REGEXP_REPLACE(REGEXP_REPLACE(COALESCE(a.canonical_name, ''), '\m(SDN\.?\s*BHD\.?|BERHAD|PLT)\M', '', 'gi'), '&|\mAND\M', ' ', 'gi'), '[^A-Z0-9]+', '', 'g'))
            = UPPER(REGEXP_REPLACE(REGEXP_REPLACE(REGEXP_REPLACE(COALESCE(b.canonical_name, ''), '\m(SDN\.?\s*BHD\.?|BERHAD|PLT)\M', '', 'gi'), '&|\mAND\M', ' ', 'gi'), '[^A-Z0-9]+', '', 'g'))
          AND LENGTH(UPPER(REGEXP_REPLACE(REGEXP_REPLACE(REGEXP_REPLACE(COALESCE(a.canonical_name, ''), '\m(SDN\.?\s*BHD\.?|BERHAD|PLT)\M', '', 'gi'), '&|\mAND\M', ' ', 'gi'), '[^A-Z0-9]+', '', 'g'))) >= 6
          AND NOT (
              COALESCE(NULLIF(a.new_brn, ''), CASE WHEN a.id_number ~ '^\d{12}$' THEN a.id_number END) IS NOT NULL
              AND COALESCE(NULLIF(b.new_brn, ''), CASE WHEN b.id_number ~ '^\d{12}$' THEN b.id_number END) IS NOT NULL
              AND COALESCE(NULLIF(a.new_brn, ''), CASE WHEN a.id_number ~ '^\d{12}$' THEN a.id_number END)
               <> COALESCE(NULLIF(b.new_brn, ''), CASE WHEN b.id_number ~ '^\d{12}$' THEN b.id_number END)
          )
          AND NOT (
              COALESCE(NULLIF(UPPER(REPLACE(COALESCE(a.old_brn, ''), '-', '')), ''),
                       CASE WHEN UPPER(REPLACE(COALESCE(a.id_number, ''), '-', '')) ~ '^\d{5,9}[A-Z]$'
                            THEN UPPER(REPLACE(a.id_number, '-', '')) END) IS NOT NULL
              AND COALESCE(NULLIF(UPPER(REPLACE(COALESCE(b.old_brn, ''), '-', '')), ''),
                           CASE WHEN UPPER(REPLACE(COALESCE(b.id_number, ''), '-', '')) ~ '^\d{5,9}[A-Z]$'
                                THEN UPPER(REPLACE(b.id_number, '-', '')) END) IS NOT NULL
              AND COALESCE(NULLIF(UPPER(REPLACE(COALESCE(a.old_brn, ''), '-', '')), ''),
                           CASE WHEN UPPER(REPLACE(COALESCE(a.id_number, ''), '-', '')) ~ '^\d{5,9}[A-Z]$'
                                THEN UPPER(REPLACE(a.id_number, '-', '')) END)
               <> COALESCE(NULLIF(UPPER(REPLACE(COALESCE(b.old_brn, ''), '-', '')), ''),
                           CASE WHEN UPPER(REPLACE(COALESCE(b.id_number, ''), '-', '')) ~ '^\d{5,9}[A-Z]$'
                                THEN UPPER(REPLACE(b.id_number, '-', '')) END)
          )
          AND (
              (
                  COALESCE(NULLIF(a.new_brn, ''), CASE WHEN a.id_number ~ '^\d{12}$' THEN a.id_number END) IS NOT NULL
                  AND COALESCE(NULLIF(UPPER(REPLACE(COALESCE(b.old_brn, ''), '-', '')), ''),
                               CASE WHEN UPPER(REPLACE(COALESCE(b.id_number, ''), '-', '')) ~ '^\d{5,9}[A-Z]$'
                                    THEN UPPER(REPLACE(b.id_number, '-', '')) END) IS NOT NULL
              )
              OR (
                  COALESCE(NULLIF(b.new_brn, ''), CASE WHEN b.id_number ~ '^\d{12}$' THEN b.id_number END) IS NOT NULL
                  AND COALESCE(NULLIF(UPPER(REPLACE(COALESCE(a.old_brn, ''), '-', '')), ''),
                               CASE WHEN UPPER(REPLACE(COALESCE(a.id_number, ''), '-', '')) ~ '^\d{5,9}[A-Z]$'
                                    THEN UPPER(REPLACE(a.id_number, '-', '')) END) IS NOT NULL
              )
              OR (
                  UPPER(COALESCE(a.id_number, '')) ~ '^(PENDING|AUTO|TEMP)-'
                  AND UPPER(COALESCE(b.id_number, '')) !~ '^(PENDING|AUTO|TEMP)-'
              )
              OR (
                  UPPER(COALESCE(b.id_number, '')) ~ '^(PENDING|AUTO|TEMP)-'
                  AND UPPER(COALESCE(a.id_number, '')) !~ '^(PENDING|AUTO|TEMP)-'
              )
              OR (
                  COALESCE(NULLIF(a.new_brn, ''), CASE WHEN a.id_number ~ '^\d{12}$' THEN a.id_number END)
                    = COALESCE(NULLIF(b.new_brn, ''), CASE WHEN b.id_number ~ '^\d{12}$' THEN b.id_number END)
                  AND COALESCE(NULLIF(a.new_brn, ''), CASE WHEN a.id_number ~ '^\d{12}$' THEN a.id_number END) IS NOT NULL
              )
              OR (
                  COALESCE(NULLIF(UPPER(REPLACE(COALESCE(a.old_brn, ''), '-', '')), ''),
                           CASE WHEN UPPER(REPLACE(COALESCE(a.id_number, ''), '-', '')) ~ '^\d{5,9}[A-Z]$'
                                THEN UPPER(REPLACE(a.id_number, '-', '')) END)
                    = COALESCE(NULLIF(UPPER(REPLACE(COALESCE(b.old_brn, ''), '-', '')), ''),
                               CASE WHEN UPPER(REPLACE(COALESCE(b.id_number, ''), '-', '')) ~ '^\d{5,9}[A-Z]$'
                                    THEN UPPER(REPLACE(b.id_number, '-', '')) END)
                  AND COALESCE(NULLIF(UPPER(REPLACE(COALESCE(a.old_brn, ''), '-', '')), ''),
                               CASE WHEN UPPER(REPLACE(COALESCE(a.id_number, ''), '-', '')) ~ '^\d{5,9}[A-Z]$'
                                    THEN UPPER(REPLACE(a.id_number, '-', '')) END) IS NOT NULL
              )
          )
        ORDER BY a.created_at ASC, b.created_at ASC
        LIMIT 1;

        EXIT WHEN rec IS NULL;

        SELECT * INTO v_keeper FROM public.customer_accounts WHERE id = rec.id_a;
        SELECT * INTO v_dup FROM public.customer_accounts WHERE id = rec.id_b;

        -- Prefer retaining row with 12-digit New BRN, then Old BRN / non-PENDING ID, then earliest created_at
        IF (CASE WHEN COALESCE(NULLIF(v_dup.new_brn, ''), CASE WHEN v_dup.id_number ~ '^\d{12}$' THEN v_dup.id_number END) IS NOT NULL THEN 0
                 WHEN UPPER(COALESCE(v_dup.id_number, '')) NOT LIKE 'PENDING-%'
                  AND UPPER(COALESCE(v_dup.id_number, '')) NOT LIKE 'AUTO-%'
                  AND UPPER(COALESCE(v_dup.id_number, '')) NOT LIKE 'TEMP-%' THEN 1
                 ELSE 2 END, v_dup.created_at, v_dup.id::text)
         < (CASE WHEN COALESCE(NULLIF(v_keeper.new_brn, ''), CASE WHEN v_keeper.id_number ~ '^\d{12}$' THEN v_keeper.id_number END) IS NOT NULL THEN 0
                 WHEN UPPER(COALESCE(v_keeper.id_number, '')) NOT LIKE 'PENDING-%'
                  AND UPPER(COALESCE(v_keeper.id_number, '')) NOT LIKE 'AUTO-%'
                  AND UPPER(COALESCE(v_keeper.id_number, '')) NOT LIKE 'TEMP-%' THEN 1
                 ELSE 2 END, v_keeper.created_at, v_keeper.id::text) THEN
            SELECT * INTO v_keeper FROM public.customer_accounts WHERE id = rec.id_b;
            SELECT * INTO v_dup FROM public.customer_accounts WHERE id = rec.id_a;
        END IF;

        v_k_new := COALESCE(NULLIF(v_keeper.new_brn, ''), CASE WHEN v_keeper.id_number ~ '^\d{12}$' THEN v_keeper.id_number END);
        v_d_new := COALESCE(NULLIF(v_dup.new_brn, ''), CASE WHEN v_dup.id_number ~ '^\d{12}$' THEN v_dup.id_number END);
        v_k_old := COALESCE(NULLIF(UPPER(REPLACE(COALESCE(v_keeper.old_brn, ''), '-', '')), ''),
                            CASE WHEN UPPER(REPLACE(COALESCE(v_keeper.id_number, ''), '-', '')) ~ '^\d{5,9}[A-Z]$'
                                 THEN UPPER(REPLACE(v_keeper.id_number, '-', '')) END);
        v_d_old := COALESCE(NULLIF(UPPER(REPLACE(COALESCE(v_dup.old_brn, ''), '-', '')), ''),
                            CASE WHEN UPPER(REPLACE(COALESCE(v_dup.id_number, ''), '-', '')) ~ '^\d{5,9}[A-Z]$'
                                 THEN UPPER(REPLACE(v_dup.id_number, '-', '')) END);

        v_final_new := COALESCE(v_k_new, v_d_new);
        v_final_old := COALESCE(v_k_old, v_d_old);

        -- Prefer display name containing '&' when both represent the same canonical company
        v_best_name := CASE
            WHEN POSITION('&' IN COALESCE(v_dup.canonical_name, '')) > 0
             AND POSITION('&' IN COALESCE(v_keeper.canonical_name, '')) = 0
                THEN v_dup.canonical_name
            ELSE v_keeper.canonical_name
        END;

        -- Re-point all CustomerAccount foreign keys to v_keeper.id
        UPDATE public.insurance_tenures SET customer_id = v_keeper.id WHERE customer_id = v_dup.id;
        UPDATE public.tracked_vehicles SET customer_id = v_keeper.id WHERE customer_id = v_dup.id;
        UPDATE public.sessions SET customer_id = v_keeper.id WHERE customer_id = v_dup.id;
        UPDATE public.vehicle_ownerships SET customer_id = v_keeper.id WHERE customer_id = v_dup.id;
        UPDATE public.ai_verification_findings SET customer_id = v_keeper.id WHERE customer_id = v_dup.id;
        UPDATE public.ai_verification_findings SET candidate_customer_id = v_keeper.id WHERE candidate_customer_id = v_dup.id;
        UPDATE public.ai_verification_findings SET candidate_customer_id = NULL WHERE customer_id = v_keeper.id AND candidate_customer_id = v_keeper.id;

        -- Release unique columns on duplicate row BEFORE deleting/updating keeper
        UPDATE public.customer_accounts
        SET new_brn = NULL,
            old_brn = NULL,
            id_number = 'MERGED-' || v_dup.id::text
        WHERE id = v_dup.id;

        -- Merge aliases, subagent metadata, contact details, and BRNs onto keeper
        FOR v_alias IN
            SELECT DISTINCT BTRIM(x)
            FROM (
                SELECT v_keeper.canonical_name AS x
                UNION ALL SELECT v_dup.canonical_name
                UNION ALL SELECT jsonb_array_elements_text(COALESCE(v_keeper.name_aliases, '[]'::jsonb))
                UNION ALL SELECT jsonb_array_elements_text(COALESCE(v_dup.name_aliases, '[]'::jsonb))
            ) t
            WHERE x IS NOT NULL AND BTRIM(x) <> ''
        LOOP
            UPDATE public.customer_accounts
            SET name_aliases = CASE
                WHEN NOT (COALESCE(name_aliases, '[]'::jsonb) @> to_jsonb(ARRAY[v_alias]))
                    THEN COALESCE(name_aliases, '[]'::jsonb) || to_jsonb(v_alias::text)
                ELSE name_aliases
            END
            WHERE id = v_keeper.id;
        END LOOP;

        DELETE FROM public.customer_accounts WHERE id = v_dup.id;

        UPDATE public.customer_accounts
        SET canonical_name = v_best_name,
            entity_type = 'corporate',
            is_fleet = true,
            subagent_id = COALESCE(subagent_id, v_dup.subagent_id),
            subagent_mode = CASE
                WHEN subagent_id IS NULL AND v_dup.subagent_id IS NOT NULL THEN
                    CASE
                        WHEN v_dup.subagent_mode IN ('unassigned', 'subagent', 'individual')
                            THEN v_dup.subagent_mode
                        ELSE 'subagent'
                    END
                ELSE subagent_mode
            END,
            phone = COALESCE(NULLIF(phone, ''), v_dup.phone),
            email = COALESCE(NULLIF(email, ''), v_dup.email),
            address = COALESCE(NULLIF(address, ''), v_dup.address),
            id_type = CASE
                WHEN v_final_new IS NOT NULL THEN 'brn_new'
                WHEN v_final_old IS NOT NULL THEN 'brn_old'
                ELSE id_type
            END,
            id_number = CASE
                WHEN v_final_new IS NOT NULL AND NOT EXISTS (
                    SELECT 1 FROM public.customer_accounts c2 WHERE c2.id <> v_keeper.id AND c2.id_number = v_final_new
                ) THEN v_final_new
                WHEN v_final_old IS NOT NULL AND UPPER(COALESCE(id_number, '')) LIKE 'PENDING-%' AND NOT EXISTS (
                    SELECT 1 FROM public.customer_accounts c2 WHERE c2.id <> v_keeper.id AND c2.id_number = v_final_old
                ) THEN v_final_old
                ELSE id_number
            END,
            new_brn = CASE
                WHEN v_final_new IS NOT NULL AND NOT EXISTS (
                    SELECT 1 FROM public.customer_accounts c2 WHERE c2.id <> v_keeper.id AND c2.new_brn = v_final_new
                ) THEN v_final_new
                ELSE new_brn
            END,
            old_brn = CASE
                WHEN v_final_old IS NOT NULL AND NOT EXISTS (
                    SELECT 1 FROM public.customer_accounts c2 WHERE c2.id <> v_keeper.id AND c2.old_brn = v_final_old
                ) THEN v_final_old
                ELSE old_brn
            END
        WHERE id = v_keeper.id;
    END LOOP;
END $$;

-- 2. Auto-resolve obsolete open duplicate_company_candidate findings (single/self/missing peer)
UPDATE public.ai_verification_findings f
SET status = 'resolved',
    resolution_action = COALESCE(f.resolution_action, 'merge_into_primary'),
    resolution_note = COALESCE(f.resolution_note, 'Auto-resolved by Migration 127 after duplicate customer merge.'),
    resolved_at = COALESCE(f.resolved_at, NOW())
WHERE f.status = 'open'
  AND f.conflict_type = 'duplicate_company_candidate'
  AND (
      f.customer_id IS NULL
      OR f.candidate_customer_id IS NULL
      OR f.customer_id = f.candidate_customer_id
      OR NOT EXISTS (
          SELECT 1
          FROM public.customer_accounts c1
          JOIN public.customer_accounts c2 ON c1.id <> c2.id
          WHERE c1.id = f.customer_id
            AND c2.id = f.candidate_customer_id
      )
  );

-- 3. Auto-resolve false historical_audit plate_mismatch findings explained by VehiclePlateHistory (e.g. CT9 -> MALAYSIA2026)
UPDATE public.ai_verification_findings f
SET status = 'resolved',
    resolution_action = COALESCE(f.resolution_action, 'dismiss'),
    resolution_note = COALESCE(f.resolution_note, 'Auto-resolved by Migration 127: tenure plate is a recorded historical plate for this vehicle.'),
    resolved_at = COALESCE(f.resolved_at, NOW())
FROM public.insurance_tenures t
WHERE f.status = 'open'
  AND f.scope = 'historical_audit'
  AND f.conflict_type = 'plate_mismatch'
  AND f.tenure_id = t.id
  AND f.tracked_vehicle_id IS NOT NULL
  AND EXISTS (
      SELECT 1
      FROM public.vehicle_plate_history vph
      WHERE vph.tracked_vehicle_id = f.tracked_vehicle_id
        AND UPPER(REGEXP_REPLACE(COALESCE(vph.plate_no, ''), '[^A-Z0-9]', '', 'g'))
          = UPPER(REGEXP_REPLACE(COALESCE(t.vehicle_no, ''), '[^A-Z0-9]', '', 'g'))
  );

-- 4. Auto-resolve stale upload_gate findings pointing to a prior/null tenure after Assign Ledger reassigned the session
UPDATE public.ai_verification_findings f
SET status = 'resolved',
    resolution_action = COALESCE(f.resolution_action, 'reassigned_ledger'),
    resolution_note = COALESCE(f.resolution_note, 'Auto-resolved by Migration 127: session reassigned to another ledger.'),
    resolved_at = COALESCE(f.resolved_at, NOW())
FROM public.sessions s
WHERE f.status = 'open'
  AND f.scope = 'upload_gate'
  AND f.conflict_type IN ('company_name_mismatch', 'plate_mismatch')
  AND f.session_id = s.id
  AND s.tenure_id IS NOT NULL
  AND (f.tenure_id IS NULL OR f.tenure_id <> s.tenure_id);

-- 5. Backfill projected next-year child tenures stuck as blank / 'Valued Client' from their parent tenure
UPDATE public.insurance_tenures t
SET customer_id = p.customer_id,
    customer_name = CASE
        WHEN NULLIF(BTRIM(COALESCE(p.customer_name, '')), '') IS NOT NULL
         AND UPPER(BTRIM(p.customer_name)) <> 'VALUED CLIENT'
            THEN p.customer_name
        ELSE t.customer_name
    END
FROM public.insurance_tenures p
WHERE t.previous_tenure_id = p.id
  AND t.customer_id IS NULL
  AND UPPER(BTRIM(COALESCE(t.customer_name, ''))) IN ('', 'VALUED CLIENT')
  AND t.is_discarded = false
  AND t.deleted_at IS NULL
  AND p.customer_id IS NOT NULL;

-- 6a. Auto-resolve false historical_audit company_name_mismatch on sealed Close - Win tenures
-- where the vehicle later changed owner on another tenure
UPDATE public.ai_verification_findings f
SET status = 'resolved',
    resolution_action = COALESCE(f.resolution_action, 'dismiss'),
    resolution_note = COALESCE(f.resolution_note, 'Auto-resolved by Migration 127: sealed Close - Win historical tenure preserved after vehicle owner change.'),
    resolved_at = COALESCE(f.resolved_at, NOW())
FROM public.insurance_tenures t
WHERE f.status = 'open'
  AND f.scope = 'historical_audit'
  AND f.conflict_type = 'company_name_mismatch'
  AND f.tenure_id = t.id
  AND t.stage = 'Close - Win'
  AND t.tracked_vehicle_id IS NOT NULL
  AND t.customer_id IS NOT NULL
  AND EXISTS (
      SELECT 1
      FROM public.insurance_tenures t2
      WHERE t2.tracked_vehicle_id = t.tracked_vehicle_id
        AND t2.id <> t.id
        AND t2.customer_id = t.customer_id
        AND t2.deleted_at IS NULL
  );

-- 6b. Auto-resolve false historical_audit plate_mismatch findings on sessions explained by VehiclePlateHistory
UPDATE public.ai_verification_findings f
SET status = 'resolved',
    resolution_action = COALESCE(f.resolution_action, 'dismiss'),
    resolution_note = COALESCE(f.resolution_note, 'Auto-resolved by Migration 127: session plate is a recorded historical plate for this vehicle.'),
    resolved_at = COALESCE(f.resolved_at, NOW())
FROM public.sessions s
WHERE f.status = 'open'
  AND f.scope = 'historical_audit'
  AND f.conflict_type = 'plate_mismatch'
  AND f.session_id = s.id
  AND COALESCE(f.tracked_vehicle_id, s.tracked_vehicle_id) IS NOT NULL
  AND EXISTS (
      SELECT 1
      FROM public.vehicle_plate_history vph
      LEFT JOIN public.insurance_tenures t ON t.id = COALESCE(f.tenure_id, s.tenure_id)
      WHERE vph.tracked_vehicle_id = COALESCE(f.tracked_vehicle_id, s.tracked_vehicle_id)
        AND UPPER(REGEXP_REPLACE(COALESCE(vph.plate_no, ''), '[^A-Z0-9]', '', 'g'))
          = UPPER(REGEXP_REPLACE(COALESCE(NULLIF(BTRIM(COALESCE(f.evidence_json->>'extracted_value', f.evidence_json->>'extracted_plate', '')), ''), t.vehicle_no, ''), '[^A-Z0-9]', '', 'g'))
  );
