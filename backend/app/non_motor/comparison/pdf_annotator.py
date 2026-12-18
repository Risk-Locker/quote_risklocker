"""Native PDF highlight annotator for Non-Motor comparison diffs (zero mutation of stored PDF)."""

from __future__ import annotations

from typing import Any

import fitz

from app.non_motor.comparison.pdf_occurrence_finder import _build_locate_candidates

_COLOR_DIFF = (0.98, 0.28, 0.28)
_COLOR_REVIEW = (0.98, 0.78, 0.12)
_COLOR_FOCUS = (0.20, 0.50, 0.95)

_PROV_SPEC_MAP: dict[str, list[tuple[str, str]]] = {
    "policy_period": [("policy_summary_provenance", "period_from"), ("policy_summary_provenance", "period_to")],
    "location_no": [("policy_summary_provenance", "location_no")],
    "situation_of_risk": [("policy_summary_provenance", "risk_location")],
    "construction_class": [("policy_summary_provenance", "construction_class")],
    "occupied_as": [("policy_summary_provenance", "occupied_as")],
    "piam_code": [("policy_summary_provenance", "piam_code"), ("policy_summary_provenance", "tariff_group")],
    "sum_insured_totals": [("policy_summary_provenance", "total_sum_insured")],
    "insured_name": [("policy_summary_provenance", "insured_name")],
    "interested_parties": [("policy_summary_provenance", "interested_parties")],
    "policy_class": [("policy_summary_provenance", "policy_class")],
    "scope_of_cover": [("policy_summary_provenance", "scope_of_cover")],
    "basic_premium": [("premium_breakdown_provenance", "basic_premium")],
    "extensions_total": [("premium_breakdown_provenance", "extensions_total")],
    "discount_or_loading": [("premium_breakdown_provenance", "discount_or_loading")],
    "gross_premium": [("premium_breakdown_provenance", "gross_premium")],
    "service_tax_amount": [("premium_breakdown_provenance", "service_tax_amount")],
    "stamp_duty": [("premium_breakdown_provenance", "stamp_duty")],
    "adjustment_amount": [("premium_breakdown_provenance", "adjustment_amount")],
    "total_due": [("premium_breakdown_provenance", "total_payable"), ("policy_summary_provenance", "total_payable")],
}


def _provenance_for_key(payload: dict[str, Any], key: str) -> tuple[int | None, str]:
    for prov_attr, field_key in _PROV_SPEC_MAP.get(key, []):
        prov_map = payload.get(prov_attr) or {}
        if isinstance(prov_map, dict):
            entry = prov_map.get(field_key)
            if isinstance(entry, dict) and entry.get("status") != "unverified" and entry.get("verification") != "unverified":
                pg = entry.get("page_number")
                q = str(entry.get("evidence_quote") or entry.get("quote") or "").strip()
                pno = int(pg) if isinstance(pg, int) and pg >= 1 else None
                if pno or q:
                    return pno, q
    if "premium" in key or key in ("total_due", "stamp_duty", "service_tax_amount"):
        pb = payload.get("premium_breakdown") or {}
        pg = pb.get("page_number") if isinstance(pb, dict) else None
        if isinstance(pg, int) and pg >= 1:
            return pg, ""
    return None, ""


def _classify_row_tone(status: str | None, verdict: str | None, expected_diff: bool = False) -> str | None:
    if expected_diff or verdict == "expected_diff":
        return None
    if verdict == "minor_wording":
        return "review"
    if verdict == "equivalent":
        return None
    if verdict == "material_diff" or status in ("mismatch", "changed", "critical", "dropped", "added"):
        return "diff"
    return None


def _collect_pair_highlight_targets(
    pair_view: dict[str, Any],
    *,
    slot: str,
    payload: dict[str, Any],
) -> list[dict[str, Any]]:
    targets: list[dict[str, Any]] = []
    base_slot = pair_view.get("base_slot") or "existing_policy"

    for row in pair_view.get("must_check_rows") or []:
        key = str(row.get("key") or "")
        if key in ("property_insured_items", "chargeable_perils"):
            continue
        tone = _classify_row_tone(row.get("status"), row.get("semantic_verdict"))
        if not tone:
            continue
        vals = row.get("values") or {}
        slot_val = str(vals.get(slot) or "").strip()
        base_val = str(vals.get(base_slot) or "").strip()
        page_hint, prov_q = _provenance_for_key(payload, key)
        query = prov_q or slot_val
        if query:
            targets.append({
                "label": str(row.get("label") or key),
                "tone": tone,
                "page": page_hint,
                "query": query,
                "fallback": slot_val,
                "base_val": base_val,
                "slot_val": slot_val,
            })

    for fd in pair_view.get("field_diffs") or []:
        tone = _classify_row_tone(
            "changed" if fd.get("changed") else "match",
            fd.get("semantic_verdict"),
            bool(fd.get("expected_to_differ")),
        )
        if not tone:
            continue
        key = str(fd.get("key") or "")
        slot_val = str((fd.get("values") or {}).get(slot) or (fd.get("base_value") if slot == base_slot else fd.get("target_value")) or "").strip()
        base_val = str((fd.get("values") or {}).get(base_slot) or fd.get("base_value") or "").strip()
        page_hint, prov_q = _provenance_for_key(payload, key)
        query = prov_q or slot_val
        if query:
            targets.append({
                "label": str(fd.get("label") or key),
                "tone": tone,
                "page": page_hint,
                "query": query,
                "fallback": slot_val,
                "base_val": base_val,
                "slot_val": slot_val,
            })

    for prop in pair_view.get("property_item_diffs") or []:
        tone = _classify_row_tone(prop.get("status"), prop.get("semantic_verdict"))
        if not tone:
            continue
        vals = prop.get("values") or {}
        slot_val = str(vals.get(slot) or "").strip()
        base_val = str(vals.get(base_slot) or "").strip()
        query = slot_val or str(prop.get("title") or "").strip()
        if query:
            targets.append({
                "label": f"Property {prop.get('item_no') or ''}: {prop.get('title') or ''}".strip(),
                "tone": tone,
                "page": None,
                "query": query,
                "fallback": str(prop.get("title") or ""),
                "base_val": base_val,
                "slot_val": slot_val,
            })

    for peril in pair_view.get("peril_diffs") or []:
        tone = _classify_row_tone(peril.get("status"), peril.get("semantic_verdict"))
        if not tone:
            continue
        vals = peril.get("values") or {}
        slot_val = str(vals.get(slot) or "").strip()
        base_val = str(vals.get(base_slot) or "").strip()
        title = str(peril.get("title") or "").strip()
        code = str(peril.get("canonical_code") or "").strip()
        if slot_val and (title or code):
            targets.append({
                "label": title or code,
                "tone": tone,
                "page": None,
                "query": title or code,
                "fallback": code or title,
                "base_val": base_val or "Not included",
                "slot_val": slot_val,
            })
    return targets


def _find_all_page_rects(
    doc: fitz.Document,
    query: str,
    fallback_query: str,
    preferred_page: int | None,
    *,
    max_pages_hit: int = 6,
) -> list[tuple[int, list[fitz.Rect]]]:
    total_pages = int(doc.page_count)
    cands = _build_locate_candidates(query, fallback_query)
    if not cands or total_pages <= 0:
        return []
    flags = getattr(fitz, "TEXT_DEHYPHENATE", 0)
    page_order: list[int] = []
    if preferred_page and 1 <= preferred_page <= total_pages:
        page_order.append(preferred_page - 1)
    page_order.extend(
        idx for idx in range(min(total_pages, 100)) if idx != (preferred_page - 1 if preferred_page else -1)
    )

    hits: list[tuple[int, list[fitz.Rect]]] = []
    matched_terms: list[tuple[str, str]] | None = None
    for idx in page_order:
        page = doc[idx]
        search_terms = matched_terms if matched_terms is not None else cands[:5]
        for term, kind in search_terms:
            rects = page.search_for(term, flags=flags)
            if rects:
                hits.append((idx, rects[:10]))
                if matched_terms is None:
                    matched_terms = [(term, kind)]
                break
        if len(hits) >= max_pages_hit:
            break
    return hits


def build_annotated_diff_pdf(
    pdf_bytes: bytes,
    *,
    slot: str,
    session_detail: dict[str, Any],
    focus_query: str = "",
    focus_fallback_query: str = "",
    focus_page: int | None = None,
    focus_label: str = "",
) -> bytes:
    """Return a copy of the PDF with real highlight annotations for detected differences."""
    summary = session_detail.get("comparison_summary") or {}
    pair_views = summary.get("pair_views") or {}
    docs = session_detail.get("documents") or {}
    slot_doc = docs.get(slot) or {}
    payload = slot_doc.get("extracted_payload") or {}

    raw_targets: list[dict[str, Any]] = []
    if slot == "renewal_quotation" and isinstance(pair_views.get("existing_vs_quote"), dict):
        raw_targets.extend(_collect_pair_highlight_targets(pair_views["existing_vs_quote"], slot=slot, payload=payload))
    elif slot == "renewal_policy" and isinstance(pair_views.get("existing_vs_policy"), dict):
        raw_targets.extend(_collect_pair_highlight_targets(pair_views["existing_vs_policy"], slot=slot, payload=payload))
    elif slot == "existing_policy":
        for pv_key in ("existing_vs_quote", "existing_vs_policy"):
            pv = pair_views.get(pv_key)
            if isinstance(pv, dict):
                raw_targets.extend(_collect_pair_highlight_targets(pv, slot=slot, payload=payload))

    if not raw_targets and isinstance(summary, dict) and summary.get("available"):
        raw_targets.extend(
            _collect_pair_highlight_targets(
                {
                    "base_slot": "existing_policy",
                    "must_check_rows": summary.get("must_check_rows") or [],
                    "field_diffs": summary.get("field_diffs") or [],
                    "property_item_diffs": summary.get("property_item_diffs") or [],
                    "peril_diffs": summary.get("peril_diffs") or [],
                },
                slot=slot,
                payload=payload,
            )
        )

    if focus_query.strip() or focus_fallback_query.strip():
        raw_targets.insert(0, {
            "label": focus_label.strip() or "Selected Field",
            "tone": "focus",
            "page": focus_page,
            "query": focus_query.strip(),
            "fallback": focus_fallback_query.strip(),
            "base_val": "",
            "slot_val": focus_query.strip(),
        })

    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        seen_boxes: set[tuple[int, float, float]] = set()
        seen_labels: set[str] = set()
        for target in raw_targets:
            lbl_key = f"{target['label']}|{target['query']}".lower()
            if lbl_key in seen_labels:
                continue
            seen_labels.add(lbl_key)
            page_hits = _find_all_page_rects(
                doc,
                target["query"],
                target.get("fallback") or "",
                target.get("page"),
            )
            for page_idx, rects in page_hits:
                fresh_rects = [
                    r for r in rects
                    if (page_idx, round(float(r.x0), 1), round(float(r.y0), 1)) not in seen_boxes
                ]
                if not fresh_rects:
                    continue
                for r in fresh_rects:
                    seen_boxes.add((page_idx, round(float(r.x0), 1), round(float(r.y0), 1)))
                page = doc[page_idx]
                annot = page.add_highlight_annot(fresh_rects)
                tone = target.get("tone")
                color = _COLOR_FOCUS if tone == "focus" else (_COLOR_REVIEW if tone == "review" else _COLOR_DIFF)
                annot.set_colors(stroke=color)
                annot.set_opacity(0.42 if tone == "focus" else (0.45 if tone == "review" else 0.40))
                base_v = target.get("base_val") or "—"
                slot_v = target.get("slot_val") or "—"
                content = f"Master Key: {base_v}\nThis PDF: {slot_v}" if target.get("base_val") else f"Highlighted: {slot_v}"
                annot.set_info(title=f"RiskLocker · {target['label']}", content=content)
                annot.update()
        return doc.tobytes(deflate=True)
    finally:
        doc.close()
