"""AI-first baseline diff engine anchored to `existing_policy` (zero regex)."""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from app.non_motor.comparison.formatters import (
    EXPECTED_TO_DIFFER_LABELS,
    FIELD_DIFF_SPECS,
    FIELD_KEY_BY_LABEL,
    build_quote_input_sheet,
    classify_money_rounding_diff,
    evaluate_period_continuity_by_slot,
    evaluate_quote_policy_period,
    format_policy_period,
    slot_location_no,
    values_semantically_equal,
)
from app.non_motor.comparison.semantic_matcher import (
    are_peril_titles_semantically_aligned,
    are_peril_titles_trivially_equivalent,
    are_piam_codes_equivalent,
    classify_soft_text_match,
)
from app.non_motor.comparison.verdict_reconciler import compute_unified_issue_counts, reconcile_comparison_verdicts
from app.non_motor.extraction.batch_merger import parse_decimal_amount
from app.non_motor.extraction.clause_classifier import DEFAULT_CHARGEABLE_RULES, classify_clause_charge_type
from app.non_motor.models import VALID_SLOTS


def _anchor_slot(slot_payloads: dict[str, dict[str, Any]]) -> str:
    if "existing_policy" in slot_payloads:
        return "existing_policy"
    return next((s for s in VALID_SLOTS if s in slot_payloads), "existing_policy")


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
        delta_by_slot = {
            "renewal_quotation": next((p["delta_formatted"] for p in field_pairs if p["pair"] == "Existing → Quote"), None),
            "renewal_policy": next((p["delta_formatted"] for p in field_pairs if p["pair"] == "Existing → Policy"), None)
            if "existing_policy" in slot_payloads
            else next((p["delta_formatted"] for p in field_pairs if p["pair"] == "Quote → Policy"), None),
        }
        deltas[key] = {"primary_delta": primary["delta_decimal"] if primary else None, "delta_text": primary["delta_formatted"] if primary else None, "delta_by_slot": delta_by_slot, "pairs": field_pairs}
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
    base_slot = _anchor_slot(slot_payloads)
    out: list[dict[str, Any]] = []
    for row in prop_map.values():
        base_si = row["values"].get(base_slot)
        others = [row["values"][s] for s in VALID_SLOTS if s in slot_payloads and s != base_slot]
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
            if key not in peril_map:
                for ex_key, ex_row in list(peril_map.items()):
                    if ex_row["values"].get(slot):
                        continue
                    if (not canon or not ex_row.get("canonical_code")) and (
                        are_peril_titles_trivially_equivalent(ex_row["title"], title)
                        or are_peril_titles_semantically_aligned(ex_row["title"], title)
                    ):
                        ex_row["merged_keys"] = sorted({*ex_row.get("merged_keys", [ex_key]), key})
                        if canon and not ex_row.get("canonical_code"):
                            ex_row["canonical_code"] = canon
                            if canon not in peril_map:
                                peril_map[canon] = peril_map.pop(ex_key)
                                peril_map[canon]["key"] = canon
                                ex_key = canon
                        key = ex_key
                        break
            row = peril_map.setdefault(key, {"key": key, "canonical_code": canon or None, "title": title, "charge_type": info["charge_type"], "values": {s: None for s in VALID_SLOTS}})
            note = entry.get("excess_note") or entry.get("sub_limit_or_note")
            row["values"][slot] = f"{(canon + ' · ') if canon else ''}Included{f' ({note})' if note else ''}"
            if info["charge_type"] == "chargeable":
                row["charge_type"] = "chargeable"
    base_slot = _anchor_slot(slot_payloads)
    diffs: list[dict[str, Any]] = []
    for row in peril_map.values():
        in_base = bool(row["values"].get(base_slot))
        others = [bool(row["values"][s]) for s in VALID_SLOTS if s in slot_payloads and s != base_slot]
        status = "baseline" if not others else ("match" if all(flag == in_base for flag in others) else ("dropped" if in_base else "added"))
        sev = "info" if status in ("baseline", "match") else ("critical" if row["charge_type"] == "chargeable" else ("attention" if row["charge_type"] in ("warranty", "exclusion") else "info"))
        diffs.append({**row, "status": status, "severity": sev})
    diffs.sort(key=lambda r: (0 if r["charge_type"] == "chargeable" else 1, str(r.get("canonical_code") or r["title"])))
    return diffs


def _build_field_diffs(
    slot_payloads: dict[str, dict[str, Any]],
    *,
    any_period_gap: bool = False,
    insurer_profiles: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    diffs: list[dict[str, Any]] = []
    for section, label, getter in FIELD_DIFF_SPECS:
        fkey = FIELD_KEY_BY_LABEL.get(label, label.lower().replace(" ", "_"))
        values = {slot: (str(getter(slot_payloads[slot])).strip() or None) if slot in slot_payloads and getter(slot_payloads[slot]) is not None else None for slot in VALID_SLOTS}
        if not any(values.values()):
            continue
        ready_vals = [values[s] for s in VALID_SLOTS if s in slot_payloads]
        base_val = ready_vals[0] if ready_vals else None
        changed = len(ready_vals) >= 2 and any(not values_semantically_equal(v, base_val) for v in ready_vals[1:])
        expected_diff = label in EXPECTED_TO_DIFFER_LABELS
        verdict = "expected_diff" if expected_diff else "equivalent"
        reason: str | None = None
        is_mat = False
        if label == "Policy Period":
            is_mat = any_period_gap
            verdict = "material_diff" if is_mat else "equivalent"
        elif not expected_diff and changed:
            others = [v for v in ready_vals[1:] if v and base_val and not values_semantically_equal(v, base_val)]
            if section == "pricing" or fkey == "sum_insured_totals":
                round_hits = [classify_money_rounding_diff(base_val, v) for v in others]
                if others and len(others) == len(ready_vals) - 1 and all(hit for hit, _ in round_hits):
                    verdict = "minor_wording"
                    is_mat = False
                    reason = "Minor rounding difference only (<= RM 0.05) — quick check recommended"
                else:
                    verdict = "material_diff"
                    is_mat = True
            elif fkey == "piam_code":
                if others and all(are_piam_codes_equivalent(base_val, v) for v in others):
                    verdict = "equivalent"
                    is_mat = False
                    changed = False
                    reason = "Equivalent PIAM trade code"
                else:
                    verdict = "material_diff"
                    is_mat = True
            elif fkey == "insurer":
                states = [classify_soft_text_match(base_val, v, field_key="insurer", compare_mode="party", insurer_profiles=insurer_profiles) for v in others]
                if states and all(st == "match" for st, _ in states):
                    verdict = "equivalent"
                    is_mat = False
                    changed = False
                elif any(st == "mismatch" for st, _ in states):
                    verdict = "material_diff"
                    is_mat = True
                    reason = next((r for st, r in states if st == "mismatch" and r), None)
                else:
                    verdict = "minor_wording"
                    is_mat = False
                    reason = next((r for _, r in states if r), None)
            else:
                mode = "address" if fkey == "situation_of_risk" else ("party" if fkey in ("insured_name", "interested_parties") else "semantic")
                states = [classify_soft_text_match(base_val, v, field_key=fkey, compare_mode=mode, insurer_profiles=insurer_profiles) for v in others]
                if others and all(st == "review" for st, _ in states):
                    verdict = "minor_wording"
                    is_mat = False
                    reason = next((r for _, r in states if r), None)
                else:
                    verdict = "material_diff"
                    is_mat = True
        row_d: dict[str, Any] = {
            "key": fkey,
            "section": section, "label": label, "values": values, "changed": changed,
            "expected_to_differ": expected_diff, "is_material": is_mat,
            "semantic_verdict": verdict,
        }
        if reason:
            row_d["semantic_reason"] = reason
        diffs.append(row_d)
    return diffs


def _pick_period_summary_text(period_by_slot: dict[str, dict[str, Any]], slot_payloads: dict[str, dict[str, Any]]) -> tuple[str | None, bool]:
    qp = evaluate_quote_policy_period(slot_payloads) if ("renewal_quotation" in slot_payloads and "renewal_policy" in slot_payloads) else {"text": None, "is_mismatch": False}
    if "existing_policy" not in slot_payloads:
        return qp["text"], bool(qp["is_mismatch"])
    present = [s for s in ("renewal_policy", "renewal_quotation") if s in slot_payloads]
    any_gap = any(period_by_slot[s]["is_mismatch"] for s in present) or bool(qp["is_mismatch"])
    for s in present:
        if period_by_slot[s]["is_mismatch"] and period_by_slot[s]["text"]:
            return period_by_slot[s]["text"], True
    if qp["is_mismatch"] and qp["text"]:
        return qp["text"], True
    for s in present:
        if period_by_slot[s]["text"]:
            return period_by_slot[s]["text"], any_gap
    return None, any_gap


def build_ten_must_check_rows(
    slot_payloads: dict[str, dict[str, Any]],
    clause_rules: list[dict[str, Any]] | None = None,
    *,
    _precomputed: tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]], dict[str, dict[str, Any]]] | None = None,
) -> list[dict[str, Any]]:
    """Emit all 11 mandatory Must-Check Key Points with per-slot continuity & Decimal deltas."""
    fin, prop_diffs, peril_diffs, period_by_slot = _precomputed or (
        diff_financial_totals(slot_payloads),
        diff_property_insured_items(slot_payloads),
        diff_perils_and_clauses(slot_payloads, clause_rules),
        evaluate_period_continuity_by_slot(slot_payloads),
    )
    period_delta, period_gap = _pick_period_summary_text(period_by_slot, slot_payloads)
    base_slot = _anchor_slot(slot_payloads)

    def _scalar_row(key: str, label: str, getter: Any, *, delta_text: str | None = None, delta_by_slot: dict[str, str | None] | None = None, is_money: bool = False, compare_mode: str = "semantic") -> dict[str, Any]:
        vals = {s: (str(getter(slot_payloads[s])).strip() or None) if s in slot_payloads and getter(slot_payloads[s]) is not None else None for s in VALID_SLOTS}
        base, others = vals.get(base_slot), [vals[s] for s in VALID_SLOTS if s in slot_payloads and s != base_slot]
        sem_verdict: str | None = None
        sem_reason: str | None = None
        if not base and not others:
            status = "pending"
        elif not others:
            status = "baseline"
        elif (base is not None and not all(values_semantically_equal(v, base) for v in others)) or (base is None and any(v is not None for v in others)):
            diff_others = [v for v in others if v is not None and base is not None and not values_semantically_equal(v, base)]
            if base is not None and all(v is not None for v in others) and diff_others:
                if key == "piam_code" and all(are_piam_codes_equivalent(base, v) for v in diff_others):
                    status, sem_verdict = "match", "equivalent"
                    sem_reason = "Equivalent PIAM trade code"
                elif is_money and all(classify_money_rounding_diff(base, v)[0] for v in diff_others):
                    status, sem_verdict = "review", "minor_wording"
                    sem_reason = "Minor rounding difference only (<= RM 0.05) — quick check recommended"
                elif not is_money and all(classify_soft_text_match(base, v, field_key=key, compare_mode=compare_mode)[0] == "review" for v in diff_others):
                    status, sem_verdict = "review", "minor_wording"
                    sem_reason = classify_soft_text_match(base, diff_others[0], field_key=key, compare_mode=compare_mode)[1]
                else:
                    status = "mismatch"
            else:
                status = "mismatch"
        else:
            status = "match"
        row: dict[str, Any] = {"key": key, "label": label, "values": vals, "status": status, "delta_text": delta_text}
        if sem_verdict:
            row["semantic_verdict"] = sem_verdict
        if sem_reason:
            row["semantic_reason"] = sem_reason
        if delta_by_slot is not None:
            row["delta_by_slot"] = delta_by_slot
        return row

    p_vals = {s: (format_policy_period((slot_payloads[s] or {}).get("policy_summary") or {}) if s in slot_payloads else None) for s in VALID_SLOTS}
    p_others = [p_vals[s] for s in VALID_SLOTS if s in slot_payloads and s != base_slot]
    p_status = "pending" if (not p_vals.get(base_slot) and not p_others) else ("baseline" if not p_others else ("mismatch" if period_gap else "match"))
    period_row = {
        "key": "policy_period", "label": "Policy Period", "values": p_vals, "status": p_status,
        "delta_text": period_delta,
        "delta_by_slot": {s: period_by_slot[s]["text"] for s in ("renewal_quotation", "renewal_policy")},
        "period_continuity_by_slot": period_by_slot,
    }
    has_prop_diff = any(r["status"] == "changed" for r in prop_diffs)
    has_peril_diff = any(r["charge_type"] == "chargeable" and r["status"] in ("dropped", "added") for r in peril_diffs)
    return [
        period_row,
        _scalar_row("location_no", "Location No.", slot_location_no, compare_mode="exact"),
        _scalar_row("situation_of_risk", "Situation of Risk", lambda p: (p.get("policy_summary") or {}).get("risk_location"), compare_mode="address"),
        _scalar_row("construction_class", "Construction", lambda p: (p.get("policy_summary") or {}).get("construction_class")),
        _scalar_row("occupied_as", "Occupied As", lambda p: (p.get("policy_summary") or {}).get("occupied_as")),
        _scalar_row("piam_code", "PIAM Code", lambda p: ((p.get("policy_summary") or {}).get("piam_code") or (p.get("policy_summary") or {}).get("tariff_group")), compare_mode="exact"),
        {"key": "property_insured_items", "label": "Property Insured Items", "values": {s: (f"{len(slot_payloads[s].get('coverage_items') or [])} item(s)" if s in slot_payloads else None) for s in VALID_SLOTS}, "status": "mismatch" if has_prop_diff else ("match" if len(slot_payloads) >= 2 else "baseline"), "delta_text": f"{len(prop_diffs)} item(s)"},
        _scalar_row("sum_insured_totals", "Total Sum Insured", lambda p: (p.get("policy_summary") or {}).get("total_sum_insured"), delta_text=fin["deltas"]["sum_insured_totals"]["delta_text"], delta_by_slot=fin["deltas"]["sum_insured_totals"]["delta_by_slot"], is_money=True),
        _scalar_row("gross_premium", "Gross Premium", lambda p: (p.get("premium_breakdown") or {}).get("gross_premium"), delta_text=fin["deltas"]["gross_premium"]["delta_text"], delta_by_slot=fin["deltas"]["gross_premium"]["delta_by_slot"], is_money=True),
        _scalar_row("total_due", "Total Due", lambda p: (p.get("premium_breakdown") or {}).get("total_payable") or (p.get("policy_summary") or {}).get("total_payable"), delta_text=fin["deltas"]["total_due"]["delta_text"], delta_by_slot=fin["deltas"]["total_due"]["delta_by_slot"], is_money=True),
        {"key": "chargeable_perils", "label": "Chargeable Perils", "values": {s: (f"{sum(1 for r in peril_diffs if r['charge_type'] == 'chargeable' and r['values'].get(s))} chargeable" if s in slot_payloads else None) for s in VALID_SLOTS}, "status": "mismatch" if has_peril_diff else ("match" if len(slot_payloads) >= 2 else "baseline"), "delta_text": "Mismatch!" if has_peril_diff else ("Aligned" if len(slot_payloads) >= 2 else None)},
    ]


def _compute_pair_views(
    slot_payloads: dict[str, dict[str, Any]],
    clause_rules: list[dict[str, Any]] | None,
    period_by_slot: dict[str, dict[str, Any]],
    ai_comp: dict[str, Any] | None,
    insurer_profiles: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    from app.non_motor.comparison.pair_diff_helper import build_focused_pair_view

    views: dict[str, Any] = {}
    if "existing_policy" in slot_payloads and "renewal_quotation" in slot_payloads:
        eq_p = period_by_slot["renewal_quotation"]
        views["existing_vs_quote"] = build_focused_pair_view(slot_payloads, clause_rules, base_slot="existing_policy", target_slot="renewal_quotation", period_delta=eq_p["text"], period_mismatch=bool(eq_p["is_mismatch"]), ai_comparison=ai_comp, insurer_profiles=insurer_profiles)
    if "existing_policy" in slot_payloads and "renewal_policy" in slot_payloads:
        ep_p = period_by_slot["renewal_policy"]
        views["existing_vs_policy"] = build_focused_pair_view(slot_payloads, clause_rules, base_slot="existing_policy", target_slot="renewal_policy", period_delta=ep_p["text"], period_mismatch=bool(ep_p["is_mismatch"]), ai_comparison=ai_comp, insurer_profiles=insurer_profiles)
    if "renewal_quotation" in slot_payloads and "renewal_policy" in slot_payloads:
        qp = evaluate_quote_policy_period(slot_payloads)
        views["quote_vs_policy"] = build_focused_pair_view(slot_payloads, clause_rules, base_slot="renewal_quotation", target_slot="renewal_policy", period_delta=qp["text"], period_mismatch=bool(qp["is_mismatch"]), ai_comparison=ai_comp, insurer_profiles=insurer_profiles)
    return views


def _apply_list_row_overrides(
    items: list[dict[str, Any]],
    *,
    prefix: str,
    overrides: dict[str, Any],
) -> list[dict[str, Any]]:
    """Apply staff kept/hidden row overrides to property_item_diffs or peril_diffs."""
    if not overrides or not items:
        return items
    out: list[dict[str, Any]] = []
    for raw in items:
        item = dict(raw)
        ov = overrides.get(f"{prefix}:{item.get('key')}")
        if isinstance(ov, dict):
            note = ov.get("note")
            if ov.get("hidden"):
                item["is_hidden"] = True
                item["user_hidden"] = True
                if note:
                    item["override_note"] = note
            if ov.get("kept"):
                item["status"] = "match"
                item["semantic_verdict"] = "equivalent"
                item["semantic_reason"] = note or "Accepted by staff"
                item["user_resolution"] = "kept"
                if note:
                    item["override_note"] = note
        out.append(item)
    return out


def build_baseline_comparison_bundle(
    slot_docs: dict[str, Any],
    clause_rules: list[dict[str, Any]] | None = None,
    *,
    saved_ai_comparison: dict[str, Any] | None = None,
    blueprint: dict[str, Any] | None = None,
    row_overrides: dict[str, Any] | None = None,
    learned_equivalences: list[dict[str, Any]] | None = None,
    insurer_profiles: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Single source of truth comparison bundle reconciled with Studio blueprints & AI Semantic Review."""
    from app.non_motor.comparison.blueprint_diff_engine import (
        build_blueprint_comparison_sections,
        compute_green_light_summary,
    )

    slot_payloads = _extract_ready_slot_payloads(slot_docs)
    overrides = row_overrides if isinstance(row_overrides, dict) else {}
    fin = diff_financial_totals(slot_payloads)
    period_by_slot = evaluate_period_continuity_by_slot(slot_payloads)
    _, any_period_gap = _pick_period_summary_text(period_by_slot, slot_payloads)
    property_item_diffs = diff_property_insured_items(slot_payloads)
    peril_diffs = diff_perils_and_clauses(slot_payloads, clause_rules)
    must_check_rows = build_ten_must_check_rows(slot_payloads, clause_rules, _precomputed=(fin, property_item_diffs, peril_diffs, period_by_slot))
    available = len(slot_payloads) >= 2
    field_diffs = _build_field_diffs(slot_payloads, any_period_gap=any_period_gap, insurer_profiles=insurer_profiles) if available else []
    ai_comp = saved_ai_comparison if (available and isinstance(saved_ai_comparison, dict) and saved_ai_comparison) else None
    active_slots = list(slot_payloads.keys())
    base_slot = "existing_policy" if "existing_policy" in slot_payloads else (active_slots[0] if active_slots else "existing_policy")
    peril_diffs = reconcile_comparison_verdicts(
        must_check_rows, field_diffs, property_item_diffs, peril_diffs, ai_comp,
        active_slots=active_slots, base_slot=base_slot, period_mismatch=any_period_gap,
    )
    property_item_diffs = _apply_list_row_overrides(property_item_diffs, prefix="prop", overrides=overrides)
    peril_diffs = _apply_list_row_overrides(peril_diffs, prefix="peril", overrides=overrides)
    pair_views = _compute_pair_views(slot_payloads, clause_rules, period_by_slot, ai_comp, insurer_profiles=insurer_profiles)
    if overrides:
        for pv in pair_views.values():
            if isinstance(pv, dict):
                pv["property_item_diffs"] = _apply_list_row_overrides(pv.get("property_item_diffs") or [], prefix="prop", overrides=overrides)
                pv["peril_diffs"] = _apply_list_row_overrides(pv.get("peril_diffs") or [], prefix="peril", overrides=overrides)
    blueprint_sections = (
        build_blueprint_comparison_sections(
            slot_payloads, blueprint, period_by_slot=period_by_slot, ai_comp=ai_comp,
            row_overrides=overrides, learned_equivalences=learned_equivalences,
            insurer_profiles=insurer_profiles,
        )
        if (blueprint and blueprint.get("sections"))
        else []
    )
    green_light = compute_green_light_summary(
        ready_slots=active_slots,
        blueprint_sections=blueprint_sections or None,
        must_check_rows=must_check_rows,
        property_item_diffs=property_item_diffs,
        peril_diffs=peril_diffs,
    )
    quote_input_sheet = build_quote_input_sheet(slot_payloads, peril_diffs)
    counts = (
        compute_unified_issue_counts(
            must_check_rows, field_diffs, property_item_diffs, peril_diffs, ai_comp,
            blueprint_sections=blueprint_sections or None,
        )
        if available
        else {"material_diff_count": 0, "critical_alert_count": 0, "minor_wording_count": 0, "structured_material_count": 0, "ai_findings_count": 0}
    )
    comparison_summary = {
        "available": available, "base_slot": base_slot, "ready_slots": list(slot_payloads.keys()),
        "metrics": fin["metrics"] if available else [], "field_diffs": field_diffs,
        "must_check_rows": must_check_rows, "property_item_diffs": property_item_diffs,
        "peril_diffs": peril_diffs, "quote_input_sheet": quote_input_sheet, "ai_comparison": ai_comp,
        "period_continuity_by_slot": period_by_slot,
        "blueprint_sections": blueprint_sections,
        "blueprint_classes": list((blueprint or {}).get("classes") or []),
        "green_light_summary": green_light,
        "material_diff_count": counts["material_diff_count"],
        "critical_alert_count": counts["critical_alert_count"],
        "minor_wording_count": counts["minor_wording_count"],
        "issue_counts": counts,
        "pair_views": pair_views,
    }
    return {
        "comparison_summary": comparison_summary, "must_check_rows": must_check_rows,
        "field_diffs": field_diffs, "property_item_diffs": property_item_diffs,
        "peril_diffs": peril_diffs, "metrics": fin["metrics"],
        "financial_totals": fin, "quote_input_sheet": quote_input_sheet,
    }
