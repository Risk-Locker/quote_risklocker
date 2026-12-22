"""Dynamic Studio-blueprint comparison engine with 6-state markers & Fix/Hide/Keep overrides (zero regex)."""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from app.non_motor.comparison.formatters import format_policy_period, slot_location_no, values_semantically_equal
from app.non_motor.extraction.batch_merger import parse_decimal_amount
from app.non_motor.models import VALID_SLOTS

_SUMMARY_ALIAS_MAP: dict[str, str] = {
    "policy_no": "policy_or_quote_no",
    "policy_or_quote_no": "policy_or_quote_no",
    "situation_of_risk": "risk_location",
    "risk_location": "risk_location",
    "sum_insured_totals": "total_sum_insured",
    "total_sum_insured": "total_sum_insured",
    "total_due": "total_payable",
    "total_payable": "total_payable",
}
_PREMIUM_KEYS = frozenset({
    "basic_premium", "extensions_total", "discount_or_loading", "gross_premium",
    "service_tax_pct", "service_tax_amount", "stamp_duty", "adjustment_amount",
    "total_payable", "total_due",
})
_LIST_SECTION_KEYS = frozenset({
    "coverage_items", "perils_covered", "clauses_and_warranties", "excesses_and_deductibles",
    "endorsements", "locations_and_risks", "property_insured_items", "chargeable_perils",
})
_MAPPED_SCALAR_KEYS_SKIP_DYNAMIC = frozenset({
    "policy_period", "location_no", "risk_location", "situation_of_risk", "insured_name",
    "interested_parties", "insurer", "policy_or_quote_no", "policy_no", "date_of_issue",
    "construction_class", "occupied_as", "piam_code", "tariff_group", "total_sum_insured",
    "sum_insured_totals", "gross_premium", "service_tax_amount", "stamp_duty", "total_payable",
    "total_due", "basic_premium", "extensions_total", "discount_or_loading",
})


def _resolve_raw_value_and_prov(payload: dict[str, Any] | None, field_key: str) -> tuple[str | None, dict[str, Any]]:
    if not isinstance(payload, dict) or not payload:
        return None, {}
    ps = payload.get("policy_summary") or {}
    pb = payload.get("premium_breakdown") or {}
    cf = payload.get("custom_fields") or {}
    ps_prov = payload.get("policy_summary_provenance") or {}
    pb_prov = payload.get("premium_breakdown_provenance") or {}
    cf_prov = payload.get("custom_fields_provenance") or {}

    if field_key == "policy_period":
        val = format_policy_period(ps)
        prov = ps_prov.get("period_from") or ps_prov.get("period_to") or {}
        return val, prov if isinstance(prov, dict) else {}
    if field_key == "location_no":
        return slot_location_no(payload), ps_prov.get("location_no") if isinstance(ps_prov.get("location_no"), dict) else {}
    if field_key in ("total_due", "total_payable"):
        val = pb.get("total_payable") or ps.get("total_payable")
        prov = pb_prov.get("total_payable") or ps_prov.get("total_payable") or {}
        return (str(val).strip() or None) if val is not None else None, prov if isinstance(prov, dict) else {}
    if field_key in _PREMIUM_KEYS:
        val = pb.get(field_key)
        prov = pb_prov.get(field_key) or {}
        return (str(val).strip() or None) if val is not None else None, prov if isinstance(prov, dict) else {}

    mapped_ps = _SUMMARY_ALIAS_MAP.get(field_key, field_key)
    if mapped_ps in ps and ps.get(mapped_ps) not in (None, "", "null"):
        prov = ps_prov.get(mapped_ps) or {}
        return str(ps[mapped_ps]).strip() or None, prov if isinstance(prov, dict) else {}
    if field_key in cf and cf.get(field_key) not in (None, "", "null"):
        prov = cf_prov.get(field_key) or {}
        return str(cf[field_key]).strip() or None, prov if isinstance(prov, dict) else {}
    for sec in payload.get("dynamic_sections") or []:
        if not isinstance(sec, dict):
            continue
        for row in sec.get("rows") or []:
            if not isinstance(row, dict):
                continue
            r_lbl = str(row.get("label") or "").strip().lower().replace(" ", "_")
            if r_lbl == field_key.lower() and row.get("value") not in (None, "", "null"):
                return str(row["value"]).strip() or None, {
                    "page_number": row.get("page_number"), "evidence_quote": row.get("evidence_quote") or row.get("value"),
                    "verification": row.get("verified"), "boxes": row.get("boxes"),
                }
    return None, {}


def _money_delta_text(base_val: str | None, target_val: str | None) -> str | None:
    ld, rd = parse_decimal_amount(base_val), parse_decimal_amount(target_val)
    if ld is None or rd is None:
        return None
    diff = (rd - ld).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return "RM 0.00" if diff == Decimal("0.00") else f"{'+' if diff > 0 else ''}RM {diff:,.2f}"


def _index_ai_field_verdicts(ai_comp: dict[str, Any] | None) -> dict[tuple[str, str], dict[str, Any]]:
    out: dict[tuple[str, str], dict[str, Any]] = {}
    if not isinstance(ai_comp, dict):
        return out
    for fv in ai_comp.get("field_verdicts") or []:
        if isinstance(fv, dict) and fv.get("key"):
            out[(str(fv["key"]).strip().lower(), str(fv.get("pair") or "").strip().lower())] = fv
    return out


def _pair_key_for(base_slot: str, slot: str) -> str:
    if base_slot == "existing_policy" and slot == "renewal_quotation":
        return "existing_vs_quote"
    if base_slot == "existing_policy" and slot == "renewal_policy":
        return "existing_vs_policy"
    return "quote_vs_policy"


def _norm_equiv_token(val: Any) -> str:
    return " ".join("".join(ch.lower() if ch.isalnum() else " " for ch in str(val or "")).split())


def _matches_learned_equivalence(
    field_key: str,
    base_val: str | None,
    target_val: str | None,
    learned_equivalences: list[dict[str, Any]] | None,
) -> bool:
    if not learned_equivalences or not base_val or not target_val:
        return False
    ln, rn = _norm_equiv_token(base_val), _norm_equiv_token(target_val)
    if not ln or not rn:
        return False
    fk_low = field_key.lower()
    for eq in learned_equivalences:
        eq_fk = str(eq.get("field_key") or "").strip().lower()
        if eq_fk and eq_fk != fk_low:
            continue
        el = str(eq.get("left_norm") or "").strip()
        er = str(eq.get("right_norm") or "").strip()
        if (ln == el and rn == er) or (ln == er and rn == el):
            return True
    return False


def _evaluate_cell_state(
    *,
    field_key: str, compare_mode: str, base_slot: str, slot: str,
    base_val: str | None, target_val: str | None, target_prov: dict[str, Any],
    base_prov: dict[str, Any] | None = None,
    period_by_slot: dict[str, dict[str, Any]], ai_verdicts: dict[tuple[str, str], dict[str, Any]],
    has_manual_override: bool, is_kept: bool,
    learned_equivalences: list[dict[str, Any]] | None = None,
) -> tuple[str, str | None, str | None]:
    if slot == base_slot:
        return "baseline", None, None
    if is_kept:
        return "match", "Accepted by reviewer", None
    if compare_mode == "expected_diff":
        return "expected_diff", "Expected to differ across documents", None
    if not base_val and not target_val:
        return "empty", "Not printed in either document", None
    if base_val and not target_val:
        return "missing", "Missing / Not printed in this document", None
    if not base_val and target_val:
        return "added", "Added in renewal document", None

    # Strict Hospital Abstention Gate: NEVER show Green ✓ when either read disagreed or is unverified
    bp = base_prov or {}
    t_ver = str(target_prov.get("verification") or "").lower()
    b_ver = str(bp.get("verification") or "").lower()
    delta_txt = _money_delta_text(base_val, target_val) if compare_mode == "money_delta" else None
    if not has_manual_override and (t_ver == "disputed_abstain" or b_ver == "disputed_abstain"):
        reason = str(target_prov.get("abstain_reason") or bp.get("abstain_reason") or "Two independent AI reads disagreed — click to inspect PDF")
        return "review", reason, delta_txt

    if compare_mode == "period_continuity":
        p_info = period_by_slot.get(slot) or {}
        if isinstance(p_info.get("is_mismatch"), bool):
            return ("mismatch", p_info.get("text") or "Policy period gap/overlap", p_info.get("text")) if p_info["is_mismatch"] else ("match", p_info.get("text") or "Continuous renewal", p_info.get("text"))

    is_exact = str(base_val).strip() == str(target_val).strip()
    is_equal = is_exact if compare_mode == "exact" else values_semantically_equal(base_val, target_val)
    equiv_reason: str | None = None
    if not is_equal and _matches_learned_equivalence(field_key, base_val, target_val, learned_equivalences):
        is_equal = True
        equiv_reason = "Matched via learned equivalence rule"
    if not is_equal:
        pk = _pair_key_for(base_slot, slot)
        fv = ai_verdicts.get((field_key.lower(), pk)) or ai_verdicts.get((field_key.lower(), "")) or ai_verdicts.get((_SUMMARY_ALIAS_MAP.get(field_key, field_key).lower(), pk))
        if fv:
            v = str(fv.get("verdict") or "").lower()
            reason = str(fv.get("reason") or "").strip() or None
            if v == "equivalent":
                return "match", reason or "Semantically equivalent", delta_txt
            if v == "minor_wording":
                return "review", reason or "Minor wording nuance — review recommended", delta_txt
            return "mismatch", reason or "Differs from Master Key", delta_txt
        return "mismatch", "Differs from Master Key", delta_txt

    if not has_manual_override and (t_ver == "unverified" or b_ver == "unverified"):
        return "review", "Unverified AI read — inspect PDF to confirm", delta_txt
    return "match", equiv_reason or "Matched with Master Key", delta_txt


def _build_blueprint_row(
    row_spec: dict[str, Any], slot_payloads: dict[str, dict[str, Any]], *,
    base_slot: str, period_by_slot: dict[str, dict[str, Any]],
    ai_verdicts: dict[tuple[str, str], dict[str, Any]], row_overrides: dict[str, Any],
    learned_equivalences: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    fk = str(row_spec["field_key"])
    ov = row_overrides.get(fk) if isinstance(row_overrides.get(fk), dict) else {}
    fixed_map = ov.get("fixed_values") if isinstance(ov.get("fixed_values"), dict) else {}
    is_kept = bool(ov.get("kept"))
    is_user_hidden = bool(ov.get("hidden"))
    cmp_mode = str(row_spec.get("compare_mode") or "semantic")

    values: dict[str, str | None] = {}
    provenance: dict[str, dict[str, Any]] = {}
    for s in VALID_SLOTS:
        raw_v, raw_p = _resolve_raw_value_and_prov(slot_payloads.get(s), fk) if s in slot_payloads else (None, {})
        if s in fixed_map and str(fixed_map[s] or "").strip():
            values[s] = str(fixed_map[s]).strip()
            provenance[s] = {**raw_p, "manual_override": True}
        else:
            values[s] = raw_v
            provenance[s] = raw_p

    base_val = values.get(base_slot)
    cell_statuses: dict[str, str] = {}
    cell_reasons: dict[str, str | None] = {}
    delta_by_slot: dict[str, str | None] = {}
    for s in VALID_SLOTS:
        if s not in slot_payloads:
            cell_statuses[s] = "empty"
            cell_reasons[s] = None
            delta_by_slot[s] = None
            continue
        st, rsn, dt = _evaluate_cell_state(
            field_key=fk, compare_mode=cmp_mode, base_slot=base_slot, slot=s,
            base_val=base_val, target_val=values.get(s), target_prov=provenance.get(s) or {},
            base_prov=provenance.get(base_slot) or {},
            period_by_slot=period_by_slot, ai_verdicts=ai_verdicts,
            has_manual_override=(s in fixed_map), is_kept=is_kept,
            learned_equivalences=learned_equivalences,
        )
        cell_statuses[s] = st
        cell_reasons[s] = rsn
        delta_by_slot[s] = dt

    all_empty = all(not values.get(s) for s in VALID_SLOTS if s in slot_payloads)
    auto_hidden = bool(row_spec.get("hide_when_empty", True)) and all_empty and not fixed_map and not ov.get("note")
    active_non_base = [cell_statuses[s] for s in VALID_SLOTS if s in slot_payloads and s != base_slot]
    row_status = (
        "pending" if (all_empty or not active_non_base)
        else ("mismatch" if "mismatch" in active_non_base
              else ("missing" if "missing" in active_non_base
                    else ("review" if "review" in active_non_base
                          else ("added" if "added" in active_non_base
                                else ("expected_diff" if all(st == "expected_diff" for st in active_non_base) else "match")))))
    )
    return {
        "field_key": fk, "label": str(row_spec["label"]),
        "value_type": str(row_spec.get("value_type") or "text"),
        "is_must_check": bool(row_spec.get("is_must_check")),
        "compare_mode": cmp_mode, "hide_when_empty": bool(row_spec.get("hide_when_empty", True)),
        "values": values, "provenance": provenance,
        "cell_statuses": cell_statuses, "cell_reasons": cell_reasons, "delta_by_slot": delta_by_slot,
        "status": row_status, "auto_hidden": auto_hidden, "is_hidden": is_user_hidden or auto_hidden,
        "user_hidden": is_user_hidden, "user_resolution": "kept" if is_kept else ("fixed" if fixed_map else None),
        "override_note": ov.get("note"),
    }


def build_blueprint_comparison_sections(
    slot_payloads: dict[str, dict[str, Any]],
    blueprint: dict[str, Any] | None,
    *,
    period_by_slot: dict[str, dict[str, Any]] | None = None,
    ai_comp: dict[str, Any] | None = None,
    row_overrides: dict[str, Any] | None = None,
    learned_equivalences: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Build dynamic blueprint-driven comparison sections with 6-state markers & trailing extra fields."""
    if not blueprint or not blueprint.get("sections"):
        return []
    base_slot = "existing_policy" if "existing_policy" in slot_payloads else next((s for s in VALID_SLOTS if s in slot_payloads), "existing_policy")
    ai_verdicts = _index_ai_field_verdicts(ai_comp)
    overrides = row_overrides if isinstance(row_overrides, dict) else {}
    p_by_slot = period_by_slot or {}
    seen_keys: set[str] = set(_MAPPED_SCALAR_KEYS_SKIP_DYNAMIC)
    out_sections: list[dict[str, Any]] = []

    for sec in blueprint.get("sections") or []:
        if sec.get("section_kind") in ("itemized_table", "perils_clauses", "excesses", "endorsements"):
            continue
        rows_out: list[dict[str, Any]] = []
        for r_spec in sec.get("rows") or []:
            fk = str(r_spec.get("field_key") or "")
            if not fk or fk in _LIST_SECTION_KEYS:
                continue
            seen_keys.add(fk.lower())
            rows_out.append(_build_blueprint_row(
                r_spec, slot_payloads, base_slot=base_slot, period_by_slot=p_by_slot,
                ai_verdicts=ai_verdicts, row_overrides=overrides,
                learned_equivalences=learned_equivalences,
            ))
        if rows_out:
            diff_cnt = sum(1 for r in rows_out if not r["is_hidden"] and r["status"] in ("mismatch", "missing", "added"))
            out_sections.append({
                "slug": str(sec.get("slug") or "section"), "title": str(sec.get("title") or "Details"),
                "section_kind": str(sec.get("section_kind") or "scalar_fields"),
                "default_collapsed": bool(sec.get("default_collapsed")),
                "class_slug": str(sec.get("class_slug") or "universal"),
                "diff_count": diff_cnt, "rows": rows_out,
            })

    # Append unmapped dynamic_sections so zero extracted non-Fire details are ever lost
    extra_specs: dict[str, dict[str, Any]] = {}
    for payload in slot_payloads.values():
        for sec in payload.get("dynamic_sections") or []:
            if not isinstance(sec, dict):
                continue
            for row in sec.get("rows") or []:
                lbl = str((row or {}).get("label") or "").strip()
                if not lbl:
                    continue
                fk = lbl.lower().replace(" ", "_")[:80]
                if fk not in seen_keys and fk not in extra_specs:
                    extra_specs[fk] = {"field_key": fk, "label": lbl, "value_type": "text", "is_must_check": False, "compare_mode": "semantic", "hide_when_empty": True}
    if extra_specs:
        extra_rows = [
            _build_blueprint_row(
                spec, slot_payloads, base_slot=base_slot, period_by_slot=p_by_slot,
                ai_verdicts=ai_verdicts, row_overrides=overrides,
                learned_equivalences=learned_equivalences,
            )
            for spec in extra_specs.values()
        ]
        out_sections.append({
            "slug": "dynamic_extra", "title": "Additional Detected Details",
            "section_kind": "scalar_fields", "default_collapsed": False, "class_slug": "dynamic",
            "diff_count": sum(1 for r in extra_rows if not r["is_hidden"] and r["status"] in ("mismatch", "missing", "added")),
            "rows": extra_rows,
        })
    return out_sections
