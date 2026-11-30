-- 102_etiqa_dpp_english_only.sql
-- Idempotent forward migration:
-- Remove Mandarin/Chinese text from Etiqa Driver Passenger Protection (Plans 1-3)
-- catalog offerings, bundle tier display overrides, and any draft selection overrides
-- so all benefit titles and descriptions remain English-only.

BEGIN;

-- 1. Update Etiqa Driver Passenger Protection catalog_offerings label_override to English-only
UPDATE public.catalog_offerings co
SET label_override = 'Driver Passenger Protection',
    updated_at = NOW()
FROM public.benefit_catalog_revisions bcr,
     public.benefit_catalogs bc,
     public.insurance_companies ic,
     public.benefit_concepts bcon
WHERE co.catalog_revision_id = bcr.id
  AND bcr.catalog_id = bc.id
  AND bc.company_id = ic.id
  AND co.concept_id = bcon.id
  AND LOWER(COALESCE(ic.slug, '')) = 'etiqa'
  AND bcon.concept_key = 'driver-passenger-protector'
  AND (
      co.label_override ~ '[一-龥]'
      OR co.label_override LIKE '%意外%'
  );

-- 2. Update Etiqa Driver Passenger Protection bundle tiers (Plans 1-3) to English-only titles & descriptions
UPDATE public.company_benefit_bundle_tiers t
SET display_title = CASE t.tier_key
        WHEN 'plan_1' THEN 'Driver Passenger Protection Plan 1'
        WHEN 'plan_2' THEN 'Driver Passenger Protection Plan 2'
        WHEN 'plan_3' THEN 'Driver Passenger Protection Plan 3'
        ELSE t.display_title
    END,
    display_description = CASE t.tier_key
        WHEN 'plan_1' THEN E'Death and Disability - RM 15,000 / Passenger\nMedical Expenses - RM 500 / Passenger\nFuneral Expenses - RM 1,000 / Passenger'
        WHEN 'plan_2' THEN E'Death and Disability - RM 30,000 / Passenger\nMedical Expenses - RM 1,000 / Passenger\nFuneral Expenses - RM 1,000 / Passenger'
        WHEN 'plan_3' THEN E'Death and Disability - RM 50,000 / Passenger\nMedical Expenses - RM 1,500 / Passenger\nFuneral Expenses - RM 1,000 / Passenger'
        ELSE t.display_description
    END,
    updated_at = NOW()
FROM public.company_benefit_bundles b
WHERE t.bundle_id = b.id
  AND b.bundle_key = 'etiqa-driver-passenger-protection'
  AND t.tier_key IN ('plan_1', 'plan_2', 'plan_3');

-- 3. Defensively clear any Chinese label_override on Etiqa Driver Passenger Protection draft_benefit_selections
UPDATE public.draft_benefit_selections dbs
SET label_override = NULL
FROM public.quotation_drafts qd,
     public.insurance_companies ic,
     public.benefit_concepts bcon
WHERE dbs.draft_id = qd.id
  AND qd.company_id = ic.id
  AND dbs.concept_id = bcon.id
  AND LOWER(COALESCE(ic.slug, '')) = 'etiqa'
  AND bcon.concept_key = 'driver-passenger-protector'
  AND (
      dbs.label_override ~ '[一-龥]'
      OR dbs.label_override LIKE '%意外%'
  );

COMMIT;
