-- Migration 123: Copilot Persistent Brain (Memories & Skills) and Universal Plan Mode Tables

BEGIN;

-- 1. Persistent Copilot Memories (Personal + Global Brain Context)
CREATE TABLE IF NOT EXISTS public.copilot_memories (
    id UUID PRIMARY KEY,
    scope VARCHAR(20) NOT NULL DEFAULT 'user',
    owner_user_id UUID REFERENCES public.users(id) ON DELETE CASCADE,
    created_by_user_id UUID REFERENCES public.users(id) ON DELETE SET NULL,
    category VARCHAR(60) NOT NULL DEFAULT 'general',
    title VARCHAR(180) NOT NULL,
    content TEXT NOT NULL,
    tags_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS ix_copilot_memories_scope_owner_active
    ON public.copilot_memories (scope, owner_user_id, is_active, updated_at DESC);

-- 2. Persistent Copilot Skills (Reusable Workflows & Domain Playbooks)
CREATE TABLE IF NOT EXISTS public.copilot_skills (
    id UUID PRIMARY KEY,
    scope VARCHAR(20) NOT NULL DEFAULT 'user',
    owner_user_id UUID REFERENCES public.users(id) ON DELETE CASCADE,
    created_by_user_id UUID REFERENCES public.users(id) ON DELETE SET NULL,
    slug VARCHAR(100) NOT NULL,
    name VARCHAR(180) NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    instructions_markdown TEXT NOT NULL,
    trigger_hints_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS ix_copilot_skills_scope_owner_active
    ON public.copilot_skills (scope, owner_user_id, is_active, slug);

-- 3. Universal Plan Mode Action Plans (Side-by-Side Diff & Checkbox Approvals)
CREATE TABLE IF NOT EXISTS public.copilot_action_plans (
    id UUID PRIMARY KEY,
    thread_id UUID NOT NULL REFERENCES public.copilot_threads(id) ON DELETE CASCADE,
    message_id UUID REFERENCES public.copilot_messages(id) ON DELETE SET NULL,
    user_id UUID NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
    title VARCHAR(255) NOT NULL,
    summary TEXT NOT NULL DEFAULT '',
    plan_kind VARCHAR(40) NOT NULL DEFAULT 'generic',
    status VARCHAR(30) NOT NULL DEFAULT 'pending',
    items_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    execution_result_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    approved_by_user_id UUID REFERENCES public.users(id) ON DELETE SET NULL,
    executed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS ix_copilot_action_plans_thread_created
    ON public.copilot_action_plans (thread_id, created_at DESC);

-- Lock down new tables from Supabase PostgREST anon/authenticated roles
DO $$
DECLARE
    tbl TEXT;
BEGIN
    FOREACH tbl IN ARRAY ARRAY['copilot_memories', 'copilot_skills', 'copilot_action_plans'] LOOP
        BEGIN
            EXECUTE format('REVOKE ALL PRIVILEGES ON TABLE public.%I FROM anon, authenticated', tbl);
        EXCEPTION WHEN undefined_object THEN
            NULL;
        END;
        EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY', tbl);
    END LOOP;
END $$;

COMMIT;
