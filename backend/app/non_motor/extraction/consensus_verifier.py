"""Blind dual-reader consensus verifier with high-DPI crop tie-breaker & strict abstention gate (zero regex)."""

from __future__ import annotations

import json
import threading
from typing import Any, Callable

from app.non_motor.extraction.batch_merger import parse_decimal_amount
from app.non_motor.extraction.page_grounder import (
    build_page_token_index,
    find_quote_pages,
    ground_extracted_payload,
    normalize_tokens_str,
)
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
_MONEY_KEYS = frozenset({
    "total_sum_insured",
    "basic_premium",
    "extensions_total",
    "discount_or_loading",
    "gross_premium",
    "service_tax_amount",
    "stamp_duty",
    "adjustment_amount",
    "total_payable",
    "total_due",
})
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


def _locate_field_bucket(merged: dict[str, Any], key: str) -> tuple[dict[str, Any], dict[str, Any], str]:
    pb = merged.setdefault("premium_breakdown", {})
    ps = merged.setdefault("policy_summary", {})
    cf = merged.setdefault("custom_fields", {}) if isinstance(merged.get("custom_fields"), dict) else {}
    if key in pb and (pb.get(key) not in (None, "", "null") or key not in ps):
        return pb, merged.setdefault("premium_breakdown_provenance", {}), "premium_breakdown"
    if key in ps:
        return ps, merged.setdefault("policy_summary_provenance", {}), "policy_summary"
    return cf, merged.setdefault("custom_fields_provenance", {}), "custom_fields"


def _values_match(field_key: str, left: Any, right: Any) -> bool:
    ls, rs = str(left or "").strip(), str(right or "").strip()
    if not ls and not rs:
        return True
    if not ls or not rs:
        return False
    if field_key in _MONEY_KEYS:
        ld, rd = parse_decimal_amount(ls), parse_decimal_amount(rs)
        if ld is not None and rd is not None:
            return ld == rd
    ln, rn = normalize_tokens_str(ls), normalize_tokens_str(rs)
    if ln == rn:
        return True
    ld, rd = parse_decimal_amount(ls), parse_decimal_amount(rs)
    if ld is not None and rd is not None:
        return ld == rd
    return False


def _select_consensus_pages(merged: dict[str, Any], target_keys: list[str], operative_pages: list[int]) -> list[int]:
    op_set = set(operative_pages)
    pages: list[int] = []
    for k in target_keys:
        _, prov_bucket, _ = _locate_field_bucket(merged, k)
        pno = (prov_bucket.get(k) or {}).get("page_number") if isinstance(prov_bucket.get(k), dict) else None
        if isinstance(pno, int) and pno in op_set:
            pages.append(pno)
    if not pages:
        pages.extend(operative_pages[:2] + operative_pages[-2:])
    return sorted(set(pages))[:5]


def _resolve_disputes_with_tiebreaker(
    merged: dict[str, Any],
    disputes: list[dict[str, Any]],
    *,
    pdf_bytes: bytes | None,
    slot: str,
    filename: str,
    operative_pages: list[int],
    total_pages: int,
    page_texts: dict[int, dict[str, Any]],
    actor_user_id: str | None,
    telemetry: list[dict[str, Any]],
    telemetry_lock: threading.Lock,
    call_gemini_fn: Callable[..., dict[str, Any] | None],
) -> tuple[int, list[str]]:
    norm_by_page, _, scanned_pages = build_page_token_index(page_texts)
    media_parts: list[dict[str, Any]] = []
    crop_count = 0
    for d in disputes:
        if not pdf_bytes or crop_count >= 4:
            break
        pno = d.get("page_number")
        boxes = d.get("boxes")
        box = boxes[0] if isinstance(boxes, list) and boxes and isinstance(boxes[0], dict) else None
        if isinstance(pno, int) and 1 <= pno <= total_pages:
            try:
                b64 = render_cropped_region_jpeg(pdf_bytes, pno, box=box, band=None if box else "middle", scale=3.5)
                media_parts.append({"text": f"[HIGH-DPI CROP: `{d['field_key']}` on physical p.{pno}]"})
                media_parts.append({"inlineData": {"mimeType": "image/jpeg", "data": b64}})
                crop_count += 1
            except Exception:
                continue

    prompt = (
        f"HIGH-DPI CROP TIE-BREAKER for `{filename}` (slot: {slot}).\n"
        "Two independent readers disagreed on the exact printed values below. Look ONLY at the zoomed crops above:\n"
        f"{json.dumps([{'field_key': d['field_key'], 'pass1_value': d['pass1_value'], 'pass2_value': d['pass2_value'], 'page_number': d['page_number']} for d in disputes], ensure_ascii=False)}\n\n"
        "For EACH field, pick the exact verbatim text printed on the page (`resolution: 'resolved'`), "
        "OR return `resolution: 'abstain'` if blurry/ambiguous or uncertain.\n"
        'Return strict JSON: {"resolutions": [{"field_key": string, "resolution": "resolved"|"abstain", "chosen_value": string|null, "page_number": int|null, "evidence_quote": string|null}]}'
    )
    resolved_map: dict[str, dict[str, Any]] = {}
    try:
        res = call_gemini_fn(
            media_parts or [{"text": f"No crops available for {filename}."}],
            prompt, stage="consensus_tiebreaker", filename=filename,
            actor_user_id=actor_user_id, telemetry=telemetry, telemetry_lock=telemetry_lock, max_tokens=2048,
        )
        for item in (res or {}).get("resolutions") or []:
            if isinstance(item, dict) and item.get("field_key"):
                resolved_map[str(item["field_key"]).strip()] = item
    except Exception:
        resolved_map = {}

    tie_broken = 0
    abstained_fields: list[str] = []
    for d in disputes:
        fk = d["field_key"]
        bucket, prov_bucket, bname = _locate_field_bucket(merged, fk)
        prov = dict(prov_bucket.get(fk) or {}) if isinstance(prov_bucket.get(fk), dict) else {}
        item = resolved_map.get(fk) or {}
        chosen = item.get("chosen_value")
        chosen_pno = item.get("page_number") or d.get("page_number")
        is_resolved = str(item.get("resolution") or "").lower() == "resolved" and chosen not in (None, "", "null")
        proof_ok = False
        if is_resolved:
            hits = find_quote_pages(norm_by_page, item.get("evidence_quote"), chosen)
            if hits:
                proof_ok = True
            elif isinstance(chosen_pno, int) and chosen_pno in scanned_pages and (
                _values_match(fk, chosen, d["pass1_value"]) or _values_match(fk, chosen, d["pass2_value"])
            ):
                proof_ok = True

        if is_resolved and proof_ok:
            bucket[fk] = chosen
            if bname == "custom_fields":
                merged["custom_fields"] = bucket
            prov["verification"] = "consensus_verified"
            prov["tie_broken"] = True
            prov["page_number"] = chosen_pno
            if item.get("evidence_quote"):
                prov["evidence_quote"] = item["evidence_quote"]
            prov.pop("disputed_candidates", None)
            prov.pop("abstain_reason", None)
            prov_bucket[fk] = prov
            tie_broken += 1
        else:
            prov["verification"] = "disputed_abstain"
            prov["disputed_candidates"] = [d["pass1_value"], d["pass2_value"]]
            prov["abstain_reason"] = (
                f"Two independent AI reads disagreed ({d['pass1_value'] or 'empty'} vs {d['pass2_value'] or 'empty'}) — click to inspect PDF."
            )
            prov_bucket[fk] = prov
            abstained_fields.append(fk)

    if tie_broken > 0:
        preserved_states: list[tuple[str, str, dict[str, Any]]] = []
        for pname in ("policy_summary_provenance", "premium_breakdown_provenance", "custom_fields_provenance"):
            pbucket = merged.get(pname)
            if isinstance(pbucket, dict):
                for pk, pv in pbucket.items():
                    if isinstance(pv, dict) and pv.get("verification") in ("consensus_verified", "disputed_abstain"):
                        preserved_states.append((pname, pk, dict(pv)))
        ground_extracted_payload(merged, page_texts=page_texts, operative_pages=operative_pages, total_pages=total_pages, pdf_bytes=pdf_bytes)
        for pname, pk, old_pv in preserved_states:
            pbucket = merged.setdefault(pname, {})
            if isinstance(pbucket.get(pk), dict):
                pbucket[pk]["verification"] = old_pv["verification"]
                if old_pv.get("tie_broken"):
                    pbucket[pk]["tie_broken"] = True
                if old_pv.get("disputed_candidates"):
                    pbucket[pk]["disputed_candidates"] = old_pv["disputed_candidates"]
                if old_pv.get("abstain_reason"):
                    pbucket[pk]["abstain_reason"] = old_pv["abstain_reason"]
            else:
                pbucket[pk] = old_pv
        for d in disputes:
            fk = d["field_key"]
            if fk not in abstained_fields:
                _, prov_bucket, _ = _locate_field_bucket(merged, fk)
                if isinstance(prov_bucket.get(fk), dict):
                    prov_bucket[fk]["verification"] = "consensus_verified"
                    prov_bucket[fk]["tie_broken"] = True
    return tie_broken, abstained_fields


def run_blind_consensus_verification(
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
    cancel_check: Callable[[], bool] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Blind second read on high-stakes fields with high-DPI crop tie-breaker & strict abstention."""
    if cancel_check is not None and cancel_check():
        raise ExtractionCancelledError("Cancelled by user.")
    target_keys: list[str] = list(_CRITICAL_CORE_KEYS)
    for k in (blueprint or {}).get("must_check_keys") or []:
        if k not in _SKIP_LIST_KEYS and k not in target_keys:
            target_keys.append(str(k))
    # Limit to keys present in merged or universal core
    checked_keys: list[str] = []
    for k in target_keys:
        bucket, _, _ = _locate_field_bucket(merged, k)
        if k in _CRITICAL_CORE_KEYS or bucket.get(k) not in (None, "", "null"):
            checked_keys.append(k)

    selected = _select_consensus_pages(merged, checked_keys, operative_pages)
    if not selected or not checked_keys:
        return merged, {"ran": False, "status": "skipped_no_pages", "skipped_reason": "no_pages", "checked_count": 0, "agreed_count": 0, "tie_broken_count": 0, "abstained_count": 0, "abstained_fields": []}

    pass1_slots = {str(t["slot_id"]) for t in telemetry if t.get("slot_id") and str(t.get("stage") or "").startswith(("core_", "property_", "perils_"))}
    blind_prompt = (
        f"BLIND INDEPENDENT CONSENSUS READ for `{filename}` (slot: {slot}, pages {selected}).\n"
        "You have NOT been shown any previous extraction. Read these exact fields freshly from the page images and text above.\n"
        f"Fields to read: {checked_keys}\n"
        "Rules: Copy exact printed values (dates, RM amounts, names). If a Physical Page 1 Endorsement Schedule amends Insured Name or Sum Insured, use the amended value (never substitute a single mortgagee bank from a later page). Use `null` if not printed on these pages. Never guess.\n"
        'Return strict JSON: {"values": {field_key: string|null}, "field_evidence": {field_key: {"page_number": int, "evidence_quote": string}}, "chargeable_peril_count": int|null}'
    )
    tel_before = len(telemetry)
    try:
        blind_res = call_gemini_fn(
            build_media_fn(selected, total_pages, page_texts, page_images), blind_prompt,
            stage="consensus_blind_read", filename=filename, actor_user_id=actor_user_id,
            telemetry=telemetry, telemetry_lock=telemetry_lock, exclude_slot_ids=pass1_slots or None, max_tokens=2048,
        )
    except Exception:
        return merged, {"ran": False, "status": "skipped_unavailable", "skipped_reason": "blind_read_unavailable", "checked_count": 0, "agreed_count": 0, "tie_broken_count": 0, "abstained_count": 0, "abstained_fields": []}

    if not isinstance(blind_res, dict) or not isinstance(blind_res.get("values"), dict):
        return merged, {"ran": False, "status": "skipped_unavailable", "skipped_reason": "blind_read_unstructured", "checked_count": 0, "agreed_count": 0, "tie_broken_count": 0, "abstained_count": 0, "abstained_fields": []}

    blind_slots = {str(t["slot_id"]) for t in telemetry[tel_before:] if t.get("slot_id") and t.get("stage") == "consensus_blind_read"}
    used_same_key = bool(blind_slots and pass1_slots and blind_slots.issubset(pass1_slots))

    blind_vals = blind_res["values"]
    agreed = 0
    disputes: list[dict[str, Any]] = []
    for fk in checked_keys:
        if fk not in blind_vals:
            continue
        bucket, prov_bucket, _ = _locate_field_bucket(merged, fk)
        v1 = bucket.get(fk)
        v2 = blind_vals.get(fk)
        if v1 in (None, "", "null") and v2 in (None, "", "null"):
            continue
        prov = dict(prov_bucket.get(fk) or {}) if isinstance(prov_bucket.get(fk), dict) else {}
        if _values_match(fk, v1, v2):
            agreed += 1
            if str(prov.get("verification") or "").lower() in ("text_verified", "visual"):
                prov["verification"] = "consensus_verified"
                prov_bucket[fk] = prov
        else:
            disputes.append({
                "field_key": fk,
                "pass1_value": str(v1).strip() if v1 not in (None, "", "null") else None,
                "pass2_value": str(v2).strip() if v2 not in (None, "", "null") else None,
                "page_number": prov.get("page_number") or (blind_res.get("field_evidence", {}).get(fk) or {}).get("page_number") or selected[0],
                "boxes": prov.get("boxes"),
            })

    tie_broken = 0
    abstained_fields: list[str] = []
    if disputes:
        if cancel_check is not None and cancel_check():
            raise ExtractionCancelledError("Cancelled by user.")
        tie_broken, abstained_fields = _resolve_disputes_with_tiebreaker(
            merged, disputes, pdf_bytes=pdf_bytes, slot=slot, filename=filename,
            operative_pages=operative_pages, total_pages=total_pages, page_texts=page_texts,
            actor_user_id=actor_user_id, telemetry=telemetry, telemetry_lock=telemetry_lock,
            call_gemini_fn=call_gemini_fn,
        )

    return merged, {
        "ran": True,
        "status": "same_key_fallback" if used_same_key else "verified",
        "checked_count": len(checked_keys),
        "agreed_count": agreed,
        "tie_broken_count": tie_broken,
        "abstained_count": len(abstained_fields),
        "abstained_fields": abstained_fields,
    }
