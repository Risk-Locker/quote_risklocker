-- 126_vehicle_ownership_and_wob_towing_cleanup.sql
-- 1. Separate vehicle ownership ('Private' | 'Company') on tracked_vehicles so Category and Ownership are cleanly orthogonal.
-- 2. Repair historical motorcycles misclassified as Lorry/Commercial BEFORE backfilling ownership_type so private motorcycles are not marked Company.
-- 3. Backfill ownership_type ('Private' | 'Company') on tracked_vehicles.
-- 4. Default tenure_comparison_entries.towing_limit to 'Not Included' (never 'Unlimited').
-- 5. Normalize legacy WOB percentage strings ('Yes (0%)' -> 'Yes', 'No (15%..40%)' -> 'No', 'N/A*' -> 'Not Applicable') and clear betterment_rate.
-- 6. Force non-overridden Motorcycle/Lorry comparison rows to Towing='Not Included' and WOB='Not Applicable' (plus TPO/TPFT WOB='Not Applicable').

ALTER TABLE public.tracked_vehicles
    ADD COLUMN IF NOT EXISTS ownership_type VARCHAR(20) DEFAULT NULL;

ALTER TABLE public.tracked_vehicles
    DROP CONSTRAINT IF EXISTS chk_tracked_vehicles_ownership_type;

ALTER TABLE public.tracked_vehicles
    ADD CONSTRAINT chk_tracked_vehicles_ownership_type
    CHECK (ownership_type IS NULL OR ownership_type IN ('Private', 'Company'));

-- Repair obvious historical motorcycles saved as Lorry/Commercial BEFORE backfilling ownership_type
UPDATE public.tracked_vehicles tv
SET vehicle_type = CASE
    WHEN COALESCE(tv.ownership_type, '') = 'Company'
      OR EXISTS (
          SELECT 1
          FROM public.customer_accounts ca
          WHERE ca.id = tv.customer_id
            AND LOWER(COALESCE(ca.entity_type, '')) = 'corporate'
      )
    THEN 'CompanyMotorcycle'
    ELSE 'Motorcycle'
END
WHERE tv.vehicle_type IN ('Lorry', 'Commercial', 'Truck')
  AND (COALESCE(tv.car_brand, '') || ' ' || COALESCE(tv.car_model, '')) ~* '\y(YAMAHA|MODENAS|SYM|KAWASAKI|VESPA|DUCATI|BENELLI|KTM|APRILIA|HARLEY|CFMOTO|QJMOTOR|AVETA|EX5|Y15|Y16|LC135|NVX|NMAX|XMAX|RS150|RS-X|VARIO|WAVE|DASH|KRISS|ELEGAN|VF3I)\y'
  AND COALESCE(tv.engine_cc, '') !~* '\y(KG|TON|TONNE|MT|BDM|BTM)\y';

-- Backfill ownership_type where NULL
UPDATE public.tracked_vehicles tv
SET ownership_type = 'Company'
WHERE tv.ownership_type IS NULL
  AND (
      tv.vehicle_type IN ('CompanyCar', 'CompanyMotorcycle', 'Lorry', 'Truck', 'Commercial', 'EVCommercial')
      OR EXISTS (
          SELECT 1
          FROM public.customer_accounts ca
          WHERE ca.id = tv.customer_id
            AND LOWER(COALESCE(ca.entity_type, '')) = 'corporate'
      )
  );

UPDATE public.tracked_vehicles
SET ownership_type = 'Private'
WHERE ownership_type IS NULL
  AND vehicle_type IN ('Car', 'NonSaloonCar', 'Motorcycle', 'EVSaloonCar', 'EVNonSaloonCar', 'EVMotorcycle');

-- Update default on towing_limit column
ALTER TABLE public.tenure_comparison_entries
    ALTER COLUMN towing_limit SET DEFAULT 'Not Included';

-- Clean legacy WOB percentage strings on all comparison entries
UPDATE public.tenure_comparison_entries
SET betterment_display = 'Yes',
    betterment_rate = NULL
WHERE betterment_display IS NOT NULL
  AND LOWER(TRIM(betterment_display)) LIKE 'yes%';

UPDATE public.tenure_comparison_entries
SET betterment_display = 'Not Applicable',
    waiver_betterment = FALSE,
    betterment_rate = NULL
WHERE betterment_display IS NOT NULL
  AND LOWER(TRIM(betterment_display)) IN ('n/a', 'n/a (third party)', 'not applicable', 'not_applicable');

UPDATE public.tenure_comparison_entries
SET betterment_display = 'No',
    waiver_betterment = FALSE,
    betterment_rate = NULL
WHERE betterment_display IS NOT NULL
  AND (
      LOWER(TRIM(betterment_display)) ~ '^no\s*\(\d'
      OR LOWER(TRIM(betterment_display)) = 'no'
  );

-- Clear any lingering betterment_rate values
UPDATE public.tenure_comparison_entries
SET betterment_rate = NULL
WHERE betterment_rate IS NOT NULL;

-- Set Towing = 'Not Included' on non-overridden Motorcycle & Lorry comparison entries
UPDATE public.tenure_comparison_entries tce
SET towing_limit = 'Not Included',
    towing_km = 'Not Included'
FROM public.insurance_tenures it
JOIN public.tracked_vehicles tv ON tv.id = it.tracked_vehicle_id
WHERE tce.tenure_id = it.id
  AND tv.vehicle_type IN ('Motorcycle', 'CompanyMotorcycle', 'EVMotorcycle', 'Lorry', 'Truck', 'Commercial', 'EVCommercial')
  AND NOT (COALESCE(tce.manual_overrides::jsonb, '[]'::jsonb) ? 'towing_limit')
  AND NOT (COALESCE(tce.manual_overrides::jsonb, '[]'::jsonb) ? 'towing_km');

-- Set WOB = 'Not Applicable' on non-overridden Motorcycle/Lorry OR TPO/TPFT comparison entries
UPDATE public.tenure_comparison_entries tce
SET waiver_betterment = FALSE,
    betterment_rate = NULL,
    betterment_display = 'Not Applicable'
FROM public.insurance_tenures it
LEFT JOIN public.tracked_vehicles tv ON tv.id = it.tracked_vehicle_id
WHERE tce.tenure_id = it.id
  AND (
      tv.vehicle_type IN ('Motorcycle', 'CompanyMotorcycle', 'EVMotorcycle', 'Lorry', 'Truck', 'Commercial', 'EVCommercial')
      OR LOWER(COALESCE(it.coverage_type, '')) ~ '(third party|tpft|tpo)'
  )
  AND NOT (COALESCE(tce.manual_overrides::jsonb, '[]'::jsonb) ? 'waiver_betterment');
