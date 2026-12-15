import sys
from pathlib import Path
from typing import Any

import fitz
import pytest


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
FIXTURES = ROOT / "tests" / "fixtures"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.extraction.candidate_finder import find_candidates
from app.extraction.draft_mapper import build_draft
from app.extraction.orchestrator import ExtractionOrchestrator


COMPANY_RECORDS = [
    {"name": "AmGen", "source_template_category": "Amgen / AmAssurance / Kurnia-style", "aliases": ["amgen", "amgeneral"]},
    {"name": "Etiqa Takaful", "source_template_category": "Etiqa Takaful", "aliases": ["etiqa"]},
    {"name": "Lonpac", "source_template_category": "Other / Unknown", "aliases": ["lonpac"]},
    {"name": "Kurnia", "source_template_category": "Amgen / AmAssurance / Kurnia-style", "aliases": ["kurnia"]},
]


def extract_fixture(name: str, source_filename: str) -> dict:
    text = (FIXTURES / name).read_text(encoding="utf-8")
    candidates = find_candidates(
        text,
        [{"page": 1, "text": text}],
        source_filename=source_filename,
        db_companies=COMPANY_RECORDS,
    )
    fields, warnings, status = build_draft(candidates)
    return {"fields": fields, "warnings": warnings, "status": status}


def field_value(fields: dict, key: str) -> str:
    return str(fields[key]["value"])


def test_amgen_fixture_extracts_visible_motor_values():
    fields = extract_fixture("amgen_motor.txt", "20260522_TST1234_Quotation_Amgen.pdf")["fields"]
    assert field_value(fields, "customer_name") == "TEST CUSTOMER"
    assert field_value(fields, "vehicle_no") == "TST1234"
    assert field_value(fields, "car_brand") == "PROTON"
    assert "WAJA ENHANCED" in field_value(fields, "car_model")
    assert field_value(fields, "vehicle_year") == "2005"
    assert field_value(fields, "cover_start_date") == "2026-07-09"
    assert field_value(fields, "cover_end_date") == "2027-07-08"
    assert field_value(fields, "coverage_amount") == "10000.00"
    assert field_value(fields, "ncd_percent") == "45.00"
    assert field_value(fields, "total_amount") == "717.02"
    assert field_value(fields, "insurance_company") == "AmGen"
    assert "Windscreen Damage" in field_value(fields, "optional_covers")


def test_etiqa_fixture_extracts_semantic_values():
    fields = extract_fixture("etiqa_motor.txt", "20260330_TST5678_Quotation_ETIQA.pdf")["fields"]
    assert field_value(fields, "customer_name") == "ALICE TESTER"
    assert field_value(fields, "vehicle_no") == "TST5678"
    assert field_value(fields, "car_brand") == "PERODUA"
    assert field_value(fields, "car_model") == "PERODUA ATIVA 1.0L TURBO AV"
    assert field_value(fields, "vehicle_year") == "2023"
    assert field_value(fields, "cover_start_date") == "2026-05-16"
    assert field_value(fields, "cover_end_date") == "2027-05-15"
    assert field_value(fields, "coverage_type") == "Comprehensive"
    assert field_value(fields, "coverage_amount") == "57000.00"
    assert field_value(fields, "ncd_percent") == "55.00"
    assert field_value(fields, "total_amount") == "1242.62"


@pytest.mark.parametrize(
    ("filename", "company"),
    [
        ("20260522_TST1234_Quotation_Amgen.pdf", "AmGen"),
        ("20260522_TST1234_Quotation_Etiqa_REF.pdf", "Etiqa Takaful"),
        ("20260603_TST1234_Quotation_Lonpac.pdf", "Lonpac"),
        ("20260707_TST339_Quotation_Kurnia.pdf", "Kurnia"),
    ],
)
def test_filename_company_detection_is_specific(filename: str, company: str):
    fields, _, _ = build_draft(find_candidates(
        "MOTOR QUOTATION",
        [{"page": 1, "text": "MOTOR QUOTATION"}],
        source_filename=filename,
        db_companies=COMPANY_RECORDS,
    ))
    assert field_value(fields, "insurance_company") == company


def test_native_pdf_extraction_uses_real_text_layer(tmp_path, monkeypatch):
    from unittest.mock import MagicMock

    path = tmp_path / "quotation.pdf"
    document: Any = fitz.open()
    page = document.new_page()
    page.insert_text((72, 72), "MOTOR QUOTATION TEST CUSTOMER TST1234\n" + (" " * 400))
    document.save(path)
    document.close()

    mock_pool = MagicMock()
    mock_pool.get_all_keys.return_value = ("AIzaSyMockKey",)
    monkeypatch.setattr("app.extraction.gemini_extractor.get_key_pool", lambda: mock_pool)
    monkeypatch.setattr(
        "app.extraction.gemini_extractor.extract_with_gemini_sync",
        lambda *_a, **_kw: {"customer_name": "TEST CUSTOMER", "vehicle_no": "TST1234", "insurance_company": "AmAssurance"},
    )

    result = ExtractionOrchestrator().extract_file(path)
    assert "MOTOR QUOTATION" in result["full_record"]["raw_text"]
    assert "PyMuPDF native text" in result["full_record"]["method_summary"]
    assert any("Gemini AI Extraction" in m for m in result["full_record"]["method_summary"])


def test_review_ui_contains_pdf_text_and_template_workflow():
    review_phase = (ROOT / "frontend" / "src" / "components" / "session-workspace" / "review-phase.tsx").read_text(encoding="utf-8")
    assert "<iframe" in review_phase
    assert "Found near" not in review_phase
    assert "confidence" not in review_phase.lower()
    # Confirm retired v1-v6 routes remain removed
    assert not (ROOT / "frontend" / "src" / "app" / "review").exists()
    assert not (ROOT / "frontend" / "src" / "app" / "batches").exists()


def test_byte_fallback_is_not_used_for_draft_candidates():
    native_pdf = (ROOT / "backend" / "app" / "extraction" / "native_pdf.py").read_text(encoding="utf-8")
    assert "fallback byte text" not in native_pdf


def test_quotation_final_price_and_insurance_premium_netting():
    from app.extraction.candidate_finder import CandidateValue
    from app.extraction.draft_mapper import build_draft

    candidates = {
        "customer_name": [CandidateValue(page=1, field="customer_name", score=0.99, value="HING GUAN SENG", evidence="", warnings=[], source_method="test")],
        "vehicle_no": [CandidateValue(page=1, field="vehicle_no", score=0.99, value="JXA8233", evidence="", warnings=[], source_method="test")],
        "insurance_company": [CandidateValue(page=1, field="insurance_company", score=0.99, value="AmAssurance", evidence="", warnings=[], source_method="test")],
        "total_amount": [CandidateValue(page=1, field="total_amount", score=0.99, value="2,922.85", evidence="", warnings=[], source_method="test")],
        "premium": [CandidateValue(page=1, field="premium", score=0.99, value="2,922.85", evidence="", warnings=[], source_method="test")],
    }
    benefit_lines = [
        {"raw_label": "Windscreen", "premium_cost": "600.00"},
        {"raw_label": "LLTP", "premium_cost": "71.85"},
        {"raw_label": "LLOP", "premium_cost": "7.50"},
        {"raw_label": "Private Car 365 Plan 2", "premium_cost": "166.00"},
    ]
    fields, _, _ = build_draft(candidates, benefit_lines=benefit_lines)
    # Total Payable is preserved as Final Price
    assert fields["total_amount"]["value"] == "2922.85"
    # Insurance Premium is preserved directly as true underwriter net contribution (zero fake subtraction)
    assert fields["premium"]["value"] == "2922.85"
    # Unmentioned roadtax/runner fee are not auto-injected
    assert fields["roadtax"]["value"] == ""
    assert fields["service_fee"]["value"] == ""


def test_adjusted_total_text_reactive_and_no_double_count():
    from app.rendering.render_context import adjusted_total_text

    fields = {
        "premium": {"value": "2077.50"},
        "total_amount": {"value": "2922.85"},
        "roadtax": {"value": ""},
        "service_fee": {"value": ""},
    }
    extras = [
        {"price": {"amount": 600.0}},
        {"price": {"amount": 71.85}},
        {"price": {"amount": 7.5}},
        {"price": {"amount": 166.0}},
    ]
    # Sum is exactly 2,922.85 (no double-counting)
    assert adjusted_total_text(fields, extras) == "2,922.85"

    # Adding an add-on reactively increases only the final price
    extras_with_addon = extras + [{"price": {"amount": 50.0}}]
    assert adjusted_total_text(fields, extras_with_addon) == "2,972.85"


def test_extract_with_limits_accepts_db_packs_and_corrections_without_typeerror(tmp_path, monkeypatch):
    from unittest.mock import MagicMock
    from app.extraction.sandbox import extract_with_limits

    doc: Any = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), "TEST QUOTATION FOR CUSTOMER\n" + (" " * 400))
    pdf_path = tmp_path / "test_quote.pdf"
    doc.save(str(pdf_path))
    doc.close()

    mock_pool = MagicMock()
    mock_pool.get_all_keys.return_value = ("AIzaSyMockKey",)
    monkeypatch.setattr("app.extraction.gemini_extractor.get_key_pool", lambda: mock_pool)
    monkeypatch.setattr(
        "app.extraction.gemini_extractor.extract_with_gemini_sync",
        lambda *_a, **_kw: {"customer_name": "TEST CUSTOMER", "vehicle_no": "JAA1234", "insurance_company": "Etiqa"},
    )

    context = {
        "db_aliases": {},
        "db_brands": ["HONDA"],
        "db_models": ["CIVIC"],
        "db_companies": [],
        "db_benefit_concepts": [],
        "db_packs": [{"id": "pack-1", "name": "Basic"}],
        "db_corrections": [{"id": "corr-1"}],
        "extra_unknown_kwarg": "safe",
    }
    result = extract_with_limits(
        pdf_path,
        enhanced_reading=False,
        source_filename="test_quote.pdf",
        **context,
    )
    assert isinstance(result, dict)
    assert "draft" in result


def test_valuation_type_detection_and_no_conflict():
    from app.extraction.candidate_finder import CandidateValue, find_candidates
    from app.extraction.draft_mapper import build_draft

    # 1. QBE explicit Agreed Value = Yes
    qbe_agreed_text = (
        "QBE INSURANCE (MALAYSIA) BERHAD\n"
        "Vehicle Sum Insured: RM 68,000.00\n"
        "Agreed Value = Yes\n"
        "Market Value = No\n"
        "Gross Premium: RM 1,800.00\n"
    )
    candidates1 = find_candidates(qbe_agreed_text, [])
    draft1, _, _ = build_draft(candidates1)
    assert draft1["valuation_type"]["value"] == "Agreed Value"
    assert draft1["coverage_amount"]["value"] == "68000.00"

    # 2. QBE explicit Market Value = Yes
    qbe_market_text = (
        "QBE INSURANCE (MALAYSIA) BERHAD\n"
        "Vehicle Sum Insured: RM 45,000.00\n"
        "Agreed Value = No\n"
        "Market Value = Yes\n"
        "Gross Premium: RM 1,200.00\n"
    )
    candidates2 = find_candidates(qbe_market_text, [])
    draft2, _, _ = build_draft(candidates2)
    assert draft2["valuation_type"]["value"] == "Market Value"
    assert draft2["coverage_amount"]["value"] == "45000.00"

    # 3. AI-extracted Agreed Value overrides noisy text and defaults
    candidates3 = {
        "insurance_company": [CandidateValue(page=1, field="insurance_company", score=0.98, value="Allianz", evidence="Gemini", warnings=[], source_method="gemini_vision")],
        "coverage_amount": [CandidateValue(page=1, field="coverage_amount", score=0.98, value="80000.00", evidence="Gemini", warnings=[], source_method="gemini_vision")],
        "premium": [CandidateValue(page=1, field="premium", score=0.98, value="2000.00", evidence="Gemini", warnings=[], source_method="gemini_vision")],
        "valuation_type": [CandidateValue(page=1, field="valuation_type", score=0.98, value="Agreed Value", evidence="Gemini multimodal extraction: Agreed Value", warnings=[], source_method="gemini_vision")],
    }
    draft3, _, _ = build_draft(candidates3)
    assert draft3["valuation_type"]["value"] == "Agreed Value"
    assert draft3["coverage_amount"]["value"] == "80000.00"

    # 4. Standard default when neither is explicitly agreed
    default_text = (
        "ETIQA GENERAL TAKAFUL\n"
        "Sum Insured: RM 50,000.00\n"
        "Premium: RM 1,100.00\n"
    )
    candidates4 = find_candidates(default_text, [])
    draft4, _, _ = build_draft(candidates4)
    assert draft4["valuation_type"]["value"] == "Market Value"
    assert draft4["coverage_amount"]["value"] == "50000.00"


def test_valuation_negative_qualifier_excess_default_and_validity_fallback():
    from app.extraction.candidate_finder import find_candidates
    from app.extraction.draft_mapper import build_draft

    # STMB quotation format with AGREED VALUE : NO and PERIOD OF TAKAFUL
    stmb_text = (
        "TAKAFUL SCHEME : MOTOR TAKAFUL\n"
        "PARTICIPANT : LIM CHEE KEONG\n"
        "PERIOD OF TAKAFUL : 09/07/2025 TO 08/07/2026\n"
        "REGIST. NO : JJC9250\n"
        "SUM COVERED (RM) : 10,000.00\n"
        "NCD : 38.33 %\n"
        "AGREED VALUE : NO\n"
        "TOTAL CONTRIBUTION : RM 671.10\n"
    )
    candidates = find_candidates(stmb_text, [])
    draft, _, _ = build_draft(candidates)
    assert draft["valuation_type"]["value"] == "Market Value"
    assert draft["excess_amount"]["value"] == "0.00"
    assert draft["valid_until"]["value"] == ""
    assert draft["valid_until"]["status"] == "ready"


def test_rag_system_prompt_string_tiers_and_benefits_defensive():
    from app.extraction.gemini_extractor import build_rag_system_prompt

    # db_packs with string plans as returned by get_db_packs
    db_packs = [
        {"name": "Auto360", "plans": ["Basic", "Comprehensive", "Premier"]},
        {"name": "Standard Pack", "tiers": ["Silver", "Gold"]},
        "Standalone String Package",
    ]
    db_companies = [
        {"name": "AmAssurance", "aliases": ["AmGeneral", "Kurnia"]},
        "Etiqa General Insurance",
    ]
    db_benefit_concepts = [
        {"concept_key": "windscreen", "label": "Windscreen Damage"},
        "Towing Service",
    ]
    correction_memory = [
        {"field": "vehicle_year", "original_value": "2026", "corrected_value": "2024", "frequency": 3},
        "invalid_non_dict_entry",
    ]

    prompt = build_rag_system_prompt(
        db_companies=db_companies,
        db_benefit_concepts=db_benefit_concepts,
        db_aliases={},
        db_packs=db_packs,
        correction_memory=correction_memory,
    )

    assert "Auto360 (plans: Basic, Comprehensive, Premier)" in prompt
    assert "Standard Pack (plans: Silver, Gold)" in prompt
    assert "Windscreen Damage" in prompt
    assert "AmAssurance" in prompt
    # Blind correction_memory prompt injection decommissioned
    assert "Field 'vehicle_year'" not in prompt


def test_normalize_vehicle_model_text():
    from app.extraction.draft_mapper import normalize_vehicle_model_text

    # Tesla quotation truncation + missing parenthesis + brand prepend
    assert (
        normalize_vehicle_model_text("MODEL 3 PREMIUM RWD (ENHANCED AUTOPILO", "TESLA")
        == "TESLA MODEL 3 PREMIUM RWD (ENHANCED AUTOPILOT)"
    )

    # Make is BMW, Model is BMW M3 -> no duplicate brand
    assert normalize_vehicle_model_text("BMW M3", "BMW") == "BMW M3"

    # Make is BMW, Model accidentally has duplicate BMW BMW M3 -> dedup to BMW M3
    assert normalize_vehicle_model_text("BMW BMW M3", "BMW") == "BMW M3"

    # Make is HONDA, Model is HONDA CIVIC 1.5 TC-P (A) -> keep as HONDA CIVIC
    assert (
        normalize_vehicle_model_text("HONDA CIVIC 1.5 TC-P (A)", "HONDA")
        == "HONDA CIVIC 1.5 TC-P (A)"
    )

    # Make is HONDA, Model is CIVIC 1.5 TC-P (A) -> prepend HONDA
    assert (
        normalize_vehicle_model_text("CIVIC 1.5 TC-P (A)", "HONDA")
        == "HONDA CIVIC 1.5 TC-P (A)"
    )

    # Make is HONDA, Model is CITY 1.5L V SENSING -> prepend HONDA
    assert (
        normalize_vehicle_model_text("CITY 1.5L V SENSING", "HONDA")
        == "HONDA CITY 1.5L V SENSING"
    )

    # Make is MERCEDES-BENZ, Model is C200 AMG -> prepend MERCEDES-BENZ
    assert (
        normalize_vehicle_model_text("C200 AMG", "MERCEDES-BENZ")
        == "MERCEDES-BENZ C200 AMG"
    )

    # Make is MERCEDES-BENZ, Model is MERCEDES BENZ C200 -> no duplicate
    assert (
        normalize_vehicle_model_text("MERCEDES BENZ C200", "MERCEDES-BENZ")
        == "MERCEDES BENZ C200"
    )

    # Leading colon or hyphen cleanup
    assert (
        normalize_vehicle_model_text(": MODEL 3 (AUTOPILO", "TESLA")
        == "TESLA MODEL 3 (AUTOPILOT)"
    )


def test_excess_and_compulsory_excess_disambiguation_scenarios():
    # Scenario 1: Policy Excess stated, compulsory excess not stated
    text1 = """
    QUOTATION DETAILS
    Policy Excess: RM 500.00
    Compulsory Excess as per quotation
    """
    c1 = find_candidates(text1, [{"page": 1, "text": text1}], source_filename="quote.pdf", db_companies=COMPANY_RECORDS)
    f1, _, _ = build_draft(c1)
    assert f1["excess_amount"]["value"] == "500.00"
    assert f1["compulsory_excess"]["value"] == "0.00"

    # Scenario 2: Compulsory Excess stated, policy excess not stated
    text2 = """
    QUOTATION DETAILS
    Compulsory Excess: RM 400.00
    """
    c2 = find_candidates(text2, [{"page": 1, "text": text2}], source_filename="quote.pdf", db_companies=COMPANY_RECORDS)
    f2, _, _ = build_draft(c2)
    assert f2["excess_amount"]["value"] == "0.00"
    assert f2["compulsory_excess"]["value"] == "400.00"

    # Scenario 3: Neither stated or both 0
    text3 = """
    QUOTATION DETAILS
    Vehicle No: WXY1234
    """
    c3 = find_candidates(text3, [{"page": 1, "text": text3}], source_filename="quote.pdf", db_companies=COMPANY_RECORDS)
    f3, _, _ = build_draft(c3)
    assert f3["excess_amount"]["value"] == "0.00"
    assert f3["compulsory_excess"]["value"] == "0.00"


def test_period_of_insurans_and_malay_keywords_extraction():
    # Scenario 1: "Period of insurans" (Malaysian spelling)
    text1 = """
    SCHEDULE OF INSURANCE
    Period of insurans : 15/05/2026 to 14/05/2027
    Vehicle No: WXY1234
    """
    c1 = find_candidates(text1, [{"page": 1, "text": text1}], source_filename="quote1.pdf", db_companies=COMPANY_RECORDS)
    f1, _, _ = build_draft(c1)
    assert f1["cover_start_date"]["value"] == "2026-05-15"
    assert f1["cover_end_date"]["value"] == "2027-05-14"

    # Scenario 2: "Tempoh Insurans" with month names
    text2 = """
    IKHTISAR POLISI
    Tempoh Insurans: Dari 01-Jan-2026 Sehingga 31-Dec-2026
    No Kenderaan: VAA8888
    """
    c2 = find_candidates(text2, [{"page": 1, "text": text2}], source_filename="quote2.pdf", db_companies=COMPANY_RECORDS)
    f2, _, _ = build_draft(c2)
    assert f2["cover_start_date"]["value"] == "2026-01-01"
    assert f2["cover_end_date"]["value"] == "2026-12-31"

    # Scenario 3: "Period of insurance" across two lines
    text3 = """
    Period of insurance
    From 10/10/2026 To 09/10/2027
    """
    c3 = find_candidates(text3, [{"page": 1, "text": text3}], source_filename="quote3.pdf", db_companies=COMPANY_RECORDS)
    f3, _, _ = build_draft(c3)
    assert f3["cover_start_date"]["value"] == "2026-10-10"
    assert f3["cover_end_date"]["value"] == "2027-10-09"


def test_quotation_validity_date_extraction_and_7day_math():
    from datetime import date
    from app.domain.motor.quotation_validity import (
        compute_quotation_validity_date,
        compute_today_validity_date,
        format_quotation_validity_display,
        parse_source_date,
        resolve_workspace_validity_field,
    )

    # 1. Extraction isolates valid_until cleanly (never triggers check_needed or copies PDF issue/expiry dates)
    bilingual_text = (
        "Tarikh Cadangan atau\n"
        "Pengisytiharan\n\n"
        "Date of Issue / Time\n"
        "Tarikh Dikeluarkan / Waktu\n\n"
        "07-01-2026\n\n"
        "07-01-2026 12:15:09 PM\n"
        "Vehicle No: DEW56\n"
    )
    c_bi = find_candidates(bilingual_text, [{"page": 1, "text": bilingual_text}], source_filename="quote.pdf")
    f_bi, _, _ = build_draft(c_bi, raw_text=bilingual_text, source_filename="quote.pdf")
    assert f_bi["issue_date"]["value"] == "2026-01-07"
    assert f_bi["valid_until"]["value"] == ""
    assert f_bi["valid_until"]["status"] == "ready"

    # 2. Month rollover, year rollover, leap year, non-leap Feb, and today + 6d domain helper
    assert compute_today_validity_date(date(2026, 11, 30)).isoformat() == "2026-12-06"
    assert compute_today_validity_date(date(2026, 12, 10)).isoformat() == "2026-12-16"
    assert compute_quotation_validity_date("30 -11-2026").isoformat() == "2026-12-06"
    assert format_quotation_validity_display("2026-12-06") == "6 December 2026"
    assert compute_quotation_validity_date("2026 - 01 -07").isoformat() == "2026-01-13"
    assert compute_quotation_validity_date("28-12-2026").isoformat() == "2027-01-03"
    assert format_quotation_validity_display("2027-01-03") == "3 January 2027"
    assert compute_quotation_validity_date("26-02-2024").isoformat() == "2024-03-03"
    assert compute_quotation_validity_date("26-02-2026").isoformat() == "2026-03-04"
    assert parse_source_date("07-01-2026 12:15:09 PM").isoformat() == "2026-01-07"

    # 3. Kurnia / AmAssurance fixture: valid_until stays neutral at upload/extraction stage
    amgen_fields = extract_fixture("amgen_motor.txt", "20260928_TST1234_Quotation_Amgen.pdf")["fields"]
    assert amgen_fields["issue_date"]["value"] == "2026-05-22"
    assert amgen_fields["valid_until"]["value"] == ""
    assert amgen_fields["valid_until"]["status"] == "ready"

    # 4. Workspace resolver dynamically sets today + 6d regardless of old PDF dates, preserves same-day manual edit/clear, and resets next day
    stale_fields = {"issue_date": {"value": "2025-01-01"}, "valid_until": {"value": "2025-01-07"}}
    res_day1 = resolve_workspace_validity_field(stale_fields, {}, today=date(2026, 11, 30))
    assert res_day1["value"] == "2026-12-06"
    assert res_day1["base_date"] == "2026-11-30"
    assert res_day1["source"] == "workspace_today_plus_6d"

    same_day_edit = resolve_workspace_validity_field(
        {"valid_until": {"value": "2026-12-15"}},
        {"valid_until": {"decision": "edit", "decided_at": "2026-11-30T15:30:00+00:00"}},
        today=date(2026, 11, 30),
    )
    assert same_day_edit["value"] == "2026-12-15"
    assert same_day_edit["source"] == "manual"

    same_day_clear = resolve_workspace_validity_field(
        {"valid_until": {"value": ""}},
        {"valid_until": {"decision": "clear", "decided_at": "2026-11-30T15:30:00+00:00"}},
        today=date(2026, 11, 30),
    )
    assert same_day_clear["value"] == ""
    assert same_day_clear["source"] == "manual_clear"

    # Opening 10 days later (2026-12-10) automatically refreshes past prior-day edit/clear -> 2026-12-16
    res_day11_after_edit = resolve_workspace_validity_field(
        {"valid_until": {"value": "2026-12-15"}},
        {"valid_until": {"decision": "edit", "decided_at": "2026-11-30T15:30:00+00:00"}},
        today=date(2026, 12, 10),
    )
    assert res_day11_after_edit["value"] == "2026-12-16"
    assert res_day11_after_edit["base_date"] == "2026-12-10"
    assert res_day11_after_edit["source"] == "workspace_today_plus_6d"


def test_stmb_company_1day_vs_other_companies_7day_validity():
    from datetime import date
    from types import SimpleNamespace
    from app.domain.motor.quotation_validity import (
        get_workspace_validity_inclusive_days,
        is_stmb_company,
        resolve_workspace_validity_field,
    )

    # 1. STMB / Takaful Malaysia identification (never falsely triggers on generic Takaful)
    assert is_stmb_company(company=SimpleNamespace(slug="takaful-malaysia", name="Syarikat Takaful Malaysia Am Berhad")) is True
    assert is_stmb_company(company_name="STMB") is True
    assert is_stmb_company(company_name="Syarikat Takaful Malaysia Am Berhad") is True
    assert is_stmb_company(fields={"insurance_company": {"value": "Takaful Malaysia"}}) is True
    assert is_stmb_company(company=SimpleNamespace(slug="etiqa", name="Etiqa General Takaful Berhad")) is False
    assert is_stmb_company(company_name="Zurich General Takaful Malaysia Berhad") is False
    assert is_stmb_company(company_name="QBE Insurance (Malaysia) Berhad") is False
    assert is_stmb_company(company_name="AmAssurance") is False

    # Assigned company takes precedence over stale extracted insurance_company text
    assert (
        is_stmb_company(
            company=SimpleNamespace(slug="qbe", name="QBE Insurance (Malaysia) Berhad"),
            fields={"insurance_company": {"value": "STMB"}},
        )
        is False
    )
    assert (
        is_stmb_company(
            company=SimpleNamespace(slug="takaful-malaysia", name="Syarikat Takaful Malaysia Am Berhad"),
            fields={"insurance_company": {"value": "QBE"}},
        )
        is True
    )

    # 2. Inclusive day counts
    assert get_workspace_validity_inclusive_days(company_name="STMB") == 1
    assert get_workspace_validity_inclusive_days(company_name="Etiqa General Takaful Berhad") == 7

    # 3. STMB resolves strictly to present date (today + 0d), keeps same-day edit/clear, resets to new today next day
    stmb_company = SimpleNamespace(slug="takaful-malaysia", name="Syarikat Takaful Malaysia Am Berhad")
    stmb_day1 = resolve_workspace_validity_field(
        {"issue_date": {"value": "2025-01-01"}, "valid_until": {"value": "2025-01-07"}},
        {},
        today=date(2026, 11, 30),
        company=stmb_company,
    )
    assert stmb_day1["value"] == "2026-11-30"
    assert stmb_day1["detected_value"] == "2026-11-30"
    assert stmb_day1["base_date"] == "2026-11-30"
    assert stmb_day1["source"] == "workspace_today_stmb_1d"

    stmb_same_day_edit = resolve_workspace_validity_field(
        {"valid_until": {"value": "2026-12-03"}},
        {"valid_until": {"decision": "edit", "decided_at": "2026-11-30T15:30:00+00:00"}},
        today=date(2026, 11, 30),
        company=stmb_company,
    )
    assert stmb_same_day_edit["value"] == "2026-12-03"
    assert stmb_same_day_edit["source"] == "manual"

    stmb_next_day = resolve_workspace_validity_field(
        {"valid_until": {"value": "2026-12-03"}},
        {"valid_until": {"decision": "edit", "decided_at": "2026-11-30T15:30:00+00:00"}},
        today=date(2026, 12, 10),
        company=stmb_company,
    )
    assert stmb_next_day["value"] == "2026-12-10"
    assert stmb_next_day["source"] == "workspace_today_stmb_1d"

    # Non-STMB (including Etiqa General Takaful Berhad) remains today + 6d
    etiqa_takaful = resolve_workspace_validity_field(
        {},
        {},
        today=date(2026, 11, 30),
        company=SimpleNamespace(slug="etiqa", name="Etiqa General Takaful Berhad"),
    )
    assert etiqa_takaful["value"] == "2026-12-06"
    assert etiqa_takaful["source"] == "workspace_today_plus_6d"


def test_strip_nul_bytes_and_extract_native_sanitizes_control_nuls(tmp_path) -> None:
    import sys
    from types import SimpleNamespace
    from unittest.mock import patch

    from app.extraction.native_pdf import extract_native
    from app.shared.text_utils import strip_nul_bytes

    nested = {
        "raw\x00": ["a\x00b", ("c\x00d", 123)],
        "nested": {"inner": "hello\x00world"},
        "num": 42,
    }
    cleaned = strip_nul_bytes(nested)
    assert cleaned == {
        "raw": ["ab", ("cd", 123)],
        "nested": {"inner": "helloworld"},
        "num": 42,
    }

    class _FakeRect:
        width = 595.0
        height = 842.0

    class _FakePage:
        rect = _FakeRect()

        def get_text(self, mode: str):
            if mode == "text":
                return "STMB\x00 Cover Note\x00 VBT8329"
            if mode == "blocks":
                return [(0, 0, 100, 20, "Block\x00Text")]
            if mode == "words":
                return [(0, 0, 50, 10, "VBT\x008329")]
            return []

        def get_images(self, full: bool = True):
            return []

    class _FakeDoc:
        def __enter__(self):
            return [_FakePage()]

        def __exit__(self, *_args):
            return False

    fake_pdf = tmp_path / "stmb_nul.pdf"
    fake_pdf.write_bytes(b"%PDF-1.4\n")

    fake_fitz = SimpleNamespace(open=lambda _path: _FakeDoc())
    with patch.dict(sys.modules, {"fitz": fake_fitz}):
        bundle = extract_native(fake_pdf)

    assert "\x00" not in bundle.raw_text
    assert bundle.raw_text == "STMB Cover Note VBT8329"
    assert "\x00" not in bundle.page_text[0]["text"]
    assert bundle.blocks[0]["text"] == "BlockText"
    assert bundle.words[0]["text"] == "VBT8329"

    # Also verify pdfplumber fallback path strips \x00 from words, tables, and page_text
    class _FakePlumberPage:
        width = 595.0
        height = 842.0

        def extract_words(self):
            return [{"text": "TAKAFUL\x00", "x0": 1, "top": 1, "x1": 10, "bottom": 10}]

        def extract_tables(self):
            return [[["Header\x00", "Value\x001"]]]

        def extract_text(self):
            return "Fallback\x00 Page"

    class _FakePlumberDoc:
        pages = [_FakePlumberPage()]

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    fake_fitz_empty = SimpleNamespace(open=lambda _path: (_ for _ in ()).throw(RuntimeError("empty")))
    fake_plumber = SimpleNamespace(open=lambda _path: _FakePlumberDoc())
    with patch.dict(sys.modules, {"fitz": fake_fitz_empty, "pdfplumber": fake_plumber}):
        pb_bundle = extract_native(fake_pdf)

    assert "\x00" not in pb_bundle.raw_text
    assert pb_bundle.raw_text == "Fallback Page"
    assert pb_bundle.words[0]["text"] == "TAKAFUL"
    assert pb_bundle.tables[0]["rows"] == [["Header", "Value1"]]




