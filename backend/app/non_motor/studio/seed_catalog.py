"""Declarative Non-Motor Studio seed catalog derived from the 81-PDF forensic scan."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.non_motor.extraction.clause_classifier import normalize_clause_code
from app.non_motor.models import NonMotorClauseRule
from app.non_motor.studio_models import (
    NonMotorInsuranceClass,
    NonMotorInsurerProfile,
    NonMotorLearnedPattern,
    NonMotorTemplateRow,
    NonMotorTemplateSection,
)

# Row tuple: (field_key, label, value_type, is_must_check, compare_mode, hide_when_empty, ai_hint)
RowSpec = tuple[str, str, str, bool, str, bool, str]
SectionSpec = tuple[str, str, str, bool, list[RowSpec]]


def _universal_core_sections() -> list[SectionSpec]:
    return [
        (
            "identity", "Policy Identity & Parties", "scalar_fields", False,
            [
                ("insurer", "Insurer / Takaful Operator", "text", True, "party", False, "Extract insurer or Takaful operator name; renewal must match existing insurer unless explicitly switched."),
                ("policy_or_quote_no", "Policy / Quote / Cert No.", "text", False, "expected_diff", False, "Extract Policy, Quotation, e-Cover Note, or Takaful Certificate number."),
                ("policy_period", "Period of Insurance", "date_period", True, "period_continuity", False, "Extract PROPOSED renewal term for quotes; verify +1d continuity."),
                ("insured_name", "Insured / Participant", "text", True, "party", False, "Clean insured or Takaful participant legal name."),
                ("interested_parties", "Interested Parties / Chargee", "text", False, "party", True, "Bank, mortgagee, chargee, principal, or loss payee if printed."),
            ],
        ),
        (
            "financials", "Premium & Tax Breakdown", "financials", False,
            [
                ("gross_premium", "Gross Premium / Contribution", "money", True, "money_delta", False, "Total before SST/Service Tax and Stamp Duty."),
                ("discount_or_loading", "Discount / Rebate / Loading", "money", False, "money_delta", True, "Rebate, discount, or loading amount if printed."),
                ("service_tax_amount", "Service Tax (SST)", "money", False, "money_delta", True, "Malaysian SST applies to gross premium only, never stamp duty."),
                ("stamp_duty", "Stamp Duty", "money", False, "money_delta", False, "Statutory RM 10.00 stamp duty unless exempt."),
                ("total_due", "Total Due / Payable", "money", True, "money_delta", False, "Final amount payable after tax, stamp duty, and rounding adjustment."),
            ],
        ),
    ]


SEED_CLASSES: list[dict[str, Any]] = [
    {
        "slug": "fire", "name": "Fire / Property", "category_group": "property", "display_order": 10,
        "description": "Fire, Fire Premier 365, Enhanced Fire, Fire Consequential Loss & Legal Shield.",
        "detection_hints": ["fire premier", "fire material damage", "fire 365", "enhanced fire protection", "fire insurance", "fire takaful", "kebakaran", "piam code"],
        "sections": [
            ("risk_fire", "Fire Risk Details", "scalar_fields", False, [
                ("location_no", "Location No.", "text", True, "exact", True, "Printed risk location number (e.g. Location 1, Loc 01)."),
                ("situation_of_risk", "Situation of Risk", "text", True, "address", False, "Insured premises physical address."),
                ("construction_class", "Construction Class", "text", True, "semantic", False, "Construction classification (e.g. 1A, C1B)."),
                ("occupied_as", "Occupied As", "text", True, "semantic", False, "Premises occupancy/usage verbatim."),
                ("piam_code", "PIAM / Trade Code", "text", True, "exact", True, "Tariff/PIAM trade code and group if printed."),
                ("total_sum_insured", "Total Sum Insured", "money", True, "money_delta", False, "Combined property sum insured / sum covered."),
            ]),
            ("property_items", "Property Insured Items", "itemized_table", False, [
                ("coverage_items", "Itemized Property Schedule", "list", True, "semantic", False, "Extract numbered items (1.01, 1.02) with sum insured and basis."),
            ]),
            ("perils_fire", "Perils, Clauses & Warranties", "perils_clauses", False, [
                ("perils_covered", "Chargeable & Additional Perils", "list", True, "semantic", False, "Ticked/purchased perils ONLY (FP*, P*). Ignore unchecked checkbox rows."),
                ("clauses_and_warranties", "Clauses & Warranties", "list", False, "semantic", True, "FC*, FW*, FEA*, and exclusions."),
            ]),
            ("excesses_fire", "Excesses & Endorsements", "excesses", True, [
                ("excesses_and_deductibles", "Excesses / Deductibles", "list", False, "semantic", True, "Only excesses attached to covered perils."),
                ("endorsements", "Endorsements", "list", False, "semantic", True, "Chronological endorsements; latest amendment wins."),
            ]),
        ],
    },
    {
        "slug": "burglary", "name": "Burglary & Theft", "category_group": "crime", "display_order": 20,
        "description": "Commercial Burglary, Theft, Hold-Up / Armed Robbery & First Loss policies.",
        "detection_hints": ["burglary", "theft section limit", "bgpw", "bgsac", "bg008", "hold up / armed robbery", "first loss"],
        "sections": [
            ("risk_burglary", "Burglary Cover Details", "scalar_fields", False, [
                ("risk_location", "Premises / Risk Location", "text", True, "address", False, "Insured premises address for burglary cover."),
                ("cover_basis", "Cover Basis (First Loss / Full Value)", "text", True, "semantic", False, "Indicate First Loss or Full Value basis if printed."),
                ("total_sum_insured", "Total Sum Insured / Theft Limit", "money", True, "money_delta", False, "Overall burglary or theft section limit."),
                ("security_warranty", "Security Warranty / Alarm", "text", True, "semantic", True, "Burglar alarm, locks, guard, or CCTV conditions."),
                ("sub_limit_attractive", "Hold-Up / Attractive Items Sub-Limit", "money", False, "money_delta", True, "Sub-limit for full theft, cigarettes, or attractive items."),
            ]),
            ("burglary_items", "Stock & Contents Items", "itemized_table", False, [
                ("coverage_items", "Insured Stock / Contents", "list", True, "semantic", True, "Stock, contents, machinery, or cash-in-safe items."),
            ]),
            ("burglary_extensions", "Burglary Extensions & Warranties", "perils_clauses", False, [
                ("clauses_and_warranties", "Extensions & Clauses (BG*)", "list", True, "semantic", False, "BG008 Hold-Up, Key Clause, Vehicle Load, Misdescription, BGPW."),
                ("excesses_and_deductibles", "Excesses / Deductibles", "list", False, "semantic", True, "Any printed burglary/theft excess."),
            ]),
        ],
    },
    {
        "slug": "car", "name": "Contractors' All Risks (CAR)", "category_group": "engineering", "display_order": 30,
        "description": "Construction works, Contract Works Material Damage (Sec I) & Third Party Liability (Sec II).",
        "detection_hints": ["contractors all risks", "contractor's all risk", "contract works", "takaful semua risiko kontraktor", "total contract value"],
        "sections": [
            ("car_project", "Project & Parties", "scalar_fields", False, [
                ("contract_title", "Contract / Project Title", "text", True, "semantic", False, "Full construction project / renovation title."),
                ("contract_site", "Contract Site Location", "text", True, "address", False, "Project site address or lot number."),
                ("principal_name", "Principal / Employer", "text", True, "party", True, "Principal / landlord / project owner."),
                ("contractor_names", "Main & Sub-Contractors", "text", True, "party", False, "Main contractor and nominated/appointed sub-contractors."),
                ("maintenance_period", "Maintenance Period", "text", True, "semantic", False, "Defects liability / maintenance period duration (e.g. 12 months)."),
            ]),
            ("car_limits", "Section I & II Limits", "scalar_fields", False, [
                ("contract_works_si", "Sec I — Contract Works", "money", True, "money_delta", False, "Contract works value / material damage SI."),
                ("removal_of_debris", "Sec I — Removal of Debris", "money", False, "money_delta", True, "Debris removal sum insured."),
                ("professional_fees", "Sec I — Professional Fees", "money", False, "money_delta", True, "Architects/surveyors/engineers fees."),
                ("principal_existing_property", "Sec I — Existing Property", "money", False, "money_delta", True, "Principal's existing / surrounding property limit."),
                ("total_sum_insured", "Sec I — Total Contract Value (TCV)", "money", True, "money_delta", False, "Combined Section I Total Contract Value."),
                ("tpl_limit_aoa", "Sec II — TPL Limit (Any One Accident)", "money", True, "money_delta", False, "Third Party Liability limit per accident/occurrence."),
                ("tpl_limit_agg", "Sec II — TPL Limit (Aggregate)", "money", False, "money_delta", True, "Third Party Liability aggregate limit if printed."),
            ]),
            ("car_deductibles", "Deductibles, Endorsements & Subjectivities", "excesses", False, [
                ("excesses_and_deductibles", "Special Deductibles (AOG / Flood / Others)", "list", True, "semantic", False, "Separate Sec I AOG/Flood/Collapse vs normal loss vs Sec II TPL deductibles."),
                ("clauses_and_warranties", "Endorsements & Clauses (E0*)", "list", False, "semantic", False, "E001 SRCC, E002 Cross Liability, E004 Extended Maintenance, E006/E007."),
                ("subjectivities", "Subjectivities", "list", False, "semantic", True, "Quotation underwriting subjectivities / conditions precedent."),
            ]),
        ],
    },
    {
        "slug": "ear", "name": "Erection All Risks (EAR)", "category_group": "engineering", "display_order": 40,
        "description": "Machinery/plant erection, installation, testing & commissioning engineering risks.",
        "detection_hints": ["erection all risks", "erection all risk", "testing and commissioning"],
        "sections": [
            ("ear_project", "Project & Testing Scope", "scalar_fields", False, [
                ("contract_title", "Project / Erection Title", "text", True, "semantic", False, "Full erection/installation scope title."),
                ("contract_site", "Erection Site Location", "text", True, "address", False, "Site address where erection/testing takes place."),
                ("contractor_names", "Principal / Contractor", "text", True, "party", False, "Landlord, employer, main contractor, sub-contractors."),
                ("testing_period", "Testing & Commissioning Period", "text", True, "semantic", True, "Testing period included within policy term."),
                ("maintenance_period", "Maintenance Period", "text", True, "semantic", False, "Extended/visits maintenance period duration."),
            ]),
            ("ear_limits", "Section I & II Limits", "scalar_fields", False, [
                ("contract_works_si", "Sec I — Erection / Contract Works", "money", True, "money_delta", False, "Value of plant/machinery to be erected & installed."),
                ("total_sum_insured", "Sec I — Total Contract Value (TCV)", "money", True, "money_delta", False, "Total sum insured for Section I."),
                ("tpl_limit_aoa", "Sec II — TPL Limit (Any One Accident)", "money", True, "money_delta", False, "Third Party Liability any one accident."),
                ("tpl_limit_agg", "Sec II — TPL Limit (Aggregate)", "money", False, "money_delta", True, "Third Party Liability any one period/aggregate."),
            ]),
            ("ear_deductibles", "Deductibles & Endorsements", "excesses", False, [
                ("excesses_and_deductibles", "Special Deductibles (AOG / Flood / Testing)", "list", True, "semantic", False, "Capture % of loss or minimum RM whichever is higher."),
                ("clauses_and_warranties", "Endorsements & Clauses (E0*)", "list", False, "semantic", False, "Sec I and Sec II clauses/warranties/exclusions."),
                ("subjectivities", "Subjectivities", "list", False, "semantic", True, "Underwriting subjectivities before binding."),
            ]),
        ],
    },
    {
        "slug": "workmens_comp", "name": "Workmen's Compensation / EL", "category_group": "liability", "display_order": 50,
        "description": "Workmen's Compensation, Employer's Liability, Common Law Limit & wage rolls.",
        "detection_hints": ["workmen's compensation", "workmen compensation", "employer liability", "common law limit", "wca"],
        "sections": [
            ("wc_scope", "Scope & Statutory Limits", "scalar_fields", False, [
                ("trade_or_project", "Business / Trade / Project", "text", True, "semantic", False, "Insured business or linked construction project."),
                ("territorial_limit", "Site / Territorial Scope", "text", True, "address", False, "Covered premises or geographical boundary."),
                ("common_law_limit", "Common Law Limit", "money", True, "money_delta", False, "Common Law Limit per accident / in aggregate."),
                ("estimated_wages", "Estimated Annual Wages / Headcount", "text", True, "semantic", True, "Estimated earnings, wage roll, or number of workers."),
                ("worker_categories", "Worker Categories / Occupations", "list", False, "semantic", True, "Worker classes/occupations and earnings breakdown."),
            ]),
            ("wc_terms", "Warranties, Clauses & Excesses", "perils_clauses", False, [
                ("clauses_and_warranties", "WC Clauses & Warranties", "list", False, "semantic", False, "Special clauses, exclusions, and endorsements."),
                ("excesses_and_deductibles", "Excesses / Deductibles", "list", False, "semantic", True, "Any applicable WC/EL excess."),
            ]),
        ],
    },
    {
        "slug": "machinery_all_risks", "name": "Machinery / All Risks", "category_group": "engineering", "display_order": 60,
        "description": "Scheduled machinery, equipment, All Risks & plant policies.",
        "detection_hints": ["machinery breakdown", "all risks section", "plant and machinery", "equipment all risks"],
        "sections": [
            ("mach_scope", "All Risks / Machinery Scope", "scalar_fields", False, [
                ("risk_location", "Location / Geographical Scope", "text", True, "address", False, "Premises or 'Anywhere in Malaysia'."),
                ("valuation_basis", "Basis of Valuation", "text", True, "semantic", False, "Market Value, Reinstatement, or Agreed Value."),
                ("total_sum_insured", "Total Sum Insured", "money", True, "money_delta", False, "Aggregate sum insured of all machines/items."),
            ]),
            ("mach_items", "Machinery / Equipment Schedule", "itemized_table", False, [
                ("coverage_items", "Scheduled Machines & Items", "list", True, "semantic", False, "Item description, serial/model if shown, and sum insured."),
            ]),
            ("mach_terms", "Deductibles & Clauses", "excesses", False, [
                ("excesses_and_deductibles", "Deductibles / Excesses", "list", True, "semantic", True, "Printed excess amount or formula."),
                ("clauses_and_warranties", "Clauses & Warranties", "list", False, "semantic", True, "Applicable warranties/extensions."),
            ]),
        ],
    },
    {
        "slug": "public_liability", "name": "Public / General Liability", "category_group": "liability", "display_order": 70,
        "description": "Public Liability, Combined GL, bodily injury & third-party property damage.",
        "detection_hints": ["public liability", "combined gl", "general liability", "limit of indemnity"],
        "sections": [
            ("pl_scope", "Liability Scope & Limits", "scalar_fields", False, [
                ("trade_or_business", "Business / Trade Description", "text", True, "semantic", False, "Insured trade or business description."),
                ("risk_location", "Insured Premises / Location", "text", True, "address", True, "Defined premises or site address."),
                ("territorial_limit", "Territorial Limit", "text", True, "semantic", False, "E.g. Within Malaysia."),
                ("jurisdiction", "Jurisdiction", "text", True, "semantic", True, "E.g. Malaysia Courts."),
                ("limit_of_indemnity_aoa", "Limit of Indemnity (Any One Accident)", "money", True, "money_delta", False, "Per-accident/occurrence indemnity limit."),
                ("limit_of_indemnity_agg", "Limit of Indemnity (Any One Period)", "money", False, "money_delta", True, "Annual aggregate limit if applicable."),
            ]),
            ("pl_extensions", "Extensions, Clauses & Excesses", "perils_clauses", False, [
                ("clauses_and_warranties", "Extensions & Endorsements (EL* / PL*)", "list", True, "semantic", False, "Work Away, Waiver of Subrogation, Contractors/Sub-Contractors, Loading/Unloading."),
                ("excesses_and_deductibles", "Excesses / Deductibles", "list", True, "semantic", True, "Property damage or general excess."),
            ]),
        ],
    },
    {
        "slug": "fidelity_guarantee", "name": "Fidelity Guarantee", "category_group": "crime", "display_order": 80,
        "description": "Employee dishonesty, fraud, loss caused by unidentifiable employees & audit fees.",
        "detection_hints": ["fidelity guarantee", "fg001", "fgpw", "unidentifiable employees"],
        "sections": [
            ("fg_scope", "Guarantee Limits", "scalar_fields", False, [
                ("total_sum_insured", "Aggregate Guarantee Limit", "money", True, "money_delta", False, "Total Fidelity Guarantee sum insured."),
                ("covered_employees", "Covered Employees / Positions", "text", True, "semantic", True, "Named or category/headcount of covered staff."),
                ("risk_location", "Premises / Business Address", "text", False, "address", True, "Insured premises address."),
            ]),
            ("fg_terms", "Clauses & Excesses", "perils_clauses", False, [
                ("clauses_and_warranties", "Clauses & Extensions (FG*)", "list", False, "semantic", False, "FG001 Auditor Fees, FG002 Auto Additions, FG004 Unidentifiable Employees, FGPW."),
                ("excesses_and_deductibles", "Excesses / Deductibles", "list", False, "semantic", True, "Deductible per loss or employee."),
            ]),
        ],
    },
    {
        "slug": "plate_glass", "name": "Plate Glass", "category_group": "property", "display_order": 90,
        "description": "Fixed glass, shopfront glass breakage & lettering.",
        "detection_hints": ["plate glass", "shopfront glass"],
        "sections": [
            ("pg_scope", "Glass Risk Details", "scalar_fields", False, [
                ("risk_location", "Premises / Glass Location", "text", True, "address", False, "Site/shopfront address."),
                ("total_sum_insured", "Total Sum Insured", "money", True, "money_delta", False, "Total plate glass sum insured."),
            ]),
            ("pg_items", "Glass Items & Clauses", "itemized_table", False, [
                ("coverage_items", "Scheduled Glass Items", "list", False, "semantic", True, "Glass type, dimensions, lettering, and sum insured."),
                ("excesses_and_deductibles", "Excesses / Deductibles", "list", False, "semantic", True, "Any glass breakage excess."),
            ]),
        ],
    },
]

SEED_INSURER_PROFILES: list[dict[str, Any]] = [
    {"slug": "liberty", "name": "Liberty General Insurance", "aliases": ["Liberty Insurance", "AmGeneral", "Kurnia", "AmAssurance"], "producer_hints": ["PDFium", "iText 7", "PyPDF2", "Microsoft Excel", "Microsoft: Print To PDF"], "layout_notes": "3 formats: Modern bilingual portal (Helvetica), Legacy mainframe Courier (endorsements p.1-2, invoice LAST page), and Excel dual-class quotes (CAR+WC, EAR+WC)."},
    {"slug": "qbe", "name": "QBE Insurance (Malaysia)", "aliases": ["QBE", "QBE Malaysia"], "producer_hints": ["OpenText Exstream", "Adobe Acrobat Pro DC"], "layout_notes": "SME Business Insurance Solution has a Page 2 Cover Section Yes/No selector grid; strictly ignore unselected No sections. Uses proprietary Stag Sans font."},
    {"slug": "stmb", "name": "Syarikat Takaful Malaysia (STMB)", "aliases": ["STMB", "Takaful Malaysia", "STMAB"], "producer_hints": ["Skia/PDF", "Developer Express"], "layout_notes": "Takaful wording: Participant = Insured, Sum Covered = Sum Insured, Total Contribution = Gross Premium, Certificate No. = Policy No. Debit Note p.4, 31p wording tail."},
    {"slug": "etiqa", "name": "Etiqa General Takaful", "aliases": ["Etiqa", "Etiqa Takaful"], "producer_hints": ["pdfgen", "iText 1.3"], "layout_notes": "Takaful bilingual schedules with occasional intentionally blank separator pages (p.2)."},
    {"slug": "tune", "name": "Tune Protect Malaysia", "aliases": ["Tune Insurance", "Tune Protect"], "producer_hints": ["PyPDF2", "PDFium"], "layout_notes": "Burglary schedules with long multi-page schedule/conditions sections."},
    {"slug": "generali", "name": "Generali Insurance Malaysia", "aliases": ["Generali", "AXA Affin", "MPI Generali"], "producer_hints": ["DocuCentre"], "layout_notes": "Legacy/office scans frequently lack embedded text layer — Vision extraction mandatory."},
    {"slug": "msig", "name": "MSIG Insurance (Malaysia)", "aliases": ["MSIG"], "producer_hints": ["Image Conversion Plug-in"], "layout_notes": "Often supplied as scanned quotation image PDFs — Vision extraction mandatory."},
    {"slug": "ucd", "name": "UCD GIS Agency Software", "aliases": ["UCD", "ucdsoftware.com.my"], "producer_hints": ["Acrobat Distiller", "Developer Express"], "layout_notes": "On-prem agency desktop software generating clean typed ArialMT invoices, quotations & official receipts (1.00 spans/line)."},
]

SEED_CLAUSE_RULES: list[tuple[str | None, str, list[str], str, str, bool]] = [
    ("burglary", "BG008", [], "Hold Up / Armed Robbery Extension", "free", False),
    ("burglary", "BG011", [], "Key Clause", "free", False),
    ("burglary", "BG014", [], "Misdescription Clause", "free", False),
    ("burglary", "BG017", [], "Reinstatement of Loss", "free", False),
    ("burglary", "BG019", [], "Vehicle Load Clause", "free", False),
    ("burglary", "BGPW", [], "Premium Warranty", "warranty", False),
    ("car", "E001", [], "Strike, Riot & Civil Commotion (SRCC)", "chargeable", False),
    ("car", "E002", [], "Cross Liability", "free", False),
    ("car", "E004", [], "Extended Maintenance Cover", "chargeable", False),
    ("car", "E006", [], "Overtime, Night Work & Express Freight", "free", False),
    ("car", "E007", [], "Air Freight", "free", False),
    ("ear", "E001", [], "Strike, Riot & Civil Commotion (SRCC)", "chargeable", False),
    ("ear", "E004", [], "Extended Maintenance Cover", "chargeable", False),
    ("public_liability", "ELCP", [], "Waiver of Subrogation Rights", "free", False),
    ("public_liability", "ELEY", [], "Work Away Risks", "free", False),
    ("public_liability", "ELHE", [], "Loss Notification Clause", "free", False),
    ("public_liability", "ELBU", [], "Non-Owned & Hired Motor Vehicle Liability", "chargeable", False),
    ("fidelity_guarantee", "FG001", [], "Auditor's and Accountant's Fees", "free", False),
    ("fidelity_guarantee", "FG002", [], "Automatic Additions and Deletions", "free", False),
    ("fidelity_guarantee", "FG004", [], "Loss Caused by Unidentifiable Employees", "free", False),
    ("fidelity_guarantee", "FGPW", [], "Premium Warranty", "warranty", False),
    (None, "FSA1-ST", ["FSA1"], "Non-Consumer Insurance Contract", "free", False),
    (None, "PDPA", [], "Personal Data Protection Act 2010", "free", False),
    (None, "CLC13", [], "Communicable Disease Exclusion", "exclusion", False),
]

SEED_LEARNED_PATTERNS: list[dict[str, str]] = [
    {"insurer": "liberty", "class_slug": "fire", "producer": "PyPDF2", "pattern_type": "layout_map", "title": "Legacy Mainframe Invoice on Final Page", "instruction": "Liberty legacy Courier schedules place Endorsements on p.1-2 and the Tax Invoice on the very last page (e.g. p.14 or p.55). Always inspect tail pages."},
    {"insurer": "qbe", "class_slug": "", "producer": "OpenText Exstream", "pattern_type": "layout_map", "title": "QBE SME Cover Section Yes/No Filter", "instruction": "Read Page 2 Coverage Summary table first; extract and render ONLY sections marked Selected: Yes and strictly ignore all No sections."},
    {"insurer": "stmb", "class_slug": "", "producer": "Skia/PDF", "pattern_type": "field_hint", "title": "Takaful Terminology Mapping", "instruction": "Map Participant -> insured_name, Sum Covered -> total_sum_insured, Total Contribution -> gross_premium, Certificate No. -> policy_or_quote_no."},
]


def _seed_class_sections(db: Session, cls_obj: NonMotorInsuranceClass, spec_sections: list[SectionSpec]) -> None:
    all_sections = [*_universal_core_sections(), *spec_sections]
    for s_idx, (s_slug, s_title, s_kind, default_collapsed, rows) in enumerate(all_sections, start=1):
        sec_obj = db.scalar(
            select(NonMotorTemplateSection).where(
                NonMotorTemplateSection.class_id == cls_obj.id,
                NonMotorTemplateSection.slug == s_slug,
            )
        )
        if sec_obj is None:
            sec_obj = NonMotorTemplateSection(
                class_id=cls_obj.id, slug=s_slug, title=s_title, section_kind=s_kind,
                display_order=s_idx * 10, default_collapsed=default_collapsed, is_active=True,
            )
            db.add(sec_obj)
            db.flush()
        for r_idx, (fk, lbl, vtype, mc, cmode, hide_empty, hint) in enumerate(rows, start=1):
            exists = db.scalar(
                select(NonMotorTemplateRow).where(
                    NonMotorTemplateRow.section_id == sec_obj.id,
                    NonMotorTemplateRow.field_key == fk,
                )
            )
            if exists is None:
                db.add(NonMotorTemplateRow(
                    section_id=sec_obj.id, field_key=fk, label=lbl, value_type=vtype,
                    is_must_check=mc, compare_mode=cmode, hide_when_empty=hide_empty,
                    ai_extraction_hint=hint, display_order=r_idx * 10, is_system=True, is_active=True,
                ))


def ensure_studio_seeded(db: Session) -> None:
    """Idempotently seed separated insurance classes, sections, rows, profiles, rules, and patterns."""
    cls_by_slug: dict[str, NonMotorInsuranceClass] = {}
    for c_spec in SEED_CLASSES:
        cls_obj = db.scalar(select(NonMotorInsuranceClass).where(NonMotorInsuranceClass.slug == c_spec["slug"]))
        if cls_obj is None:
            cls_obj = NonMotorInsuranceClass(
                slug=c_spec["slug"], name=c_spec["name"], category_group=c_spec["category_group"],
                description=c_spec["description"], detection_hints=c_spec["detection_hints"],
                display_order=c_spec["display_order"], is_active=True,
            )
            db.add(cls_obj)
            db.flush()
        cls_by_slug[cls_obj.slug] = cls_obj
        _seed_class_sections(db, cls_obj, c_spec["sections"])

    prof_by_slug: dict[str, NonMotorInsurerProfile] = {}
    for p_spec in SEED_INSURER_PROFILES:
        prof = db.scalar(select(NonMotorInsurerProfile).where(NonMotorInsurerProfile.slug == p_spec["slug"]))
        if prof is None:
            prof = NonMotorInsurerProfile(
                slug=p_spec["slug"], name=p_spec["name"], aliases=p_spec["aliases"],
                producer_hints=p_spec["producer_hints"], layout_notes=p_spec["layout_notes"], is_active=True,
            )
            db.add(prof)
            db.flush()
        prof_by_slug[prof.slug] = prof

    for c_slug, code, aliases, title, charge_type, match_prefix in SEED_CLAUSE_RULES:
        norm = normalize_clause_code(code)
        cid = cls_by_slug[c_slug].id if c_slug and c_slug in cls_by_slug else None
        existing = db.scalar(select(NonMotorClauseRule).where(NonMotorClauseRule.class_id == cid, NonMotorClauseRule.normalized_code == norm))
        if existing is None:
            db.add(NonMotorClauseRule(
                class_id=cid, insurer_slug=None, code=code, normalized_code=norm,
                aliases=aliases, title=title, charge_type=charge_type,
                match_base_prefix=match_prefix, is_active=True,
            ))

    for pat in SEED_LEARNED_PATTERNS:
        existing_pat = db.scalar(
            select(NonMotorLearnedPattern).where(
                NonMotorLearnedPattern.title == pat["title"],
                NonMotorLearnedPattern.pattern_type == pat["pattern_type"],
            )
        )
        if existing_pat is None:
            db.add(NonMotorLearnedPattern(
                insurer_profile_id=prof_by_slug[pat["insurer"]].id if pat["insurer"] in prof_by_slug else None,
                class_id=cls_by_slug[pat["class_slug"]].id if pat["class_slug"] in cls_by_slug else None,
                producer_signature=pat["producer"], pattern_type=pat["pattern_type"],
                title=pat["title"], instruction=pat["instruction"], status="approved",
            ))
    db.commit()
