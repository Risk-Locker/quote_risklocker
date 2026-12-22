-- 007_non_motor_studio_templates_and_memory.sql
-- Universal Non-Motor Studio: separated insurance classes, section/row template builder,
-- class-scoped peril/clause rules, insurer profiles, learned patterns, and session blueprint overrides.

UPDATE public.non_motor_portal_meta
SET schema_stage = 'studio_v5',
    updated_at = NOW(),
    notes = 'Non-Motor Studio classes, dynamic section/row templates, class-scoped clause rules, insurer profiles & learned patterns active.'
WHERE id = 1;

CREATE TABLE IF NOT EXISTS public.nm_insurance_classes (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    slug VARCHAR(64) NOT NULL UNIQUE,
    name VARCHAR(120) NOT NULL,
    category_group VARCHAR(60) NOT NULL DEFAULT 'commercial',
    description TEXT NOT NULL DEFAULT '',
    detection_hints JSONB NOT NULL DEFAULT '[]'::jsonb,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    display_order INTEGER NOT NULL DEFAULT 100,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_nm_insurance_classes_order
    ON public.nm_insurance_classes (display_order, slug);

CREATE TABLE IF NOT EXISTS public.nm_template_sections (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    class_id UUID NOT NULL REFERENCES public.nm_insurance_classes(id) ON DELETE CASCADE,
    slug VARCHAR(64) NOT NULL,
    title VARCHAR(140) NOT NULL,
    section_kind VARCHAR(32) NOT NULL DEFAULT 'scalar_fields',
    display_order INTEGER NOT NULL DEFAULT 10,
    default_collapsed BOOLEAN NOT NULL DEFAULT FALSE,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_nm_template_sections_class_slug UNIQUE (class_id, slug),
    CONSTRAINT nm_template_sections_kind_check
        CHECK (section_kind IN ('scalar_fields', 'itemized_table', 'perils_clauses', 'excesses', 'financials', 'endorsements'))
);

CREATE INDEX IF NOT EXISTS idx_nm_template_sections_class_order
    ON public.nm_template_sections (class_id, display_order);

CREATE TABLE IF NOT EXISTS public.nm_template_rows (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    section_id UUID NOT NULL REFERENCES public.nm_template_sections(id) ON DELETE CASCADE,
    field_key VARCHAR(80) NOT NULL,
    label VARCHAR(160) NOT NULL,
    value_type VARCHAR(24) NOT NULL DEFAULT 'text',
    is_must_check BOOLEAN NOT NULL DEFAULT FALSE,
    compare_mode VARCHAR(32) NOT NULL DEFAULT 'semantic',
    hide_when_empty BOOLEAN NOT NULL DEFAULT TRUE,
    ai_extraction_hint TEXT NOT NULL DEFAULT '',
    display_order INTEGER NOT NULL DEFAULT 10,
    is_system BOOLEAN NOT NULL DEFAULT FALSE,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_nm_template_rows_section_key UNIQUE (section_id, field_key),
    CONSTRAINT nm_template_rows_value_type_check
        CHECK (value_type IN ('text', 'money', 'date_period', 'percentage', 'list')),
    CONSTRAINT nm_template_rows_compare_mode_check
        CHECK (compare_mode IN ('semantic', 'money_delta', 'period_continuity', 'address', 'party', 'expected_diff', 'exact'))
);

CREATE INDEX IF NOT EXISTS idx_nm_template_rows_section_order
    ON public.nm_template_rows (section_id, display_order);

CREATE TABLE IF NOT EXISTS public.nm_insurer_profiles (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    slug VARCHAR(64) NOT NULL UNIQUE,
    name VARCHAR(160) NOT NULL,
    aliases JSONB NOT NULL DEFAULT '[]'::jsonb,
    producer_hints JSONB NOT NULL DEFAULT '[]'::jsonb,
    layout_notes TEXT NOT NULL DEFAULT '',
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS public.nm_learned_patterns (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    insurer_profile_id UUID NULL REFERENCES public.nm_insurer_profiles(id) ON DELETE SET NULL,
    class_id UUID NULL REFERENCES public.nm_insurance_classes(id) ON DELETE SET NULL,
    producer_signature VARCHAR(160) NOT NULL DEFAULT '',
    pattern_type VARCHAR(32) NOT NULL DEFAULT 'field_hint',
    field_key VARCHAR(80) NULL,
    title VARCHAR(180) NOT NULL,
    instruction TEXT NOT NULL,
    sample_evidence JSONB NOT NULL DEFAULT '{}'::jsonb,
    status VARCHAR(24) NOT NULL DEFAULT 'approved',
    created_by_email VARCHAR(255) NULL,
    approved_by_email VARCHAR(255) NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT nm_learned_patterns_type_check
        CHECK (pattern_type IN ('layout_map', 'field_hint', 'clause_alias', 'correction_example')),
    CONSTRAINT nm_learned_patterns_status_check
        CHECK (status IN ('pending_review', 'approved', 'rejected'))
);

CREATE INDEX IF NOT EXISTS idx_nm_learned_patterns_scope
    ON public.nm_learned_patterns (insurer_profile_id, class_id, status);

ALTER TABLE public.nm_clause_rules
    ADD COLUMN IF NOT EXISTS class_id UUID NULL REFERENCES public.nm_insurance_classes(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS insurer_slug VARCHAR(64) NULL;

DROP INDEX IF EXISTS public.uq_nm_clause_rules_norm_code;

CREATE INDEX IF NOT EXISTS idx_nm_clause_rules_norm_code
    ON public.nm_clause_rules (normalized_code);

CREATE INDEX IF NOT EXISTS idx_nm_clause_rules_class_id
    ON public.nm_clause_rules (class_id);

CREATE UNIQUE INDEX IF NOT EXISTS uq_nm_clause_rules_scope_code
    ON public.nm_clause_rules (COALESCE(class_id::text, ''), COALESCE(insurer_slug, ''), normalized_code);

ALTER TABLE public.nm_sessions
    ADD COLUMN IF NOT EXISTS class_ids JSONB NOT NULL DEFAULT '[]'::jsonb,
    ADD COLUMN IF NOT EXISTS row_overrides JSONB NOT NULL DEFAULT '{}'::jsonb,
    ADD COLUMN IF NOT EXISTS final_locked_at TIMESTAMPTZ NULL,
    ADD COLUMN IF NOT EXISTS final_locked_by VARCHAR(160) NULL;

-- Seed 9 separated Malaysian commercial Non-Motor insurance classes (idempotent)
INSERT INTO public.nm_insurance_classes (slug, name, category_group, description, detection_hints, display_order)
VALUES
    ('fire', 'Fire / Property', 'property', 'Fire, Fire Premier 365, Enhanced Fire, Fire Consequential Loss & Legal Shield.', '["fire premier","fire material damage","fire 365","enhanced fire protection","fire insurance","fire takaful","kebakaran","piam code"]'::jsonb, 10),
    ('burglary', 'Burglary & Theft', 'crime', 'Commercial Burglary, Theft, Hold-Up / Armed Robbery & First Loss policies.', '["burglary","theft section limit","bgpw","bgsac","bg008","hold up / armed robbery","first loss"]'::jsonb, 20),
    ('car', 'Contractors'' All Risks (CAR)', 'engineering', 'Construction works, Contract Works Material Damage (Sec I) & Third Party Liability (Sec II).', '["contractors all risks","contractor''s all risk","contract works","takaful semua risiko kontraktor","total contract value"]'::jsonb, 30),
    ('ear', 'Erection All Risks (EAR)', 'engineering', 'Machinery/plant erection, installation, testing & commissioning engineering risks.', '["erection all risks","erection all risk","testing and commissioning"]'::jsonb, 40),
    ('workmens_comp', 'Workmen''s Compensation / EL', 'liability', 'Workmen''s Compensation, Employer''s Liability, Common Law Limit & wage rolls.', '["workmen''s compensation","workmen compensation","employer liability","common law limit","wca"]'::jsonb, 50),
    ('machinery_all_risks', 'Machinery / All Risks', 'engineering', 'Scheduled machinery, equipment, All Risks & plant policies.', '["machinery breakdown","all risks section","plant and machinery","equipment all risks"]'::jsonb, 60),
    ('public_liability', 'Public / General Liability', 'liability', 'Public Liability, Combined GL, bodily injury & third-party property damage.', '["public liability","combined gl","general liability","limit of indemnity"]'::jsonb, 70),
    ('fidelity_guarantee', 'Fidelity Guarantee', 'crime', 'Employee dishonesty, fraud, loss caused by unidentifiable employees & audit fees.', '["fidelity guarantee","fg001","fgpw","unidentifiable employees"]'::jsonb, 80),
    ('plate_glass', 'Plate Glass', 'property', 'Fixed glass, shopfront glass breakage & lettering.', '["plate glass","shopfront glass"]'::jsonb, 90)
ON CONFLICT (slug) DO NOTHING;

-- Backfill existing Fire clause rules to the Fire class (leaving global rules un-scoped)
UPDATE public.nm_clause_rules
SET class_id = (SELECT id FROM public.nm_insurance_classes WHERE slug = 'fire')
WHERE class_id IS NULL
  AND (
    normalized_code LIKE 'FP%'
    OR normalized_code LIKE 'FC%'
    OR normalized_code LIKE 'FW%'
    OR normalized_code LIKE 'FEA%'
    OR normalized_code LIKE 'F-PL%'
    OR normalized_code LIKE 'P0%'
  );

-- Seed 8 insurer/generator profiles discovered from the 81-PDF forensic scan
INSERT INTO public.nm_insurer_profiles (slug, name, aliases, producer_hints, layout_notes)
VALUES
    ('liberty', 'Liberty General Insurance', '["Liberty Insurance","AmGeneral","Kurnia","AmAssurance"]'::jsonb, '["PDFium","iText 7","PyPDF2","Microsoft Excel","Microsoft: Print To PDF"]'::jsonb, '3 formats: Modern bilingual portal (Helvetica), Legacy mainframe Courier (endorsements p.1-2, invoice LAST page), and Excel dual-class quotes (CAR+WC, EAR+WC).'),
    ('qbe', 'QBE Insurance (Malaysia)', '["QBE","QBE Malaysia"]'::jsonb, '["OpenText Exstream","Adobe Acrobat Pro DC"]'::jsonb, 'SME Business Insurance Solution has a Page 2 Cover Section Yes/No selector grid; strictly ignore unselected No sections. Uses proprietary Stag Sans font.'),
    ('stmb', 'Syarikat Takaful Malaysia (STMB)', '["STMB","Takaful Malaysia","STMAB"]'::jsonb, '["Skia/PDF","Developer Express"]'::jsonb, 'Takaful wording: Participant = Insured, Sum Covered = Sum Insured, Total Contribution = Gross Premium, Certificate No. = Policy No. Debit Note p.4, 31p wording tail.'),
    ('etiqa', 'Etiqa General Takaful', '["Etiqa","Etiqa Takaful"]'::jsonb, '["pdfgen","iText 1.3"]'::jsonb, 'Takaful bilingual schedules with occasional intentionally blank separator pages (p.2).'),
    ('tune', 'Tune Protect Malaysia', '["Tune Insurance","Tune Protect"]'::jsonb, '["PyPDF2","PDFium"]'::jsonb, 'Burglary schedules with long multi-page schedule/conditions sections.'),
    ('generali', 'Generali Insurance Malaysia', '["Generali","AXA Affin","MPI Generali"]'::jsonb, '["DocuCentre"]'::jsonb, 'Legacy/office scans frequently lack embedded text layer — Vision extraction mandatory.'),
    ('msig', 'MSIG Insurance (Malaysia)', '["MSIG"]'::jsonb, '["Image Conversion Plug-in"]'::jsonb, 'Often supplied as scanned quotation image PDFs — Vision extraction mandatory.'),
    ('ucd', 'UCD GIS Agency Software', '["UCD","ucdsoftware.com.my"]'::jsonb, '["Acrobat Distiller","Developer Express"]'::jsonb, 'On-prem agency desktop software generating clean typed ArialMT invoices, quotations & official receipts (1.00 spans/line).')
ON CONFLICT (slug) DO NOTHING;

-- Lock down direct PostgREST access matching prior Non-Motor migrations (vanilla PG + Supabase safe)
ALTER TABLE public.nm_insurance_classes ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.nm_template_sections ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.nm_template_rows ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.nm_insurer_profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.nm_learned_patterns ENABLE ROW LEVEL SECURITY;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        REVOKE ALL PRIVILEGES ON TABLE public.nm_insurance_classes, public.nm_template_sections, public.nm_template_rows, public.nm_insurer_profiles, public.nm_learned_patterns FROM anon;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        REVOKE ALL PRIVILEGES ON TABLE public.nm_insurance_classes, public.nm_template_sections, public.nm_template_rows, public.nm_insurer_profiles, public.nm_learned_patterns FROM authenticated;
    END IF;
END
$$;
