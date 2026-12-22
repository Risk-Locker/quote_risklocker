"""Independent verification reviewer pass for Non-Motor hybrid extraction (zero regex)."""

from __future__ import annotations

import threading
from typing import Any, Callable

from app.non_motor.extraction.extraction_prompts import build_reviewer_prompt
from app.non_motor.extraction.math_auditor import run_decimal_math_audit
from app.non_motor.extraction.page_grounder import ground_extracted_payload

_CORE_SCALAR_KEYS = (
    "period_from", "period_to", "location_no", "risk_location",
    "construction_class", "occupied_as", "piam_code", "total_sum_insured",
)


def maybe_run_reviewer_pass(
    merged: dict[str, Any],
    *,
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
    pdf_bytes: bytes | None = None,
    blueprint: dict[str, Any] | None = None,
    blueprint_context: str = "",
) -> tuple[dict[str, Any], bool]:
    """Run an independent verification call on a separate key when anomalies or missing fields exist."""
    ps, pb = merged.get("policy_summary") or {}, merged.get("premium_breakdown") or {}
    cf = merged.setdefault("custom_fields", {}) if isinstance(merged.get("custom_fields"), dict) else {}
    ps_prov, pb_prov = merged.get("policy_summary_provenance") or {}, merged.get("premium_breakdown_provenance") or {}
    cf_prov = merged.get("custom_fields_provenance") or {}
    math_audit = merged.get("math_audit") or {}
    target_keys = tuple(blueprint["must_check_keys"]) if (blueprint and blueprint.get("must_check_keys")) else _CORE_SCALAR_KEYS
    missing_unverified: list[str] = []
    for k in target_keys:
        if k in ("gross_premium", "total_payable", "service_tax_amount", "stamp_duty", "property_insured_items", "chargeable_perils", "policy_period"):
            continue
        if k in ps:
            if not ps.get(k) or (ps_prov.get(k) or {}).get("verification") == "unverified":
                missing_unverified.append(k)
        elif not cf.get(k) or (cf_prov.get(k) or {}).get("verification") == "unverified":
            missing_unverified.append(k)
    for pk in ("gross_premium", "total_payable"):
        if not pb.get(pk) or (pb_prov.get(pk) or {}).get("verification") == "unverified":
            missing_unverified.append(pk)

    should_run = (
        (not math_audit.get("verified"))
        or bool(missing_unverified)
        or bool(merged.get("endorsements"))
        or (slot == "renewal_quotation" and bool(ps.get("period_from") or ps.get("period_to")))
    )
    if not should_run:
        return merged, False

    key_pages: list[int] = [e["page_number"] for e in (merged.get("endorsements") or []) if isinstance(e, dict) and isinstance(e.get("page_number"), int)]
    key_pages.extend(p for p in (ps.get("source_pages") or []) if isinstance(p, int))
    if isinstance(pb.get("page_number"), int):
        key_pages.append(pb["page_number"])
    key_pages.extend(operative_pages[:4] + operative_pages[-2:])
    op_set = set(operative_pages)
    selected = sorted({p for p in key_pages if p in op_set})[:6]
    if not selected:
        return merged, False

    used_slots = {str(t["slot_id"]) for t in telemetry if t.get("slot_id")}
    prompt = build_reviewer_prompt(
        slot=slot, filename=filename, current_summary=ps, current_premium=pb, math_audit=math_audit,
        endorsements=merged.get("endorsements") or [], missing_or_unverified=missing_unverified, pages=selected,
        blueprint_context=blueprint_context, current_custom_fields=cf,
    )
    try:
        patch = call_gemini_fn(
            build_media_fn(selected, total_pages, page_texts, page_images), prompt,
            stage="reviewer_audit", filename=filename, actor_user_id=actor_user_id,
            telemetry=telemetry, telemetry_lock=telemetry_lock, exclude_slot_ids=used_slots or None, max_tokens=4096,
        )
    except Exception:
        return merged, False
    if not isinstance(patch, dict):
        return merged, False

    for k, v in (patch.get("policy_summary_patch") or {}).items():
        if k in ps and v not in (None, "", "null"):
            ps[k] = v
    for k, v in (patch.get("premium_breakdown_patch") or {}).items():
        if k in pb and v not in (None, "", "null"):
            pb[k] = v
    for k, v in (patch.get("custom_fields_patch") or {}).items():
        clean_k = str(k or "").strip()
        if clean_k and v not in (None, "", "null"):
            cf[clean_k] = v
            merged["custom_fields"] = cf
    ev_patch = patch.get("field_evidence_patch") if isinstance(patch.get("field_evidence_patch"), dict) else {}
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
    if patch.get("reviewer_notes"):
        merged["reviewer_notes"] = [str(n) for n in patch["reviewer_notes"] if str(n or "").strip()]

    audit = run_decimal_math_audit(merged)
    merged["math_audit"] = audit
    pb["math_check_note"] = audit["summary_note"]
    ground_extracted_payload(merged, page_texts=page_texts, operative_pages=operative_pages, total_pages=total_pages, pdf_bytes=pdf_bytes)
    return merged, True
