-- 139_quote_insurer_logo_override.sql
-- Additive schema update for per-quote insurer logo overrides on Comparison & Quotations.
-- Allows staff to set a Studio/stored logo, a quote-scoped uploaded logo, or custom text badge
-- per comparison entry / quotation session without mutating global Studio InsuranceCompany logos.

-- 1. Add nullable JSONB logo_override column on tenure_comparison_entries
ALTER TABLE public.tenure_comparison_entries
    ADD COLUMN IF NOT EXISTS logo_override JSONB NULL;

COMMENT ON COLUMN public.tenure_comparison_entries.logo_override IS
    'Optional per-quote logo override: NULL (default Studio), {"mode":"asset","asset_id":"<uuid>","source":"studio|upload","label":"..."}, or {"mode":"text","text":"..."}';

-- 2. Safely widen business_assets.asset_kind CHECK constraint to allow quote_custom_logo
DO $$
DECLARE
    r RECORD;
BEGIN
    FOR r IN
        SELECT c.conname
        FROM pg_constraint c
        WHERE c.conrelid = 'public.business_assets'::regclass
          AND c.contype = 'c'
          AND pg_get_constraintdef(c.oid) ILIKE '%asset_kind%'
    LOOP
        EXECUTE format('ALTER TABLE public.business_assets DROP CONSTRAINT %I', r.conname);
    END LOOP;

    ALTER TABLE public.business_assets
        ADD CONSTRAINT business_assets_asset_kind_check
        CHECK (asset_kind IN (
            'company_logo',
            'benefit_art',
            'template_art',
            'template_background',
            'decorative',
            'quote_custom_logo',
            'other'
        ));
END $$;
