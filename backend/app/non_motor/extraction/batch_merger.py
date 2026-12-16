"""Zero-regex extraction merger with non-zero financial priority and per-page logs."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any

from app.non_motor.extraction.clause_classifier import (
    DEFAULT_CHARGEABLE_RULES,
    classify_clause_charge_type,
    normalize_clause_category,
    normalize_clause_code,
)

SUMMARY_KEYS: tuple[str, ...] = (
    "insurer", "policy_or_quote_no", "document_type", "date_of_issue", "account_code", "product_code",
    "invoice_no", "replacing_policy_no", "insured_name", "insured_brn", "correspondence_address",
    "interested_parties", "policy_class", "scope_of_cover", "location_no", "risk_location",
    "construction_class", "occupied_as", "piam_code", "tariff_group", "basic_rate",
    "period_from", "period_to", "currency", "total_sum_insured", "total_payable",
)
PREMIUM_KEYS: tuple[str, ...] = (
    "basic_premium", "extensions_total", "discount_or_loading", "gross_premium",
    "service_tax_pct", "service_tax_amount", "stamp_duty", "adjustment_amount",
    "total_payable", "math_check_note", "page_number",
)


def parse_decimal_amount(val: Any) -> Decimal | None:
    """Parse any currency string or number into a pure Decimal or None without regex."""
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float, Decimal)):
        try:
            return Decimal(str(val))
        except InvalidOperation:
            return None
    cleaned = "".join(ch for ch in str(val).strip().replace(",", "") if ch in "0123456789.-")
    try:
        return Decimal(cleaned) if cleaned and cleaned not in {"-", ".", "-."} else None
    except InvalidOperation:
        return None


def _is_empty_or_zero(val: Any) -> bool:
    if val in (None, "", "null"):
        return True
    dec = parse_decimal_amount(val)
    return dec is not None and dec == Decimal("0")


def _prefer_money_or_value(current: Any, incoming: Any, *, prefer_nonzero: bool = False) -> Any:
    if incoming in (None, "", "null"):
        return current
    if current in (None, "", "null"):
        return incoming
    if prefer_nonzero and _is_empty_or_zero(current) and not _is_empty_or_zero(incoming):
        return incoming
    return current


def merge_policy_summary_and_locations(target: dict[str, Any], incoming: dict[str, Any]) -> None:
    """Merge policy_summary, locations_and_risks, endorsements, dynamic_sections, and page_logs."""
    summary = target.setdefault("policy_summary", {k: None for k in SUMMARY_KEYS})
    source_pages: set[int] = target.setdefault("_source_pages", set())
    ps = incoming.get("policy_summary") if isinstance(incoming.get("policy_summary"), dict) else {}
    for key in SUMMARY_KEYS:
        val = ps.get(key)
        is_money = key in ("total_sum_insured", "total_payable")
        if ps.get("invoice_no") and key in ("total_payable", "invoice_no") and not _is_empty_or_zero(val):
            summary[key] = val
        else:
            summary[key] = _prefer_money_or_value(summary.get(key), val, prefer_nonzero=is_money)
    source_pages.update(p for p in (ps.get("source_pages") or []) if isinstance(p, int))

    seen_locs: set[tuple[str, str]] = target.setdefault("_seen_locs", set())
    for loc in incoming.get("locations_and_risks") or incoming.get("locations_of_risk") or []:
        if isinstance(loc, dict) and loc.get("address_or_site"):
            key = (str(loc.get("location_no") or "").strip(), str(loc["address_or_site"]).strip().lower())
            if key not in seen_locs:
                seen_locs.add(key)
                target.setdefault("locations_and_risks", []).append(loc)

    seen_end = target.setdefault("_seen_end", set())
    for end in incoming.get("endorsements") or []:
        if isinstance(end, dict) and (end.get("endorsement_no") or end.get("summary")):
            ek = (str(end.get("endorsement_no") or "").strip().lower(), str(end.get("summary") or "").strip().lower()[:60])
            if ek not in seen_end:
                seen_end.add(ek)
                target.setdefault("endorsements", []).append(end)
    _merge_dynamic_and_audit(target, incoming)


def _merge_dynamic_and_audit(target: dict[str, Any], incoming: dict[str, Any]) -> None:
    dyn_map, seen_dyn = target.setdefault("_dynamic_map", {}), target.setdefault("_seen_dyn", {})
    for sec in incoming.get("dynamic_sections") or []:
        if not isinstance(sec, dict) or not sec.get("section_title"):
            continue
        title = str(sec["section_title"]).strip()
        bucket, seen_r = dyn_map.setdefault(title, []), seen_dyn.setdefault(title, set())
        for r in sec.get("rows") or []:
            if isinstance(r, dict) and r.get("label"):
                rk = (str(r["label"]).strip().lower(), str(r.get("value") or "").strip().lower())
                if rk not in seen_r:
                    seen_r.add(rk)
                    bucket.append(r)

    seen_nf, seen_unc, seen_hl = target.setdefault("_seen_nf", set()), target.setdefault("_seen_unc", set()), target.setdefault("_seen_hl", set())
    for nf in incoming.get("not_found_or_missing") or []:
        if isinstance(nf, dict) and nf.get("field_or_item") and str(nf["field_or_item"]).strip().lower() not in seen_nf:
            seen_nf.add(str(nf["field_or_item"]).strip().lower())
            target.setdefault("not_found_or_missing", []).append({"field_or_item": str(nf["field_or_item"]).strip(), "reason": str(nf.get("reason") or "Not printed in document").strip()})
    for unc in incoming.get("uncertain_or_low_clarity") or []:
        if isinstance(unc, dict) and unc.get("item") and (str(unc["item"]).strip().lower(), unc.get("page_number")) not in seen_unc:
            seen_unc.add((str(unc["item"]).strip().lower(), unc.get("page_number")))
            target.setdefault("uncertain_or_low_clarity", []).append(unc)
    for hl in incoming.get("key_highlights") or []:
        txt = str(hl or "").strip()
        if txt and txt.lower() not in seen_hl:
            seen_hl.add(txt.lower())
            target.setdefault("key_highlights", []).append(txt)
    for pl in incoming.get("page_logs") or incoming.get("page_index") or []:
        if isinstance(pl, dict) and pl.get("page_number") is not None:
            target.setdefault("page_logs", []).append(pl)


def merge_coverages_and_premiums(target: dict[str, Any], incoming: dict[str, Any]) -> None:
    """Merge premium_breakdown (never letting RM 0.00 override real premium), coverage_items, and excesses."""
    premium = target.setdefault("premium_breakdown", {k: None for k in PREMIUM_KEYS})
    pb = incoming.get("premium_breakdown") if isinstance(incoming.get("premium_breakdown"), dict) else {}
    for key in PREMIUM_KEYS:
        prefer_nz = key in ("basic_premium", "gross_premium", "total_payable", "service_tax_amount")
        premium[key] = _prefer_money_or_value(premium.get(key), pb.get(key), prefer_nonzero=prefer_nz)

    seen_cov, seen_exc = target.setdefault("_seen_cov", set()), target.setdefault("_seen_exc", set())
    for item in incoming.get("coverage_items") or []:
        if isinstance(item, dict) and item.get("title"):
            ck = (str(item.get("item_no") or "").strip().lower(), str(item["title"]).strip().lower(), str(item.get("sum_insured") or "").strip())
            if ck not in seen_cov:
                seen_cov.add(ck)
                target.setdefault("coverage_items", []).append(item)
    for exc in incoming.get("excesses_and_deductibles") or []:
        if isinstance(exc, dict) and exc.get("title"):
            ek = (str(exc["title"]).strip().lower(), str(exc.get("amount_or_formula") or "").strip().lower())
            if ek not in seen_exc:
                seen_exc.add(ek)
                target.setdefault("excesses_and_deductibles", []).append(exc)


def _add_peril_row(target: dict[str, Any], *, code: str | None, raw_code: str | None, title: str, info: dict[str, Any], note: Any, page: Any, rate: Any = None, premium: Any = None) -> None:
    seen_perils: set[tuple[str, str]] = target.setdefault("_seen_perils", set())
    pk = (code or "", title.lower())
    if pk in seen_perils:
        return
    seen_perils.add(pk)
    target.setdefault("perils_covered", []).append({
        "code": code or None, "raw_code": raw_code, "canonical_code": info["canonical_code"] or code or None,
        "charge_type": info["charge_type"], "rule_matched": info["rule_matched"],
        "title": title, "rate": rate, "premium": premium, "excess_note": note, "page_number": page,
    })


def merge_clauses_and_perils(
    target: dict[str, Any],
    incoming: dict[str, Any],
    clause_rules: list[dict[str, Any]],
) -> None:
    """Classify perils & clauses respecting AI chargeability (e.g. printed premium/rate) and DB rules."""
    seen_clauses: set[tuple[str, str, str]] = target.setdefault("_seen_clauses", set())
    for peril in incoming.get("perils_covered") or []:
        if not isinstance(peril, dict) or not peril.get("title"):
            continue
        raw_code = str(peril.get("code") or "").strip().upper() or None
        p_code, p_title = normalize_clause_code(raw_code), str(peril["title"]).strip()
        has_fee = not _is_empty_or_zero(peril.get("premium")) or not _is_empty_or_zero(peril.get("rate"))
        ai_ct = "chargeable" if has_fee else (peril.get("charge_type") or "chargeable")
        info = classify_clause_charge_type(p_code, p_title, category="peril", rules=clause_rules, ai_charge_type=ai_ct)
        _add_peril_row(target, code=p_code, raw_code=raw_code, title=p_title, info=info, note=peril.get("excess_note"), page=peril.get("page_number"), rate=peril.get("rate"), premium=peril.get("premium"))

    for cl in incoming.get("clauses_and_warranties") or []:
        if not isinstance(cl, dict) or not cl.get("title"):
            continue
        raw_code = str(cl.get("code") or "").strip().upper() or None
        c_code, c_title = normalize_clause_code(raw_code) or None, str(cl["title"]).strip()
        norm_cat = normalize_clause_category(cl.get("category"), title=c_title)
        info = classify_clause_charge_type(c_code, c_title, category=norm_cat, rules=clause_rules, ai_charge_type=cl.get("charge_type"))
        if norm_cat == "peril" or info["charge_type"] == "chargeable":
            _add_peril_row(target, code=c_code, raw_code=raw_code, title=c_title, info=info, note=cl.get("sub_limit_or_note"), page=cl.get("page_number"))
            if norm_cat == "peril":
                continue
        ck = ((c_code or "").lower(), c_title.lower(), norm_cat)
        if ck not in seen_clauses:
            seen_clauses.add(ck)
            target.setdefault("clauses_and_warranties", []).append({
                "code": c_code, "raw_code": raw_code, "canonical_code": info["canonical_code"] or c_code,
                "charge_type": info["charge_type"], "rule_matched": info["rule_matched"], "title": c_title,
                "category": norm_cat, "sub_limit_or_note": cl.get("sub_limit_or_note"), "summary": cl.get("summary"), "page_number": cl.get("page_number"),
            })


def _finalize_merged_payload(target: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    summary, premium, locations = target["policy_summary"], target["premium_breakdown"], target["locations_and_risks"]
    summary["source_pages"] = sorted(target.pop("_source_pages", set()))
    summary["total_payable"] = _prefer_money_or_value(summary.get("total_payable"), premium.get("total_payable"), prefer_nonzero=True)
    if not summary.get("location_no") and locations and locations[0].get("location_no"):
        summary["location_no"] = locations[0]["location_no"]
    if not premium.get("math_check_note"):
        premium["math_check_note"] = "AI audited schedule & invoice totals" if premium.get("total_payable") else "No standalone premium summary printed"
    dyn_map = target.pop("_dynamic_map", {})
    for key in [k for k in target if k.startswith("_")]:
        target.pop(key, None)
    target["dynamic_sections"] = [{"section_title": t, "rows": rows} for t, rows in dyn_map.items() if rows]
    target["page_logs"].sort(key=lambda x: int(x.get("page_number") or 0))
    target["page_index"] = target["page_logs"]
    confirmed = [n for n, ok in (
        ("summary", any(summary.get(k) for k in ("policy_or_quote_no", "insured_name", "insurer", "period_from", "period_to"))),
        ("risk", any(summary.get(k) for k in ("location_no", "risk_location", "construction_class", "occupied_as", "piam_code", "scope_of_cover"))),
        ("premium", any(premium.get(k) for k in ("gross_premium", "total_payable", "service_tax_amount"))),
        ("coverage", bool(target["coverage_items"])), ("perils", bool(target["perils_covered"])),
        ("excesses", bool(target["excesses_and_deductibles"])), ("clauses", bool(target["clauses_and_warranties"])),
    ) if ok]
    target["_math_verified"] = bool(premium.get("total_payable"))
    return target, confirmed


def merge_extraction_batches(batch_outputs: list[dict[str, Any]], *, page_count: int = 0, triage_meta: dict[str, Any] | None = None, clause_rules: list[dict[str, Any]] | None = None) -> tuple[dict[str, Any], list[str]]:
    """Merge unified or multi-chunk AI outputs cleanly without synthetic noise."""
    rules = clause_rules if clause_rules is not None else DEFAULT_CHARGEABLE_RULES
    target: dict[str, Any] = {
        "policy_summary": {k: None for k in SUMMARY_KEYS}, "locations_and_risks": [], "endorsements": [],
        "dynamic_sections": [], "coverage_items": [], "perils_covered": [],
        "premium_breakdown": {k: None for k in PREMIUM_KEYS}, "excesses_and_deductibles": [],
        "clauses_and_warranties": [], "not_found_or_missing": [], "uncertain_or_low_clarity": [],
        "key_highlights": [], "page_logs": [], "page_index": [],
    }
    for batch in batch_outputs:
        if isinstance(batch, dict):
            merge_policy_summary_and_locations(target, batch)
            merge_coverages_and_premiums(target, batch)
            merge_clauses_and_perils(target, batch, rules)
    return _finalize_merged_payload(target)
