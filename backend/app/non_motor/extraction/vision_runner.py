"""Zero-regex unified native-PDF Gemini AI extraction runner with per-page & fleet logs."""

from __future__ import annotations

import base64
from datetime import datetime, timezone
import time
from typing import Any, Callable

from sqlalchemy.orm import Session

from app.non_motor.extraction.batch_merger import merge_extraction_batches
from app.non_motor.extraction.page_telemetry import build_sub_pdf
from app.non_motor.extraction.page_triage import (
    compute_rolling_batch_eta,
    emit_extraction_progress,
    triage_operative_pages,
)
from app.services.ai_fleet_gateway import get_fleet_gateway
from app.services.gemini_account_service import get_key_pool
from app.shared.gemini_parts import extract_json_object

OPERATIVE_BATCH_SIZE = 20

SLOT_LABELS: dict[str, str] = {
    "existing_policy": "Existing Policy",
    "renewal_quotation": "Renewal Quotation",
    "renewal_policy": "Renewal Policy",
}

_EXTRACTION_SCHEMA_JSON = """{
  "policy_summary": {
    "insurer": string|null, "policy_or_quote_no": string|null, "document_type": string|null,
    "date_of_issue": string|null, "invoice_no": string|null, "replacing_policy_no": string|null,
    "insured_name": string|null, "interested_parties": string|null, "policy_class": string|null,
    "scope_of_cover": string|null, "location_no": string|null, "risk_location": string|null,
    "construction_class": string|null, "occupied_as": string|null, "piam_code": string|null,
    "tariff_group": string|null, "period_from": string|null, "period_to": string|null,
    "currency": string|null, "total_sum_insured": string|null, "total_payable": string|null,
    "source_pages": [int]
  },
  "locations_and_risks": [{"location_no": string|null, "address_or_site": string, "occupancy_or_business": string|null, "construction_or_spec": string|null, "codes_or_rates": string|null, "page_number": int}],
  "endorsements": [{"endorsement_no": string|null, "effective_date": string|null, "additional_or_refund_due": string|null, "summary": string, "page_number": int}],
  "dynamic_sections": [{"section_title": string, "rows": [{"label": string, "value": string, "page_number": int}]}],
  "coverage_items": [{"item_no": string|null, "title": string, "description": string|null, "sum_insured": string|null, "rate": string|null, "premium": string|null, "basis": string|null, "page_number": int}],
  "perils_covered": [{"code": string|null, "title": string, "charge_type": "chargeable"|"free", "rate": string|null, "premium": string|null, "excess_note": string|null, "page_number": int}],
  "premium_breakdown": {"basic_premium": string|null, "extensions_total": string|null, "discount_or_loading": string|null, "gross_premium": string|null, "service_tax_pct": string|null, "service_tax_amount": string|null, "stamp_duty": string|null, "adjustment_amount": string|null, "total_payable": string|null, "math_check_note": string|null, "page_number": int|null},
  "excesses_and_deductibles": [{"title": string, "amount_or_formula": string, "applies_to": string|null, "page_number": int}],
  "clauses_and_warranties": [{"code": string|null, "title": string, "category": "warranty"|"clause"|"endorsement"|"extension"|"exclusion"|"subjectivity"|"peril", "charge_type": "chargeable"|"free"|"warranty"|"exclusion", "sub_limit_or_note": string|null, "summary": string, "page_number": int}],
  "uncertain_or_low_clarity": [{"item": string, "note": string, "page_number": int|null}],
  "key_highlights": [string],
  "page_logs": [{"page_number": int, "page_role": string, "detected_summary": string, "items_found": int}]
}"""


def get_non_motor_ai_status() -> dict[str, Any]:
    """Inspect active AI Fleet accounts for Non-Motor availability without importing Motor DB models."""
    pool = get_key_pool()
    try:
        pool.sync_accounts()
    except Exception:
        pass
    healthy = [acc for acc in pool.get_accounts() if not acc.is_paused and acc.status not in ("denied", "invalid_key")]
    dedicated = [acc for acc in healthy if (getattr(acc, "workload_scope", "all") or "all") == "non_motor_only"]
    shared = [acc for acc in healthy if (getattr(acc, "workload_scope", "all") or "all") == "all"]
    return {
        "ai_ready": bool(dedicated or shared),
        "mode": "dedicated" if dedicated else ("shared_fallback" if shared else "unconfigured"),
        "dedicated_keys_count": len(dedicated), "shared_fallback_keys_count": len(shared),
        "key_labels": [acc.label for acc in (dedicated or shared)],
    }


def build_non_motor_batch_prompt(
    *,
    slot: str,
    batch_pages: list[int],
    total_pages: int,
    filename: str = "document.pdf",
) -> str:
    """Build native-PDF Underwriter & Financial Auditor prompt with exact original page mapping."""
    slot_label = SLOT_LABELS.get(slot, slot)
    mapping = ", ".join(f"PDF p.{i + 1} = Orig p.{orig}" for i, orig in enumerate(batch_pages))
    return (
        f"You are an elite Malaysian commercial insurance underwriter & financial auditor inspecting `{filename}` ({slot_label}, {total_pages} pages total).\n"
        f"Attached is a lossless native PDF subset. Page map: [{mapping}]. ALWAYS cite the **Original page number (Orig p.N)**.\n\n"
        f"THINK LIKE 30 SENIOR UNDERWRITERS — HANDLE ANY PDF STRUCTURE:\n"
        f"1. **Document Hierarchy & Stacked Endorsements:** Policies often staple Endorsements (`*003`, `*001` showing `TOTAL DUE: RM 0.00`) on top of the Base Policy Schedule and trailing Tax Invoice. Reconcile ALL pages chronologically: record every endorsement in `endorsements`, reflect the **latest amended truth** (Insured, Interested Parties/Mortgagees, Plot/Risk addresses), and take the **true Policy Gross Premium, Service Tax, Stamp Duty, and Total Due** from the Base Schedule / Invoice — NEVER let a RM 0.00 endorsement hide the real policy premium!\n"
        f"2. **Spatial & Multi-Column Vision:** Read multi-column headers, split tables, indented blocks, and checkbox grids accurately row-by-row.\n"
        f"3. **Focused Core + Universal Class Adaptation:** Lock accurately onto Policy Period, Total Sum Insured, Gross Premium, Total Due, Location No., Situation of Risk, Construction Class, Occupied As, PIAM Code, EVERY numbered Property/Coverage item (`1.01`, `1.02`, ..., `10.02`, etc.), and ALL attached perils/clauses (e.g., `FP003`, `P003`, `F-PL1`, `FW26`, `LMA5410`). Set `charge_type: 'chargeable'` on any peril/extension carrying a rate or premium. For non-Fire classes (Liability, CAR, GPA, Marine, Cyber, etc.), leave inapplicable Fire fields `null` and populate `dynamic_sections` with the class-specific limits, deductibles, and schedules.\n"
        f"4. **Financial Math Audit:** Verify whether Basic/Property + Extensions - Discount = Gross Premium, and Gross + Service Tax + Stamp Duty + Rounding = Total Payable, writing a clear note in `premium_breakdown.math_check_note`.\n"
        f"5. **Per-Page Detection Log:** Output one `page_logs` entry for EVERY Original page in this subset explaining what was on that page (`detected_summary`) and how many items were extracted.\n\n"
        f"Return a single strict JSON object:\n{_EXTRACTION_SCHEMA_JSON}"
    )


def _run_native_pdf_call(
    page_subset: list[int],
    *,
    pdf_bytes: bytes,
    slot: str,
    total_pages: int,
    filename: str,
    actor_user_id: str | None,
    telemetry: list[dict[str, Any]],
) -> dict[str, Any] | None:
    sub_pdf = build_sub_pdf(pdf_bytes, page_subset)
    b64_pdf = base64.b64encode(sub_pdf).decode("ascii")
    prompt = build_non_motor_batch_prompt(slot=slot, batch_pages=page_subset, total_pages=total_pages, filename=filename)
    parts: list[dict[str, Any]] = [{"text": prompt}, {"inlineData": {"mimeType": "application/pdf", "data": b64_pdf}}]
    return get_fleet_gateway().execute_gemini_request(
        payload={"contents": [{"role": "user", "parts": parts}], "generationConfig": {"temperature": 0.1, "responseMimeType": "application/json"}},
        purpose="non_motor_extraction",
        filename=filename,
        actor_user_id=actor_user_id,
        timeout_seconds=95.0,
        max_attempts=4,
        max_wait_seconds=150.0,
        telemetry_log=telemetry,
        parse_fn=lambda d: extract_json_object(d) or None,
    )


def _assemble_full_page_logs(operative_pages: list[int], skipped: list[dict[str, Any]], extracted_logs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_page: dict[int, dict[str, Any]] = {}
    for item in extracted_logs or []:
        pno = item.get("page_number")
        if isinstance(pno, int) and pno > 0:
            by_page[pno] = {
                "page_number": pno, "status": "read",
                "page_role": str(item.get("page_role") or "operative_page"),
                "detected_summary": str(item.get("detected_summary") or item.get("brief_label") or "Extracted by AI"),
                "items_found": int(item.get("items_found") or 0),
            }
    for pno in operative_pages:
        by_page.setdefault(pno, {"page_number": pno, "status": "read", "page_role": "operative_page", "detected_summary": "Read in native PDF pass", "items_found": 0})
    for sk in skipped or []:
        pno = sk.get("page_number")
        if isinstance(pno, int) and pno > 0 and pno not in by_page:
            by_page[pno] = {
                "page_number": pno, "status": "skipped",
                "page_role": str(sk.get("page_type") or "boilerplate"),
                "detected_summary": f"Skipped: {sk.get('reason') or 'Boilerplate / Brochure'}",
                "items_found": 0,
            }
    return [by_page[k] for k in sorted(by_page)]


def _build_vision_meta(
    *,
    started_mono: float,
    final_eta: dict[str, Any],
    total_pages: int,
    operative_pages: list[int],
    skipped: list[dict[str, Any]],
    page_logs: list[dict[str, Any]],
    triage: dict[str, Any],
    batches_processed: int,
    telemetry: list[dict[str, Any]],
    math_verified: bool,
) -> dict[str, Any]:
    fleet_calls = [
        {
            "stage": t.get("stage"), "model": t.get("model"), "lane_id": t.get("slot_id"),
            "status_code": t.get("status_code"), "is_success": bool(t.get("is_success")),
            "total_tokens": int(t.get("total_tokens") or 0), "latency_ms": int(t.get("latency_ms") or 0),
            "error": t.get("error"),
        }
        for t in telemetry
    ]
    return {
        "schema_version": "nm_v4_native_pdf", "extracted_at": datetime.now(timezone.utc).isoformat(),
        "duration_seconds": round(time.monotonic() - started_mono, 1), "sec_per_batch": final_eta["sec_per_batch"],
        "total_pages": total_pages, "pages_scanned": len(operative_pages), "operative_pages": operative_pages,
        "pages_skipped_boilerplate": len(skipped), "skipped_boilerplate_pages": skipped,
        "page_logs": page_logs, "fleet_calls": fleet_calls,
        "triage_bypassed": bool(triage.get("triage_bypassed")), "batches_processed": batches_processed,
        "models_used": sorted({str(t.get("model") or "") for t in telemetry if t.get("model")}),
        "total_tokens": sum(int(t.get("total_tokens") or 0) for t in telemetry), "math_verified": math_verified,
    }


def extract_non_motor_pdf_with_vision(
    pdf_bytes: bytes, *, slot: str, filename: str = "document.pdf", actor_user_id: str | None = None,
    api_key: str | None = None, settings: Any = None, db: Session | None = None,
    on_progress: Callable[[dict[str, Any]], None] | None = None,
    historical_benchmarks: dict[str, Any] | None = None,
    clause_rules: list[dict[str, Any]] | None = None, skip_triage: bool = False,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Zero-regex unified Native-PDF Gemini extraction with visual scout & per-page logs."""
    started_mono, telemetry = time.monotonic(), []
    prior_sec = float((historical_benchmarks or {}).get("sec_per_operative_batch") or 5.5)
    emit_extraction_progress(on_progress, {"stage": "scanning_pages", "stage_label": "Inspecting PDF pages...", "progress_pct": 14})
    triage = triage_operative_pages(pdf_bytes, filename=filename, slot=slot, actor_user_id=actor_user_id, telemetry=telemetry, on_progress=on_progress, skip_triage=skip_triage)
    total_pages, operative_pages, skipped = triage["total_pages"], triage["operative_pages"], triage["skipped_boilerplate"]
    chunks = [operative_pages[i : i + OPERATIVE_BATCH_SIZE] for i in range(0, len(operative_pages), OPERATIVE_BATCH_SIZE)]
    init_eta = compute_rolling_batch_eta(completed_batches=0, total_batches=len(chunks), elapsed_sec=time.monotonic() - started_mono, historical_sec_per_batch=prior_sec)
    emit_extraction_progress(on_progress, {
        "stage": "rendering_pages", "stage_label": f"Reading {len(operative_pages)} native PDF pages (skipped {len(skipped)} wording/promo)",
        "progress_pct": 45, "pages_total": total_pages, "pages_selected": len(operative_pages),
        "pages_skipped_boilerplate": len(skipped), "skipped_boilerplate_pages": skipped[:25], "batches_done": 0, "batches_total": len(chunks),
        "estimated_total_seconds": init_eta["estimated_total_seconds"], "estimated_remaining_seconds": init_eta["eta_seconds"],
    })
    batch_results, pages_read, extract_started = [], 0, time.monotonic()
    for idx, page_subset in enumerate(chunks):
        parsed = _run_native_pdf_call(page_subset, pdf_bytes=pdf_bytes, slot=slot, total_pages=total_pages, filename=filename, actor_user_id=actor_user_id, telemetry=telemetry)
        pages_read += len(page_subset)
        if isinstance(parsed, dict):
            batch_results.append(parsed)
            partial, confirmed = merge_extraction_batches(batch_results, page_count=total_pages, triage_meta=triage, clause_rules=clause_rules)
            partial.pop("_math_verified", None)
            eta = compute_rolling_batch_eta(completed_batches=idx + 1, total_batches=len(chunks), elapsed_sec=time.monotonic() - extract_started, historical_sec_per_batch=prior_sec)
            emit_extraction_progress(on_progress, {
                "stage": "extracting_details", "stage_label": f"Confirmed {len(confirmed)} sections · {pages_read}/{len(operative_pages)} pages audited",
                "progress_pct": 52 + int(40 * ((idx + 1) / max(1, len(chunks)))), "pages_total": total_pages, "pages_selected": len(operative_pages),
                "pages_skipped_boilerplate": len(skipped), "pages_read_so_far": pages_read, "batches_done": idx + 1, "batches_total": len(chunks),
                "estimated_remaining_seconds": eta["eta_seconds"], "confirmed_sections": confirmed, "partial_payload": partial,
            })
    if not batch_results:
        raise RuntimeError("AI Native-PDF extraction returned no structured JSON payload.")
    merged, _ = merge_extraction_batches(batch_results, page_count=total_pages, triage_meta=triage, clause_rules=clause_rules)
    math_verified = bool(merged.pop("_math_verified", False))
    full_logs = _assemble_full_page_logs(operative_pages, skipped, merged.get("page_logs") or [])
    merged["page_logs"] = merged["page_index"] = full_logs
    final_eta = compute_rolling_batch_eta(completed_batches=len(chunks), total_batches=len(chunks), elapsed_sec=time.monotonic() - extract_started, historical_sec_per_batch=prior_sec)
    meta = _build_vision_meta(started_mono=started_mono, final_eta=final_eta, total_pages=total_pages, operative_pages=operative_pages, skipped=skipped, page_logs=full_logs, triage=triage, batches_processed=len(batch_results), telemetry=telemetry, math_verified=math_verified)
    return merged, meta
