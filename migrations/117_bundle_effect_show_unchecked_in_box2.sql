-- 117_bundle_effect_show_unchecked_in_box2.sql
-- Adds DB-driven `show_unchecked_in_box2` flag to `company_benefit_bundle_effects`
-- and enables it for STMB / Takaful Malaysia Motor PA Plus Plan 4 -> Unlimited Towing Assistance.

BEGIN;

ALTER TABLE public.company_benefit_bundle_effects
    ADD COLUMN IF NOT EXISTS show_unchecked_in_box2 BOOLEAN NOT NULL DEFAULT FALSE;

UPDATE public.company_benefit_bundle_effects eff
SET show_unchecked_in_box2 = TRUE,
    updated_at = NOW()
FROM public.company_benefit_bundle_tiers t
JOIN public.company_benefit_bundles b ON b.id = t.bundle_id
JOIN public.insurance_companies ic ON ic.id = b.company_id
JOIN public.benefit_concepts bc ON bc.concept_key = 'towing'
WHERE eff.tier_id = t.id
  AND eff.target_concept_id = bc.id
  AND ic.slug = 'takaful-malaysia'
  AND b.bundle_key = 'stmb-motor-pa-plus'
  AND t.tier_key = 'plan_4'
  AND eff.effect_type <> 'hide_from_box1';

COMMIT;
