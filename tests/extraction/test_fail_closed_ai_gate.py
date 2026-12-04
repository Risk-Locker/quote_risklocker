"""Strict AI-Only Fail-Closed Gate + AmAssurance Cover Note Regression + Paced Live Gemini Tests."""

from pathlib import Path
from unittest.mock import MagicMock, patch
import fitz
import pytest

from app.core.errors import AIExtractionUnavailableException
from app.extraction.orchestrator import ExtractionOrchestrator
from app.extraction.page_filter import split_operative_pages


def _build_amassurance_33page_covernote_pdf(path: Path) -> Path:
    doc = fitz.open()
    # Page 1: Private Car Schedule
    p1 = doc.new_page()
    p1.insert_text(
        (40, 50),
        (
            "Liberty General Insurance Berhad\n"
            "PRIVATE CAR SCHEDULE / JADUAL KERETA PERSENDIRIAN\n"
            "auto365 Comprehensive Premier\n"
            "The Insured / Pemegang Polisi: LEE XIA WEI\n"
            "I.C. No.: 960312016596\n"
            "Policy No.: AME0200849   Account No.: V10700-00\n"
            "Type of Cover: COMPREHENSIVE PREMIER\n"
            "Period of Insurance: From 17-01-2026 To 16-01-2027\n"
            "Make & Type of Body: PERODUA BEZZA GX / 4D SEDAN\n"
            "Registration No.: JUY6819   Year of Manufacture: 2022   C.C.: 998.00 CC\n"
            "Engine No.: H29D88N   Chassis No.: PM2B300S003044117\n"
            "Sum Insured: RM 31,000.00 (Agreed Value)   Excess: RM 0.00\n"
            "Premium: 1,211.87   NCD 45.00%: 545.34   Net: 666.53\n"
            "Optional Cover:\n"
            "Inclusion Of Special Perils / Convulsions Of Nature: 71.30\n"
            "Windscreen Damage (RM 800.00): 120.00\n"
            "Gross Premium / Premium Kasar: 857.83\n"
            "Service Tax / Cukai Perkhidmatan 8%: 68.63\n"
            "Stamp Duty / Duti Setem: 10.00\n"
            "Total Due / Jumlah Berbayar: RM 936.46\n"
            "Date of Issue: 13-01-2026\n"
        ),
    )
    # Page 2: Certificate of Insurance
    p2 = doc.new_page()
    p2.insert_text(
        (40, 50),
        (
            "CERTIFICATE OF INSURANCE / SIJIL INSURANS\n"
            "AKTA PENGANGKUTAN JALAN RAYA 1987 (MALAYSIA)\n"
            "Certificate No.: AME0200849 01-C1   Vehicle: JUY6819\n"
            "Sum Insured: RM 31,000.00 (Agreed Value)   NCD: 45.00%\n"
        ),
    )
    # Page 3: Invoice
    p3 = doc.new_page()
    p3.insert_text(
        (40, 50),
        (
            "SST-01-26-18478498   Date: 13-01-2026\n"
            "Name: LEE XIA WEI   Cover Note No.: AME0200849\n"
            "Gross Premium / Premium Kasar: 857.83\n"
            "Service Tax 8%: 68.63   Stamp Duty: 10.00   Total Payable: 936.46\n"
        ),
    )
    # Page 4-9: Privacy Clause, Claims Guide, Policy Booklet Cover
    p4 = doc.new_page()
    p4.insert_text((40, 50), "PRIVACY CLAUSE\n1.0 PRIVACY CLAUSE\nLiberty General Insurance Berhad Privacy Notice.")
    p5 = doc.new_page()
    p5.insert_text((40, 50), "COMPREHENSIVE COVER:\nHOW TO CLAIM FROM OWN INSURANCE COMPANY\n1. WHAT TO CLAIM")
    p6 = doc.new_page()
    p6.insert_text((40, 50), "OWN DAMAGE CLAIM\nQUICK GUIDE TO MOTOR INSURANCE CLAIMS\nStep 1: Call Roadside Assistance for towing service.")
    p7 = doc.new_page()
    p7.insert_text((40, 50), "Enhanced Private Car Policy\nLiberty General Insurance Berhad\nYour private car will be protected 365 days under our insurance.")
    p8 = doc.new_page()
    p8.insert_text((40, 50), "auto365 Comprehensive Premier\nA private car insurance which is based on individual risk price that you can have for your vehicle.")
    p9 = doc.new_page()
    p9.insert_text((40, 50), "1\nWho we cover\nYou may check it out on the schedule that we have issued to you.\n• pay for any death of, bodily injury or property damage to any third party")
    # Page 10: Key Benefits and Features menu
    p10 = doc.new_page()
    p10.insert_text(
        (40, 50),
        (
            "2\nThis table provides you with the summary of insurance we offer.\n"
            "Other benefits:\nAll drivers\nTowing assistance (up to 365km)\n"
            "Compassionate allowance for loss of vehicle (CALV)\nKey care cover\n"
            "Optional cover:\nStrike, riot and civil commotion\n"
            "Legal liability to passenger(s)\n"
            "Compensation for assessed repair time (CART)\n"
            "Legal liability of passengers for negligent acts\n"
            "Waiver of betterment\n"
            "auto365 Comprehensive Premier Insurance – Key Benefits and Features\n"
        ),
    )
    # Page 12: Your Insurance Contract with lowercase bullet 'the Schedule'
    p11 = doc.new_page()
    p11.insert_text((40, 50), "3\nOur helpline provides you with vehicle assistance\ndedicated 'friend on the roadside'")
    p12 = doc.new_page()
    p12.insert_text(
        (40, 50),
        (
            "4\nYour Insurance Contract\nYour insurance contract with us is made up of the following documents:\n"
            "•\nthe Schedule\n•\nthe Certificate of Insurance\n"
            "Enhanced Private Car Policy\nConsumer Insurance Contracts\n"
        ),
    )
    for pg in range(13, 34):
        px = doc.new_page()
        px.insert_text((40, 50), f"{pg - 8}\nGeneral Conditions\nYou may refer to the policy wording for details.")

    doc.save(path)
    doc.close()
    return path


def test_fail_closed_raises_when_no_api_keys(tmp_path: Path):
    """When no Gemini API keys exist, extraction must raise 503 rather than falling back to regex."""
    dummy_pdf = tmp_path / "test.pdf"
    dummy_pdf.write_bytes(b"%PDF-1.4 " + b"X" * 600)

    orchestrator = ExtractionOrchestrator()

    mock_pool = MagicMock()
    mock_pool.get_all_keys.return_value = ()

    with patch("app.extraction.gemini_extractor.get_key_pool", return_value=mock_pool):
        with pytest.raises(AIExtractionUnavailableException) as exc_info:
            orchestrator.extract_file(dummy_pdf, fail_closed=True)

        assert exc_info.value.status_code == 503
        assert "No Gemini API key configured" in exc_info.value.message


def test_fail_closed_raises_when_quota_exhausted_429(tmp_path: Path):
    """When Gemini returns None / rate-limited 429, extract_file raises AIExtractionUnavailableException."""
    dummy_pdf = tmp_path / "test.pdf"
    dummy_pdf.write_bytes(b"%PDF-1.4 " + b"X" * 600)

    orchestrator = ExtractionOrchestrator()

    mock_pool = MagicMock()
    mock_pool.get_all_keys.return_value = ("AIzaSyMockKey",)
    mock_pool.get_last_error_message.return_value = "RESOURCE_EXHAUSTED: Rate limit exceeded (429)"

    with patch("app.extraction.gemini_extractor.get_key_pool", return_value=mock_pool), \
         patch("app.extraction.gemini_extractor.extract_with_gemini_sync", return_value=None):
        with pytest.raises(AIExtractionUnavailableException) as exc_info:
            orchestrator.extract_file(dummy_pdf, fail_closed=True)

        assert exc_info.value.status_code == 429
        assert "AI Extraction Unavailable" in exc_info.value.message


def test_strict_ai_only_never_falls_back_even_when_fail_closed_false(tmp_path: Path):
    """Even if a legacy caller passes fail_closed=False, extraction must stop without regex fallback."""
    dummy_pdf = tmp_path / "test.pdf"
    dummy_pdf.write_bytes(b"%PDF-1.4 " + b"X" * 600)

    orchestrator = ExtractionOrchestrator()

    mock_pool = MagicMock()
    mock_pool.get_all_keys.return_value = ()

    with patch("app.extraction.gemini_extractor.get_key_pool", return_value=mock_pool):
        with pytest.raises(AIExtractionUnavailableException) as exc_info:
            orchestrator.extract_file(dummy_pdf, fail_closed=False)
        assert exc_info.value.status_code == 503
        assert "without regex fallback" in exc_info.value.message


def test_strict_ai_only_raises_on_gemini_exception(tmp_path: Path):
    """Unexpected Gemini runtime errors must stop extraction (never silently fall back to regex)."""
    dummy_pdf = tmp_path / "test.pdf"
    dummy_pdf.write_bytes(b"%PDF-1.4 " + b"X" * 600)

    orchestrator = ExtractionOrchestrator()
    mock_pool = MagicMock()
    mock_pool.get_all_keys.return_value = ("AIzaSyMockKey",)

    with patch("app.extraction.gemini_extractor.get_key_pool", return_value=mock_pool), \
         patch("app.extraction.gemini_extractor.extract_with_gemini_sync", side_effect=RuntimeError("Upstream timeout")):
        with pytest.raises(AIExtractionUnavailableException) as exc_info:
            orchestrator.extract_file(dummy_pdf)
        assert exc_info.value.status_code == 503
        assert "Upstream timeout" in exc_info.value.message


def test_amassurance_33page_covernote_page_filter_strips_policy_wording_booklet(tmp_path: Path):
    """Only Pages 1-3 (Schedule, CI, Invoice) remain operative; Pages 4-33 booklet noise is stripped."""
    from app.extraction.native_pdf import extract_native

    pdf_path = _build_amassurance_33page_covernote_pdf(tmp_path / "20260113_JUY6819_CoverNote_Amgen.pdf")
    native = extract_native(pdf_path)
    op_pages, excluded = split_operative_pages(native.page_text)
    assert [p["page"] for p in op_pages] == [1, 2, 3]
    assert excluded == set(range(4, 34))


def test_amassurance_covernote_ai_only_no_regex_private_car_365_or_booklet_pollution(tmp_path: Path):
    """Prose like 'private car will be protected 365 days' + Page 10/12 booklet never triggers regex add-ons."""
    pdf_path = _build_amassurance_33page_covernote_pdf(tmp_path / "20260113_JUY6819_CoverNote_Amgen.pdf")
    orchestrator = ExtractionOrchestrator()

    mock_pool = MagicMock()
    mock_pool.get_all_keys.return_value = ("AIzaSyMockKey",)
    mock_gemini_payload = {
        "insurance_company": "AmAssurance",
        "document_type": "covernote",
        "policy_number": "AME0200849",
        "quotation_no": "AME0200849",
        "customer_name": "LEE XIA WEI",
        "ic_or_brn": "960312016596",
        "vehicle_no": "JUY6819",
        "car_brand": "PERODUA",
        "car_model": "BEZZA GX",
        "vehicle_year": "2022",
        "engine_cc": "998 CC",
        "chassis_no": "PM2B300S003044117",
        "engine_no": "H29D88N",
        "cover_start_date": "17-01-2026",
        "cover_end_date": "16-01-2027",
        "issue_date": "2026-01-13",
        "valuation_type": "Agreed Value",
        "coverage_amount": "31000.00",
        "basic_premium_vehicle": "1211.87",
        "ncd_percent": "45.00",
        "ncd_amount": "545.34",
        "gross_premium": "857.83",
        "service_tax": "68.63",
        "stamp_duty": "10.00",
        "premium": "936.46",
        "total_amount": "936.46",
        "detected_package_name": "auto365 Comprehensive Premier",
        "detected_benefits": [
            {
                "label": "Inclusion of Special Perils",
                "concept_key": "special-perils",
                "value": "Included",
                "premium_cost": "71.30",
                "is_optional_cover": True,
            },
            {
                "label": "Windscreen Damage",
                "concept_key": "windscreen",
                "coverage_limit": "800.00",
                "premium_cost": "120.00",
                "is_optional_cover": True,
            },
        ],
    }

    concepts = [
        {"concept_id": "c-sp", "concept_key": "special-perils", "label": "Special Perils"},
        {"concept_id": "c-ws", "concept_key": "windscreen", "label": "Windscreen Coverage"},
        {"concept_id": "c-365", "concept_key": "private-car-365", "label": "Private Car 365"},
    ]
    companies = [{"id": "comp-am", "name": "AmAssurance", "aliases": ["AmAssurance", "AmGeneral", "Amgen"]}]

    with patch("app.extraction.gemini_extractor.get_key_pool", return_value=mock_pool), \
         patch("app.extraction.gemini_extractor.extract_with_gemini_sync", return_value=mock_gemini_payload), \
         patch("app.extraction.brand_logo_scanner.verify_brand_logo_with_vision", return_value=None):
        res = orchestrator.extract_file(
            pdf_path,
            source_filename="20260113_JUY6819_CoverNote_Amgen.pdf",
            db_companies=companies,
            db_benefit_concepts=concepts,
        )

    benefit_lines = res["full_record"]["benefit_lines"]
    assert len(benefit_lines) == 2
    assert all(str(b.get("line_id") or "").startswith("gemini_") for b in benefit_lines)
    keys = {m.get("concept_key") for b in benefit_lines for m in (b.get("candidate_mappings") or [])}
    assert keys == {"special-perils", "windscreen"}
    fields = res["draft"]["fields"]
    assert fields["valuation_type"]["value"] == "Agreed Value"
    assert fields.get("optional_covers", {}).get("value") in (None, "")


@pytest.mark.live_gemini
def test_live_gemini_paced_amassurance_covernote_extraction(tmp_path: Path, live_gemini_pacer, monkeypatch):
    """Opt-in sequential paced live Gemini API test (RL_LIVE_GEMINI_TESTS=1)."""
    from dotenv import load_dotenv
    from sqlalchemy import text
    from app.db.session import SessionLocal
    from app.extraction import gemini_extractor
    from app.services import gemini_account_service

    load_dotenv(".env")
    gemini_account_service._account_manager = None
    pool = gemini_extractor.get_key_pool()
    if not pool.get_all_keys():
        ro_db = SessionLocal()
        try:
            ro_db.execute(text("SET TRANSACTION READ ONLY"))
            pool.sync_accounts(db=ro_db)
        finally:
            ro_db.rollback()
            ro_db.close()
    if not pool.get_all_keys():
        pytest.skip("No Gemini API keys configured in local pool.")
    # Prevent internal pytest in_test guard in sync_accounts(db=None) from wiping read-only synced keys
    monkeypatch.setattr(pool, "sync_accounts", lambda *_a, **_kw: None)

    live_gemini_pacer.acquire_slot("amassurance_33page_covernote")
    pdf_path = _build_amassurance_33page_covernote_pdf(tmp_path / "20260113_JUY6819_CoverNote_Amgen.pdf")

    concepts = [
        {"concept_id": "c-sp", "concept_key": "special-perils", "label": "Special Perils"},
        {"concept_id": "c-ws", "concept_key": "windscreen", "label": "Windscreen Coverage"},
        {"concept_id": "c-365", "concept_key": "private-car-365", "label": "Private Car 365"},
    ]
    companies = [{"id": "comp-am", "name": "AmAssurance", "aliases": ["AmAssurance", "AmGeneral", "Amgen"]}]

    res = ExtractionOrchestrator().extract_file(
        pdf_path,
        source_filename="20260113_JUY6819_CoverNote_Amgen.pdf",
        db_companies=companies,
        db_benefit_concepts=concepts,
        enable_dual_model_consensus=False,
    )

    fields = res["draft"]["fields"]
    assert fields["vehicle_no"]["value"] == "JUY6819"
    assert fields["valuation_type"]["value"] == "Agreed Value"
    benefit_lines = res["full_record"]["benefit_lines"]
    assert all(str(b.get("line_id") or "").startswith("gemini_") for b in benefit_lines)
    keys = {m.get("concept_key") for b in benefit_lines for m in (b.get("candidate_mappings") or [])}
    assert "private-car-365" not in keys
    assert "motor-pa-plus" not in keys
    assert "special-perils" in keys
    assert "windscreen" in keys

