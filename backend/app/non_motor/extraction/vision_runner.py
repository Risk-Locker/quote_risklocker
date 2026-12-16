"""2-Pass Pure Gemini Vision PDF extraction runner with rolling ETA & progressive hydration."""

from __future__ import annotations

import base64
from datetime import datetime, timezone
import time
from typing import Any, Callable

import fitz
from sqlalchemy.orm import Session

from app.non_motor.extraction.batch_merger import merge_extraction_batches
from app.non_motor.extraction.page_telemetry import extract_structured_text_for_pages
from app.non_motor.extraction.page_triage import (
    compute_rolling_batch_eta,
    emit_extraction_progress,
    triage_operative_pages,
)
from app.services.ai_fleet_gateway import get_fleet_gateway
from app.services.gemini_account_service import get_key_pool
from app.shared.gemini_parts import extract_json_object

OPERATIVE_BATCH_SIZE = 6

SLOT_LABELS: dict[str, str] = {
    "existing_policy": "Existing Policy",
    "renewal_quotation": "Renewal Quotation",
    "renewal_policy": "Renewal Policy",
}

_EXTRACTION_SCHEMA_JSON = """{
  "policy_summary": {
    "insurer": string|null, "policy_or_quote_no": string|null, "document_type": string|null,
    "date_of_issue": string|null, "account_code": string|null, "product_code": string|null,
    "invoice_no": string|null, "replacing_policy_no": string|null, "insured_name": string|null,
    "insured_brn": string|null, "correspondence_address": string|null, "interested_parties": string|null,
    "policy_class": string|null, "scope_of_cover": string|null, "location_no": string|null,
    "risk_location": string|null, "construction_class": string|null, "occupied_as": string|null,
    "piam_code": string|null, "tariff_group": string|null, "basic_rate": string|null,
    "period_from": string|null, "period_to": string|null, "currency": string|null,
    "total_sum_insured": string|null, "total_payable": string|null, "source_pages": [int]
  },
  "locations_and_risks": [{"location_no": string|null, "address_or_site": string, "occupancy_or_business": string|null, "construction_or_spec": string|null, "codes_or_rates": string|null, "key_attributes": [{"label": string, "value": string}], "page_number": int}],
  "dynamic_sections": [{"section_title": string, "rows": [{"label": string, "value": string, "page_number": int}]}],
  "coverage_items": [{"item_no": string|null, "title": string, "description": string|null, "sum_insured": string|null, "rate": string|null, "premium": string|null, "basis": string|null, "page_number": int}],
  "perils_covered": [{"code": string|null, "title": string, "excess_note": string|null, "page_number": int}],
  "premium_breakdown": {"basic_premium": string|null, "extensions_total": string|null, "discount_or_loading": string|null, "gross_premium": string|null, "service_tax_pct": string|null, "service_tax_amount": string|null, "stamp_duty": string|null, "adjustment_amount": string|null, "total_payable": string|null, "page_number": int|null},
  "excesses_and_deductibles": [{"title": string, "amount_or_formula": string, "applies_to": string|null, "page_number": int}],
  "clauses_and_warranties": [{"code": string|null, "title": string, "category": "warranty"|"clause"|"endorsement"|"extension"|"exclusion"|"subjectivity"|"peril", "sub_limit_or_note": string|null, "summary": string, "page_number": int}],
  "not_found_or_missing": [{"field_or_item": string, "reason": string}],
  "uncertain_or_low_clarity": [{"item": string, "note": string, "page_number": int|null}],
  "key_highlights": [string],
  "page_index": [{"page_number": int, "page_type": string, "brief_label": string}]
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
    mode = "dedicated" if dedicated else ("shared_fallback" if shared else "unconfigured")
    return {
        "ai_ready": bool(dedicated or shared),
        "mode": mode,
        "dedicated_keys_count": len(dedicated),
        "shared_fallback_keys_count": len(shared),
        "key_labels": [acc.label for acc in (dedicated or shared)],
    }


def build_non_motor_batch_prompt(
    *,
    slot: str,
    batch_pages: list[int],
    total_pages: int,
    filename: str = "document.pdf",
) -> str:
    """Build strict Gemini Vision extraction prompt for a batch of operative Non-Motor pages."""
    slot_label = SLOT_LABELS.get(slot, slot)
    pages_str = ", ".join(str(p) for p in batch_pages)
    return (
        f"You are a senior Malaysian commercial Non-Motor insurance analyst extracting deal-critical truth.\n"
        f"Document role: {slot_label} | File: {filename} | Reading pages [{pages_str}] of {total_pages}.\n"
        f"Each image is prefixed with [Page N of {total_pages}].\n\n"
        f"STRICT EXTRACTION RULES:\n"
        f"1. Capture primary identifier verbatim into `policy_summary.policy_or_quote_no`.\n"
        f"2. Extract `period_from`, `period_to`, `location_no`, `risk_location`, `occupied_as`, `piam_code`, `total_sum_insured`, `gross_premium`, `total_payable`, plus class-specific limits into `dynamic_sections`.\n"
        f"3. Extract all sites in `locations_and_risks` and every numbered property item into `coverage_items`.\n"
        f"4. Checkbox peril grids: extract ONLY ticked/checked rows into `perils_covered` and ONLY excesses on ticked rows.\n"
        f"5. Preserve exact printed clause/peril codes (`FP003`, `FP005A`, `FP006B`, `FP008V`, `FP008B`, `FP012B`, `FP013`, `FEA01`, `FC*`, `FW*`) and sub-limits.\n"
        f"6. List omitted expected fields under `not_found_or_missing` and ambiguous items under `uncertain_or_low_clarity`. Zero hallucination.\n"
        f"7. When an aligned text reference is provided alongside the image, use it to preserve exact multi-column table alignment and verbatim codes/amounts while verifying ticked checkboxes visually on the image.\n\n"
        f"Return a single strict JSON object:\n{_EXTRACTION_SCHEMA_JSON}"
    )


def _render_operative_page_images(pdf_bytes: bytes, operative_pages: list[int]) -> list[tuple[int, str]]:
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        matrix = fitz.Matrix(2.0, 2.0)
        return [
            (p_num, base64.b64encode(doc[p_num - 1].get_pixmap(matrix=matrix, alpha=False).tobytes("jpeg", jpg_quality=85)).decode("ascii"))
            for p_num in operative_pages
        ]
    finally:
        doc.close()


def _run_vision_batch(
    chunk: list[tuple[int, str]],
    *,
    slot: str,
    total_pages: int,
    filename: str,
    actor_user_id: str | None,
    telemetry: list[dict[str, Any]],
    aligned_texts: dict[int, str] | None = None,
) -> dict[str, Any] | None:
    prompt = build_non_motor_batch_prompt(slot=slot, batch_pages=[p for p, _ in chunk], total_pages=total_pages, filename=filename)
    parts: list[dict[str, Any]] = [{"text": prompt}]
    for page_num, b64_img in chunk:
        parts.append({"text": f"[Page {page_num} of {total_pages}]"})
        aligned = (aligned_texts or {}).get(page_num)
        if aligned:
            parts.append({"text": f"[Page {page_num} aligned text reference]\n{aligned}"})
        parts.append({"inlineData": {"mimeType": "image/jpeg", "data": b64_img}})
    return get_fleet_gateway().execute_gemini_request(
        payload={"contents": [{"role": "user", "parts": parts}], "generationConfig": {"temperature": 0.1, "responseMimeType": "application/json"}},
        purpose="non_motor_extraction",
        filename=filename,
        actor_user_id=actor_user_id,
        timeout_seconds=75.0,
        max_attempts=4,
        max_wait_seconds=120.0,
        telemetry_log=telemetry,
        parse_fn=lambda d: extract_json_object(d) or None,
    )


def _emit_batch_done(
    on_progress: Callable[[dict[str, Any]], None] | None,
    *,
    batch_idx: int,
    total_batches: int,
    pages_read: int,
    total_pages: int,
    page_count_op: int,
    skipped_count: int,
    partial: dict[str, Any],
    confirmed: list[str],
    eta: dict[str, Any],
) -> None:
    emit_extraction_progress(on_progress, {
        "stage": "extracting_details",
        "stage_label": f"Confirmed {len(confirmed)} sections · {pages_read}/{page_count_op} operative pages read",
        "progress_pct": 48 + int(42 * (batch_idx / max(1, total_batches))),
        "pages_total": total_pages, "pages_selected": page_count_op, "pages_skipped_boilerplate": skipped_count,
        "pages_read_so_far": pages_read, "batches_done": batch_idx, "batches_total": total_batches,
        "estimated_remaining_seconds": eta["eta_seconds"], "confirmed_sections": confirmed, "partial_payload": partial,
    })


def _build_vision_meta(
    *,
    started_mono: float,
    final_eta: dict[str, Any],
    total_pages: int,
    pages_scanned: int,
    skipped: list[dict[str, Any]],
    triage: dict[str, Any],
    batches_processed: int,
    telemetry: list[dict[str, Any]],
    math_verified: bool,
) -> dict[str, Any]:
    return {
        "schema_version": "nm_v3", "extracted_at": datetime.now(timezone.utc).isoformat(),
        "duration_seconds": round(time.monotonic() - started_mono, 1), "sec_per_batch": final_eta["sec_per_batch"],
        "total_pages": total_pages, "pages_scanned": pages_scanned,
        "pages_skipped_boilerplate": len(skipped), "skipped_boilerplate_pages": skipped,
        "triage_bypassed": bool(triage.get("triage_bypassed")), "batches_processed": batches_processed,
        "models_used": sorted({str(t.get("model") or "") for t in telemetry if t.get("model")}),
        "total_tokens": sum(int(t.get("total_tokens") or 0) for t in telemetry), "math_verified": math_verified,
    }


def extract_non_motor_pdf_with_vision(
    pdf_bytes: bytes,
    *,
    slot: str,
    filename: str = "document.pdf",
    actor_user_id: str | None = None,
    api_key: str | None = None,
    settings: Any = None,
    db: Session | None = None,
    on_progress: Callable[[dict[str, Any]], None] | None = None,
    historical_benchmarks: dict[str, Any] | None = None,
    clause_rules: list[dict[str, Any]] | None = None,
    skip_triage: bool = False,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """2-Pass Pure Gemini Image Vision extraction with rolling ETA & progressive batch hydration."""
    started_mono, telemetry = time.monotonic(), []
    prior_sec = float((historical_benchmarks or {}).get("sec_per_operative_batch") or 5.5)
    emit_extraction_progress(on_progress, {"stage": "scanning_pages", "stage_label": "Scanning PDF pages...", "progress_pct": 18})
    triage = triage_operative_pages(pdf_bytes, filename=filename, slot=slot, actor_user_id=actor_user_id, telemetry=telemetry, on_progress=on_progress, skip_triage=skip_triage)
    total_pages, operative_pages, skipped = triage["total_pages"], triage["operative_pages"], triage["skipped_boilerplate"]
    aligned_texts = extract_structured_text_for_pages(pdf_bytes, operative_pages)
    page_images = _render_operative_page_images(pdf_bytes, operative_pages)
    chunks = [page_images[i : i + OPERATIVE_BATCH_SIZE] for i in range(0, len(page_images), OPERATIVE_BATCH_SIZE)]
    init_eta = compute_rolling_batch_eta(completed_batches=0, total_batches=len(chunks), elapsed_sec=time.monotonic() - started_mono, historical_sec_per_batch=prior_sec)
    emit_extraction_progress(on_progress, {
        "stage": "rendering_pages", "stage_label": f"Selected {len(operative_pages)} operative pages (skipped {len(skipped)} brochure/boilerplate)",
        "progress_pct": 42, "pages_total": total_pages, "pages_selected": len(operative_pages), "pages_skipped_boilerplate": len(skipped),
        "skipped_boilerplate_pages": skipped[:25], "batches_done": 0, "batches_total": len(chunks),
        "estimated_total_seconds": init_eta["estimated_total_seconds"], "estimated_remaining_seconds": init_eta["eta_seconds"],
    })
    batch_results, pages_read, extract_started = [], 0, time.monotonic()
    for idx, chunk in enumerate(chunks):
        parsed = _run_vision_batch(chunk, slot=slot, total_pages=total_pages, filename=filename, actor_user_id=actor_user_id, telemetry=telemetry, aligned_texts=aligned_texts)
        pages_read += len(chunk)
        if isinstance(parsed, dict):
            batch_results.append(parsed)
            partial, confirmed = merge_extraction_batches(batch_results, page_count=total_pages, triage_meta=triage, clause_rules=clause_rules)
            partial.pop("_math_verified", None)
            eta = compute_rolling_batch_eta(completed_batches=idx + 1, total_batches=len(chunks), elapsed_sec=time.monotonic() - extract_started, historical_sec_per_batch=prior_sec)
            _emit_batch_done(on_progress, batch_idx=idx + 1, total_batches=len(chunks), pages_read=pages_read, total_pages=total_pages, page_count_op=len(page_images), skipped_count=len(skipped), partial=partial, confirmed=confirmed, eta=eta)
    if not batch_results:
        raise RuntimeError("AI Vision extraction returned no structured JSON payload.")
    merged, _ = merge_extraction_batches(batch_results, page_count=total_pages, triage_meta=triage, clause_rules=clause_rules)
    math_verified = bool(merged.pop("_math_verified", False))
    final_eta = compute_rolling_batch_eta(completed_batches=len(chunks), total_batches=len(chunks), elapsed_sec=time.monotonic() - extract_started, historical_sec_per_batch=prior_sec)
    meta = _build_vision_meta(started_mono=started_mono, final_eta=final_eta, total_pages=total_pages, pages_scanned=len(page_images), skipped=skipped, triage=triage, batches_processed=len(batch_results), telemetry=telemetry, math_verified=math_verified)
    return merged, meta
