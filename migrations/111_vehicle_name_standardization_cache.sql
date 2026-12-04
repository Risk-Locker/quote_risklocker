-- 111_vehicle_name_standardization_cache.sql
-- Persistent cache for 2-step AI vehicle name standardization (Core Brand + Core Model only).

CREATE TABLE IF NOT EXISTS public.vehicle_name_cache (
    raw_key VARCHAR(255) PRIMARY KEY,
    raw_input TEXT NOT NULL,
    standardized_brand VARCHAR(120) NOT NULL,
    standardized_model VARCHAR(160) NOT NULL,
    combined_name VARCHAR(200) NOT NULL,
    source VARCHAR(40) NOT NULL DEFAULT 'gemini_ai',
    prompt_version INTEGER NOT NULL DEFAULT 1,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

ALTER TABLE public.vehicle_name_cache ENABLE ROW LEVEL SECURITY;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        REVOKE ALL PRIVILEGES ON TABLE public.vehicle_name_cache FROM anon;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        REVOKE ALL PRIVILEGES ON TABLE public.vehicle_name_cache FROM authenticated;
    END IF;
END $$;
