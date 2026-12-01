-- 105_comparison_remarks.sql
-- Add dedicated comparison_remarks column on insurance_tenures for quick
-- side-by-side remarks in the Marketing Comparison workspace.

ALTER TABLE public.insurance_tenures
ADD COLUMN IF NOT EXISTS comparison_remarks TEXT;
