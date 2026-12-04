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


def _build_qbe_13page_covernote_pdf(path: Path) -> Path:
    doc = fitz.open()
    # Page 1: Mid-term NCD Withdrawal Endorsement
    p1 = doc.new_page()
    p1.insert_text(
        (40, 50),
        (
            "QBE INSURANCE (MALAYSIA) BERHAD\n"
            "Private Car Protector\n"
            "POLICY SCHEDULE\n"
            "Endorsement\n"
            "Policy Number: 49-VA120131-MVA-E001\n"
            "Period of Insurance: 22/02/2026 to 21/02/2027\n"
            "Date of issue 21/10/2026\n"
            "The Insured: SIA MING YAN\n"
            "It is hereby declared and agreed that with effect from 20/10/2026, NCD 55% is hereby withdrawn\n"
            "Vehicle Registration No: JTG7020\n"
            "MYR Premium 507.10   Service Tax 40.57   Total Premium Due MYR 547.67\n"
        ),
    )
    # Page 2: Mid-term Debit Note
    p2 = doc.new_page()
    p2.insert_text(
        (40, 50),
        (
            "Policy Number: 49-VA120131-MVA-E001\n"
            "Debit Note   Date 21/10/2026\n"
            "Reason: Withdraw / Recover NCD\n"
            "Gross Premium 507.10   8% SST 40.57   Stamp Duty -   Total Amount Due 547.67\n"
        ),
    )
    # Page 3: Certificate of Insurance
    p3 = doc.new_page()
    p3.insert_text(
        (40, 50),
        (
            "CERTIFICATE OF INSURANCE/SIJIL INSURANS\n"
            "POLICY NO.: VA120131   1. REGISTRATION NO.: JTG7020\n"
            "2. NAME OF INSURED: SIA MING YAN\n"
            "3. EFFECTIVE DATE: 22-02-2026   4. EXPIRY: 21-02-2027\n"
        ),
    )
    # Page 4: Full Annual Policy Schedule
    p4 = doc.new_page()
    p4.insert_text(
        (40, 50),
        (
            "Private Car Protector   POLICY SCHEDULE   New Business\n"
            "Date of issue: 05-01-2026   Page 1 of 5   STAMP DUTY PAID\n"
            "Policy No.: VA120131   Period of Insurance: 22-02-2026 - 21-02-2027\n"
            "The Insured: SIA MING YAN   I.C No.: 901029015635\n"
            "Make & Model: MERCEDES-BENZ C 200   Registration No.: JTG7020   Year of Manufacture: 2021\n"
            "Cubic Capacity: 1991 CC   Chassis No.: WDD2050422R000001   Engine No.: 27492030000001\n"
            "Sum Insured: 78,000.00   Agreed Value\n"
            "BASIC PREMIUM / PREMIUM ASAS: 2,692.24\n"
            "NO CLAIM DISCOUNT (NCD) 55.00%: 1,480.73\n"
            "EXTRA BENEFIT / PERLINDUNGAN TAMBAHAN: 811.30\n"
            "ALL DRIVERS: 0.00   20.00\n"
            "LEGAL LIABILITY OF PASSENGERS: 0.00   7.50\n"
            "LEGAL LIABILITY TO PASSENGERS: 0.00   37.80\n"
            "WINDSCREEN DAMAGE: 3,600.00   540.00\n"
            "INCLUSION OF SPECIAL PERILS: 78,000.00   156.00\n"
            "DRIVER PASSENGER PROTECTOR PLAN 1: 10,000.00   50.00\n"
            "GROSS PREMIUM / PREMIUM KASAR: 2,022.81\n"
            "SERVICE TAX 8%: 161.82   STAMP DUTY: 10.00\n"
            "TOTAL AMOUNT DUE: 2,194.63\n"
        ),
    )
    # Page 5: Endorsement Clauses & Warranties
    p5 = doc.new_page()
    p5.insert_text(
        (40, 50),
        (
            "Policy Number VA120131   Page 2 of 5\n"
            "AUTHORISED DRIVER* / PEMANDU YANG DIBERI KUASA*: a) ALL DRIVERS\n"
            "ENDORSEMENT CLAUSES & WARRANTIES: SECTION A & B,02F,030,072,089,057,N4,087\n"
        ),
    )
    # Page 6: Legislation Boilerplate
    p6 = doc.new_page()
    p6.insert_text(
        (40, 50),
        (
            "Policy Number VA120131   Page 3 of 5\n"
            "Legislation: Road Transport Act 1987 (Malaysia)\n"
            "Avoidance of Certain Terms and Right of Recovery is limited to Section 94, 95 and 96.\n"
        ),
    )
    # Page 7: Proposer Particulars Questionnaire
    p7 = doc.new_page()
    p7.insert_text(
        (40, 50),
        (
            "Policy Number VA120131   Page 4 of 5\n"
            "PARTICULAR OF PROPOSER / BUTIR-BUTIR PENCADANG\n"
            "Where is the vehicle normally garaged? Roadside - public parking\n"
        ),
    )
    # Page 8: Proposer Claim History Questionnaire
    p8 = doc.new_page()
    p8.insert_text(
        (40, 50),
        (
            "Policy Number VA120131   Page 5 of 5\n"
            "Have you or any named driver made a claim during the past 2 years under any Motor Vehicle Policy?\n"
            "Has any insurer declined, cancelled or refused your proposal\n"
        ),
    )
    # Page 9: Original Annual Invoice
    p9 = doc.new_page()
    p9.insert_text(
        (40, 50),
        (
            "INVOICE   Date 05-01-2026   Invoice No.: TM20264900000167\n"
            "Policy No.: VA120131   Period of Insurance: 22-02-2026 - 21-02-2027\n"
            "Gross Premium 2,022.81   8% SST 161.82   Stamp Duty 10.00   Total Amount Due 2,194.63\n"
        ),
    )
    # Pages 10-13: 0-text scanned appendix pages
    for _ in range(10, 14):
        doc.new_page()

    doc.save(path)
    doc.close()
    return path


def test_qbe_multipage_page_filter_and_dynamic_visual_crops(tmp_path: Path):
    """Multi-page filter strips boilerplate & 0-text appendices on digital PDFs and zooms real schedule pages."""
    from app.extraction.native_pdf import extract_native
    from app.extraction.page_filter import format_page_labeled_operative_text, slice_pdf_bytes_excluding_pages
    from app.extraction.visual_zone_crops import render_schedule_and_pricing_crops

    pdf_path = _build_qbe_13page_covernote_pdf(tmp_path / "20261021_JTG7020_CoverNote_QBE.pdf")
    native = extract_native(pdf_path)
    op_pages, excluded = split_operative_pages(native.page_text)
    kept_nums = [p["page"] for p in op_pages]
    assert kept_nums == [1, 2, 3, 4, 5, 9]
    assert excluded == {6, 7, 8, 10, 11, 12, 13}

    # Purely scanned 4-page 0-text PDF must keep all 4 pages intact.
    scanned_pages = [{"page": i, "text": ""} for i in range(1, 5)]
    scan_kept, scan_excl = split_operative_pages(scanned_pages)
    assert [p["page"] for p in scan_kept] == [1, 2, 3, 4]
    assert scan_excl == set()

    labeled = format_page_labeled_operative_text(op_pages)
    assert "=== PAGE 1 ===" in labeled
    assert "=== PAGE 4 ===" in labeled
    assert "=== PAGE 9 ===" in labeled

    op_pdf = slice_pdf_bytes_excluding_pages(pdf_path.read_bytes(), excluded)
    crops = render_schedule_and_pricing_crops(
        op_pdf,
        dpi=350,
        zoom_pricing_dpi=400,
        include_pricing_zoom=True,
        page_number_map=kept_nums,
    )
    captions = [cap for _, cap in crops]
    assert any("Operative Page 4 High-Resolution Scan" in c for c in captions)
    assert any("Page 4 Vehicle Specification & Capacity Crop" in c for c in captions)
    assert any("Page 4 Ultra-Sharp Pricing & Optional Riders Zoom" in c for c in captions)
    assert any("Page 9 Ultra-Sharp Pricing & Optional Riders Zoom" in c for c in captions)


def test_gemini_schema_has_chain_of_thought_audit_first_and_temperature():
    """GEMINI_EXTRACTION_SCHEMA starts with document_and_pricing_audit and honors temperature + text+vision."""
    from types import SimpleNamespace
    from app.extraction import gemini_extractor

    props_keys = list(gemini_extractor.GEMINI_EXTRACTION_SCHEMA["properties"].keys())
    assert props_keys[0] == "document_and_pricing_audit"
    assert "document_and_pricing_audit" in gemini_extractor.GEMINI_EXTRACTION_SCHEMA["required"]

    captured: dict = {}

    class _MockGateway:
        def execute_gemini_request(self, **kwargs):
            captured["payload"] = kwargs["payload"]
            return {"document_and_pricing_audit": "ok", "insurance_company": "QBE", "total_amount": "2194.63"}

    fake_pool = SimpleNamespace(
        get_all_keys=lambda: ("key-1",),
        get_last_error_message=lambda: None,
    )
    # Bypass GeminiAccountManager isinstance check to test both temperature and parts composition cleanly
    with patch("app.extraction.gemini_extractor.get_key_pool", return_value=fake_pool), \
         patch("app.extraction.gemini_extractor.isinstance", side_effect=lambda obj, cls: True if obj is fake_pool and getattr(cls, "__name__", "") == "GeminiAccountManager" else isinstance(obj, cls), create=True), \
         patch("app.services.ai_fleet_gateway.get_fleet_gateway", return_value=_MockGateway()):
        out = gemini_extractor.extract_with_gemini_sync(
            b"%PDF-1.4 " + b"X" * 600,
            document_text="=== PAGE 4 ===\nBasic Premium 2692.24\nGross Premium 2022.81",
            source_filename="20261021_JTG7020_CoverNote_QBE.pdf",
            vision_images=[(b"\x89PNG" + b"0" * 200, "Page 4 Pricing Zoom")],
            inject_document_text=True,
            temperature=0.15,
        )

    assert out is not None
    payload = captured["payload"]
    assert payload["generationConfig"]["temperature"] == pytest.approx(0.15)
    user_parts = payload["contents"][0]["parts"]
    inline_mimes = [p["inline_data"]["mime_type"] for p in user_parts if "inline_data" in p]
    texts = [p["text"] for p in user_parts if "text" in p]
    assert "application/pdf" in inline_mimes
    assert "image/png" in inline_mimes
    assert any("<untrusted_document_content>" in t and "=== PAGE 4 ===" in t for t in texts)


def test_brand_scanner_strictly_liberty_group_and_rejects_other(db_session):
    """Non-Liberty insurers never invoke Liberty logo scanner, and 'other' is rejected everywhere."""
    from types import SimpleNamespace
    from app.extraction import brand_logo_scanner, multi_zoom_pipeline
    from app.models.tables import Batch, ExtractionRecord, QuotationDraft, Session as QuotationSession, UploadedFile
    from app.services.session_rescan_service import apply_gemini_result

    assert multi_zoom_pipeline._should_verify_brand_visually(
        {"raw_text": "QBE INSURANCE (MALAYSIA) BERHAD Policy VA120131", "page1_text": "QBE INSURANCE"},
        {},
        "20261021_JTG7020_CoverNote_QBE.pdf",
    ) is False
    assert multi_zoom_pipeline._should_verify_brand_visually(
        {"raw_text": "Etiqa General Takaful Berhad", "page1_text": "Etiqa"},
        {},
        "Etiqa_Quote.pdf",
    ) is False
    assert multi_zoom_pipeline._should_verify_brand_visually(
        {"raw_text": "Liberty General Insurance Berhad auto365", "page1_text": "AmAssurance"},
        {},
        "Amgen.pdf",
    ) is True

    # High-confidence brand_verdict (>= 0.85) authoritatively overrides insurance_company without redundant Referee escalation.
    conflicts_hi, _ = multi_zoom_pipeline._audit_conflicts_and_math(
        {},
        {},
        {"insurance_company": "Liberty", "coverage_type": "Comprehensive", "coverage_amount": "31000.00"},
        None,
        {"canonical_company": "AmAssurance", "confidence": 1.0},
        "",
    )
    assert not any("insurance_company:" in c for c in conflicts_hi)

    companies = [
        {"company_id": "c-qbe", "name": "QBE", "aliases": ["QBE", "QBE Insurance"]},
        {"company_id": "c-lib", "name": "Liberty", "aliases": ["Liberty"]},
    ]
    assert brand_logo_scanner._match_canonical_brand("other", companies) == ""
    assert brand_logo_scanner._match_canonical_brand("Unknown", companies) == ""

    batch = Batch(id="b-qbe", owner_id="u1", name="QBE", status="ready")
    up = UploadedFile(
        id="up-qbe",
        batch_id="b-qbe",
        owner_id="u1",
        original_filename="20261021_JTG7020_CoverNote_QBE.pdf",
        content_type="application/pdf",
        storage_path="x.pdf",
        size_bytes=1024,
        status="ready",
    )
    draft = QuotationDraft(id="d-qbe", uploaded_file_id="up-qbe", owner_id="u1", status="ready", fields={})
    sess = QuotationSession(id="s-qbe", owner_id="u1", uploaded_file_id="up-qbe", draft_id="d-qbe", quotation_ref="Q-1", status="active")
    rec = ExtractionRecord(id="er-qbe", uploaded_file_id="up-qbe")
    db_session.add_all([batch, up, draft, sess, rec])
    db_session.flush()

    apply_gemini_result(
        db=db_session,
        settings=SimpleNamespace(),
        draft=draft,
        session=sess,
        uploaded=up,
        extraction=rec,
        gemini_res={
            "document_and_pricing_audit": "Page 4 is full schedule",
            "insurance_company": "other",
            "customer_name": "SIA MING YAN",
            "vehicle_no": "JTG7020",
            "car_brand": "MERCEDES-BENZ",
            "car_model": "C 200",
            "coverage_type": "Comprehensive",
            "coverage_amount": "78000.00",
            "basic_premium": "2692.24",
            "ncd_percent": "55.00",
            "ncd_amount": "1480.73",
            "gross_premium": "2022.81",
            "service_tax": "161.82",
            "stamp_duty": "10.00",
            "total_amount": "2194.63",
            "detected_benefits": [],
        },
        quotation_ref="Q-1",
        db_companies=companies,
        db_benefit_concepts=[],
        brand_verdict={"canonical_company": "other", "confidence": 0.99},
    )
    assert "document_and_pricing_audit" not in draft.fields
    assert draft.fields["insurance_company"]["value"] == "QBE"
    assert sess.detected_company == "QBE"


def test_redetect_passes_is_covernote_prior_warnings_and_referee_temperature(monkeypatch, tmp_path: Path):
    """Re-detect forwards is_covernote & prior_warnings, enables 400-DPI zoom + temp=0.15, and cleaner Referee wins."""
    from types import SimpleNamespace
    from app.extraction import multi_zoom_pipeline
    from app.models.tables import Batch, QuotationDraft, Session as QuotationSession, UploadedFile, User
    from app.services import redetect_job_service

    pdf_path = _build_qbe_13page_covernote_pdf(tmp_path / "20261021_JTG7020_CoverNote_QBE.pdf")
    pdf_bytes = pdf_path.read_bytes()

    zoom_flags: list[bool] = []
    orig_crop = multi_zoom_pipeline.render_schedule_and_pricing_crops

    def _spy_crops(*args, **kwargs):
        zoom_flags.append(bool(kwargs.get("include_pricing_zoom")))
        return orig_crop(*args, **kwargs)

    monkeypatch.setattr(multi_zoom_pipeline, "render_schedule_and_pricing_crops", _spy_crops)
    monkeypatch.setattr(multi_zoom_pipeline, "_has_multi_slot_consensus_fleet", lambda _p: False)
    fake_pool = SimpleNamespace(get_all_keys=lambda: ("key-1",), get_last_error_message=lambda: None)
    monkeypatch.setattr(multi_zoom_pipeline.gemini_extractor, "get_key_pool", lambda: fake_pool)

    calls: list[dict] = []

    def _fake_extract(*args, **kwargs):
        calls.append(kwargs)
        if len(calls) == 1:
            return {
                "document_and_pricing_audit": "pass 1",
                "insurance_company": "QBE",
                "vehicle_no": "JTG7020",
                "coverage_type": "Comprehensive",
                "coverage_amount": "78000.00",
                "basic_premium": "2692.24",
                "ncd_percent": "55.00",
                "ncd_amount": "1480.73",
                "gross_premium": "2022.81",
                "service_tax": "161.82",
                "stamp_duty": "10.00",
                "total_amount": "547.67",
                "detected_benefits": [
                    {"label": "Extra Junk", "premium_cost": "0.00"},
                    {"label": "Windscreen", "premium_cost": "540.00"},
                ],
            }
        return {
            "document_and_pricing_audit": "pass 2 fixed",
            "insurance_company": "QBE",
            "vehicle_no": "JTG7020",
            "coverage_type": "Comprehensive",
            "coverage_amount": "78000.00",
            "basic_premium": "2692.24",
            "ncd_percent": "55.00",
            "ncd_amount": "1480.73",
            "total_optional_cover_amount": "811.30",
            "gross_premium": "2022.81",
            "service_tax": "161.82",
            "stamp_duty": "10.00",
            "total_amount": "2194.63",
            "detected_benefits": [
                {"label": "All Drivers", "premium_cost": "20.00"},
                {"label": "LLOP", "premium_cost": "7.50"},
                {"label": "LLP", "premium_cost": "37.80"},
                {"label": "Windscreen", "coverage_limit": "3600", "premium_cost": "540.00"},
                {"label": "Special Perils", "premium_cost": "156.00"},
                {"label": "DPP Plan 1", "premium_cost": "50.00"},
            ],
        }

    monkeypatch.setattr(multi_zoom_pipeline.gemini_extractor, "extract_with_gemini_sync", _fake_extract)
    res = multi_zoom_pipeline.run_multi_zoom_vision_pipeline(
        pdf_bytes=pdf_bytes,
        source_filename="20261021_JTG7020_CoverNote_QBE.pdf",
        is_covernote=True,
        prior_warnings=["Accounting Proof Gate: Final Payable mismatch (547.67 vs 2194.63)"],
        enable_dual_model_consensus=False,
    )
    assert zoom_flags[0] is True
    assert calls[0]["inject_document_text"] is True
    assert calls[0]["temperature"] == pytest.approx(0.15)
    assert "PREVIOUS EXTRACTION AUDIT FAILURE" in (calls[0]["extra_prompt_guidance"] or "")
    assert len(calls) == 2
    assert calls[1]["temperature"] == pytest.approx(0.15)
    assert res.accounting_verdict is not None and res.accounting_verdict.passed is True
    assert res.gemini_res["total_amount"] == "2194.63"

    # Merge helper prefers cleaner Referee benefits even when fewer items than noisy Pass 1.
    merged = multi_zoom_pipeline._merge_reconciled_result(
        {
            "basic_premium": "1000.00",
            "ncd_amount": "0.00",
            "loading_amount": "100.00",
            "gross_premium": "1000.00",
            "service_tax": "80.00",
            "stamp_duty": "10.00",
            "total_amount": "1090.00",
            "detected_benefits": [{"label": "A"}, {"label": "B"}, {"label": "C"}],
        },
        {
            "basic_premium": "1000.00",
            "ncd_amount": "0.00",
            "loading_amount": "0.00",
            "gross_premium": "1000.00",
            "service_tax": "80.00",
            "stamp_duty": "10.00",
            "total_amount": "1090.00",
            "detected_benefits": [{"label": "Windscreen", "premium_cost": "0.00"}],
        },
    )
    assert len(merged["detected_benefits"]) == 1
    assert merged["loading_amount"] == "0.00"

    # Verify _execute_single_session_redetect forwards is_covernote & prior_warnings.
    from tests.conftest import db_session as _unused  # noqa: F401
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from app.models.tables import Base
    import threading

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    try:
        user = User(id="u-cn", email="u@test.local", password_hash="x", name="Tester", role="staff", status="active")
        batch = Batch(id="b-cn", owner_id="u-cn", name="CN", status="ready")
        up = UploadedFile(
            id="up-cn",
            batch_id="b-cn",
            owner_id="u-cn",
            original_filename="20261021_JTG7020_CoverNote_QBE.pdf",
            content_type="application/pdf",
            storage_path="x.pdf",
            size_bytes=len(pdf_bytes),
            status="ready",
        )
        draft = QuotationDraft(
            id="d-cn",
            uploaded_file_id="up-cn",
            owner_id="u-cn",
            status="check_needed",
            warnings=["Accounting Proof Gate: mismatch"],
            fields={"total_amount": {"value": "547.67", "warnings": ["Total mismatch"]}},
        )
        sess = QuotationSession(
            id="s-cn",
            owner_id="u-cn",
            uploaded_file_id="up-cn",
            draft_id="d-cn",
            quotation_ref="Q-CN",
            document_type="covernote",
            status="active",
        )
        db.add_all([user, batch, up, draft, sess])
        db.flush()

        captured_pipe: dict = {}

        def _fake_deep(**kwargs):
            captured_pipe.update(kwargs)
            from app.extraction.deep_redetect_engine import DeepRedetectResult
            return DeepRedetectResult(
                gemini_res={
                    "insurance_company": "QBE",
                    "customer_name": "SIA MING YAN",
                    "vehicle_no": "JTG7020",
                    "car_brand": "MERCEDES-BENZ",
                    "car_model": "C 200",
                    "coverage_type": "Comprehensive",
                    "coverage_amount": "78000.00",
                    "basic_premium": "2692.24",
                    "ncd_percent": "55.00",
                    "ncd_amount": "1480.73",
                    "gross_premium": "2022.81",
                    "service_tax": "161.82",
                    "stamp_duty": "10.00",
                    "total_amount": "2194.63",
                    "detected_benefits": [],
                },
                native_raw_text="QBE",
                native_fields={},
            )

        monkeypatch.setattr(redetect_job_service, "load_pdf_bytes", lambda *_a, **_kw: pdf_bytes)
        monkeypatch.setattr(redetect_job_service, "load_extraction_context", lambda *_a, **_kw: {"db_companies": [], "db_benefit_concepts": []})
        monkeypatch.setattr(redetect_job_service, "run_deep_redetect_pipeline", _fake_deep)
        monkeypatch.setattr("app.services.session_rescan_service.apply_gemini_result", lambda **_kw: None)

        redetect_job_service._execute_single_session_redetect(
            db,
            session_id="s-cn",
            user=user,
            settings=SimpleNamespace(),
            cancel_event=threading.Event(),
            on_step=lambda *_a, **_kw: None,
            sync_comparison=False,
        )
        assert captured_pipe["is_covernote"] is True
        assert captured_pipe["prior_warnings"] == ["Accounting Proof Gate: mismatch", "Total mismatch"]
    finally:
        db.close()


@pytest.mark.live_gemini
def test_live_gemini_paced_real_qbe_and_amgen_covernotes(tmp_path: Path, live_gemini_pacer, monkeypatch):
    """Paced live Gemini verification against BOTH real production PDFs from read-only storage."""
    from decimal import Decimal
    from dotenv import load_dotenv
    from sqlalchemy import select, text
    from app.core.config import get_settings
    from app.db.session import SessionLocal
    from app.extraction import gemini_extractor
    from app.extraction.multi_zoom_pipeline import run_multi_zoom_vision_pipeline
    from app.models.tables import UploadedFile
    from app.services import ai_fleet_gateway, gemini_account_service
    from app.services.pdf_content import load_pdf_bytes
    from app.workers.extraction_worker import load_extraction_context

    load_dotenv(".env")
    gemini_account_service._account_manager = None
    ai_fleet_gateway._GLOBAL_GATEWAY = None
    pool = gemini_extractor.get_key_pool()

    ro_db = SessionLocal()
    try:
        try:
            ro_db.execute(text("SET TRANSACTION READ ONLY"))
        except Exception as exc:
            pytest.skip(f"Live PostgreSQL not reachable for read-only PDF check: {exc}")

        if not pool.get_all_keys():
            pool.sync_accounts(db=ro_db)
        if not pool.get_all_keys():
            pytest.skip("No Gemini API keys configured in local pool.")
        monkeypatch.setattr(pool, "sync_accounts", lambda *_a, **_kw: None)

        ctx = load_extraction_context(ro_db)
        qbe_row = ro_db.scalars(
            select(UploadedFile)
            .where(UploadedFile.original_filename == "20261021_JTG7020_CoverNote_QBE.pdf")
            .order_by(UploadedFile.created_at.desc())
        ).first()
        amgen_row = ro_db.scalars(
            select(UploadedFile)
            .where(UploadedFile.original_filename == "20260113_JUY6819_CoverNote_Amgen.pdf")
            .order_by(UploadedFile.created_at.desc())
        ).first()
        if not qbe_row or not amgen_row:
            pytest.skip("Real production PDF rows not present in local DB.")

        settings = get_settings()
        qbe_bytes = load_pdf_bytes(qbe_row, settings)
        amgen_bytes = load_pdf_bytes(amgen_row, settings)
    finally:
        ro_db.rollback()
        ro_db.close()

    # 1. Real QBE 13-page cover note (paced, 1 call initially + referee only if needed)
    live_gemini_pacer.acquire_slot("real_qbe_13page_covernote")
    qbe_res = run_multi_zoom_vision_pipeline(
        pdf_bytes=qbe_bytes,
        source_filename="20261021_JTG7020_CoverNote_QBE.pdf",
        db_context=ctx,
        enable_dual_model_consensus=False,
        is_covernote=True,
    )
    qg = qbe_res.gemini_res
    print("\n[LIVE QBE AUDIT]", qg.get("document_and_pricing_audit"))
    print("[LIVE QBE FIELDS]", {k: qg.get(k) for k in ("insurance_company", "customer_name", "vehicle_no", "basic_premium", "ncd_percent", "ncd_amount", "total_optional_cover_amount", "gross_premium", "service_tax", "stamp_duty", "total_amount", "coverage_amount")})
    print("[LIVE QBE BENEFITS]", qg.get("detected_benefits"))
    print("[LIVE QBE VERDICT]", qbe_res.accounting_verdict)
    print("[LIVE QBE TELEMETRY]", qbe_res.telemetry_log)

    assert "qbe" in str(qg.get("insurance_company") or "").lower()
    assert str(qg.get("insurance_company") or "").lower() != "other"
    assert qbe_res.accounting_verdict is not None and qbe_res.accounting_verdict.passed is True
    assert Decimal(str(qg["basic_premium"]).replace(",", "")) == Decimal("2692.24")
    assert Decimal(str(qg["ncd_amount"]).replace(",", "")) == Decimal("1480.73")
    assert Decimal(str(qg["gross_premium"]).replace(",", "")) == Decimal("2022.81")
    assert Decimal(str(qg["service_tax"]).replace(",", "")) == Decimal("161.82")
    assert Decimal(str(qg["stamp_duty"]).replace(",", "")) == Decimal("10.00")
    assert Decimal(str(qg["total_amount"]).replace(",", "")) == Decimal("2194.63")
    assert qbe_res.accounting_verdict.sum_optional_riders == Decimal("811.30")

    # 2. Real AmAssurance 33-page cover note (paced)
    live_gemini_pacer.acquire_slot("real_amgen_33page_covernote")
    am_res = run_multi_zoom_vision_pipeline(
        pdf_bytes=amgen_bytes,
        source_filename="20260113_JUY6819_CoverNote_Amgen.pdf",
        db_context=ctx,
        enable_dual_model_consensus=False,
        is_covernote=True,
    )
    ag = am_res.gemini_res
    print("\n[LIVE AMGEN AUDIT]", ag.get("document_and_pricing_audit"))
    print("[LIVE AMGEN FIELDS]", {k: ag.get(k) for k in ("insurance_company", "customer_name", "vehicle_no", "valuation_type", "coverage_amount", "basic_premium", "ncd_amount", "gross_premium", "service_tax", "stamp_duty", "total_amount")})
    print("[LIVE AMGEN BENEFITS]", ag.get("detected_benefits"))
    print("[LIVE AMGEN VERDICT]", am_res.accounting_verdict)
    print("[LIVE AMGEN TELEMETRY]", am_res.telemetry_log)

    assert "amassurance" in str(ag.get("insurance_company") or "").lower()
    assert str(ag.get("vehicle_no") or "").upper().replace(" ", "") == "JUY6819"
    assert ag.get("valuation_type") == "Agreed Value"
    assert Decimal(str(ag["coverage_amount"]).replace(",", "")) == Decimal("31000.00")
    assert Decimal(str(ag["total_amount"]).replace(",", "")) == Decimal("936.46")
    assert am_res.accounting_verdict is not None and am_res.accounting_verdict.passed is True
    am_labels = " ".join(str(b.get("label") or "").lower() + " " + str(b.get("concept_key") or "").lower() for b in (ag.get("detected_benefits") or []))
    assert "365" not in am_labels
    assert "motor-pa-plus" not in am_labels
    assert "special" in am_labels
    assert "windscreen" in am_labels


