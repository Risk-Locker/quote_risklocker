-- 002_non_motor_sessions_and_documents.sql
-- Isolated Non-Motor comparison sessions & 3-slot PDF documents.
-- Runs strictly against rl_nonmotor (never touches the primary/Motor database).

UPDATE public.non_motor_portal_meta
SET schema_stage = 'sessions_v1',
    updated_at = NOW(),
    notes = 'Isolated Non-Motor sessions & 3-slot comparison documents active.'
WHERE id = 1;

CREATE TABLE IF NOT EXISTS public.nm_sessions (
    id UUID PRIMARY KEY,
    title VARCHAR(200) NOT NULL DEFAULT 'Untitled Session',
    policy_class VARCHAR(80) NULL,
    notes TEXT NOT NULL DEFAULT '',
    status VARCHAR(32) NOT NULL DEFAULT 'draft'
        CHECK (status IN ('draft', 'in_progress', 'completed', 'archived')),
    created_by_user_id VARCHAR(64) NULL,
    created_by_email VARCHAR(255) NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at TIMESTAMPTZ NULL
);

CREATE TABLE IF NOT EXISTS public.nm_session_documents (
    id UUID PRIMARY KEY,
    session_id UUID NOT NULL REFERENCES public.nm_sessions(id) ON DELETE CASCADE,
    slot VARCHAR(32) NOT NULL
        CHECK (slot IN ('existing_policy', 'renewal_quotation', 'renewal_policy')),
    original_filename VARCHAR(255) NOT NULL,
    storage_bucket VARCHAR(120) NOT NULL,
    object_key VARCHAR(512) NOT NULL,
    file_size_bytes INTEGER NOT NULL DEFAULT 0 CHECK (file_size_bytes >= 0),
    sha256 VARCHAR(64) NOT NULL,
    page_count INTEGER NOT NULL DEFAULT 0 CHECK (page_count >= 0),
    extraction_status VARCHAR(32) NOT NULL DEFAULT 'uploaded'
        CHECK (extraction_status IN ('uploaded', 'extracting', 'ready', 'failed')),
    extraction_error TEXT NULL,
    extracted_payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    extraction_meta JSONB NOT NULL DEFAULT '{}'::jsonb,
    uploaded_by_user_id VARCHAR(64) NULL,
    uploaded_by_email VARCHAR(255) NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at TIMESTAMPTZ NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_nm_session_documents_active_slot
    ON public.nm_session_documents (session_id, slot)
    WHERE deleted_at IS NULL;

CREATE INDEX IF NOT EXISTS idx_nm_sessions_active_updated
    ON public.nm_sessions (updated_at DESC)
    WHERE deleted_at IS NULL;

CREATE INDEX IF NOT EXISTS idx_nm_session_documents_active_session
    ON public.nm_session_documents (session_id)
    WHERE deleted_at IS NULL;

ALTER TABLE public.nm_sessions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.nm_session_documents ENABLE ROW LEVEL SECURITY;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        REVOKE ALL PRIVILEGES ON TABLE public.nm_sessions FROM anon;
        REVOKE ALL PRIVILEGES ON TABLE public.nm_session_documents FROM anon;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        REVOKE ALL PRIVILEGES ON TABLE public.nm_sessions FROM authenticated;
        REVOKE ALL PRIVILEGES ON TABLE public.nm_session_documents FROM authenticated;
    END IF;
END
$$;
