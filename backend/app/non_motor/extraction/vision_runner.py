"""Hybrid multimodal Gemini Vision + layout-text extraction runner with independent verification."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import gc
import threading
import time
from typing import Any, Callable

from sqlalchemy.orm import Session

from app.core.errors import AIExtractionUnavailableException
from app.non_motor.extraction.batch_merger import merge_extraction_batches
from app.non_motor.extraction.consensus_verifier import run_blind_consensus_verification
from app.non_motor.extraction.document_classifier import classify_non_motor_document
from app.non_motor.extraction.document_fingerprinter import fingerprint_non_motor_pdf
from app.non_motor.extraction.extraction_prompts import (
    SLOT_LABELS,
    SYSTEM_INSTRUCTION,
    build_blueprint_prompt_block,
    build_core_risk_prompt,
    build_perils_clauses_prompt,
    build_property_financials_prompt,
)
from app.non_motor.extraction.math_auditor import run_decimal_math_audit
from app.non_motor.extraction.page_grounder import ground_extracted_payload
from app.non_motor.extraction.page_telemetry import (
    extract_page_texts_and_tables,
    render_page_images_for_extraction,
)
from app.non_motor.extraction.page_triage import (
    ExtractionCancelledError,
    compute_rolling_batch_eta,
    emit_extraction_progress,
    triage_operative_pages,
)
from app.non_motor.extraction.self_corrector import run_self_correction_loop
from app.services.ai_fleet_gateway import get_fleet_gateway
from app.services.gemini_account_service import get_key_pool
from app.shared.gemini_parts import extract_json_object

OPERATIVE_BATCH_SIZE = 4
_PASS_BUILDERS = {
    "core_risk": build_core_risk_prompt,
    "property_financials": build_property_financials_prompt,
    "perils_clauses": build_perils_clauses_prompt,
}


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


def build_non_motor_batch_prompt(*, slot: str, batch_pages: list[int], total_pages: int, filename: str = "document.pdf") -> str:
    """Backwards-compatible prompt helper delegating to Pass A core prompt."""
    return build_core_risk_prompt(slot=slot, batch_pages=batch_pages, total_pages=total_pages, filename=filename)


def _build_chunk_media_parts(page_subset: list[int], total_pages: int, page_texts: dict[int, dict[str, Any]], page_images: dict[int, str]) -> list[dict[str, Any]]:
    parts: list[dict[str, Any]] = []
    for pno in page_subset:
        txt = str((page_texts.get(pno) or {}).get("text") or "").strip()
        header = f"=== PHYSICAL PAGE {pno} OF {total_pages} ==="
        parts.append({"text": f"{header}\n{txt}" if txt else f"{header}\n[Scanned / Image Page]"})
        b64 = page_images.get(pno)
        if b64:
            parts.append({"inlineData": {"mimeType": "image/jpeg", "data": b64}})
    return parts


def _call_gemini_json(
    media_parts: list[dict[str, Any]], prompt: str, *, stage: str, filename: str, actor_user_id: str | None,
    telemetry: list[dict[str, Any]], telemetry_lock: threading.Lock, exclude_slot_ids: set[str] | None = None, max_tokens: int = 8192,
) -> dict[str, Any] | None:
    payload = {
        "system_instruction": {"parts": [{"text": SYSTEM_INSTRUCTION}]},
        "contents": [{"role": "user", "parts": [*media_parts, {"text": prompt}]}],
        "generationConfig": {"temperature": 0.0, "maxOutputTokens": max_tokens, "responseMimeType": "application/json"},
    }
    local_tel: list[dict[str, Any]] = []
    gw = get_fleet_gateway()
    try:
        try:
            res = gw.execute_gemini_request(
                payload=payload, purpose="non_motor_extraction", filename=filename, actor_user_id=actor_user_id,
                exclude_slot_ids=exclude_slot_ids, timeout_seconds=38.0, max_attempts=6, max_wait_seconds=180.0,
                telemetry_log=local_tel, parse_fn=lambda d: extract_json_object(d) or None,
            )
        except Exception as exc:
            err_low = str(exc).lower()
            should_retry_all_slots = bool(
                exclude_slot_ids
                and (
                    isinstance(exc, AIExtractionUnavailableException)
                    or "no_eligible_keys" in err_low
                    or "eligible" in err_low
                    or "no active" in err_low
                    or "unavailable" in err_low
                )
            )
            if should_retry_all_slots:
                res = gw.execute_gemini_request(
                    payload=payload, purpose="non_motor_extraction", filename=filename, actor_user_id=actor_user_id,
                    exclude_slot_ids=None, timeout_seconds=38.0, max_attempts=6, max_wait_seconds=180.0,
                    telemetry_log=local_tel, parse_fn=lambda d: extract_json_object(d) or None,
                )
            else:
                raise
    finally:
        with telemetry_lock:
            for t in local_tel:
                telemetry.append({**t, "stage": stage})
    return res if isinstance(res, dict) else None


def _passes_for_chunk(chunk_idx: int, total_chunks: int, chunk_pages: list[int], triage: dict[str, Any]) -> list[str]:
    if not triage.get("needs_triage"):
        return ["core_risk", "property_financials", "perils_clauses"]
    roles = {str((triage.get("page_roles") or {}).get(p) or "unknown").lower() for p in chunk_pages}
    passes: list[str] = []
    if chunk_idx == 0 or roles & {"endorsement", "policy_schedule", "operative_schedule", "risk_and_items", "cover_letter_or_signature", "unknown"}:
        passes.append("core_risk")
    if chunk_idx in (0, total_chunks - 1) or roles & {"policy_schedule", "operative_schedule", "risk_and_items", "premium_and_invoice", "endorsement", "unknown"}:
        passes.append("property_financials")
    if roles & {"perils_and_clauses_list", "clauses_and_warranties", "policy_schedule", "operative_schedule", "endorsement", "unknown"}:
        passes.append("perils_clauses")
    return passes or ["core_risk"]


def _assemble_full_page_logs(operative_pages: list[int], skipped: list[dict[str, Any]], extracted_logs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    op_set = set(operative_pages)
    by_page: dict[int, dict[str, Any]] = {}
    for item in extracted_logs or []:
        pno = item.get("page_number")
        if isinstance(pno, int) and pno in op_set:
            by_page[pno] = {
                "page_number": pno, "status": "read", "page_role": str(item.get("page_role") or "operative_page"),
                "detected_summary": str(item.get("detected_summary") or item.get("brief_label") or "Extracted by AI"),
                "items_found": int(item.get("items_found") or 0),
            }
    for pno in operative_pages:
        by_page.setdefault(pno, {"page_number": pno, "status": "read", "page_role": "operative_page", "detected_summary": "Audited in hybrid pass", "items_found": 0})
    for sk in skipped or []:
        pno = sk.get("page_number")
        if isinstance(pno, int) and pno not in op_set and pno not in by_page:
            by_page[pno] = {
                "page_number": pno, "status": "skipped", "page_role": str(sk.get("page_type") or "boilerplate"),
                "detected_summary": f"Skipped: {sk.get('reason') or 'Boilerplate / Brochure'}", "items_found": 0,
            }
    return [by_page[k] for k in sorted(by_page)]


def _build_vision_meta(
    *, started_mono: float, final_eta: dict[str, Any], total_pages: int, operative_pages: list[int],
    skipped: list[dict[str, Any]], page_logs: list[dict[str, Any]], triage: dict[str, Any],
    batches_processed: int, telemetry: list[dict[str, Any]], math_audit: dict[str, Any], reviewer_pass_ran: bool,
    fingerprint: dict[str, Any] | None = None, detected_class_slugs: list[str] | None = None,
    applied_pattern_ids: list[str] | None = None,
    self_correction: dict[str, Any] | None = None, consensus_summary: dict[str, Any] | None = None,
    archive_fast_mode: bool = False,
) -> dict[str, Any]:
    fleet_calls = [
        {"stage": t.get("stage"), "model": t.get("model"), "lane_id": t.get("slot_id"), "status_code": t.get("status_code"), "is_success": bool(t.get("is_success")), "total_tokens": int(t.get("total_tokens") or 0), "latency_ms": int(t.get("latency_ms") or 0), "error": t.get("error")}
        for t in telemetry
    ]
    return {
        "schema_version": "nm_v7_consensus_grounded", "extracted_at": datetime.now(timezone.utc).isoformat(),
        "duration_seconds": round(time.monotonic() - started_mono, 1), "sec_per_batch": final_eta["sec_per_batch"],
        "total_pages": total_pages, "pages_scanned": len(operative_pages), "operative_pages": operative_pages,
        "pages_skipped_boilerplate": len(skipped), "skipped_boilerplate_pages": skipped,
        "page_logs": page_logs, "fleet_calls": fleet_calls,
        "triage_bypassed": bool(triage.get("triage_bypassed")), "batches_processed": batches_processed,
        "models_used": sorted({str(t.get("model") or "") for t in telemetry if t.get("model")}),
        "total_tokens": sum(int(t.get("total_tokens") or 0) for t in telemetry),
        "math_verified": bool(math_audit.get("verified")), "math_audit": math_audit, "reviewer_pass_ran": reviewer_pass_ran,
        "self_correction": self_correction or {}, "consensus_summary": consensus_summary or {},
        "structural_fingerprint": fingerprint or {},
        "detected_class_slugs": list(detected_class_slugs or []),
        "applied_pattern_ids": list(applied_pattern_ids or []),
        "archive_fast_mode": bool(archive_fast_mode),
    }


def _all_present_core_text_verified(merged: dict[str, Any]) -> bool:
    """Return True only when required identity/dates exist and all present core fields are text_verified."""
    ps = merged.get("policy_summary") or {}
    pb = merged.get("premium_breakdown") or {}
    ps_prov = merged.get("policy_summary_provenance") or {}
    pb_prov = merged.get("premium_breakdown_provenance") or {}
    # Mandatory identity & tenure fields must be non-empty to skip blind consensus
    for req_key in ("insured_name", "period_from", "period_to"):
        if ps.get(req_key) in (None, "", "null"):
            return False
    checked = 0
    for key, src, prov_src in (
        ("insured_name", ps, ps_prov),
        ("period_from", ps, ps_prov),
        ("period_to", ps, ps_prov),
        ("total_sum_insured", ps, ps_prov),
        ("gross_premium", pb, pb_prov),
        ("total_payable", pb, pb_prov),
    ):
        if src.get(key) in (None, "", "null"):
            continue
        checked += 1
        prov = prov_src.get(key) or {}
        if str(prov.get("verification") or "").lower() not in ("text_verified", "consensus_verified"):
            return False
    return checked > 0


def _resolve_studio_blueprint_context(
    fingerprint: dict[str, Any],
    studio_context: dict[str, Any] | None,
) -> tuple[dict[str, Any] | None, str, list[str], list[str]]:
    if not studio_context:
        return None, "", list(fingerprint.get("detected_class_slugs") or []), []
    from app.non_motor.studio.template_resolver import resolve_blueprint_from_loaded_classes

    studio_classes = studio_context.get("studio_classes") or []
    profiles = studio_context.get("insurer_profiles") or []
    patterns = studio_context.get("learned_patterns") or []
    manual_ids = [str(x).strip() for x in (studio_context.get("session_class_ids") or []) if str(x).strip()]
    active_slugs_or_ids = manual_ids or list(fingerprint.get("detected_class_slugs") or [])
    blueprint = resolve_blueprint_from_loaded_classes(studio_classes, active_slugs_or_ids) if active_slugs_or_ids else None
    insurer_slug = str(fingerprint.get("insurer_slug") or "").lower()
    layout_sig = str(fingerprint.get("layout_signature") or "").strip().lower()
    prof = next((p for p in profiles if str(p.get("slug") or "").lower() == insurer_slug), None) if insurer_slug else None
    active_class_ids = {str(c.get("id") or "") for c in ((blueprint or {}).get("classes") or [])}
    matched_patterns = [
        p for p in patterns
        if str(p.get("status") or "").lower() == "approved"
        and p.get("pattern_type") != "clause_alias"
        and (not p.get("insurer_profile_id") or (prof and str(p.get("insurer_profile_id")) == str(prof.get("id"))))
        and (not p.get("class_id") or str(p.get("class_id")) in active_class_ids)
        and (not p.get("producer_signature") or not layout_sig or str(p.get("producer_signature") or "").strip().lower() == layout_sig or str(p.get("producer_signature") or "").strip().lower() in str(fingerprint.get("producer") or "").lower())
    ]
    matched_patterns.sort(key=lambda p: (
        0 if (layout_sig and str(p.get("producer_signature") or "").strip().lower() == layout_sig) else 1,
        0 if (prof and str(p.get("insurer_profile_id") or "") == str(prof.get("id"))) else 1,
        0 if (p.get("class_id") and str(p.get("class_id")) in active_class_ids) else 1,
        0 if p.get("pattern_type") == "correction_example" else 1,
    ))
    bp_block = build_blueprint_prompt_block(blueprint, matched_patterns, prof, fingerprint)
    resolved_slugs = [str(c["slug"]) for c in ((blueprint or {}).get("classes") or [])] or list(fingerprint.get("detected_class_slugs") or [])
    pattern_ids = [str(p["id"]) for p in matched_patterns if p.get("id")]
    return blueprint, bp_block, resolved_slugs, pattern_ids


def extract_non_motor_pdf_with_vision(
    pdf_bytes: bytes, *, slot: str, filename: str = "document.pdf", actor_user_id: str | None = None,
    api_key: str | None = None, settings: Any = None, db: Session | None = None,
    on_progress: Callable[[dict[str, Any]], None] | None = None,
    historical_benchmarks: dict[str, Any] | None = None,
    clause_rules: list[dict[str, Any]] | None = None, skip_triage: bool = False,
    studio_context: dict[str, Any] | None = None, archive_fast_mode: bool = False,
    cancel_check: Callable[[], bool] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Hybrid Vision + PyMuPDF/pdfplumber parallel multi-pass extraction driven by Studio blueprints."""
    def _check_cancel() -> None:
        if cancel_check is not None and cancel_check():
            raise ExtractionCancelledError("Cancelled by user.")

    started_mono, telemetry, tel_lock = time.monotonic(), [], threading.Lock()
    prior_sec = float((historical_benchmarks or {}).get("sec_per_operative_batch") or 5.5)
    _check_cancel()
    emit_extraction_progress(on_progress, {"stage": "scanning_pages", "stage_label": "Fingerprinting PDF & checking document class...", "progress_pct": 12})
    fingerprint = fingerprint_non_motor_pdf(
        pdf_bytes, filename=filename,
        studio_classes=(studio_context or {}).get("studio_classes"),
        insurer_profiles=(studio_context or {}).get("insurer_profiles"),
    )
    manual_class_ids = [str(x).strip() for x in ((studio_context or {}).get("session_class_ids") or []) if str(x).strip()]
    skip_classifier = bool(
        manual_class_ids
        and not fingerprint.get("is_scanned_document")
        and (fingerprint.get("gatekeeper_flag") or "ok") == "ok"
    )
    if not skip_classifier:
        _check_cancel()
        fingerprint = classify_non_motor_document(
            pdf_bytes, fingerprint=fingerprint,
            studio_classes=(studio_context or {}).get("studio_classes"),
            insurer_profiles=(studio_context or {}).get("insurer_profiles"),
            filename=filename, slot=slot, actor_user_id=actor_user_id,
            telemetry=telemetry, telemetry_lock=tel_lock, call_gemini_fn=_call_gemini_json,
        )
    blueprint, bp_block, resolved_slugs, pattern_ids = _resolve_studio_blueprint_context(fingerprint, studio_context)
    triage = triage_operative_pages(
        pdf_bytes, filename=filename, slot=slot, actor_user_id=actor_user_id,
        telemetry=telemetry, on_progress=on_progress, skip_triage=skip_triage, fingerprint=fingerprint,
        cancel_check=cancel_check,
    )
    total_pages, operative_pages, skipped = triage["total_pages"], triage["operative_pages"], triage["skipped_boilerplate"]
    if archive_fast_mode:
        operative_pages = operative_pages[:4]
    page_texts = extract_page_texts_and_tables(pdf_bytes, operative_pages, include_tables=False)
    scanned_set = {p for p, info in page_texts.items() if info.get("is_scanned")}
    page_images = render_page_images_for_extraction(pdf_bytes, operative_pages, scanned_pages=scanned_set)

    chunks = [operative_pages[i : i + OPERATIVE_BATCH_SIZE] for i in range(0, len(operative_pages), OPERATIVE_BATCH_SIZE)]
    if archive_fast_mode:
        tasks = [(0, pn, chunks[0]) for pn in ("core_risk", "property_financials")] if chunks else []
    else:
        tasks = [(ci, pn, ch) for ci, ch in enumerate(chunks) for pn in _passes_for_chunk(ci, len(chunks), ch, triage)]
    init_eta = compute_rolling_batch_eta(completed_batches=0, total_batches=len(tasks), elapsed_sec=time.monotonic() - started_mono, historical_sec_per_batch=prior_sec)
    emit_extraction_progress(on_progress, {
        "stage": "rendering_pages", "stage_label": f"Reading {len(operative_pages)} pages across {len(tasks)} focused passes...",
        "progress_pct": 42, "pages_total": total_pages, "pages_selected": len(operative_pages),
        "pages_skipped_boilerplate": len(skipped), "skipped_boilerplate_pages": skipped[:25], "batches_done": 0, "batches_total": len(tasks),
        "estimated_total_seconds": init_eta["estimated_total_seconds"], "estimated_remaining_seconds": init_eta["eta_seconds"],
    })

    raw_results: dict[tuple[int, str], dict[str, Any]] = {}
    extract_started = time.monotonic()
    with ThreadPoolExecutor(max_workers=min(3, max(1, len(tasks)))) as pool:
        fut_map = {
            pool.submit(
                _call_gemini_json, _build_chunk_media_parts(ch, total_pages, page_texts, page_images),
                _PASS_BUILDERS[pn](slot=slot, batch_pages=ch, total_pages=total_pages, filename=filename, blueprint_context=bp_block),
                stage=pn, filename=filename, actor_user_id=actor_user_id, telemetry=telemetry, telemetry_lock=tel_lock,
            ): (ci, pn)
            for ci, pn, ch in tasks
        }
        for done_idx, fut in enumerate(as_completed(fut_map), start=1):
            if cancel_check is not None and cancel_check():
                for pending in fut_map:
                    pending.cancel()
                raise ExtractionCancelledError("Cancelled by user.")
            res = fut.result()
            if isinstance(res, dict):
                raw_results[fut_map[fut]] = res
                partial, confirmed = merge_extraction_batches([raw_results[k] for k in sorted(raw_results)], page_count=total_pages, triage_meta=triage, clause_rules=clause_rules)
                partial.pop("_math_verified", None)
                eta = compute_rolling_batch_eta(completed_batches=done_idx, total_batches=len(tasks), elapsed_sec=time.monotonic() - extract_started, historical_sec_per_batch=prior_sec)
                emit_extraction_progress(on_progress, {
                    "stage": "extracting_details", "stage_label": f"Confirmed {len(confirmed)} sections · {done_idx}/{len(tasks)} passes complete",
                    "progress_pct": 48 + int(40 * (done_idx / max(1, len(tasks)))), "pages_total": total_pages, "pages_selected": len(operative_pages),
                    "pages_skipped_boilerplate": len(skipped), "batches_done": done_idx, "batches_total": len(tasks),
                    "estimated_remaining_seconds": eta["eta_seconds"], "confirmed_sections": confirmed, "partial_payload": partial,
                })

    if not raw_results:
        raise RuntimeError("AI extraction returned no structured JSON payload.")
    ordered_outputs = [raw_results[k] for k in sorted(raw_results)]
    merged, _ = merge_extraction_batches(ordered_outputs, page_count=total_pages, triage_meta=triage, clause_rules=clause_rules, preserve_evidence=True)
    merged["detected_classes"] = resolved_slugs
    ground_extracted_payload(merged, page_texts=page_texts, operative_pages=operative_pages, total_pages=total_pages, pdf_bytes=pdf_bytes)
    if archive_fast_mode:
        self_corr_meta = {"status": "skipped_archive_fast_mode", "cycles_run": 0}
        consensus_meta = {"status": "skipped_archive_fast_mode", "reason": "Archive Fast Mode enabled for historical past policy"}
    else:
        _check_cancel()
        merged, self_corr_meta = run_self_correction_loop(
            merged, pdf_bytes=pdf_bytes, slot=slot, filename=filename, operative_pages=operative_pages, total_pages=total_pages,
            page_texts=page_texts, page_images=page_images, actor_user_id=actor_user_id, telemetry=telemetry, telemetry_lock=tel_lock,
            call_gemini_fn=_call_gemini_json, build_media_fn=_build_chunk_media_parts,
            blueprint=blueprint, blueprint_context=bp_block, cancel_check=cancel_check,
        )
        pre_math = run_decimal_math_audit(merged)
        core_verified = _all_present_core_text_verified(merged)
        if not scanned_set and pre_math.get("verified") is True and core_verified:
            consensus_meta = {
                "ran": False,
                "status": "skipped_deterministic_verified",
                "reason": "All critical fields verified verbatim against PDF text and Decimal math balanced",
            }
        else:
            _check_cancel()
            merged, consensus_meta = run_blind_consensus_verification(
                merged, pdf_bytes=pdf_bytes, slot=slot, filename=filename, operative_pages=operative_pages, total_pages=total_pages,
                page_texts=page_texts, page_images=page_images, actor_user_id=actor_user_id, telemetry=telemetry, telemetry_lock=tel_lock,
                call_gemini_fn=_call_gemini_json, build_media_fn=_build_chunk_media_parts, blueprint=blueprint,
                cancel_check=cancel_check,
            )
    page_images.clear()
    gc.collect()
    final_math = run_decimal_math_audit(merged)
    merged["math_audit"] = final_math
    if isinstance(merged.get("premium_breakdown"), dict):
        merged["premium_breakdown"]["math_check_note"] = final_math["summary_note"]
    merged.pop("_math_verified", None)
    reviewer_ran = int(self_corr_meta.get("cycles_run") or 0) > 0
    full_logs = _assemble_full_page_logs(operative_pages, skipped, merged.get("page_logs") or [])
    merged["page_logs"] = merged["page_index"] = full_logs
    final_eta = compute_rolling_batch_eta(completed_batches=len(tasks), total_batches=len(tasks), elapsed_sec=time.monotonic() - extract_started, historical_sec_per_batch=prior_sec)
    meta = _build_vision_meta(
        started_mono=started_mono, final_eta=final_eta, total_pages=total_pages, operative_pages=operative_pages,
        skipped=skipped, page_logs=full_logs, triage=triage, batches_processed=len(raw_results), telemetry=telemetry,
        math_audit=final_math, reviewer_pass_ran=reviewer_ran,
        fingerprint=fingerprint, detected_class_slugs=resolved_slugs, applied_pattern_ids=pattern_ids,
        self_correction=self_corr_meta, consensus_summary=consensus_meta,
        archive_fast_mode=archive_fast_mode,
    )
    return merged, meta
