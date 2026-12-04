-- 112_whatsapp_teaser_templates_and_confirmed.sql
-- WhatsApp Teaser Studio: cross-ledger reusable teaser templates (personal & team, single & multi)
-- and per-comparison confirmed/locked teaser snapshots.

CREATE TABLE IF NOT EXISTS public.whatsapp_teaser_templates (
    id UUID PRIMARY KEY,
    name VARCHAR(80) NOT NULL,
    description VARCHAR(240),
    quote_mode VARCHAR(16) NOT NULL DEFAULT 'both',
    scope VARCHAR(16) NOT NULL DEFAULT 'team',
    created_by_user_id UUID REFERENCES public.users(id) ON DELETE SET NULL,
    is_default_single BOOLEAN NOT NULL DEFAULT FALSE,
    is_default_multi BOOLEAN NOT NULL DEFAULT FALSE,
    render_mode VARCHAR(16) NOT NULL DEFAULT 'hybrid',
    template_body TEXT NOT NULL,
    entry_block_body TEXT NOT NULL DEFAULT '',
    style_config JSONB NOT NULL DEFAULT '{}'::jsonb,
    example_output TEXT,
    usage_count INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at TIMESTAMPTZ,
    purge_after TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS ix_wa_teaser_templates_scope_user
    ON public.whatsapp_teaser_templates (scope, created_by_user_id)
    WHERE deleted_at IS NULL;

CREATE UNIQUE INDEX IF NOT EXISTS uq_wa_teaser_team_default_single
    ON public.whatsapp_teaser_templates (scope)
    WHERE scope = 'team' AND is_default_single = TRUE AND deleted_at IS NULL;

CREATE UNIQUE INDEX IF NOT EXISTS uq_wa_teaser_team_default_multi
    ON public.whatsapp_teaser_templates (scope)
    WHERE scope = 'team' AND is_default_multi = TRUE AND deleted_at IS NULL;

CREATE UNIQUE INDEX IF NOT EXISTS uq_wa_teaser_personal_default_single
    ON public.whatsapp_teaser_templates (created_by_user_id)
    WHERE scope = 'personal' AND is_default_single = TRUE AND deleted_at IS NULL;

CREATE UNIQUE INDEX IF NOT EXISTS uq_wa_teaser_personal_default_multi
    ON public.whatsapp_teaser_templates (created_by_user_id)
    WHERE scope = 'personal' AND is_default_multi = TRUE AND deleted_at IS NULL;

CREATE TABLE IF NOT EXISTS public.tenure_whatsapp_teasers (
    tenure_id UUID PRIMARY KEY REFERENCES public.insurance_tenures(id) ON DELETE CASCADE,
    teaser_text TEXT NOT NULL,
    quote_mode VARCHAR(16) NOT NULL DEFAULT 'multi',
    selected_entry_ids JSONB NOT NULL DEFAULT '[]'::jsonb,
    template_id UUID REFERENCES public.whatsapp_teaser_templates(id) ON DELETE SET NULL,
    builtin_style_id VARCHAR(48),
    options_snapshot JSONB NOT NULL DEFAULT '{}'::jsonb,
    pricing_fingerprint VARCHAR(64) NOT NULL,
    source_mode VARCHAR(24) NOT NULL DEFAULT 'deterministic',
    confirmed_by_user_id UUID REFERENCES public.users(id) ON DELETE SET NULL,
    confirmed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS ix_tenure_whatsapp_teasers_template_id
    ON public.tenure_whatsapp_teasers (template_id);

ALTER TABLE public.whatsapp_teaser_templates ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.tenure_whatsapp_teasers ENABLE ROW LEVEL SECURITY;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        REVOKE ALL PRIVILEGES ON TABLE public.whatsapp_teaser_templates FROM anon;
        REVOKE ALL PRIVILEGES ON TABLE public.tenure_whatsapp_teasers FROM anon;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        REVOKE ALL PRIVILEGES ON TABLE public.whatsapp_teaser_templates FROM authenticated;
        REVOKE ALL PRIVILEGES ON TABLE public.tenure_whatsapp_teasers FROM authenticated;
    END IF;
END $$;
