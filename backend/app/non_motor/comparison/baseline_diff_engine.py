"""AI-first baseline diff engine anchored to `existing_policy` (zero regex)."""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from app.non_motor.comparison.formatters import (
    FIELD_DIFF_SPECS,
    build_quote_input_sheet,
    evaluate_period_continuity,
    format_policy_period,
    slot_location_no,
    values_semantically_equal,
)
from app.non_motor.extraction.batch_merger import parse_decimal_amount
from app.non_motor.extraction.clause_classifier import DEFAULT_CHARGEABLE_RULES, classify_clause_charge_type
from app.non_motor.models import VALID_SLOTS


def _extract_ready_slot_payloads(slot_docs: dict[str, Any]) -> dict[str, dict[str, Any]]:
    ready: dict[str, dict[str, Any]] = {}
    for slot in VALID_SLOTS:
        doc = slot_docs.get(slot)
        if isinstance(doc, dict) and doc:
            ready[slot] = doc
        elif doc is not None and getattr(doc, "extraction_status", None) == "ready" and isinstance(getattr(doc, "extracted_payload", None), dict):
            ready[slot] = doc.extracted_payload
    return ready


def format_rm_decimal(val: Any) -> str:
    """Format any numeric/currency value strictly with Decimal ROUND_HALF_UP."""
    dec = parse_decimal_amount(val)
    if dec is None:
        return ""
    return f"RM {dec.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP):,.2f}"


def _build_delta_metric(label: str, left_val: Any, right_val: Any, pair_label: str) -> dict[str, Any] | None:
    left_dec, right_dec = parse_decimal_amount(left_val), parse_decimal_amount(right_val)
    if left_dec is None or right_dec is None:
        return None
    diff = (right_dec - left_dec).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    pct = float(((diff / left_dec) * Decimal("100")).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)) if left_dec > Decimal("0.00") else None
    delta_fmt = "RM 0.00" if diff == Decimal("0.00") else f"{'+' if diff > 0 else ''}RM {diff:,.2f}"
    return {
        "label": label, "pair": pair_label, "left_formatted": f"RM {left_dec:,.2f}",
        "right_formatted": f"RM {right_dec:,.2f}", "delta_decimal": diff, "delta_formatted": delta_fmt,
        "delta_pct": pct, "direction": "up" if diff > 0 else ("down" if diff < 0 else "same"),
    }


def diff_financial_totals(slot_payloads: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Compute pure-Decimal deltas across Existing -> Quote -> Policy for SI, Gross Premium & Total Due."""
    getters: dict[str, Any] = {
        "sum_insured_totals": lambda p: (p.get("policy_summary") or {}).get("total_sum_insured"),
        "gross_premium": lambda p: (p.get("premium_breakdown") or {}).get("gross_premium"),
        "total_due": lambda p: (p.get("premium_breakdown") or {}).get("total_payable") or (p.get("policy_summary") or {}).get("total_payable"),
    }
    pair_defs = [("Existing → Quote", "existing_policy", "renewal_quotation"), ("Quote → Policy", "renewal_quotation", "renewal_policy"), ("Existing → Policy", "existing_policy", "renewal_policy")]
    metrics, deltas = [], {}
    for key, getter in getters.items():
        field_pairs: list[dict[str, Any]] = []
        for pair_label, left_slot, right_slot in pair_defs:
            if left_slot in slot_payloads and right_slot in slot_payloads:
                metric = _build_delta_metric(key, getter(slot_payloads[left_slot]), getter(slot_payloads[right_slot]), pair_label)
                if metric:
                    field_pairs.append(metric)
                    if key == "total_due" and (pair_label != "Existing → Policy" or "renewal_quotation" not in slot_payloads):
                        metrics.append({**metric, "label": "Total Payable"})
                    elif key == "sum_insured_totals" and pair_label in ("Existing → Quote", "Quote → Policy"):
                        metrics.append({**metric, "label": "Sum Insured"})
        primary = next((p for p in field_pairs if p["pair"] in ("Existing → Quote", "Existing → Policy")), field_pairs[0] if field_pairs else None)
        deltas[key] = {"primary_delta": primary["delta_decimal"] if primary else None, "delta_text": primary["delta_formatted"] if primary else None, "pairs": field_pairs}
    return {"metrics": metrics, "deltas": deltas}


def diff_property_insured_items(slot_payloads: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """Align numbered/titled property insured lines (`1.01`, `10.02`, ...) against Existing Policy."""
    prop_map: dict[str, dict[str, Any]] = {}
    for slot in VALID_SLOTS:
        payload = slot_payloads.get(slot) or {}
        for idx, item in enumerate(payload.get("coverage_items") or []):
            if not isinstance(item, dict) or not item.get("title"):
                continue
            item_no, title = str(item.get("item_no") or "").strip(), str(item["title"]).strip()
            key = f"NO:{item_no.lower()}" if item_no else f"TITLE:{' '.join(title.lower().split())[:60]}"
            row = prop_map.setdefault(key, {"key": key, "item_no": item_no or f"#{idx + 1}", "title": title, "values": {s: None for s in VALID_SLOTS}, "descriptions": {s: None for s in VALID_SLOTS}})
            row["values"][slot] = str(item.get("sum_insured") or "").strip() or "Covered"
            row["descriptions"][slot] = f"{item_no + ' ' if item_no else ''}{title}".strip()
    out: list[dict[str, Any]] = []
    for row in prop_map.values():
        base_si = row["values"].get("existing_policy")
        others = [row["values"][s] for s in ("renewal_quotation", "renewal_policy") if s in slot_payloads]
        status = "baseline" if not others else ("match" if base_si and all(values_semantically_equal(v, base_si) for v in others) else "changed")
        out.append({**row, "status": status})
    return out


def diff_perils_and_clauses(
    slot_payloads: dict[str, dict[str, Any]],
    clause_rules: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Align perils & clauses against Existing Policy respecting AI chargeability & DB rules."""
    rules = clause_rules if clause_rules is not None else DEFAULT_CHARGEABLE_RULES
    peril_map: dict[str, dict[str, Any]] = {}
    for slot in VALID_SLOTS:
        payload = slot_payloads.get(slot) or {}
        entries = [(p, "peril") for p in (payload.get("perils_covered") or [])] + [(c, c.get("category")) for c in (payload.get("clauses_and_warranties") or []) if isinstance(c, dict)]
        for entry, cat in entries:
            if not isinstance(entry, dict) or not entry.get("title"):
                continue
            title = str(entry["title"]).strip()
            info = classify_clause_charge_type(entry.get("code"), title, category=cat, rules=rules, ai_charge_type=entry.get("charge_type"))
            canon = info["canonical_code"] or info["normalized_code"]
            key = canon or f"TITLE:{' '.join(title.lower().split())}"
            row = peril_map.setdefault(key, {"key": key, "canonical_code": canon or None, "title": title, "charge_type": info["charge_type"], "values": {s: None for s in VALID_SLOTS}})
            note = entry.get("excess_note") or entry.get("sub_limit_or_note")
            row["values"][slot] = f"{(canon + ' · ') if canon else ''}Included{f' ({note})' if note else ''}"
            if info["charge_type"] == "chargeable":
                row["charge_type"] = "chargeable"
    diffs: list[dict[str, Any]] = []
    for row in peril_map.values():
        in_base = bool(row["values"].get("existing_policy"))
        others = [bool(row["values"][s]) for s in ("renewal_quotation", "renewal_policy") if s in slot_payloads]
        status = "baseline" if not others else ("match" if all(flag == in_base for flag in others) else ("dropped" if in_base else "added"))
        sev = "info" if status in ("baseline", "match") else ("critical" if row["charge_type"] == "chargeable" else ("attention" if row["charge_type"] in ("warranty", "exclusion") else "info"))
        diffs.append({**row, "status": status, "severity": sev})
    diffs.sort(key=lambda r: (0 if r["charge_type"] == "chargeable" else 1, str(r.get("canonical_code") or r["title"])))
    return diffs


def _build_field_diffs(slot_payloads: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    diffs: list[dict[str, Any]] = []
    for section, label, getter in FIELD_DIFF_SPECS:
        values = {slot: (str(getter(slot_payloads[slot])).strip() or None) if slot in slot_payloads and getter(slot_payloads[slot]) is not None else None for slot in VALID_SLOTS}
        if not any(values.values()):
            continue
        ready_vals = [values[s] for s in VALID_SLOTS if s in slot_payloads]
        base_val = ready_vals[0] if ready_vals else None
        changed = len(ready_vals) >= 2 and any(not values_semantically_equal(v, base_val) for v in ready_vals[1:])
        diffs.append({"section": section, "label": label, "values": values, "changed": changed})
    return diffs


def build_ten_must_check_rows(
    slot_payloads: dict[str, dict[str, Any]],
    clause_rules: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Emit all 10 mandatory Must-Check Key Points with semantic/Decimal equality."""
    fin = diff_financial_totals(slot_payloads)
    prop_diffs = diff_property_insured_items(slot_payloads)
    peril_diffs = diff_perils_and_clauses(slot_payloads, clause_rules)
    period_delta, period_gap = evaluate_period_continuity(slot_payloads)

    def _scalar_row(key: str, label: str, getter: Any, *, delta_text: str | None = None, force_mismatch: bool = False) -> dict[str, Any]:
        vals = {s: (str(getter(slot_payloads[s])).strip() or None) if s in slot_payloads and getter(slot_payloads[s]) is not None else None for s in VALID_SLOTS}
        base, others = vals.get("existing_policy"), [vals[s] for s in ("renewal_quotation", "renewal_policy") if s in slot_payloads]
        if not base and not others:
            status = "pending"
        elif not others:
            status = "baseline"
        elif force_mismatch or (base is not None and not all(values_semantically_equal(v, base) for v in others)) or (base is None and any(v is not None for v in others)):
            status = "mismatch"
        else:
            status = "match"
        return {"key": key, "label": label, "values": vals, "status": status, "delta_text": delta_text}

    has_prop_diff = any(r["status"] == "changed" for r in prop_diffs)
    has_peril_diff = any(r["charge_type"] == "chargeable" and r["status"] in ("dropped", "added") for r in peril_diffs)
    return [
        _scalar_row("policy_period", "Policy Period", lambda p: format_policy_period(p.get("policy_summary") or {}), delta_text=period_delta, force_mismatch=period_gap),
        _scalar_row("location_no", "Location No.", slot_location_no),
        _scalar_row("situation_of_risk", "Situation of Risk", lambda p: (p.get("policy_summary") or {}).get("risk_location")),
        _scalar_row("occupied_as", "Occupied As", lambda p: (p.get("policy_summary") or {}).get("occupied_as")),
        _scalar_row("piam_code", "PIAM Code", lambda p: ((p.get("policy_summary") or {}).get("piam_code") or (p.get("policy_summary") or {}).get("tariff_group"))),
        {"key": "property_insured_items", "label": "Property Insured Items", "values": {s: (f"{len(slot_payloads[s].get('coverage_items') or [])} item(s)" if s in slot_payloads else None) for s in VALID_SLOTS}, "status": "mismatch" if has_prop_diff else ("match" if len(slot_payloads) >= 2 else "baseline"), "delta_text": f"{len(prop_diffs)} item(s)"},
        _scalar_row("sum_insured_totals", "Total Sum Insured", lambda p: (p.get("policy_summary") or {}).get("total_sum_insured"), delta_text=fin["deltas"]["sum_insured_totals"]["delta_text"]),
        _scalar_row("gross_premium", "Gross Premium", lambda p: (p.get("premium_breakdown") or {}).get("gross_premium"), delta_text=fin["deltas"]["gross_premium"]["delta_text"]),
        _scalar_row("total_due", "Total Due", lambda p: (p.get("premium_breakdown") or {}).get("total_payable") or (p.get("policy_summary") or {}).get("total_payable"), delta_text=fin["deltas"]["total_due"]["delta_text"]),
        {"key": "chargeable_perils", "label": "Chargeable Perils", "values": {s: (f"{sum(1 for r in peril_diffs if r['charge_type'] == 'chargeable' and r['values'].get(s))} chargeable" if s in slot_payloads else None) for s in VALID_SLOTS}, "status": "mismatch" if has_peril_diff else ("match" if len(slot_payloads) >= 2 else "baseline"), "delta_text": "Mismatch!" if has_peril_diff else ("Aligned" if len(slot_payloads) >= 2 else None)},
    ]


def _apply_ai_verdicts(must_check_rows: list[dict[str, Any]], ai_comp: dict[str, Any] | None) -> None:
    if not isinstance(ai_comp, dict):
        return
    by_label = {str(r.get("label") or "").strip().lower(): r for r in (ai_comp.get("aligned_rows") or []) if isinstance(r, dict)}
    for row in must_check_rows:
        ai_row = by_label.get(str(row.get("label") or "").strip().lower())
        if not ai_row:
            continue
        ai_st = str(ai_row.get("status") or "").lower()
        if ai_st in ("match", "unchanged", "improved", "info"):
            row["status"] = "match"
        elif ai_st in ("critical", "changed"):
            row["status"] = "critical" if ai_st == "critical" else "mismatch"


def _compute_pair_views(slot_payloads: dict[str, dict[str, Any]], clause_rules: list[dict[str, Any]] | None) -> dict[str, Any]:
    from app.non_motor.comparison.formatters import parse_policy_date
    from app.non_motor.comparison.pair_diff_helper import build_focused_pair_view

    views: dict[str, Any] = {}
    p_delta, p_bad = evaluate_period_continuity(slot_payloads)
    if "existing_policy" in slot_payloads and "renewal_quotation" in slot_payloads:
        views["existing_vs_quote"] = build_focused_pair_view(slot_payloads, clause_rules, base_slot="existing_policy", target_slot="renewal_quotation", period_delta=p_delta, period_mismatch=p_bad)
    if "renewal_quotation" in slot_payloads and "renewal_policy" in slot_payloads:
        qp, pp = (slot_payloads["renewal_quotation"].get("policy_summary") or {}), (slot_payloads["renewal_policy"].get("policy_summary") or {})
        qf, qt, pf, pt = parse_policy_date(qp.get("period_from")), parse_policy_date(qp.get("period_to")), parse_policy_date(pp.get("period_from")), parse_policy_date(pp.get("period_to"))
        qp_bad = bool(qf and qt and pf and pt and (qf != pf or qt != pt))
        qp_delta = "Dates Differ vs Quote!" if qp_bad else ("Aligned" if qf and qt and pf and pt else None)
        views["quote_vs_policy"] = build_focused_pair_view(slot_payloads, clause_rules, base_slot="renewal_quotation", target_slot="renewal_policy", period_delta=qp_delta, period_mismatch=qp_bad)
    return views


def build_baseline_comparison_bundle(
    slot_docs: dict[str, Any],
    clause_rules: list[dict[str, Any]] | None = None,
    *,
    saved_ai_comparison: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Single source of truth comparison bundle reconciled with AI Semantic Review when present."""
    slot_payloads = _extract_ready_slot_payloads(slot_docs)
    fin = diff_financial_totals(slot_payloads)
    must_check_rows = build_ten_must_check_rows(slot_payloads, clause_rules)
    property_item_diffs = diff_property_insured_items(slot_payloads)
    peril_diffs = diff_perils_and_clauses(slot_payloads, clause_rules)
    quote_input_sheet = build_quote_input_sheet(slot_payloads, peril_diffs)
    available = len(slot_payloads) >= 2
    field_diffs = _build_field_diffs(slot_payloads) if available else []
    ai_comp = saved_ai_comparison if (available and isinstance(saved_ai_comparison, dict) and saved_ai_comparison) else None
    _apply_ai_verdicts(must_check_rows, ai_comp)
    comparison_summary = {
        "available": available, "ready_slots": list(slot_payloads.keys()),
        "metrics": fin["metrics"] if available else [], "field_diffs": field_diffs,
        "must_check_rows": must_check_rows, "property_item_diffs": property_item_diffs,
        "peril_diffs": peril_diffs, "quote_input_sheet": quote_input_sheet, "ai_comparison": ai_comp,
        "pair_views": _compute_pair_views(slot_payloads, clause_rules),
    }
    return {
        "comparison_summary": comparison_summary, "must_check_rows": must_check_rows,
        "field_diffs": field_diffs, "property_item_diffs": property_item_diffs,
        "peril_diffs": peril_diffs, "metrics": fin["metrics"],
        "financial_totals": fin, "quote_input_sheet": quote_input_sheet,
    }
