"""Section-focused batch merger and pure Decimal math check for Non-Motor extractions."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import re
from typing import Any

from app.non_motor.extraction.clause_classifier import (
    DEFAULT_CHARGEABLE_RULES,
    classify_clause_charge_type,
    normalize_clause_category,
    normalize_clause_code,
)

SUMMARY_KEYS: tuple[str, ...] = ("insurer", "policy_or_quote_no", "document_type", "date_of_issue", "account_code", "product_code", "invoice_no", "replacing_policy_no", "insured_name", "insured_brn", "correspondence_address", "interested_parties", "policy_class", "scope_of_cover", "location_no", "risk_location", "construction_class", "occupied_as", "piam_code", "tariff_group", "basic_rate", "period_from", "period_to", "currency", "total_sum_insured", "total_payable")
PREMIUM_KEYS: tuple[str, ...] = ("basic_premium", "extensions_total", "discount_or_loading", "gross_premium", "service_tax_pct", "service_tax_amount", "stamp_duty", "adjustment_amount", "total_payable", "page_number")


def parse_decimal_amount(val: Any) -> Decimal | None:
    """Parse a currency amount string/number into a pure Decimal or None."""
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float, Decimal)):
        try:
            return Decimal(str(val))
        except InvalidOperation:
            return None
    cleaned = re.sub(r"[^0-9.\-]", "", str(val).strip().replace(",", ""))
    try:
        return Decimal(cleaned) if cleaned and cleaned not in {"-", ".", "-."} else None
    except InvalidOperation:
        return None


def merge_policy_summary_and_locations(target: dict[str, Any], incoming: dict[str, Any]) -> None:
    """Merge policy_summary, locations_and_risks, dynamic_sections, audit notes, and page_index."""
    summary = target.setdefault("policy_summary", {k: None for k in SUMMARY_KEYS})
    source_pages: set[int] = target.setdefault("_source_pages", set())
    ps = incoming.get("policy_summary") if isinstance(incoming.get("policy_summary"), dict) else {}
    for key in SUMMARY_KEYS:
        val = ps.get(key)
        if val not in (None, "", "null") and (summary.get(key) in (None, "", "null") or (key in ("total_payable", "invoice_no", "gross_premium") and ps.get("invoice_no"))):
            summary[key] = val
    source_pages.update(p for p in (ps.get("source_pages") or []) if isinstance(p, int))

    seen_locs: set[tuple[str, str]] = target.setdefault("_seen_locs", set())
    for loc in incoming.get("locations_and_risks") or incoming.get("locations_of_risk") or []:
        if isinstance(loc, dict) and loc.get("address_or_site"):
            key = (str(loc.get("location_no") or "").strip(), str(loc["address_or_site"]).strip().lower())
            if key not in seen_locs:
                seen_locs.add(key)
                target.setdefault("locations_and_risks", []).append(loc)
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
            target.setdefault("not_found_or_missing", []).append({"field_or_item": str(nf["field_or_item"]).strip(), "reason": str(nf.get("reason") or "Not stated in document").strip()})
    for unc in incoming.get("uncertain_or_low_clarity") or []:
        if isinstance(unc, dict) and unc.get("item") and (str(unc["item"]).strip().lower(), unc.get("page_number")) not in seen_unc:
            seen_unc.add((str(unc["item"]).strip().lower(), unc.get("page_number")))
            target.setdefault("uncertain_or_low_clarity", []).append(unc)
    for hl in incoming.get("key_highlights") or []:
        txt = str(hl or "").strip()
        if txt and txt.lower() not in seen_hl:
            seen_hl.add(txt.lower())
            target.setdefault("key_highlights", []).append(txt)
    target.setdefault("page_index", []).extend(pi for pi in (incoming.get("page_index") or []) if isinstance(pi, dict) and pi.get("page_number") is not None)


def merge_coverages_and_premiums(target: dict[str, Any], incoming: dict[str, Any]) -> None:
    """Merge premium_breakdown, coverage_items, and excesses_and_deductibles across batches."""
    premium = target.setdefault("premium_breakdown", {k: None for k in PREMIUM_KEYS})
    pb = incoming.get("premium_breakdown") if isinstance(incoming.get("premium_breakdown"), dict) else {}
    for key in PREMIUM_KEYS:
        if premium.get(key) in (None, "", "null") and pb.get(key) not in (None, "", "null"):
            premium[key] = pb[key]
    seen_cov, seen_exc = target.setdefault("_seen_cov", set()), target.setdefault("_seen_exc", set())
    for item in incoming.get("coverage_items") or []:
        if isinstance(item, dict) and item.get("title"):
            ck = (str(item["title"]).strip().lower(), str(item.get("sum_insured") or "").strip(), item.get("page_number"))
            if ck not in seen_cov:
                seen_cov.add(ck)
                target.setdefault("coverage_items", []).append(item)
    for exc in incoming.get("excesses_and_deductibles") or []:
        if isinstance(exc, dict) and exc.get("title"):
            ek = (str(exc["title"]).strip().lower(), str(exc.get("amount_or_formula") or "").strip().lower())
            if ek not in seen_exc:
                seen_exc.add(ek)
                target.setdefault("excesses_and_deductibles", []).append(exc)


def _add_peril_row(target: dict[str, Any], *, code: str | None, raw_code: str | None, title: str, info: dict[str, Any], note: Any, page: Any) -> None:
    seen_perils: set[tuple[str, str]] = target.setdefault("_seen_perils", set())
    pk = (code or "", title.lower())
    if pk in seen_perils:
        return
    seen_perils.add(pk)
    target.setdefault("perils_covered", []).append({
        "code": code or None, "raw_code": raw_code, "canonical_code": info["canonical_code"] or code or None,
        "charge_type": info["charge_type"], "rule_matched": info["rule_matched"],
        "title": title, "excess_note": note, "page_number": page,
    })


def merge_clauses_and_perils(
    target: dict[str, Any],
    incoming: dict[str, Any],
    clause_rules: list[dict[str, Any]],
) -> None:
    """Classify and merge perils_covered and clauses_and_warranties against DB rules."""
    seen_clauses: set[tuple[str, str, str]] = target.setdefault("_seen_clauses", set())
    for peril in incoming.get("perils_covered") or []:
        if isinstance(peril, dict) and peril.get("title"):
            raw_code = str(peril.get("code") or "").strip().upper() or None
            p_code, p_title = normalize_clause_code(raw_code), str(peril["title"]).strip()
            info = classify_clause_charge_type(p_code, p_title, category="peril", rules=clause_rules)
            _add_peril_row(target, code=p_code, raw_code=raw_code, title=p_title, info=info, note=peril.get("excess_note"), page=peril.get("page_number"))

    for cl in incoming.get("clauses_and_warranties") or []:
        if not isinstance(cl, dict) or not cl.get("title"):
            continue
        raw_code = str(cl.get("code") or "").strip().upper() or None
        c_code, c_title = normalize_clause_code(raw_code) or None, str(cl["title"]).strip()
        norm_cat = normalize_clause_category(cl.get("category"), title=c_title)
        info = classify_clause_charge_type(c_code, c_title, category=norm_cat, rules=clause_rules)
        if norm_cat == "peril" or info["charge_type"] == "chargeable":
            _add_peril_row(target, code=c_code, raw_code=raw_code, title=c_title, info=info, note=cl.get("sub_limit_or_note") or None, page=cl.get("page_number"))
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
    summary["total_payable"] = summary.get("total_payable") or premium.get("total_payable")
    if not summary.get("location_no") and locations and locations[0].get("location_no"):
        summary["location_no"] = locations[0]["location_no"]

    seen_nf = target.pop("_seen_nf", set())
    if not summary.get("insured_brn") and "insured brn" not in seen_nf and "brn" not in seen_nf:
        target["not_found_or_missing"].append({"field_or_item": "Insured Registration / BRN", "reason": "Not printed on document schedule"})
    if not target["excesses_and_deductibles"] and not any("excess" in k or "deductible" in k for k in seen_nf):
        target["not_found_or_missing"].append({"field_or_item": "Excess / Deductible Schedule", "reason": "No standalone excess table printed on extracted pages"})

    gross, total = parse_decimal_amount(premium.get("gross_premium")), parse_decimal_amount(premium.get("total_payable"))
    math_verified = False
    if gross is not None and total is not None:
        parts = [parse_decimal_amount(premium.get(k)) or Decimal("0.00") for k in ("service_tax_amount", "stamp_duty", "adjustment_amount")]
        expected = (gross + sum(parts, Decimal("0.00"))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        actual = total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        math_verified = abs(expected - actual) <= Decimal("0.05")
        premium["math_check_note"] = f"Verified ({expected:,.2f} vs {actual:,.2f})" if math_verified else f"Difference detected: Gross + Tax + Stamp + Adj = {expected:,.2f} vs Total {actual:,.2f}"
        if not math_verified:
            target["uncertain_or_low_clarity"].append({"item": "Premium & Tax Total Reconciliation", "note": premium["math_check_note"], "page_number": premium.get("page_number")})
    else:
        premium["math_check_note"] = "Partial premium breakdown (manual check recommended)"

    dyn_map = target.pop("_dynamic_map", {})
    for key in [k for k in target if k.startswith("_")]:
        target.pop(key, None)
    target["dynamic_sections"] = [{"section_title": t, "rows": rows} for t, rows in dyn_map.items() if rows]
    target["page_index"].sort(key=lambda x: int(x.get("page_number") or 0))
    target["_math_verified"] = math_verified
    confirmed = [n for n, ok in (
        ("summary", any(summary.get(k) for k in ("policy_or_quote_no", "insured_name", "insurer", "period_from", "period_to"))),
        ("risk", any(summary.get(k) for k in ("location_no", "risk_location", "occupied_as", "piam_code", "scope_of_cover"))),
        ("premium", any(premium.get(k) for k in ("gross_premium", "total_payable", "service_tax_amount"))),
        ("coverage", bool(target["coverage_items"])), ("perils", bool(target["perils_covered"])),
        ("excesses", bool(target["excesses_and_deductibles"])), ("clauses", bool(target["clauses_and_warranties"])),
    ) if ok]
    return target, confirmed


def merge_extraction_batches(batch_outputs: list[dict[str, Any]], *, page_count: int = 0, triage_meta: dict[str, Any] | None = None, clause_rules: list[dict[str, Any]] | None = None) -> tuple[dict[str, Any], list[str]]:
    """Merge multi-batch Vision outputs into one normalized payload + confirmed section list."""
    rules = clause_rules if clause_rules is not None else DEFAULT_CHARGEABLE_RULES
    target: dict[str, Any] = {"policy_summary": {k: None for k in SUMMARY_KEYS}, "locations_and_risks": [], "dynamic_sections": [], "coverage_items": [], "perils_covered": [], "premium_breakdown": {k: None for k in PREMIUM_KEYS}, "excesses_and_deductibles": [], "clauses_and_warranties": [], "not_found_or_missing": [], "uncertain_or_low_clarity": [], "key_highlights": [], "page_index": []}
    for batch in batch_outputs:
        if isinstance(batch, dict):
            merge_policy_summary_and_locations(target, batch)
            merge_coverages_and_premiums(target, batch)
            merge_clauses_and_perils(target, batch, rules)
    return _finalize_merged_payload(target)
