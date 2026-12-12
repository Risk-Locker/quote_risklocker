-- 129_comparison_extra_addons_and_bundles.sql
-- Additive columns for DB-driven per-insurer Comparison Extra Add-ons,
-- tenure-scoped custom add-on definitions, and insurer Bundle/PA Plan Tier selection.

ALTER TABLE public.insurance_tenures
    ADD COLUMN IF NOT EXISTS comparison_addon_config JSONB NOT NULL DEFAULT '{}'::jsonb;

ALTER TABLE public.tenure_comparison_entries
    ADD COLUMN IF NOT EXISTS selected_bundle JSONB DEFAULT NULL;
