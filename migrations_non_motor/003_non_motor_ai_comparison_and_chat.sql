-- 003_non_motor_ai_comparison_and_chat.sql
-- Persisted AI semantic comparison report & session-grounded chatbot messages.
-- Runs strictly against rl_nonmotor (never touches the primary/Motor database).

UPDATE public.non_motor_portal_meta
SET schema_stage = 'sessions_v2_ai_compare',
    updated_at = NOW(),
    notes = 'Isolated Non-Motor sessions, 3-slot comparison documents, AI semantic diff & session chat active.'
WHERE id = 1;

ALTER TABLE public.nm_sessions
    ADD COLUMN IF NOT EXISTS comparison_status VARCHAR(32) NOT NULL DEFAULT 'idle'
        CHECK (comparison_status IN ('idle', 'running', 'ready', 'failed')),
    ADD COLUMN IF NOT EXISTS comparison_error TEXT NULL,
    ADD COLUMN IF NOT EXISTS comparison_payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    ADD COLUMN IF NOT EXISTS comparison_meta JSONB NOT NULL DEFAULT '{}'::jsonb;

CREATE TABLE IF NOT EXISTS public.nm_session_messages (
    id UUID PRIMARY KEY,
    session_id UUID NOT NULL REFERENCES public.nm_sessions(id) ON DELETE CASCADE,
    role VARCHAR(16) NOT NULL CHECK (role IN ('user', 'assistant')),
    content TEXT NOT NULL,
    citations JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_by_user_id VARCHAR(64) NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_nm_session_messages_session_created
    ON public.nm_session_messages (session_id, created_at ASC);

ALTER TABLE public.nm_session_messages ENABLE ROW LEVEL SECURITY;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        REVOKE ALL PRIVILEGES ON TABLE public.nm_session_messages FROM anon;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        REVOKE ALL PRIVILEGES ON TABLE public.nm_session_messages FROM authenticated;
    END IF;
END
$$;
