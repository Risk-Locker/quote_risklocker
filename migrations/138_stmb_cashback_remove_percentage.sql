-- 138_stmb_cashback_remove_percentage.sql
-- Idempotent forward-only migration:
-- Remove percentage text ("15%" / "Up to 15-50%") strictly from STMB (Takaful Malaysia)
-- `Non-Claim Cashback` (`cashback-no-claim`) benefit across:
--   1. public.company_benefit_configs (baseline_description)
--   2. public.catalog_offerings (label_override & description_override)
--   3. public.draft_benefit_selections (non-manual label_override)
-- Does NOT touch Etiqa, any other insurer, or any other STMB benefit.

BEGIN;

-- 1. STMB company_benefit_configs.baseline_description
UPDATE public.company_benefit_configs cbc
SET baseline_description = 'Surplus cashback return if no claims are incurred during the year.',
    updated_at = NOW()
FROM public.insurance_companies ic,
     public.benefit_concepts bc
WHERE cbc.company_id = ic.id
  AND cbc.concept_id = bc.id
  AND ic.slug = 'takaful-malaysia'
  AND bc.concept_key = 'cashback-no-claim'
  AND COALESCE(cbc.baseline_description, '') ~* '(\mup\s+to\s+)?15(\s*[-–]\s*50)?\s*%';

-- 2a. STMB catalog_offerings.label_override ("Non-Claim Cashback (15%)" -> "Non-Claim Cashback")
UPDATE public.catalog_offerings co
SET label_override = 'Non-Claim Cashback',
    updated_at = NOW()
FROM public.benefit_catalog_revisions bcr,
     public.benefit_catalogs bcat,
     public.insurance_companies ic,
     public.benefit_concepts bc
WHERE co.catalog_revision_id = bcr.id
  AND bcr.catalog_id = bcat.id
  AND bcat.company_id = ic.id
  AND co.concept_id = bc.id
  AND ic.slug = 'takaful-malaysia'
  AND bc.concept_key = 'cashback-no-claim'
  AND COALESCE(co.label_override, '') ~* '15\s*%';

-- 2b. STMB catalog_offerings.description_override
UPDATE public.catalog_offerings co
SET description_override = 'Surplus cashback return if no claims are incurred during the year.',
    updated_at = NOW()
FROM public.benefit_catalog_revisions bcr,
     public.benefit_catalogs bcat,
     public.insurance_companies ic,
     public.benefit_concepts bc
WHERE co.catalog_revision_id = bcr.id
  AND bcr.catalog_id = bcat.id
  AND bcat.company_id = ic.id
  AND co.concept_id = bc.id
  AND ic.slug = 'takaful-malaysia'
  AND bc.concept_key = 'cashback-no-claim'
  AND COALESCE(co.description_override, '') ~* '(\mup\s+to\s+)?15(\s*[-–]\s*50)?\s*%';

-- 3. STMB draft_benefit_selections.label_override (non-manual selections only)
UPDATE public.draft_benefit_selections dbs
SET label_override = 'Non-Claim Cashback',
    updated_at = NOW()
FROM public.quotation_drafts qd,
     public.insurance_companies ic,
     public.benefit_concepts bc
WHERE dbs.draft_id = qd.id
  AND qd.company_id = ic.id
  AND dbs.concept_id = bc.id
  AND ic.slug = 'takaful-malaysia'
  AND bc.concept_key = 'cashback-no-claim'
  AND COALESCE(dbs.label_override, '') ~* '15\s*%'
  AND COALESCE(dbs.evidence_snapshot->>'manually_edited', 'false') <> 'true';

COMMIT;
