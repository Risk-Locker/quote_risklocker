-- 128_non_motor_gemini_key_scope.sql
-- Assign at least 1 existing non-copilot, unpaused Gemini API key to the
-- dedicated 'non_motor_only' workload scope in public.app_settings so
-- Non-Motor extraction has an isolated DB-configured key by default.
-- Safely no-ops on empty/fresh CI databases without configured keys.

DO $$
DECLARE
    manual_val JSONB;
    keys_arr JSONB;
    scopes_val JSONB;
    scopes_map JSONB;
    paused_val JSONB;
    paused_arr JSONB;
    elem JSONB;
    elem_id TEXT;
    elem_scope TEXT;
    elem_paused BOOLEAN;
    has_non_motor BOOLEAN := FALSE;
    chosen_id TEXT := NULL;
    updated_keys JSONB := '[]'::jsonb;
    i INT;
    n INT;
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM information_schema.tables
        WHERE table_schema = 'public' AND table_name = 'app_settings'
    ) THEN
        RETURN;
    END IF;

    SELECT value INTO manual_val
    FROM public.app_settings
    WHERE key = 'gemini_manual_api_keys';

    IF manual_val IS NULL OR jsonb_typeof(manual_val->'keys') <> 'array' THEN
        RETURN;
    END IF;

    keys_arr := manual_val->'keys';
    n := jsonb_array_length(keys_arr);
    IF n = 0 THEN
        RETURN;
    END IF;

    SELECT value INTO scopes_val
    FROM public.app_settings
    WHERE key = 'gemini_key_workload_scopes';

    scopes_map := COALESCE(
        CASE WHEN jsonb_typeof(scopes_val->'scopes') = 'object' THEN scopes_val->'scopes' ELSE '{}'::jsonb END,
        '{}'::jsonb
    );

    SELECT value INTO paused_val
    FROM public.app_settings
    WHERE key = 'gemini_paused_accounts';

    paused_arr := COALESCE(
        CASE WHEN jsonb_typeof(paused_val->'paused_ids') = 'array' THEN paused_val->'paused_ids' ELSE '[]'::jsonb END,
        '[]'::jsonb
    );

    -- Check if a non_motor_only key is already assigned or pick the last eligible non-copilot key
    FOR i IN 0..(n - 1) LOOP
        elem := keys_arr->i;
        elem_id := COALESCE(NULLIF(elem->>'id', ''), 'manual_' || i::text);
        elem_scope := lower(COALESCE(NULLIF(scopes_map->>elem_id, ''), NULLIF(elem->>'workload_scope', ''), 'all'));
        elem_paused := COALESCE((elem->>'is_paused')::boolean, FALSE) OR (paused_arr ? elem_id);

        IF elem_scope = 'non_motor_only' THEN
            has_non_motor := TRUE;
        END IF;

        IF NOT elem_paused AND elem_scope <> 'copilot_only' THEN
            chosen_id := elem_id;
        END IF;
    END LOOP;

    IF has_non_motor OR chosen_id IS NULL THEN
        RETURN;
    END IF;

    -- Persist chosen_id -> 'non_motor_only' in gemini_key_workload_scopes
    INSERT INTO public.app_settings (key, value, created_at, updated_at)
    VALUES (
        'gemini_key_workload_scopes',
        jsonb_build_object('scopes', jsonb_set(scopes_map, ARRAY[chosen_id], '"non_motor_only"'::jsonb, TRUE)),
        NOW(),
        NOW()
    )
    ON CONFLICT (key) DO UPDATE
    SET value = jsonb_set(
            CASE WHEN jsonb_typeof(public.app_settings.value) = 'object' THEN public.app_settings.value ELSE '{}'::jsonb END,
            '{scopes}',
            jsonb_set(scopes_map, ARRAY[chosen_id], '"non_motor_only"'::jsonb, TRUE),
            TRUE
        ),
        updated_at = NOW();

    -- Mirror workload_scope on the matching element inside gemini_manual_api_keys
    FOR i IN 0..(n - 1) LOOP
        elem := keys_arr->i;
        elem_id := COALESCE(NULLIF(elem->>'id', ''), 'manual_' || i::text);
        IF elem_id = chosen_id THEN
            elem := jsonb_set(elem, '{workload_scope}', '"non_motor_only"'::jsonb, TRUE);
        END IF;
        updated_keys := updated_keys || jsonb_build_array(elem);
    END LOOP;

    UPDATE public.app_settings
    SET value = jsonb_set(manual_val, '{keys}', updated_keys, TRUE),
        updated_at = NOW()
    WHERE key = 'gemini_manual_api_keys';
END
$$;
