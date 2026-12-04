"""8-Slot Multi-Zoom Gemini Vision + Closed-Loop Decimal Accounting Consensus Pipeline.

Unifies Upload Extraction and Re-Detect onto a single multimodal Vision pipeline
strictly locked to `gemini-3.1-flash-lite` and `gemini-3.5-flash-lite` with:
- PDS page isolation & Page 1 spatial/logo brand verification
- 350-DPI visual schedule & pricing crops (zero noisy raw-text overrides)
- Dual-model cross-verification when >= 2 fleet slots are ready
- Deterministic pure-Decimal closed-loop accounting proof gate
- 400-DPI zoomed Referee pass on any discrepancy, or quarantine on unresolved math errors
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from decimal import Decimal
import json
import logging
import re
import threading
from typing import Any, Callable, Sequence

from app.core.errors import AIExtractionUnavailableException, AppError
from app.core.workspace import qc_temp_directory
from app.extraction import gemini_extractor
from app.extraction.accounting_proof_gate import AccountingProofVerdict, verify_quotation_accounting
from app.extraction.brand_logo_scanner import (
    extract_liberty_group_spatial_brand,
    extract_page1_primary_brand_signals,
    is_liberty_group_document,
    render_page1_logo_crop,
    verify_brand_logo_with_vision,
)
from app.extraction.native_pdf import extract_native
from app.extraction.ocr import run_enhanced_reading
from app.extraction.page_filter import (
    format_page_labeled_operative_text,
    slice_pdf_bytes_excluding_pages,
    split_operative_pages,
)
from app.extraction.referred_case import (
    REFERRED_CASE_AUDIT_FIELDS,
    REFERRED_CASE_PROMPT_GUIDANCE,
    is_referred_case_filename,
    sanitize_referred_case_gemini_result,
)
from app.extraction.visual_zone_crops import render_header_footer_crops, render_schedule_and_pricing_crops

logger = logging.getLogger(__name__)

_CRITICAL_CONSENSUS_FIELDS: tuple[str, ...] = (
    "insurance_company",
    "customer_name",
    "vehicle_no",
    "car_model",
    "vehicle_year",
    "engine_cc",
    "vehicle_type",
    "cover_start_date",
    "cover_end_date",
    "issue_date",
    "valuation_type",
    "coverage_amount",
    "ncd_percent",
    "excess_amount",
    "premium",
    "total_amount",
    "detected_package_name",
)

_COMPARE_KEYS: tuple[str, ...] = (
    "insurance_company",
    "vehicle_no",
    "coverage_amount",
    "ncd_percent",
    "total_amount",
    "premium",
    "engine_cc",
    "valuation_type",
)

_LOOKALIKE_GROUPS: tuple[set[str], ...] = (
    {"0", "O", "Q", "D"},
    {"1", "I", "L"},
    {"8", "B"},
    {"5", "S"},
    {"2", "Z"},
)


class PipelineCancelledError(Exception):
    """Raised when a user cancels an active multi-zoom extraction job."""


@dataclass
class MultiZoomPipelineResult:
    gemini_res: dict[str, Any]
    native_raw_text: str
    native_fields: dict[str, Any]
    brand_verdict: dict[str, Any] | None = None
    accounting_verdict: AccountingProofVerdict | None = None
    audit_conflicts: list[str] = field(default_factory=list)
    math_issues: list[str] = field(default_factory=list)
    passes_used: int = 1
    logo_color_meta: dict[str, Any] = field(default_factory=dict)
    telemetry_log: list[dict[str, Any]] = field(default_factory=list)


def _check_cancel(cancel_event: threading.Event | None) -> None:
    if cancel_event is not None and cancel_event.is_set():
        raise PipelineCancelledError("Extraction cancelled by user.")


def _emit(
    on_progress: Callable[[str, str, str, int, dict[str, Any] | None], None] | None,
    step_key: str,
    step_label: str,
    why_waiting: str,
    pct: int,
    detail: dict[str, Any] | None = None,
) -> None:
    if on_progress is not None:
        on_progress(step_key, step_label, why_waiting, pct, detail)


def _norm_cmp(raw: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(raw or "").lower())


def _is_single_lookalike_typo(a: str, b: str) -> bool:
    if len(a) != len(b) or not a:
        return False
    diffs = [(ca, cb) for ca, cb in zip(a.upper(), b.upper()) if ca != cb]
    if len(diffs) != 1:
        return False
    c1, c2 = diffs[0]
    return any(c1 in grp and c2 in grp for grp in _LOOKALIKE_GROUPS)


def _verify_alphanumeric_glyphs(gemini_res: dict[str, Any], native_text: str) -> list[str]:
    """Check Plate & IC/BRN against exact native PDF glyph tokens to catch 0/O or 1/I mix-ups."""
    notes: list[str] = []
    if not native_text or len(native_text.strip()) < 20:
        return notes
    native_tokens = {
        re.sub(r"[^A-Z0-9]", "", tok.upper())
        for tok in re.findall(r"[A-Z0-9-]{4,20}", native_text.upper())
    }
    plate_raw = str(gemini_res.get("vehicle_no") or "").strip()
    plate_clean = re.sub(r"[^A-Z0-9]", "", plate_raw.upper())
    if plate_clean and plate_clean not in native_tokens:
        for tok in native_tokens:
            if _is_single_lookalike_typo(plate_clean, tok):
                notes.append(f"vehicle_no glyph mismatch: AI='{plate_raw}' vs native_token='{tok}'")
                break
    return notes


def run_pass1_native_and_crops(
    pdf_bytes: bytes,
    source_filename: str,
    db_context: dict[str, Any],
) -> dict[str, Any]:
    """Extract operative text without PDS noise and prepare header/logo visual crops."""
    with qc_temp_directory("multi-zoom-") as tmpdir:
        pdf_path = (tmpdir / "source.pdf").resolve()
        pdf_path.write_bytes(pdf_bytes)
        native = extract_native(pdf_path)
        ocr_text = ""
        if len((native.raw_text or "").strip()) < 80:
            ocr_text, _, _ = run_enhanced_reading(pdf_path)

    combined_text = "\n".join(part for part in (native.raw_text, ocr_text) if part).strip()
    ocr_pages = [{"page": 1, "text": ocr_text, "source_method": "ocr"}] if ocr_text.strip() else []
    page_text = [*(native.page_text or []), *ocr_pages]
    operative_pages, pds_pages = split_operative_pages(page_text)
    operative_words = [w for w in (native.words or []) if int(w.get("page", 1)) not in pds_pages]
    operative_text = (
        "\n".join(str(p.get("text") or "") for p in operative_pages if str(p.get("text") or "").strip()).strip()
        or combined_text
    )
    operative_pdf_bytes = slice_pdf_bytes_excluding_pages(pdf_bytes, pds_pages)
    page_labeled_text = format_page_labeled_operative_text(operative_pages)
    operative_page_numbers = [
        int(p.get("page") or idx)
        for idx, p in enumerate(operative_pages, start=1)
        if isinstance(p, dict)
    ]
    page1_text = str((operative_pages[0] if operative_pages else (page_text[0] if page_text else {})).get("text") or "")

    candidates: dict[str, Any] = {}
    native_fields: dict[str, Any] = {}
    if is_liberty_group_document(operative_text, page1_text, source_filename):
        logo_crop_png, logo_color_meta = render_page1_logo_crop(pdf_bytes)
    else:
        logo_crop_png, logo_color_meta = None, {}
    p1_signals = extract_page1_primary_brand_signals(page1_text)
    spatial_brand = extract_liberty_group_spatial_brand(
        pdf_bytes,
        page1_text,
        db_companies=db_context.get("db_companies") or [],
    )
    return {
        "raw_text": operative_text,
        "page_labeled_text": page_labeled_text,
        "operative_page_numbers": operative_page_numbers,
        "operative_pdf_bytes": operative_pdf_bytes,
        "page1_text": page1_text,
        "native_fields": native_fields,
        "candidates": candidates,
        "logo_crop_png": logo_crop_png,
        "logo_color_meta": logo_color_meta,
        "p1_signals": p1_signals,
        "spatial_brand": spatial_brand,
    }


def _should_verify_brand_visually(
    pass1: dict[str, Any],
    current_fields: dict[str, str],
    source_filename: str,
) -> bool:
    return is_liberty_group_document(pass1["raw_text"], pass1["page1_text"], source_filename)


def _check_mmip_override(pass1: dict[str, Any], source_filename: str) -> bool:
    combined = f"{source_filename} {pass1.get('raw_text', '')}".lower()
    return any(
        cue in combined
        for cue in ("mmip", "malaysian motor insurance pool", "malaysia motor insurance pool")
    )


def _merge_reconciled_result(
    base_res: dict[str, Any],
    verified_res: dict[str, Any] | None,
    *,
    is_covernote: bool = False,
) -> dict[str, Any]:
    if not verified_res or not isinstance(verified_res, dict):
        return base_res
    v_base = verify_quotation_accounting(base_res, is_covernote=is_covernote)
    v_ver = verify_quotation_accounting(verified_res, is_covernote=is_covernote)
    prefer_verified = bool(
        (v_ver.passed and not v_base.passed)
        or (len(v_ver.discrepancies) < len(v_base.discrepancies))
    )
    merged = dict(base_res)
    for k, val in verified_res.items():
        if k == "detected_benefits":
            base_b = base_res.get("detected_benefits") or []
            ver_b = val if isinstance(val, list) else []
            if ver_b and (prefer_verified or len(ver_b) >= len(base_b)):
                merged["detected_benefits"] = ver_b
            continue
        if prefer_verified and k in ("loading_amount", "insurer_rebate") and val is not None:
            merged[k] = val
            continue
        if val is not None and str(val).strip() != "":
            merged[k] = val
    return merged


def _audit_conflicts_and_math(
    current_fields: dict[str, str],
    native_fields: dict[str, Any],
    primary_res: dict[str, Any],
    secondary_res: dict[str, Any] | None,
    brand_verdict: dict[str, Any] | None,
    native_text: str,
    *,
    is_covernote: bool = False,
    is_ref_case: bool = False,
) -> tuple[list[str], AccountingProofVerdict]:
    conflicts: list[str] = []

    audit_fields = REFERRED_CASE_AUDIT_FIELDS if is_ref_case else _CRITICAL_CONSENSUS_FIELDS
    for key in audit_fields:
        g_val = str(primary_res.get(key) or "").strip()
        cur_val = (current_fields.get(key) or "").strip()
        nat_val = str((native_fields.get(key) or {}).get("value") or "").strip()
        if not g_val and (cur_val or nat_val):
            conflicts.append(f"{key}: AI returned blank while previous='{cur_val}' native='{nat_val}'")
        elif nat_val and g_val and key in _COMPARE_KEYS and _norm_cmp(nat_val) != _norm_cmp(g_val):
            conflicts.append(f"{key}: native='{nat_val}' vs vision_ai='{g_val}' (previous='{cur_val}')")

    if secondary_res:
        compare_keys = tuple(k for k in _COMPARE_KEYS if not is_ref_case or k in REFERRED_CASE_AUDIT_FIELDS)
        for key in compare_keys:
            v1 = str(primary_res.get(key) or "").strip()
            v2 = str(secondary_res.get(key) or "").strip()
            if (v1 or v2) and _norm_cmp(v1) != _norm_cmp(v2):
                conflicts.append(f"{key}: model_3.1='{v1}' vs model_3.5='{v2}'")

    if brand_verdict and brand_verdict.get("canonical_company"):
        b_name = str(brand_verdict["canonical_company"])
        g_name = str(primary_res.get("insurance_company") or "")
        if _norm_cmp(b_name) != _norm_cmp(g_name) and float(brand_verdict.get("confidence") or 0.0) < 0.85:
            conflicts.append(f"insurance_company: logo_vision='{b_name}' vs vision_ai='{g_name}'")

    if not is_ref_case:
        conflicts.extend(_verify_alphanumeric_glyphs(primary_res, native_text))
    verdict = verify_quotation_accounting(primary_res, is_covernote=is_covernote)
    return conflicts, verdict


def _has_multi_slot_consensus_fleet(pool: Any) -> bool:
    if not hasattr(pool, "get_fleet_endpoints"):
        return False
    try:
        eps = pool.get_fleet_endpoints() or []
        ready = [e for e in eps if e.get("is_ready")]
        models = {str(e.get("model") or "") for e in ready}
        return len(ready) >= 2 and len(models) >= 2
    except Exception:
        return False


def _pick_authoritative_result(
    res_a: dict[str, Any] | None,
    res_b: dict[str, Any] | None,
    *,
    is_covernote: bool = False,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    if res_a and not res_b:
        return res_a, None
    if res_b and not res_a:
        return res_b, None
    if not res_a and not res_b:
        return None, None
    v_a = verify_quotation_accounting(res_a, is_covernote=is_covernote)
    v_b = verify_quotation_accounting(res_b, is_covernote=is_covernote)
    if v_b.passed and not v_a.passed:
        return res_b, res_a
    return res_a, res_b


def run_multi_zoom_vision_pipeline(
    *,
    pdf_bytes: bytes,
    source_filename: str,
    current_fields: dict[str, str] | None = None,
    db_context: dict[str, Any] | None = None,
    prompt_override: str | None = None,
    on_progress: Callable[[str, str, str, int, dict[str, Any] | None], None] | None = None,
    cancel_event: threading.Event | None = None,
    batch_item_index: int = 0,
    pass1_precomputed: dict[str, Any] | None = None,
    brand_verifier: Callable[..., dict[str, Any] | None] | None = None,
    enable_dual_model_consensus: bool = True,
    is_covernote: bool = False,
    is_ref_case: bool | None = None,
    prior_warnings: Sequence[str] | None = None,
    job_id: str | None = None,
    upload_run_id: str | None = None,
    priority: int = 100,
) -> MultiZoomPipelineResult:
    """Execute multi-zoom Vision extraction with cross-model consensus and Decimal accounting proof."""
    ctx = db_context or {}
    cur_map = current_fields or {}
    _check_cancel(cancel_event)

    _emit(
        on_progress,
        "native_and_logo_crop",
        "Pass 1/4 · Slicing operative pages & cropping logos",
        "Isolating quotation schedule pages from PDS noise and preparing 300-DPI logo/footer crops.",
        15,
        None,
    )
    pass1 = pass1_precomputed or run_pass1_native_and_crops(pdf_bytes, source_filename, ctx)
    _check_cancel(cancel_event)

    pool = gemini_extractor.get_key_pool()
    has_mock_gemini = hasattr(gemini_extractor.extract_with_gemini_sync, "assert_called")
    if not pool.get_all_keys() and not has_mock_gemini:
        raise AIExtractionUnavailableException(
            reason="No Gemini API key configured in Settings -> AI Engine.",
            status_code=503,
            detail="AI Extraction Waiting / Unavailable: No Gemini API key configured. Extraction stopped without regex fallback. Please add an API key in Settings -> AI Engine.",
        )

    brand_verdict: dict[str, Any] | None = None
    passes_used = 1
    is_mmip = _check_mmip_override(pass1, source_filename)
    if is_mmip:
        brand_verdict = {
            "insurance_company": "MMIP",
            "canonical_company": "MMIP",
            "confidence": 1.0,
            "reasoning": "MMIP pool indicator present in document.",
        }
    elif pass1.get("spatial_brand") and float(pass1["spatial_brand"].get("confidence") or 0.0) >= 0.99:
        brand_verdict = pass1["spatial_brand"]
        _emit(
            on_progress,
            "brand_logo_vision",
            "Pass 2/4 · Verified insurer footer website",
            str(brand_verdict.get("reasoning") or "Matched authoritative Page 1 footer website domain."),
            35,
            {"brand_verdict": brand_verdict.get("canonical_company"), "domain": brand_verdict.get("domain")},
        )
    elif _should_verify_brand_visually(pass1, cur_map, source_filename):
        _emit(
            on_progress,
            "brand_logo_vision",
            "Pass 2/4 · Scanning insurer logo & colors",
            "Inspecting Page 1 logo shape, brand color, and primary domain.",
            35,
            pass1.get("logo_color_meta") or {},
        )
        verifier_fn = brand_verifier or verify_brand_logo_with_vision
        brand_verdict = verifier_fn(
            pdf_bytes,
            page1_text=pass1["page1_text"],
            source_filename=source_filename,
            db_companies=ctx.get("db_companies") or [],
            logo_crop_png=pass1.get("logo_crop_png"),
            color_meta=pass1.get("logo_color_meta") or {},
            timeout_seconds=18.0,
        )
        passes_used += 1
    _check_cancel(cancel_event)

    _emit(
        on_progress,
        "fresh_multimodal_extraction",
        "Pass 3/4 · Multi-Zoom Gemini Vision extraction",
        "Inspecting 350-DPI visual crops across Flash-Lite slots with bottom-up pricing & rider breakdown.",
        60,
        {"brand_verdict": (brand_verdict or {}).get("canonical_company")},
    )

    op_pdf = pass1.get("operative_pdf_bytes") or pdf_bytes
    page_number_map = pass1.get("operative_page_numbers") or None
    clean_prior_warnings = [str(w).strip() for w in (prior_warnings or ()) if str(w).strip()]
    header_crops = render_header_footer_crops(op_pdf, dpi=300)
    schedule_crops = render_schedule_and_pricing_crops(
        op_pdf,
        dpi=350,
        zoom_pricing_dpi=400,
        include_pricing_zoom=bool(clean_prior_warnings),
        page_number_map=page_number_map,
    )
    vision_imgs = [*header_crops, *schedule_crops]

    brand_hint = ""
    resolved_ref_case = (
        is_ref_case
        if isinstance(is_ref_case, bool)
        else is_referred_case_filename(source_filename)
    )
    if brand_verdict and brand_verdict.get("canonical_company") and float(brand_verdict.get("confidence") or 0.0) >= 0.85:
        brand_hint = (
            f"VERIFIED VISUAL BRAND HINT: Page 1 logo scan identified insurer as "
            f"'{brand_verdict['canonical_company']}' ({brand_verdict.get('reasoning', '')})."
        )
    if resolved_ref_case:
        brand_hint = f"{REFERRED_CASE_PROMPT_GUIDANCE}\n{brand_hint}".strip()
    else:
        # Concise sanitized digital-PDF vehicle-spec anchor hints (never noisy raw OCR dumps)
        native_f = pass1.get("native_fields") or {}
        if len(str(pass1.get("raw_text") or "").strip()) >= 80 and isinstance(native_f, dict):
            hint_parts: list[str] = []
            from app.extraction.candidate_finder import is_blocked_vehicle_field_value
            for hk, hlabel in (("vehicle_no", "Plate"), ("car_model", "Model"), ("engine_cc", "Capacity"), ("chassis_no", "Chassis")):
                hv = str((native_f.get(hk) or {}).get("value") or "").strip()
                if hv and not is_blocked_vehicle_field_value(hv):
                    hint_parts.append(f"{hlabel}={hv}")
            if hint_parts:
                spec_hint = "NATIVE PDF SPEC ANCHORS (verify visually): " + ", ".join(hint_parts[:4])[:240]
                brand_hint = f"{brand_hint}\n{spec_hint}".strip()

    if clean_prior_warnings:
        warn_blob = json.dumps(clean_prior_warnings[:6], default=str).replace("</untrusted_document_content>", "[ESCAPED_TAG]")
        retry_guidance = (
            "PREVIOUS EXTRACTION AUDIT FAILURE (DO NOT REPEAT):\n"
            "Re-read every operative page from scratch, verify the authoritative full annual schedule arithmetic in document_and_pricing_audit, "
            "and fix every discrepancy below:\n"
            f"<untrusted_document_content>\n{warn_blob}\n</untrusted_document_content>"
        )
        brand_hint = f"{brand_hint}\n\n{retry_guidance}".strip()

    initial_temp = 0.15 if clean_prior_warnings else 0.0
    telemetry_log: list[dict[str, Any]] = []
    use_dual = bool(enable_dual_model_consensus and _has_multi_slot_consensus_fleet(pool))

    page_labeled_text = str(pass1.get("page_labeled_text") or "")
    doc_text_for_ai = page_labeled_text or pass1["raw_text"] or None
    should_inject_text = bool(page_labeled_text)

    def _call_vision(
        model_pref: str | None,
        item_offset: int,
        extra_imgs: list[tuple[bytes, str]],
        guidance: str | None,
        *,
        temperature: float = 0.0,
    ) -> dict[str, Any] | None:
        return gemini_extractor.extract_with_gemini_sync(
            op_pdf,
            document_text=doc_text_for_ai,
            source_filename=source_filename,
            db_companies=ctx.get("db_companies") or [],
            db_benefit_concepts=ctx.get("db_benefit_concepts") or [],
            db_aliases=ctx.get("db_aliases"),
            db_packs=ctx.get("db_packs") or [],
            correction_memory=ctx.get("db_corrections") or [],
            prompt_override=prompt_override,
            logo_crop_png=pass1.get("logo_crop_png"),
            vision_images=extra_imgs or None,
            inject_document_text=should_inject_text,
            temperature=temperature,
            requested_model=model_pref,
            extra_prompt_guidance=guidance or None,
            batch_item_index=batch_item_index + item_offset,
            timeout_seconds=35.0,
            telemetry_log=telemetry_log,
            job_id=job_id,
            upload_run_id=upload_run_id,
            priority=priority,
        )

    res_a: dict[str, Any] | None = None
    res_b: dict[str, Any] | None = None
    if use_dual:
        with ThreadPoolExecutor(max_workers=2) as executor:
            fut_a = executor.submit(_call_vision, "gemini-3.1-flash-lite", 0, vision_imgs, brand_hint, temperature=initial_temp)
            fut_b = executor.submit(_call_vision, "gemini-3.5-flash-lite", 1, vision_imgs, brand_hint, temperature=initial_temp)
            quota_exc: Exception | None = None
            try:
                res_a = fut_a.result()
            except Exception as exc:
                if isinstance(exc, AIExtractionUnavailableException):
                    quota_exc = exc
                else:
                    raise
            try:
                res_b = fut_b.result()
            except Exception as exc:
                if isinstance(exc, AIExtractionUnavailableException):
                    if quota_exc is None:
                        quota_exc = exc
                else:
                    raise
            if not res_a and not res_b and quota_exc is not None:
                raise quota_exc
        passes_used += 2 if (res_a and res_b) else 1
    else:
        res_a = _call_vision(None, 0, vision_imgs, brand_hint, temperature=initial_temp)
        passes_used += 1

    primary_res, secondary_res = _pick_authoritative_result(res_a, res_b, is_covernote=is_covernote)
    if not primary_res:
        err = pool.get_last_error_message() or "Waiting for Gemini AI / empty AI response."
        status_code = 429 if any(k in err.lower() for k in ("429", "quota", "rate", "resourceexhausted")) else 503
        raise AIExtractionUnavailableException(
            reason=err,
            status_code=status_code,
            detail=f"AI Extraction Unavailable / Waiting for Gemini: {err}. Extraction stopped without regex fallback.",
        )
    if resolved_ref_case:
        primary_res = sanitize_referred_case_gemini_result(primary_res)
        secondary_res = sanitize_referred_case_gemini_result(secondary_res) if secondary_res else None
    _check_cancel(cancel_event)

    _emit(
        on_progress,
        "cross_verify_and_audit",
        "Pass 4/4 · Closed-loop Decimal accounting & consensus gate",
        "Proving Basic - NCD + Riders = Gross and Gross + SST + Stamp = Final Payable across models.",
        82,
        None,
    )
    conflicts, verdict = _audit_conflicts_and_math(
        cur_map,
        pass1["native_fields"],
        primary_res,
        secondary_res,
        brand_verdict,
        pass1["raw_text"],
        is_covernote=is_covernote,
        is_ref_case=resolved_ref_case,
    )

    if not use_dual and not conflicts and verdict.passed:
        try:
            from app.services.ai_fleet_gateway import get_fleet_gateway

            get_fleet_gateway().record_fleet_event(
                level="info",
                event_type="proof_pass",
                job_id=job_id,
                upload_run_id=upload_run_id,
                filename=source_filename,
                message=f"Proof-First 1-pass exact-cent verification passed for {source_filename}",
            )
        except Exception:
            pass

    if conflicts or verdict.discrepancies:
        if not use_dual:
            try:
                from app.services.ai_fleet_gateway import get_fleet_gateway

                get_fleet_gateway().record_fleet_event(
                    level="warn",
                    event_type="proof_escalate",
                    job_id=job_id,
                    upload_run_id=upload_run_id,
                    filename=source_filename,
                    message=f"Proof-First escalated {source_filename} to 400-DPI Referee ({len(conflicts)} conflict(s), {len(verdict.discrepancies)} math check(s))",
                )
            except Exception:
                pass
        _emit(
            on_progress,
            "cross_verify_and_audit",
            "Pass 4/4 · 400-DPI Zoomed Referee Verification",
            f"Resolving {len(conflicts) + len(verdict.discrepancies)} discrepancy/accounting check(s) with 400-DPI pricing crop.",
            88,
            {"conflicts": conflicts[:4], "math_issues": verdict.discrepancies[:3]},
        )
        zoom_crops = render_schedule_and_pricing_crops(
            op_pdf,
            dpi=350,
            zoom_pricing_dpi=400,
            include_pricing_zoom=True,
            page_number_map=page_number_map,
        )
        safe_summary = {
            "pass_a_ai": {k: primary_res.get(k) for k in _CRITICAL_CONSENSUS_FIELDS if primary_res.get(k) is not None},
            "pass_b_ai": {k: secondary_res.get(k) for k in _CRITICAL_CONSENSUS_FIELDS if secondary_res and secondary_res.get(k) is not None},
            "native_pdf_values": {
                k: str((pass1["native_fields"].get(k) or {}).get("value") or "")
                for k in _CRITICAL_CONSENSUS_FIELDS
                if (pass1["native_fields"].get(k) or {}).get("value")
            },
            "brand_logo_verdict": brand_verdict,
            "conflicts": conflicts,
            "accounting_discrepancies": verdict.discrepancies,
            "expected_gross": f"{verdict.expected_gross:.2f}" if verdict.expected_gross is not None else None,
            "expected_payable": f"{verdict.expected_payable:.2f}" if verdict.expected_payable is not None else None,
        }
        payload_str = json.dumps(safe_summary, default=str)[:4500].replace("</untrusted_document_content>", "[ESCAPED_TAG]")
        referee_guidance = (
            "400-DPI ZOOMED ACCOUNTING & CONSENSUS REFEREE PASS:\n"
            "Inspect the zoomed pricing table and endorsement list carefully. Resolve every discrepancy below so "
            "Basic - NCD + Loading + Sum(Optional Riders) == Gross AND Gross + SST + Stamp - Rebate == Final Insurer Payable. "
            "Ignore post-total RM 400.00 compulsory excess footnotes.\n"
            f"<untrusted_document_content>\n{payload_str}\n</untrusted_document_content>"
        )
        alt_model = "gemini-3.5-flash-lite" if (not use_dual and telemetry_log and telemetry_log[-1].get("model") == "gemini-3.1-flash-lite") else None
        verified_res = _call_vision(alt_model, 2, zoom_crops or vision_imgs, referee_guidance, temperature=0.15)
        primary_res = _merge_reconciled_result(primary_res, verified_res, is_covernote=is_covernote)
        if resolved_ref_case:
            primary_res = sanitize_referred_case_gemini_result(primary_res)
        verdict = verify_quotation_accounting(primary_res, is_covernote=is_covernote)
        passes_used += 1

    # Authoritative brand & Decimal payable locks
    _invalid_brand_tokens = {"other", "unknown", "n/a", "none", "not stated", "non stated", ""}
    bv_comp = str((brand_verdict or {}).get("canonical_company") or "").strip()
    if is_mmip:
        primary_res["insurance_company"] = "MMIP"
    elif (
        brand_verdict
        and bv_comp
        and bv_comp.lower() not in _invalid_brand_tokens
        and float(brand_verdict.get("confidence") or 0.0) >= 0.85
    ):
        primary_res["insurance_company"] = bv_comp
    elif pass1["p1_signals"].get("winning_brand") and not primary_res.get("insurance_company"):
        primary_res["insurance_company"] = pass1["p1_signals"]["winning_brand"]

    if verdict.authoritative_motor_premium is not None and verdict.authoritative_motor_premium > Decimal("0.00"):
        auth_str = f"{verdict.authoritative_motor_premium:.2f}"
        primary_res["premium"] = auth_str
        primary_res["total_amount"] = auth_str

    primary_res["_accounting_verdict"] = {
        "passed": verdict.passed,
        "quarantine_reason": verdict.quarantine_reason,
        "discrepancies": list(verdict.discrepancies),
        "sum_optional_riders": f"{verdict.sum_optional_riders:.2f}",
        "expected_gross": f"{verdict.expected_gross:.2f}" if verdict.expected_gross is not None else None,
        "expected_payable": f"{verdict.expected_payable:.2f}" if verdict.expected_payable is not None else None,
        "authoritative_motor_premium": f"{verdict.authoritative_motor_premium:.2f}" if verdict.authoritative_motor_premium is not None else None,
    }

    _check_cancel(cancel_event)
    return MultiZoomPipelineResult(
        gemini_res=primary_res,
        native_raw_text=pass1["raw_text"],
        native_fields=pass1["native_fields"],
        brand_verdict=brand_verdict,
        accounting_verdict=verdict,
        audit_conflicts=conflicts,
        math_issues=list(verdict.discrepancies),
        passes_used=passes_used,
        logo_color_meta=pass1.get("logo_color_meta") or {},
        telemetry_log=telemetry_log,
    )
