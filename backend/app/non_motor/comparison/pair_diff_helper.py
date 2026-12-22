"""Zero-regex 2-slot focused comparison helper with semantic & Decimal tolerance."""

from __future__ import annotations

from typing import Any

from app.non_motor.comparison.formatters import (
    EXPECTED_TO_DIFFER_LABELS,
    FIELD_DIFF_SPECS,
    FIELD_KEY_BY_LABEL,
    classify_money_rounding_diff,
    format_policy_period,
    slot_location_no,
    values_semantically_equal,
)
from app.non_motor.comparison.semantic_matcher import (
    are_peril_titles_trivially_equivalent,
    classify_soft_text_match,
)
from app.non_motor.comparison.verdict_reconciler import compute_unified_issue_counts, reconcile_comparison_verdicts
from app.non_motor.extraction.batch_merger import parse_decimal_amount
from app.non_motor.extraction.clause_classifier import DEFAULT_CHARGEABLE_RULES, classify_clause_charge_type
from app.non_motor.models import VALID_SLOTS


def _diff_pair_perils(base_p: dict[str, Any], target_p: dict[str, Any], rules: list[dict[str, Any]]) -> list[dict[str, Any]]:
    peril_map: dict[str, dict[str, Any]] = {}
    for slot_key, payload in (("base", base_p), ("target", target_p)):
        entries = [(p, "peril") for p in (payload.get("perils_covered") or [])] + [
            (c, c.get("category")) for c in (payload.get("clauses_and_warranties") or []) if isinstance(c, dict)
        ]
        for entry, cat in entries:
            if not isinstance(entry, dict) or not entry.get("title"):
                continue
            title = str(entry["title"]).strip()
            info = classify_clause_charge_type(entry.get("code"), title, category=cat, rules=rules, ai_charge_type=entry.get("charge_type"))
            canon = info["canonical_code"] or info["normalized_code"]
            key = canon or f"TITLE:{' '.join(title.lower().split())}"
            if key not in peril_map:
                for ex_key, ex_row in list(peril_map.items()):
                    if slot_key in ex_row["values"]:
                        continue
                    if (not canon or not ex_row.get("canonical_code")) and are_peril_titles_trivially_equivalent(ex_row["title"], title):
                        ex_row["merged_keys"] = sorted({*ex_row.get("merged_keys", [ex_key]), key})
                        if canon and not ex_row.get("canonical_code"):
                            ex_row["canonical_code"] = canon
                            if canon not in peril_map:
                                peril_map[canon] = peril_map.pop(ex_key)
                                peril_map[canon]["key"] = canon
                                ex_key = canon
                        key = ex_key
                        break
            row = peril_map.setdefault(
                key,
                {"key": key, "canonical_code": canon or None, "title": title, "charge_type": info["charge_type"], "values": {}},
            )
            note = entry.get("excess_note") or entry.get("sub_limit_or_note")
            row["values"][slot_key] = f"{(canon + ' · ') if canon else ''}Included{f' ({note})' if note else ''}"
            if info["charge_type"] == "chargeable":
                row["charge_type"] = "chargeable"
    out: list[dict[str, Any]] = []
    for r in peril_map.values():
        b_has, t_has = bool(r["values"].get("base")), bool(r["values"].get("target"))
        status = "match" if b_has == t_has else ("dropped" if b_has else "added")
        sev = "info" if status == "match" else ("critical" if r["charge_type"] == "chargeable" else ("attention" if r["charge_type"] in ("warranty", "exclusion") else "info"))
        out.append({**r, "status": status, "severity": sev})
    return out


def _diff_pair_props(base_p: dict[str, Any], target_p: dict[str, Any]) -> list[dict[str, Any]]:
    prop_map: dict[str, dict[str, Any]] = {}
    for slot_key, payload in (("base", base_p), ("target", target_p)):
        for idx, item in enumerate(payload.get("coverage_items") or []):
            if not isinstance(item, dict) or not item.get("title"):
                continue
            item_no, title = str(item.get("item_no") or "").strip(), str(item["title"]).strip()
            key = f"NO:{item_no.lower()}" if item_no else f"TITLE:{' '.join(title.lower().split())[:60]}"
            row = prop_map.setdefault(key, {"key": key, "item_no": item_no or f"#{idx + 1}", "title": title, "values": {}, "descriptions": {}})
            row["values"][slot_key] = str(item.get("sum_insured") or "").strip() or "Covered"
            row["descriptions"][slot_key] = f"{item_no + ' ' if item_no else ''}{title}".strip()
    out: list[dict[str, Any]] = []
    for r in prop_map.values():
        bv, tv = r["values"].get("base"), r["values"].get("target")
        status = "match" if bv and tv and values_semantically_equal(bv, tv) else "changed"
        out.append({**r, "status": status})
    return out


def _format_money_delta(left_val: Any, right_val: Any) -> str | None:
    ld, rd = parse_decimal_amount(left_val), parse_decimal_amount(right_val)
    if ld is None or rd is None:
        return None
    diff = rd - ld
    return "RM 0.00" if diff == 0 else f"{'+' if diff > 0 else ''}RM {diff:,.2f}"


def _build_pair_must_checks(
    base_slot: str,
    target_slot: str,
    base_p: dict[str, Any],
    target_p: dict[str, Any],
    prop_diffs: list[dict[str, Any]],
    peril_diffs: list[dict[str, Any]],
    period_delta: str | None,
    period_mismatch: bool,
) -> list[dict[str, Any]]:
    def _row(key: str, label: str, getter: Any, *, delta: str | None = None, force_bad: bool = False, is_money: bool = False, compare_mode: str = "semantic") -> dict[str, Any]:
        bv, tv = getter(base_p), getter(target_p)
        bv_s = str(bv).strip() if bv is not None and str(bv).strip() else None
        tv_s = str(tv).strip() if tv is not None and str(tv).strip() else None
        vals = {s: (bv_s if s == base_slot else (tv_s if s == target_slot else None)) for s in VALID_SLOTS}
        if not force_bad and bv_s is None and tv_s is None:
            return {"key": key, "label": label, "values": vals, "status": "pending", "delta_text": delta}
        if not force_bad and bv_s and tv_s and not values_semantically_equal(bv_s, tv_s):
            if is_money and classify_money_rounding_diff(bv_s, tv_s)[0]:
                return {"key": key, "label": label, "values": vals, "status": "review", "semantic_verdict": "minor_wording", "semantic_reason": "Minor rounding difference only (<= RM 0.05) — quick check recommended", "delta_text": delta}
            if not is_money:
                soft_st, soft_rsn = classify_soft_text_match(bv_s, tv_s, field_key=key, compare_mode=compare_mode)
                if soft_st == "review":
                    return {"key": key, "label": label, "values": vals, "status": "review", "semantic_verdict": "minor_wording", "semantic_reason": soft_rsn, "delta_text": delta}
        bad = force_bad or (not bv_s or not tv_s or not values_semantically_equal(bv_s, tv_s))
        return {"key": key, "label": label, "values": vals, "status": "mismatch" if bad else "match", "delta_text": delta}

    has_prop = any(r["status"] == "changed" for r in prop_diffs)
    has_peril = any(r["charge_type"] == "chargeable" and r["status"] in ("dropped", "added") for r in peril_diffs)
    p_bv = format_policy_period(base_p.get("policy_summary") or {})
    p_tv = format_policy_period(target_p.get("policy_summary") or {})
    period_vals = {s: (p_bv if s == base_slot else (p_tv if s == target_slot else None)) for s in VALID_SLOTS}
    return [
        {"key": "policy_period", "label": "Policy Period", "values": period_vals, "status": "mismatch" if period_mismatch else "match", "delta_text": period_delta},
        _row("location_no", "Location No.", slot_location_no, compare_mode="exact"),
        _row("situation_of_risk", "Situation of Risk", lambda p: (p.get("policy_summary") or {}).get("risk_location"), compare_mode="address"),
        _row("construction_class", "Construction", lambda p: (p.get("policy_summary") or {}).get("construction_class")),
        _row("occupied_as", "Occupied As", lambda p: (p.get("policy_summary") or {}).get("occupied_as")),
        _row("piam_code", "PIAM Code", lambda p: ((p.get("policy_summary") or {}).get("piam_code") or (p.get("policy_summary") or {}).get("tariff_group")), compare_mode="exact"),
        {"key": "property_insured_items", "label": "Property Insured Items", "values": {s: (f"{len((base_p if s == base_slot else target_p).get('coverage_items') or [])} item(s)" if s in (base_slot, target_slot) else None) for s in VALID_SLOTS}, "status": "mismatch" if has_prop else "match", "delta_text": f"{len(prop_diffs)} item(s)"},
        _row("sum_insured_totals", "Total Sum Insured", lambda p: (p.get("policy_summary") or {}).get("total_sum_insured"), delta=_format_money_delta((base_p.get("policy_summary") or {}).get("total_sum_insured"), (target_p.get("policy_summary") or {}).get("total_sum_insured")), is_money=True),
        _row("gross_premium", "Gross Premium", lambda p: (p.get("premium_breakdown") or {}).get("gross_premium"), delta=_format_money_delta((base_p.get("premium_breakdown") or {}).get("gross_premium"), (target_p.get("premium_breakdown") or {}).get("gross_premium")), is_money=True),
        _row("total_due", "Total Due", lambda p: (p.get("premium_breakdown") or {}).get("total_payable") or (p.get("policy_summary") or {}).get("total_payable"), delta=_format_money_delta((base_p.get("premium_breakdown") or {}).get("total_payable") or (base_p.get("policy_summary") or {}).get("total_payable"), (target_p.get("premium_breakdown") or {}).get("total_payable") or (target_p.get("policy_summary") or {}).get("total_payable")), is_money=True),
        {"key": "chargeable_perils", "label": "Chargeable Perils", "values": {s: (f"{sum(1 for r in peril_diffs if r['charge_type'] == 'chargeable' and r['values'].get('base' if s == base_slot else 'target'))} chargeable" if s in (base_slot, target_slot) else None) for s in VALID_SLOTS}, "status": "mismatch" if has_peril else "match", "delta_text": "Mismatch!" if has_peril else "Aligned"},
    ]


def build_focused_pair_view(
    slot_payloads: dict[str, dict[str, Any]],
    clause_rules: list[dict[str, Any]] | None,
    *,
    base_slot: str,
    target_slot: str,
    period_delta: str | None,
    period_mismatch: bool,
    ai_comparison: dict[str, Any] | None = None,
    insurer_profiles: list[dict[str, Any]] | None = None,
) -> dict[str, Any] | None:
    """Build an isolated pair diff between `base_slot` and `target_slot` with zero regex."""
    base_p, target_p = slot_payloads.get(base_slot), slot_payloads.get(target_slot)
    if not base_p or not target_p:
        return None
    rules = clause_rules if clause_rules is not None else DEFAULT_CHARGEABLE_RULES
    raw_perils = _diff_pair_perils(base_p, target_p, rules)
    raw_props = _diff_pair_props(base_p, target_p)
    must_check = _build_pair_must_checks(base_slot, target_slot, base_p, target_p, raw_props, raw_perils, period_delta, period_mismatch)
    field_diffs = []
    for section, label, getter in FIELD_DIFF_SPECS:
        bv, tv = getter(base_p), getter(target_p)
        bv_s = str(bv).strip() if bv is not None and str(bv).strip() else None
        tv_s = str(tv).strip() if tv is not None and str(tv).strip() else None
        if not (bv_s or tv_s):
            continue
        fkey = FIELD_KEY_BY_LABEL.get(label, label.lower().replace(" ", "_"))
        expected_diff = label in EXPECTED_TO_DIFFER_LABELS
        changed = not values_semantically_equal(bv_s, tv_s)
        verdict = "expected_diff" if expected_diff else "equivalent"
        reason: str | None = None
        is_mat = False
        if label == "Policy Period":
            is_mat = period_mismatch
            verdict = "material_diff" if is_mat else "equivalent"
        elif not expected_diff and changed:
            if bv_s and tv_s and (section == "pricing" or fkey == "sum_insured_totals") and classify_money_rounding_diff(bv_s, tv_s)[0]:
                verdict, is_mat, reason = "minor_wording", False, "Minor rounding difference only (<= RM 0.05) — quick check recommended"
            elif bv_s and tv_s and fkey == "insurer":
                st, rsn = classify_soft_text_match(bv_s, tv_s, field_key="insurer", compare_mode="party", insurer_profiles=insurer_profiles)
                if st == "match":
                    verdict, is_mat, changed = "equivalent", False, False
                elif st == "review":
                    verdict, is_mat, reason = "minor_wording", False, rsn
                else:
                    verdict, is_mat, reason = "material_diff", True, rsn
            elif bv_s and tv_s:
                mode = "address" if fkey == "situation_of_risk" else ("party" if fkey in ("insured_name", "interested_parties") else "semantic")
                st, rsn = classify_soft_text_match(bv_s, tv_s, field_key=fkey, compare_mode=mode, insurer_profiles=insurer_profiles)
                if st == "review":
                    verdict, is_mat, reason = "minor_wording", False, rsn
                else:
                    verdict, is_mat = "material_diff", True
            else:
                verdict, is_mat = "material_diff", True
        fd_row: dict[str, Any] = {
            "key": fkey,
            "section": section, "label": label, "base_value": bv_s, "target_value": tv_s,
            "changed": changed, "expected_to_differ": expected_diff, "is_material": is_mat,
            "semantic_verdict": verdict,
        }
        if reason:
            fd_row["semantic_reason"] = reason
        field_diffs.append(fd_row)
    peril_diffs = [{**r, "values": {base_slot: r["values"].get("base"), target_slot: r["values"].get("target")}} for r in raw_perils]
    prop_diffs = [{**r, "values": {base_slot: r["values"].get("base"), target_slot: r["values"].get("target")}, "descriptions": {base_slot: r["descriptions"].get("base"), target_slot: r["descriptions"].get("target")}} for r in raw_props]
    pair_key = "quote_vs_policy" if (base_slot == "renewal_quotation" and target_slot == "renewal_policy") else (
        "existing_vs_quote" if (base_slot == "existing_policy" and target_slot == "renewal_quotation") else "existing_vs_policy"
    )
    peril_diffs = reconcile_comparison_verdicts(
        must_check, field_diffs, prop_diffs, peril_diffs, ai_comparison,
        active_slots=[base_slot, target_slot], base_slot=base_slot, pair_key=pair_key, period_mismatch=period_mismatch,
    )
    counts = compute_unified_issue_counts(must_check, field_diffs, prop_diffs, peril_diffs, ai_comparison)
    return {
        "base_slot": base_slot,
        "target_slot": target_slot,
        "mismatch_count": sum(1 for r in must_check if r["status"] in ("mismatch", "changed", "critical")),
        "material_diff_count": counts["structured_material_count"],
        "must_check_rows": must_check,
        "field_diffs": field_diffs,
        "property_item_diffs": prop_diffs,
        "peril_diffs": peril_diffs,
    }
