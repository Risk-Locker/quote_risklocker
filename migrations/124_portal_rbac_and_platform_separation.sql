-- 124_portal_rbac_and_platform_separation.sql
-- Multi-portal RBAC matrix: separates platform identity/security from per-portal access
-- ('motor', 'non_motor') with explicit 'none' (hidden), 'staff', and 'admin' roles.

CREATE TABLE IF NOT EXISTS public.user_portal_roles (
    id UUID PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
    portal_key VARCHAR(32) NOT NULL CHECK (portal_key IN ('motor', 'non_motor')),
    portal_role VARCHAR(32) NOT NULL CHECK (portal_role IN ('none', 'staff', 'admin')),
    granted_by UUID REFERENCES public.users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_user_portal_roles_user_portal UNIQUE (user_id, portal_key)
);

CREATE INDEX IF NOT EXISTS idx_user_portal_roles_user_id
    ON public.user_portal_roles (user_id);

ALTER TABLE public.user_portal_roles ENABLE ROW LEVEL SECURITY;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        REVOKE ALL PRIVILEGES ON TABLE public.user_portal_roles FROM anon;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        REVOKE ALL PRIVILEGES ON TABLE public.user_portal_roles FROM authenticated;
    END IF;
END
$$;

-- Day-1 backfill: existing users initially receive matching role access for both portals
-- (admins/devs can then hide Motor, hide Non-Motor, or hide both per user in /settings/users).
INSERT INTO public.user_portal_roles (id, user_id, portal_key, portal_role, created_at, updated_at)
SELECT
    (
        substr(md5(u.id::text || ':motor'), 1, 8) || '-' ||
        substr(md5(u.id::text || ':motor'), 9, 4) || '-' ||
        '4' || substr(md5(u.id::text || ':motor'), 14, 3) || '-' ||
        'a' || substr(md5(u.id::text || ':motor'), 18, 3) || '-' ||
        substr(md5(u.id::text || ':motor'), 21, 12)
    )::uuid,
    u.id,
    'motor',
    CASE WHEN LOWER(u.role) IN ('dev', 'admin') THEN 'admin' ELSE 'staff' END,
    NOW(),
    NOW()
FROM public.users u
ON CONFLICT (user_id, portal_key) DO NOTHING;

INSERT INTO public.user_portal_roles (id, user_id, portal_key, portal_role, created_at, updated_at)
SELECT
    (
        substr(md5(u.id::text || ':non_motor'), 1, 8) || '-' ||
        substr(md5(u.id::text || ':non_motor'), 9, 4) || '-' ||
        '4' || substr(md5(u.id::text || ':non_motor'), 14, 3) || '-' ||
        'a' || substr(md5(u.id::text || ':non_motor'), 18, 3) || '-' ||
        substr(md5(u.id::text || ':non_motor'), 21, 12)
    )::uuid,
    u.id,
    'non_motor',
    CASE WHEN LOWER(u.role) IN ('dev', 'admin') THEN 'admin' ELSE 'staff' END,
    NOW(),
    NOW()
FROM public.users u
ON CONFLICT (user_id, portal_key) DO NOTHING;
