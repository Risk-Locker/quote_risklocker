import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.extraction.candidate_finder import find_candidates
from app.extraction.draft_mapper import build_draft
from app.extraction.validators import normalize_date, normalize_money, validate_date_range
from app.rendering.pdf_generator import PdfRendererUnavailable, html_to_pdf
from app.rendering.template_renderer import render_quotation_html
from app.services.template_config import default_template_config, normalize_template_config


def test_messy_text_maps_customer_vehicle_and_year():
    text = "NAME : XKSFSKSGS CAR- PROTON model no. ajbgyubygwpv is saga blm dngdnf 2010 sgsgs"
    candidates = find_candidates(text, [{"page": 1, "text": text}])
    fields, warnings, status = build_draft(candidates)

    assert fields["customer_name"]["value"] == "XKSFSKSGS"
    assert fields["car_brand"]["value"] == "PROTON"
    assert fields["car_model"]["value"] == "PROTON SAGA BLM"
    assert fields["vehicle_year"]["value"] == "2010"
    assert status in {"Check Needed", "Cannot Read"}
    assert warnings


def test_messy_compact_text_maps_model_cc_and_coverage_type():
    text = "SAGA1556cc1.6lcomprehensiveJALANSetiatropika"
    candidates = find_candidates(text, [{"page": 1, "text": text}])
    fields, _, _ = build_draft(candidates)

    assert fields["car_model"]["value"] == "SAGA"
    assert "1556" in fields["engine_cc"]["value"]
    assert fields["coverage_type"]["value"] == "Comprehensive"


def test_ncd_brackets_are_normalized_to_number():
    text = "CONTRIBUTION SUMMARY\nNCD (55.00%)\nRM\n891.50"
    candidates = find_candidates(text, [{"page": 1, "text": text}])
    fields, _, _ = build_draft(candidates)

    assert fields["ncd_percent"]["value"] == "55.00"


def test_money_and_date_normalization():
    assert normalize_money("RM 1,234.50") == "1234.50"
    assert normalize_date("09/07/2026") == "2026-07-09"
    assert validate_date_range("2026-07-09", "2027-07-08")[0]


def test_pdf_generation_smoke(tmp_path):
    html = render_quotation_html({"customer_name": {"value": "Test Customer"}})
    try:
        output, _ = html_to_pdf(html, tmp_path / "quotation.pdf")
    except PdfRendererUnavailable as exc:
        import pytest

        pytest.skip(f"Pinned browser renderer is unavailable in this execution sandbox: {exc}")
    data = output.read_bytes()
    assert data.startswith(b"%PDF")
    assert len(data) > 100


def test_default_template_is_canvas_locked_and_visual():
    config = normalize_template_config(default_template_config())

    assert config["locked"] is True
    assert config["canvas"]["width"] == 794
    assert any(element["type"] == "benefit-section" for element in config["canvas"]["elements"])


def test_canvas_renderer_uses_fields():
    config = default_template_config(locked=False)
    fields = {
        "vehicle_no": {"value": "ABC1234"},
        "coverage_type": {"value": "Comprehensive"},
    }

    html = render_quotation_html(fields, template_config=config)

    assert "ABC1234" in html
    assert "Comprehensive" in html


def test_sum_insured_rejects_loading_trailer_and_small_values():
    # AmAssurance multi-column line where Agreed Value is next to trailer/loading amount 446.85
    text = "Agreed Value RM 446.85 : Basic Premium (Trailer) NCD 25.00% : Loading Basic Premium (Vehicle)"
    candidates = find_candidates(text, [{"page": 1, "text": text}])
    # Should not produce sum_insured or agreed_value candidate from trailer loading
    sum_cands = candidates.get("sum_insured", [])
    assert not any("446.85" in str(c.value) for c in sum_cands)


def test_draft_mapper_sets_detected_value_and_prefers_realistic_sum_insured():
    from app.extraction.types import CandidateValue

    cands = {
        "coverage_amount": [CandidateValue(field="coverage_amount", value="71,000.00", score=0.99, source_method="gemini_multimodal")],
        "sum_insured": [CandidateValue(field="sum_insured", value="446.85", score=0.78, source_method="label_nearby")],
    }
    fields, _, _ = build_draft(cands)
    # Realistic 71,000.00 should win over 446.85
    assert fields["sum_insured"]["value"] == "71,000.00"
    # detected_value must be set
    assert fields["sum_insured"]["detected_value"] == "71,000.00"


def test_orchestrator_handles_non_plate_vehicle_no_without_nonetype_len_crash(tmp_path):
    """Non-plate vehicle_no or invalid existing chassis/engine candidates must not trigger len(None)."""
    from types import SimpleNamespace
    from unittest.mock import patch

    from app.extraction.orchestrator import ExtractionOrchestrator
    from app.extraction.types import CandidateValue

    pdf_path = tmp_path / "dummy.pdf"
    pdf_path.write_bytes(b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n")

    fake_native = SimpleNamespace(
        method_summary=["native_pymupdf"],
        raw_text="SYARIKAT TAKAFUL MALAYSIA\nPROTON SAGA\n",
        page_text=[{"page": 1, "text": "SYARIKAT TAKAFUL MALAYSIA\nPROTON SAGA\n"}],
        words=[],
        blocks=[],
        tables=[],
        images=[],
        warnings=[],
    )
    fake_gemini = {
        "insurance_company": "Takaful Malaysia",
        "customer_name": "TEST OWNER",
        "vehicle_no": "NEW",
        "chassis_no": "",
        "engine_no": "",
        "coverage_amount": "50000.00",
        "premium": "1413.50",
        "total_amount": "1413.50",
        "detected_benefits": [],
    }

    with patch("app.extraction.orchestrator.extract_native", return_value=fake_native), \
         patch(
             "app.extraction.orchestrator._collect_filename_and_brand_candidates",
             return_value={
                 "chassis_no": [CandidateValue(field="chassis_no", value="NA", score=0.5, source_method="test")],
                 "engine_no": [CandidateValue(field="engine_no", value="TBD", score=0.5, source_method="test")],
             },
         ), \
         patch("app.extraction.canonical_draft_builder.run_orchestrator_vision_step", return_value=(fake_gemini, SimpleNamespace(passed=True, quarantine_reason=None))):
        res = ExtractionOrchestrator().extract_file(
            pdf_path,
            source_filename="20260318_JRM7337_CoverNote_STMB.pdf",
            db_companies=[{"company_id": "stmb-1", "name": "Takaful Malaysia", "aliases": ["Takaful Malaysia", "STMB"]}],
        )

    assert res["draft"]["fields"]["total_amount"]["value"] == "1413.50"
    assert res["full_record"]["candidates"]["chassis_no"] == []
    assert res["full_record"]["candidates"]["engine_no"] == []


def test_orchestrator_does_not_mislabel_framework_bugs_as_ai_quota_exhausted(tmp_path):
    """Local Python errors after Gemini returns must propagate honestly instead of masquerading as ai_quota_exhausted."""
    from types import SimpleNamespace
    from unittest.mock import patch
    import pytest

    from app.extraction.orchestrator import ExtractionOrchestrator

    pdf_path = tmp_path / "dummy.pdf"
    pdf_path.write_bytes(b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n")
    fake_native = SimpleNamespace(
        method_summary=["native_pymupdf"],
        raw_text="SYARIKAT TAKAFUL MALAYSIA\nPROTON SAGA\n",
        page_text=[{"page": 1, "text": "SYARIKAT TAKAFUL MALAYSIA\nPROTON SAGA\n"}],
        words=[],
        blocks=[],
        tables=[],
        images=[],
        warnings=[],
    )
    fake_gemini = {
        "insurance_company": "Takaful Malaysia",
        "vehicle_no": "NEW",
        "premium": "1413.50",
        "detected_benefits": [],
    }

    with patch("app.extraction.orchestrator.extract_native", return_value=fake_native), \
         patch("app.extraction.canonical_draft_builder.run_orchestrator_vision_step", return_value=(fake_gemini, SimpleNamespace(passed=True, quarantine_reason=None))), \
         patch("app.services.identity_normalization_service.extract_dual_government_ids", side_effect=RuntimeError("boom_postproc")):
        with pytest.raises(RuntimeError, match="boom_postproc"):
            ExtractionOrchestrator().extract_file(
                pdf_path,
                source_filename="20260318_JRM7337_CoverNote_STMB.pdf",
            )
