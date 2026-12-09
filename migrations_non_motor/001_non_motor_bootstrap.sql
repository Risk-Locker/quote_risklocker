-- 001_non_motor_bootstrap.sql
-- Initial isolated Non-Motor database bootstrap and Data API lockdown.
-- Runs strictly against rl_nonmotor (never touches the primary/Motor database).

CREATE TABLE IF NOT EXISTS public.non_motor_portal_meta (
    id SMALLINT PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    schema_stage VARCHAR(32) NOT NULL DEFAULT 'ui_blueprint',
    initialized_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    notes TEXT NOT NULL DEFAULT 'Isolated Non-Motor portal database initialized; domain tables pending PDF structure finalization.'
);

INSERT INTO public.non_motor_portal_meta (id, schema_stage)
VALUES (1, 'ui_blueprint')
ON CONFLICT (id) DO NOTHING;

ALTER TABLE public.non_motor_portal_meta ENABLE ROW LEVEL SECURITY;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        REVOKE ALL PRIVILEGES ON TABLE public.non_motor_portal_meta FROM anon;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        REVOKE ALL PRIVILEGES ON TABLE public.non_motor_portal_meta FROM authenticated;
    END IF;
END
$$;
