-- 005_non_motor_copilot_and_artifacts.sql
-- Isolated Non-Motor Autonomous AI Copilot threads, messages, artifacts, memories & skills.
-- Runs strictly against rl_nonmotor (zero Motor DB coupling).

CREATE TABLE IF NOT EXISTS public.nm_copilot_threads (
    id UUID PRIMARY KEY,
    user_id VARCHAR(64) NOT NULL,
    user_email VARCHAR(255) NULL,
    title VARCHAR(200) NOT NULL DEFAULT 'New Non-Motor Chat',
    linked_session_id UUID NULL REFERENCES public.nm_sessions(id) ON DELETE SET NULL,
    summary_text TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at TIMESTAMPTZ NULL
);

CREATE INDEX IF NOT EXISTS idx_nm_copilot_threads_user_updated
    ON public.nm_copilot_threads (user_id, updated_at DESC)
    WHERE deleted_at IS NULL;

CREATE TABLE IF NOT EXISTS public.nm_copilot_messages (
    id UUID PRIMARY KEY,
    thread_id UUID NOT NULL REFERENCES public.nm_copilot_threads(id) ON DELETE CASCADE,
    role VARCHAR(16) NOT NULL CHECK (role IN ('user', 'assistant')),
    content_markdown TEXT NOT NULL DEFAULT '',
    tool_trace JSONB NOT NULL DEFAULT '[]'::jsonb,
    verified_links JSONB NOT NULL DEFAULT '[]'::jsonb,
    artifacts_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    model_used VARCHAR(80) NULL,
    total_tokens INTEGER NOT NULL DEFAULT 0,
    feedback VARCHAR(16) NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_nm_copilot_messages_thread_created
    ON public.nm_copilot_messages (thread_id, created_at ASC);

CREATE TABLE IF NOT EXISTS public.nm_copilot_artifacts (
    id UUID PRIMARY KEY,
    thread_id UUID NOT NULL REFERENCES public.nm_copilot_threads(id) ON DELETE CASCADE,
    message_id UUID NULL,
    owner_user_id VARCHAR(64) NOT NULL,
    filename VARCHAR(255) NOT NULL,
    kind VARCHAR(24) NOT NULL,
    mime_type VARCHAR(120) NOT NULL,
    size_bytes INTEGER NOT NULL DEFAULT 0,
    row_count INTEGER NOT NULL DEFAULT 0,
    storage_path VARCHAR(512) NOT NULL,
    preview_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_nm_copilot_artifacts_thread_created
    ON public.nm_copilot_artifacts (thread_id, created_at DESC);

CREATE TABLE IF NOT EXISTS public.nm_copilot_memories (
    id UUID PRIMARY KEY,
    owner_user_id VARCHAR(64) NULL,
    scope VARCHAR(16) NOT NULL DEFAULT 'global' CHECK (scope IN ('personal', 'global')),
    category VARCHAR(60) NOT NULL DEFAULT 'general',
    title VARCHAR(180) NOT NULL,
    content TEXT NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS public.nm_copilot_skills (
    id UUID PRIMARY KEY,
    owner_user_id VARCHAR(64) NULL,
    scope VARCHAR(16) NOT NULL DEFAULT 'global' CHECK (scope IN ('personal', 'global')),
    slug VARCHAR(80) NOT NULL,
    name VARCHAR(160) NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    instructions_markdown TEXT NOT NULL,
    trigger_keywords JSONB NOT NULL DEFAULT '[]'::jsonb,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

ALTER TABLE public.nm_copilot_threads ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.nm_copilot_messages ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.nm_copilot_artifacts ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.nm_copilot_memories ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.nm_copilot_skills ENABLE ROW LEVEL SECURITY;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        REVOKE ALL PRIVILEGES ON TABLE public.nm_copilot_threads FROM anon;
        REVOKE ALL PRIVILEGES ON TABLE public.nm_copilot_messages FROM anon;
        REVOKE ALL PRIVILEGES ON TABLE public.nm_copilot_artifacts FROM anon;
        REVOKE ALL PRIVILEGES ON TABLE public.nm_copilot_memories FROM anon;
        REVOKE ALL PRIVILEGES ON TABLE public.nm_copilot_skills FROM anon;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        REVOKE ALL PRIVILEGES ON TABLE public.nm_copilot_threads FROM authenticated;
        REVOKE ALL PRIVILEGES ON TABLE public.nm_copilot_messages FROM authenticated;
        REVOKE ALL PRIVILEGES ON TABLE public.nm_copilot_artifacts FROM authenticated;
        REVOKE ALL PRIVILEGES ON TABLE public.nm_copilot_memories FROM authenticated;
        REVOKE ALL PRIVILEGES ON TABLE public.nm_copilot_skills FROM authenticated;
    END IF;
END
$$;
