"""Unit tests for Non-Motor PDF byte LRU cache, pair_views, and native PDF diff annotator."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

import fitz

from app.non_motor.sessions import slot_document_service
from app.non_motor.comparison.baseline_diff_engine import build_baseline_comparison_bundle
from app.non_motor.comparison.pdf_annotator import build_annotated_diff_pdf


def _make_sample_pdf(lines: list[str]) -> bytes:
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    y = 72
    for line in lines:
        page.insert_text((72, y), line, fontsize=11)
        y += 22
    data = doc.tobytes()
    doc.close()
    return data


def _ready_doc(payload: dict) -> SimpleNamespace:
    return SimpleNamespace(extraction_status="ready", extracted_payload=payload)


def test_compute_pair_views_includes_existing_vs_policy_anchored_to_master():
    existing_payload = {
        "policy_summary": {
            "piam_code": "1204",
            "location_no": "Loc 01",
            "risk_location": "Lot 453 Jalan Industri",
            "period_from": "01/01/2026",
            "period_to": "31/12/2026",
            "total_sum_insured": "RM 1,000,000.00",
            "total_payable": "RM 1,000.00",
        },
        "premium_breakdown": {"gross_premium": "RM 920.00", "total_payable": "RM 1,000.00"},
        "coverage_items": [{"item_no": "1", "title": "Building", "sum_insured": "RM 1,000,000.00"}],
        "perils_covered": [{"code": "FP012B", "title": "Flood"}],
        "clauses_and_warranties": [],
    }
    quote_payload = {
        "policy_summary": {
            "piam_code": "1205",
            "location_no": "Loc 02",
            "risk_location": "Lot 453 Jalan Industri",
            "period_from": "01/01/2027",
            "period_to": "31/12/2027",
            "total_sum_insured": "RM 1,000,000.00",
            "total_payable": "RM 1,250.00",
        },
        "premium_breakdown": {"gross_premium": "RM 1,150.00", "total_payable": "RM 1,250.00"},
        "coverage_items": [{"item_no": "1", "title": "Building", "sum_insured": "RM 1,000,000.00"}],
        "perils_covered": [{"code": "FP012B", "title": "Flood"}],
        "clauses_and_warranties": [],
    }
    policy_payload = {
        "policy_summary": {
            "piam_code": "1204",
            "location_no": "Loc 01",
            "risk_location": "Lot 453 Jalan Industri",
            "period_from": "01/01/2027",
            "period_to": "31/12/2027",
            "total_sum_insured": "RM 1,000,000.00",
            "total_payable": "RM 1,000.00",
        },
        "premium_breakdown": {"gross_premium": "RM 920.00", "total_payable": "RM 1,000.00"},
        "coverage_items": [{"item_no": "1", "title": "Building", "sum_insured": "RM 1,000,000.00"}],
        "perils_covered": [{"code": "FP012B", "title": "Flood"}],
        "clauses_and_warranties": [],
    }

    bundle = build_baseline_comparison_bundle(
        {
            "existing_policy": _ready_doc(existing_payload),
            "renewal_quotation": _ready_doc(quote_payload),
            "renewal_policy": _ready_doc(policy_payload),
        }
    )
    pair_views = bundle["comparison_summary"]["pair_views"]
    assert "existing_vs_quote" in pair_views
    assert "existing_vs_policy" in pair_views
    assert pair_views["existing_vs_policy"]["base_slot"] == "existing_policy"
    assert pair_views["existing_vs_policy"]["target_slot"] == "renewal_policy"

    quote_piam = next(r for r in pair_views["existing_vs_quote"]["must_check_rows"] if r["key"] == "piam_code")
    policy_piam = next(r for r in pair_views["existing_vs_policy"]["must_check_rows"] if r["key"] == "piam_code")
    assert quote_piam["status"] == "mismatch"
    assert policy_piam["status"] == "match"


def test_build_annotated_diff_pdf_adds_real_highlight_annotations():
    quote_pdf = _make_sample_pdf(["PIAM Code: 1205", "Location No: Loc 02", "Gross Premium: RM 1,150.00"])
    session_detail = {
        "documents": {
            "renewal_quotation": {
                "extracted_payload": {
                    "policy_summary_provenance": {
                        "location_no": {"page_number": 1, "evidence_quote": "Loc 02", "status": "text_verified"},
                    },
                    "premium_breakdown_provenance": {},
                }
            }
        },
        "comparison_summary": {
            "pair_views": {
                "existing_vs_quote": {
                    "base_slot": "existing_policy",
                    "target_slot": "renewal_quotation",
                    "must_check_rows": [
                        {
                            "key": "location_no",
                            "label": "Location No.",
                            "status": "mismatch",
                            "values": {"existing_policy": "Loc 01", "renewal_quotation": "Loc 02"},
                        }
                    ],
                    "field_diffs": [],
                    "property_item_diffs": [],
                    "peril_diffs": [],
                }
            }
        },
    }

    annotated = build_annotated_diff_pdf(
        quote_pdf,
        slot="renewal_quotation",
        session_detail=session_detail,
        focus_query="1205",
        focus_label="PIAM Code",
    )
    assert annotated.startswith(b"%PDF-")

    doc = fitz.open(stream=annotated, filetype="pdf")
    try:
        page = doc[0]
        annots = list(page.annots() or [])
        assert len(annots) >= 2
        assert all(a.type[0] == 8 for a in annots)  # PDF Highlight annotation
        assert any("RiskLocker" in (a.info.get("title") or "") for a in annots)
    finally:
        doc.close()

    # Original input PDF bytes stay untouched (zero annotations)
    orig = fitz.open(stream=quote_pdf, filetype="pdf")
    try:
        orig_page = orig[0]
        assert list(orig_page.annots() or []) == []
    finally:
        orig.close()


def test_build_annotated_diff_pdf_highlights_multiple_pages():
    doc_in = fitz.open()
    for pno in (1, 2):
        page = doc_in.new_page(width=595, height=842)
        page.insert_text((72, 72), f"Schedule Page {pno}: Location No Loc 02", fontsize=11)
    multi_pdf = doc_in.tobytes()
    doc_in.close()

    session_detail = {
        "documents": {"renewal_quotation": {"extracted_payload": {}}},
        "comparison_summary": {
            "available": True,
            "must_check_rows": [
                {
                    "key": "location_no",
                    "label": "Location No.",
                    "status": "mismatch",
                    "values": {"existing_policy": "Loc 01", "renewal_quotation": "Loc 02"},
                }
            ],
            "field_diffs": [],
            "property_item_diffs": [],
            "peril_diffs": [],
        },
    }

    annotated = build_annotated_diff_pdf(
        multi_pdf,
        slot="renewal_quotation",
        session_detail=session_detail,
    )
    out = fitz.open(stream=annotated, filetype="pdf")
    try:
        p1_annots = list(out[0].annots() or [])
        p2_annots = list(out[1].annots() or [])
        assert len(p1_annots) >= 1
        assert len(p2_annots) >= 1
    finally:
        out.close()


def test_fetch_slot_pdf_bytes_caches_by_sha256():
    slot_document_service._pdf_bytes_cache.clear()
    slot_document_service._pdf_cache_total_bytes = 0

    fake_doc = SimpleNamespace(
        storage_bucket="risklocker-nonmotor-pdfs",
        object_key="sessions/s1/existing_policy/a.pdf",
        sha256="a" * 64,
        original_filename="a.pdf",
    )

    class _FakeDb:
        def scalar(self, _stmt):
            return fake_doc

    downloads = {"count": 0}

    class _FakeStorage:
        def __init__(self, *_a, **_kw):
            pass

        def download_bytes(self, _key):
            downloads["count"] += 1
            return b"%PDF-1.4 fake-bytes-" + fake_doc.sha256.encode()

    with (
        patch.object(slot_document_service, "get_active_session", return_value=None),
        patch.object(slot_document_service, "SupabaseStorage", _FakeStorage),
    ):
        b1, name1 = slot_document_service.fetch_slot_pdf_bytes(_FakeDb(), SimpleNamespace(), session_id="s1", slot="existing_policy")
        b2, name2 = slot_document_service.fetch_slot_pdf_bytes(_FakeDb(), SimpleNamespace(), session_id="s1", slot="existing_policy")
        assert b1 == b2
        assert name1 == name2 == "a.pdf"
        assert downloads["count"] == 1

        # New sha256 invalidates cache
        fake_doc.sha256 = "b" * 64
        b3, _ = slot_document_service.fetch_slot_pdf_bytes(_FakeDb(), SimpleNamespace(), session_id="s1", slot="existing_policy")
        assert b3 != b1
        assert downloads["count"] == 2


def test_page_grounder_attaches_normalized_boxes_for_verified_matches():
    from app.non_motor.extraction.page_grounder import ground_extracted_payload

    doc = fitz.open()
    page = doc.new_page(width=600, height=800)
    page.insert_text((72, 120), "Policy No: JKW000237/26-01", fontsize=12)
    page.insert_text((72, 180), "FP012B Bursting or Overflowing of Water Tanks", fontsize=11)
    pdf_bytes = doc.tobytes()
    doc.close()

    page_texts = {
        1: {
            "text": "Policy No: JKW000237/26-01\nFP012B Bursting or Overflowing of Water Tanks",
            "table_markdown": "",
            "is_scanned": False,
        }
    }
    payload = {
        "policy_summary": {
            "policy_no": "JKW000237/26-01",
            "source_pages": [1],
        },
        "premium_breakdown": {},
        "_summary_field_evidence": {
            "policy_no": {"page_number": 1, "evidence_quote": "JKW000237/26-01"},
        },
        "perils_covered": [
            {"code": "FP012B", "title": "Bursting or Overflowing of Water Tanks", "page_number": 1, "evidence_quote": "FP012B"},
        ],
    }

    grounded = ground_extracted_payload(
        payload,
        page_texts=page_texts,
        operative_pages=[1],
        total_pages=1,
        pdf_bytes=pdf_bytes,
    )
    pol_prov = grounded["policy_summary_provenance"]["policy_no"]
    assert pol_prov["verification"] == "text_verified"
    assert pol_prov["page_number"] == 1
    assert pol_prov.get("boxes")
    for b in pol_prov["boxes"]:
        assert 0.0 <= b["x0"] < b["x1"] <= 1.0
        assert 0.0 <= b["y0"] < b["y1"] <= 1.0

    peril_row = grounded["perils_covered"][0]
    assert peril_row["verified"] == "text_verified"
    assert peril_row.get("boxes")


def test_reviewer_pass_preserves_unpatched_evidence_quotes_and_boxes():
    import threading
    from app.non_motor.extraction.reviewer_pass import maybe_run_reviewer_pass

    doc = fitz.open()
    page = doc.new_page(width=600, height=800)
    page.insert_text((72, 120), "Location No: Loc 01", fontsize=12)
    page.insert_text((72, 160), "PIAM Code: 1204", fontsize=12)
    page.insert_text((72, 200), "Gross Premium: RM 1,000.00", fontsize=12)
    page.insert_text((72, 220), "Total Payable: RM 1,090.00", fontsize=12)
    pdf_bytes = doc.tobytes()
    doc.close()

    page_texts = {
        1: {
            "text": "Location No: Loc 01\nPIAM Code: 1204\nGross Premium: RM 1,000.00\nTotal Payable: RM 1,090.00",
            "table_markdown": "",
            "is_scanned": False,
        }
    }
    merged = {
        "policy_summary": {
            "location_no": "Loc 01",
            "piam_code": None,
            "period_from": "01/01/2026",
            "period_to": "31/12/2026",
            "risk_location": "Lot 1",
            "construction_class": "C1A",
            "occupied_as": "Warehouse",
            "total_sum_insured": "1000000.00",
            "source_pages": [1],
        },
        "premium_breakdown": {
            "gross_premium": "1000.00",
            "total_payable": "1090.00",
            "page_number": 1,
        },
        "policy_summary_provenance": {
            "location_no": {
                "page_number": 1,
                "all_pages": [1],
                "evidence_quote": "Location No: Loc 01",
                "verification": "text_verified",
            }
        },
        "premium_breakdown_provenance": {
            "gross_premium": {
                "page_number": 1,
                "all_pages": [1],
                "evidence_quote": "Gross Premium: RM 1,000.00",
                "verification": "text_verified",
            }
        },
        "math_audit": {"verified": False},
    }

    def _fake_call(*_a, **_kw):
        return {
            "policy_summary_patch": {"piam_code": "1204"},
            "premium_breakdown_patch": {},
            "field_evidence_patch": {
                "piam_code": {"page_number": 1, "evidence_quote": "PIAM Code: 1204"},
            },
            "reviewer_notes": ["Filled PIAM code"],
        }

    out, ran = maybe_run_reviewer_pass(
        merged,
        slot="existing_policy",
        filename="sample.pdf",
        operative_pages=[1],
        total_pages=1,
        page_texts=page_texts,
        page_images={},
        actor_user_id=None,
        telemetry=[],
        telemetry_lock=threading.Lock(),
        call_gemini_fn=_fake_call,
        build_media_fn=lambda *_a, **_kw: [],
        pdf_bytes=pdf_bytes,
    )
    assert ran is True
    # Unpatched evidence quotes must survive reviewer pass
    loc_prov = out["policy_summary_provenance"]["location_no"]
    assert loc_prov["evidence_quote"] == "Location No: Loc 01"
    assert loc_prov["page_number"] == 1
    assert loc_prov.get("boxes")

    gp_prov = out["premium_breakdown_provenance"]["gross_premium"]
    assert gp_prov["evidence_quote"] == "Gross Premium: RM 1,000.00"
    assert gp_prov["page_number"] == 1
    assert gp_prov.get("boxes")

    # Patched field gets grounded + boxed too
    piam_prov = out["policy_summary_provenance"]["piam_code"]
    assert out["policy_summary"]["piam_code"] == "1204"
    assert piam_prov["evidence_quote"] == "PIAM Code: 1204"
    assert piam_prov.get("boxes")
