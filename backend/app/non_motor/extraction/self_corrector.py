"""Closed-loop self-correcting retry engine with high-DPI region crops (zero regex)."""

from __future__ import annotations

import json
import threading
from typing import Any, Callable

from app.non_motor.extraction.math_auditor import run_decimal_math_audit
from app.non_motor.extraction.page_grounder import ground_extracted_payload
from app.non_motor.extraction.page_telemetry import render_cropped_region_jpeg
from app.non_motor.extraction.page_triage import ExtractionCancelledError

_CRITICAL_CORE_KEYS = (
    "insured_name",
    "period_from",
    "period_to",
    "total_sum_insured",
    "gross_premium",
    "service_tax_amount",
    "stamp_duty",
    "total_payable",
)
_SKIP_LIST_KEYS = frozenset({
    "property_insured_items",
    "chargeable_perils",
    "policy_period",
    "coverage_items",
    "perils_covered",
    "clauses_and_warranties",
    "excesses_and_deductibles",
    "endorsements",
    "locations_and_risks",
})
_NULL_SENTINEL = "__NULL__"


def _collect_prov(merged: dict[str, Any], key: str) -> dict[str, Any]:
    for name in ("policy_summary_provenance", "premium_breakdown_provenance", "custom_fields_provenance"):
        bucket = merged.get(name)
        if isinstance(bucket, dict) and isinstance(bucket.get(key), dict):
            return bucket[key]
    return {}


def _find_proof_failures(
    merged: dict[str, Any],
    *,
    blueprint: dict[str, Any] | None,
    math_audit: dict[str, Any],
    cycle: int,
) -> tuple[bool, list[str], list[str]]:
    ps = merged.get("policy_summary") or {}
    pb = merged.get("premium_breakdown") or {}
    cf = merged.get("custom_fields") if isinstance(merged.get("custom_fields"), dict) else {}

    math_failed = not bool(math_audit.get("verified"))
    targets: list[str] = list(_CRITICAL_CORE_KEYS)
    for k in (blueprint or {}).get("must_check_keys") or []:
        if k not in _SKIP_LIST_KEYS and k not in targets:
            targets.append(str(k))

    unverified: list[str] = []
    scanned_visual: list[str] = []
    required_core_present = ("insured_name", "period_from", "period_to", "total_sum_insured", "total_payable")
    for k in targets:
        prov = _collect_prov(merged, k)
        ver = str(prov.get("verification") or "").lower()
        has_val = (ps.get(k) not in (None, "", "null")) or (pb.get(k) not in (None, "", "null")) or (cf.get(k) not in (None, "", "null"))
        if has_val and ver == "unverified":
            if cycle == 1 or k in _CRITICAL_CORE_KEYS:
                unverified.append(k)
        elif not has_val and cycle == 1 and k in required_core_present:
            unverified.append(k)
        elif not has_val and math_failed and k in ("total_sum_insured", "gross_premium", "service_tax_amount", "stamp_duty", "total_payable"):
            unverified.append(k)
        elif cycle == 1 and has_val and ver == "visual":
            scanned_visual.append(k)
    return math_failed, unverified, scanned_visual


def _build_crop_parts(
    pdf_bytes: bytes | None,
    merged: dict[str, Any],
    suspect_fields: list[str],
    selected_pages: list[int],
    *,
    math_failed: bool,
) -> list[dict[str, Any]]:
    if not pdf_bytes:
        return []
    parts: list[dict[str, Any]] = []
    used_crops: set[tuple[int, str]] = set()
    for fk in suspect_fields:
        if len(used_crops) >= 4:
            break
        prov = _collect_prov(merged, fk)
        pno = prov.get("page_number")
        boxes = prov.get("boxes")
        box = boxes[0] if isinstance(boxes, list) and boxes and isinstance(boxes[0], dict) else None
        if isinstance(pno, int) and pno >= 1:
            crop_key = (pno, fk)
            if crop_key in used_crops:
                continue
            try:
                b64 = render_cropped_region_jpeg(pdf_bytes, pno, box=box, band=None if box else "bottom", scale=3.5)
                parts.append({"text": f"[HIGH-DPI ZOOM CROP: field `{fk}` on physical p.{pno}]"})
                parts.append({"inlineData": {"mimeType": "image/jpeg", "data": b64}})
                used_crops.add(crop_key)
            except Exception:
                continue
    if math_failed and len(used_crops) < 4:
        pb_page = (merged.get("premium_breakdown") or {}).get("page_number")
        fallback_p = pb_page if isinstance(pb_page, int) and pb_page >= 1 else (selected_pages[-1] if selected_pages else None)
        if fallback_p is not None and (fallback_p, "__math_bottom__") not in used_crops:
            try:
                b64 = render_cropped_region_jpeg(pdf_bytes, fallback_p, band="bottom", scale=3.2)
                parts.append({"text": f"[HIGH-DPI ZOOM CROP: totals/invoice area on physical p.{fallback_p}]"})
                parts.append({"inlineData": {"mimeType": "image/jpeg", "data": b64}})
            except Exception:
                pass
    return parts


def _build_self_correction_prompt(
    *,
    filename: str,
    slot: str,
    cycle: int,
    selected_pages: list[int],
    merged: dict[str, Any],
    math_audit: dict[str, Any],
    unverified_fields: list[str],
    scanned_fields: list[str],
    blueprint_context: str,
) -> str:
    ps = merged.get("policy_summary") or {}
    pb = merged.get("premium_breakdown") or {}
    cf = merged.get("custom_fields") if isinstance(merged.get("custom_fields"), dict) else {}
    bp_note = f"\n{blueprint_context}\n" if blueprint_context else ""
    snapshot = {
        "policy_summary": {k: ps.get(k) for k in ("policy_or_quote_no", "period_from", "period_to", "insured_name", "risk_location", "total_sum_insured", "total_payable")},
        "premium_breakdown": pb,
        "custom_fields": cf,
        "math_audit": {"verified": math_audit.get("verified"), "issues": math_audit.get("issues"), "anomalies": math_audit.get("anomalies")},
        "unverified_or_missing_fields": unverified_fields,
        "scanned_visual_fields_to_recheck": scanned_fields,
        "endorsements": (merged.get("endorsements") or [])[:10],
    }
    return (
        f"CLOSED-LOOP SELF-CORRECTION AUDIT (Cycle {cycle}) for `{filename}` (slot: {slot}, physical pages {selected_pages}).\n"
        f"{bp_note}"
        f"Current snapshot & proof failures:\n{json.dumps(snapshot, ensure_ascii=False)}\n\n"
        "RULES:\n"
        "1. Fix every arithmetic gap in `math_audit` by inspecting the high-DPI zoom crops and pages (check missing rebates, extensions, tax base, stamp duty, or endorsement totals).\n"
        "2. For every field in `unverified_or_missing_fields`: return the exact verbatim printed value + `{page_number, evidence_quote}`, OR return `\"__NULL__\"` if the value truly does NOT exist in the PDF (never leave a hallucination).\n"
        "3. Re-check `scanned_visual_fields_to_recheck` carefully against high-DPI zoom crops.\n"
        "4. Latest endorsement wins for amended insured/address/plots (never replace a mortgagor insured header with a single mortgagee bank from a later page); Renewal Quotation period must be the NEW renewal term.\n"
        "Return ONLY fields that need changing (empty `{}` dicts if already exact).\n\n"
        'Return strict JSON: {"policy_summary_patch": {}, "premium_breakdown_patch": {}, "custom_fields_patch": {}, '
        '"field_evidence_patch": {field_key: {"page_number": int, "evidence_quote": string}}, "correction_notes": [string]}'
    )


def _apply_patches(merged: dict[str, Any], patch: dict[str, Any]) -> list[str]:
    ps = merged.setdefault("policy_summary", {})
    pb = merged.setdefault("premium_breakdown", {})
    cf = merged.setdefault("custom_fields", {}) if isinstance(merged.get("custom_fields"), dict) else {}
    healed: list[str] = []

    ps_prov_cur = merged.get("policy_summary_provenance") if isinstance(merged.get("policy_summary_provenance"), dict) else {}
    pb_prov_cur = merged.get("premium_breakdown_provenance") if isinstance(merged.get("premium_breakdown_provenance"), dict) else {}
    cf_prov_cur = merged.get("custom_fields_provenance") if isinstance(merged.get("custom_fields_provenance"), dict) else {}

    def _apply_bucket(bucket: dict[str, Any], updates: dict[str, Any], prov_cur: dict[str, Any], allow_new: bool = False) -> None:
        for k, v in (updates or {}).items():
            clean_k = str(k or "").strip()
            if not clean_k or (not allow_new and clean_k not in bucket):
                continue
            if v == _NULL_SENTINEL:
                ver_state = str((prov_cur.get(clean_k) or {}).get("verification") or "").lower()
                if ver_state in ("text_verified", "consensus_verified"):
                    continue
                if bucket.get(clean_k) is not None:
                    bucket[clean_k] = None
                    healed.append(clean_k)
            elif v not in (None, "", "null"):
                if str(bucket.get(clean_k) or "") != str(v):
                    bucket[clean_k] = v
                    healed.append(clean_k)

    _apply_bucket(ps, patch.get("policy_summary_patch") or {}, ps_prov_cur)
    _apply_bucket(pb, patch.get("premium_breakdown_patch") or {}, pb_prov_cur)
    _apply_bucket(cf, patch.get("custom_fields_patch") or {}, cf_prov_cur, allow_new=True)
    if cf:
        merged["custom_fields"] = cf

    ev_patch = patch.get("field_evidence_patch") if isinstance(patch.get("field_evidence_patch"), dict) else {}
    ps_prov = merged.get("policy_summary_provenance") or {}
    pb_prov = merged.get("premium_breakdown_provenance") or {}
    cf_prov = merged.get("custom_fields_provenance") or {}
    sum_ev = {k: {"page_number": v.get("page_number"), "evidence_quote": v.get("evidence_quote")} for k, v in ps_prov.items() if isinstance(v, dict)}
    prem_ev = {k: {"page_number": v.get("page_number"), "evidence_quote": v.get("evidence_quote")} for k, v in pb_prov.items() if isinstance(v, dict)}
    cust_ev = {k: {"page_number": v.get("page_number"), "evidence_quote": v.get("evidence_quote")} for k, v in cf_prov.items() if isinstance(v, dict)}
    for k, v in ev_patch.items():
        if not isinstance(v, dict):
            continue
        if k in ps:
            sum_ev[k] = v
        if k in pb:
            prem_ev[k] = v
        if k in cf:
            cust_ev[k] = v
    merged["_summary_field_evidence"] = sum_ev
    merged["_premium_field_evidence"] = prem_ev
    merged["_custom_field_evidence"] = cust_ev
    if patch.get("correction_notes"):
        notes = merged.get("reviewer_notes") or []
        notes.extend(str(n) for n in patch["correction_notes"] if str(n or "").strip())
        merged["reviewer_notes"] = notes
    return healed


def run_self_correction_loop(
    merged: dict[str, Any],
    *,
    pdf_bytes: bytes | None,
    slot: str,
    filename: str,
    operative_pages: list[int],
    total_pages: int,
    page_texts: dict[int, dict[str, Any]],
    page_images: dict[int, str],
    actor_user_id: str | None,
    telemetry: list[dict[str, Any]],
    telemetry_lock: threading.Lock,
    call_gemini_fn: Callable[..., dict[str, Any] | None],
    build_media_fn: Callable[..., list[dict[str, Any]]],
    blueprint: dict[str, Any] | None = None,
    blueprint_context: str = "",
    max_cycles: int = 2,
    cancel_check: Callable[[], bool] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Iteratively self-heal broken math, unverified quotes & scanned fields with high-DPI crops."""
    cycles_run = 0
    healed_fields: list[str] = []
    op_set = set(operative_pages)
    sc_status = "clean_skip"

    for cycle in range(1, max(1, max_cycles) + 1):
        if cancel_check is not None and cancel_check():
            raise ExtractionCancelledError("Cancelled by user.")
        math_audit = merged.get("math_audit") or run_decimal_math_audit(merged)
        merged["math_audit"] = math_audit
        math_failed, unverified, scanned_visual = _find_proof_failures(merged, blueprint=blueprint, math_audit=math_audit, cycle=cycle)
        endorsement_check = cycle == 1 and bool(merged.get("endorsements"))
        if not math_failed and not unverified and not scanned_visual and not endorsement_check:
            break

        ps, pb = merged.get("policy_summary") or {}, merged.get("premium_breakdown") or {}
        key_pages: list[int] = [e["page_number"] for e in (merged.get("endorsements") or []) if isinstance(e, dict) and isinstance(e.get("page_number"), int)]
        key_pages.extend(p for p in (ps.get("source_pages") or []) if isinstance(p, int))
        if isinstance(pb.get("page_number"), int):
            key_pages.append(pb["page_number"])
        key_pages.extend(operative_pages[:2] + operative_pages[-2:])
        selected = sorted({p for p in key_pages if p in op_set})[:5]
        if not selected:
            break

        media_parts = build_media_fn(selected, total_pages, page_texts, page_images)
        media_parts.extend(_build_crop_parts(pdf_bytes, merged, [*unverified, *scanned_visual], selected, math_failed=math_failed))
        prompt = _build_self_correction_prompt(
            filename=filename, slot=slot, cycle=cycle, selected_pages=selected, merged=merged,
            math_audit=math_audit, unverified_fields=unverified, scanned_fields=scanned_visual,
            blueprint_context=blueprint_context,
        )
        used_slots = {str(t["slot_id"]) for t in telemetry if t.get("slot_id")}
        try:
            patch = call_gemini_fn(
                media_parts, prompt, stage=f"self_correct_c{cycle}", filename=filename,
                actor_user_id=actor_user_id, telemetry=telemetry, telemetry_lock=telemetry_lock,
                exclude_slot_ids=used_slots or None, max_tokens=4096,
            )
        except Exception:
            if cycles_run == 0:
                sc_status = "skipped_unavailable"
            break
        if not isinstance(patch, dict):
            if cycles_run == 0:
                sc_status = "skipped_unavailable"
            break
        cycles_run += 1
        sc_status = "completed"
        healed = _apply_patches(merged, patch)
        healed_fields.extend(f for f in healed if f not in healed_fields)
        new_audit = run_decimal_math_audit(merged)
        merged["math_audit"] = new_audit
        pb["math_check_note"] = new_audit["summary_note"]
        ground_extracted_payload(merged, page_texts=page_texts, operative_pages=operative_pages, total_pages=total_pages, pdf_bytes=pdf_bytes)
        if not healed and not math_failed:
            break

    final_audit = merged.get("math_audit") or run_decimal_math_audit(merged)
    _, rem_unv, _ = _find_proof_failures(merged, blueprint=blueprint, math_audit=final_audit, cycle=99)
    return merged, {
        "status": sc_status,
        "cycles_run": cycles_run,
        "healed_fields": healed_fields,
        "remaining_math_issues": list(final_audit.get("issues") or []),
        "remaining_unverified": rem_unv,
    }
