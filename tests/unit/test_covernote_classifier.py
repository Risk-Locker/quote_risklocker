import pytest
from types import SimpleNamespace
from app.extraction.candidate_finder import (
    score_document_type,
    detect_is_covernote,
    classify_document_type,
)
from app.services.marketing_comparison.covernote_classifier import is_covernote_document

def test_single_page_quotation_classification():
    text = """
    TAKAFUL MALAYSIA AM BERHAD
    SEBUTHARGA TAKAFUL MOTOR
    THIS IS A QUOTATION ONLY
    VALID FOR 14 DAYS
    Vehicle No: JVS3663
    Total Payable: RM 1,234.50
    """
    doc_type, score, breakdown = score_document_type(
        text=text,
        filename="20261102_JVS3663_Quotation_STMB.pdf",
        page_count=1,
    )
    assert doc_type == "quotation"
    assert breakdown.get("page_count_quotation") == -25.0
    assert detect_is_covernote(text, "20261102_JVS3663_Quotation_STMB.pdf", page_count=1) is False

def test_multi_page_cover_note_classification():
    text = """
    ALLIANZ GENERAL INSURANCE COMPANY (MALAYSIA) BERHAD
    CERTIFICATE OF INSURANCE / OFFICIAL COVER NOTE
    POLICY SCHEDULE
    Policy No: 26VEC0012345
    Period of Insurance: 01/10/2026 to 30/09/2027
    Vehicle No: JYL7732
    """
    doc_type, score, breakdown = score_document_type(
        text=text,
        filename="20261102_JYL7732_CoverNote_Allianz.pdf",
        page_count=6,
    )
    assert doc_type == "covernote"
    assert breakdown.get("page_count_covernote") == 35.0
    assert breakdown.get("filename_covernote") == 60.0
    assert detect_is_covernote(text, "20261102_JYL7732_CoverNote_Allianz.pdf", page_count=6) is True

def test_filename_inversion_protection():
    # If a quote has a passing mention of 'certificate of insurance' in terms,
    # but has quote filename and 2 pages, it remains a quotation!
    text = """
    LIBERTY GENERAL INSURANCE BERHAD
    QUOTATION SCHEDULE
    Proposal Form Ref: Q123456
    Please refer to certificate of insurance upon policy binding.
    VALID FOR 30 DAYS
    """
    doc_type, score, _ = score_document_type(
        text=text,
        filename="20260930_JQM2682_Quotation_Amgen.pdf",
        page_count=2,
    )
    assert doc_type == "quotation"


def test_short_ecovernote_without_cn_filename():
    text = """
    ETIQA GENERAL TAKAFUL BERHAD
    E-COVER NOTE / SIJIL TAKAFUL
    Cover Note No: ECN-2026-889911
    Period of Cover: 12/11/2026 to 11/11/2027
    Vehicle No: WXX1234
    """
    doc_type, score, breakdown = score_document_type(
        text=text,
        filename="motor_doc.pdf",
        page_count=2,
    )
    assert doc_type == "covernote"
    assert breakdown.get("page_count_quotation") == -25.0
    assert breakdown.get("verified_covernote_structure") == 45.0
    assert score >= 50.0


def test_misnamed_quotation_with_covernote_filename_vetoed():
    text = """
    ALLIANZ GENERAL INSURANCE COMPANY (MALAYSIA) BERHAD
    QUOTATION SCHEDULE
    THIS IS A QUOTATION
    THIS IS NOT AN INSURANCE POLICY
    Valid for 14 days.
    """
    doc_type, _score, breakdown = score_document_type(
        text=text,
        filename="CoverNote_Allianz_JVS3663.pdf",
        page_count=2,
    )
    assert doc_type == "quotation"
    assert breakdown.get("quotation_disclaimer_veto") == 1.0

    fused_type, meta = classify_document_type(
        text=text,
        filename="CoverNote_Allianz_JVS3663.pdf",
        page_count=2,
        gemini_doc_type="covernote",
    )
    assert fused_type == "quotation"
    assert meta["source"] == "deterministic_veto"


def test_two_eye_fusion_gemini_promotes_borderline_covernote():
    text = """
    ZURICH GENERAL INSURANCE MALAYSIA BERHAD
    E-COVER NOTE SCHEDULE
    Period of Cover: 01/12/2026 to 30/11/2027
    """
    fused_type, meta = classify_document_type(
        text=text,
        filename="zurich_policy_copy.pdf",
        page_count=4,
        gemini_doc_type="covernote",
    )
    assert fused_type == "covernote"
    assert meta["source"] == "gemini_promoted_borderline"
    assert meta["uncertain"] is False


def test_two_eye_fusion_marks_uncertain_on_disagreement():
    text = """
    MSIG INSURANCE (MALAYSIA) BHD
    MOTOR INSURANCE DOCUMENT
    Vehicle No: JVS3663
    Total Payable: RM 1,420.00
    """
    fused_type, meta = classify_document_type(
        text=text,
        filename="msig_doc.pdf",
        page_count=2,
        gemini_doc_type="covernote",
    )
    assert fused_type == "quotation"
    assert meta["uncertain"] is True
    assert meta["source"] == "disagreement_resolution"


def test_manual_override_beats_signals():
    text = """
    THIS IS A QUOTATION
    VALID FOR 30 DAYS
    """
    fused_cn, meta_cn = classify_document_type(
        text=text,
        filename="quote.pdf",
        page_count=1,
        gemini_doc_type="quotation",
        manual_override="covernote",
    )
    assert fused_cn == "covernote"
    assert meta_cn["source"] == "manual_override"

    fused_qt, meta_qt = classify_document_type(
        text="OFFICIAL COVER NOTE\nCover Note No: CN123456",
        filename="CoverNote_2026.pdf",
        page_count=5,
        gemini_doc_type="covernote",
        manual_override="quotation",
    )
    assert fused_qt == "quotation"
    assert meta_qt["source"] == "manual_override"


def test_is_covernote_document_is_readonly_by_default():
    text = """
    ETIQA GENERAL INSURANCE BERHAD
    OFFICIAL COVER NOTE
    Cover Note No: ECN-998877
    """
    sess = SimpleNamespace(
        document_type="quotation",
        uploaded_file=SimpleNamespace(original_filename="motor_doc.pdf"),
        display_options={},
        draft=SimpleNamespace(
            display_options={},
            full_extraction={"raw_text": text, "page_text": ["p1", "p2"]},
            extracted_data={},
        ),
    )
    assert is_covernote_document(sess) is True
    assert sess.document_type == "quotation"

    sess.draft.display_options = {"document_type_manual_override": "quotation"}
    assert is_covernote_document(sess) is False

    sess.draft.display_options = {}
    assert is_covernote_document(sess, allow_mutate=True) is True
    assert sess.document_type == "covernote"

