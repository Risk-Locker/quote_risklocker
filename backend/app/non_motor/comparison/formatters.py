"""Pure date, period continuity, field-spec, semantic normalization, and quote-sheet formatters."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from app.non_motor.comparison.semantic_matcher import are_texts_trivially_equivalent
from app.non_motor.extraction.batch_merger import parse_decimal_amount

_DATE_FORMATS: tuple[str, ...] = (
    "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%Y-%m-%d", "%Y/%m/%d",
    "%d %b %Y", "%d %B %Y", "%d-%b-%Y", "%d-%b-%y", "%m/%d/%Y",
)


def parse_policy_date(raw: str | None) -> date | None:
    """Parse Malaysian and ISO policy dates flexibly without regex or ledger imports."""
    txt = str(raw or "").strip().split("T")[0].strip()
    if not txt:
        return None
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(txt, fmt).date()
        except ValueError:
            continue
    return None


def duration_label(start: date | None, end: date | None) -> str | None:
    """Return human duration label (e.g. '1 year', '11 days', '3 months') for any policy span."""
    if not start or not end or end < start:
        return None
    days = (end - start).days + 1
    if 360 <= days <= 367:
        return "1 year"
    if days % 7 == 0 and days <= 56:
        weeks = days // 7
        return f"{weeks} week{'s' if weeks != 1 else ''}"
    if 28 <= days <= 32:
        return "1 month"
    if 88 <= days <= 93:
        return "3 months"
    if 178 <= days <= 185:
        return "6 months"
    return f"{days} days"


def format_policy_period(ps: dict[str, Any]) -> str | None:
    """Format 'period_from -> period_to (duration)' for a policy summary dict."""
    p_from, p_to = ps.get("period_from"), ps.get("period_to")
    if not p_from and not p_to:
        return None
    dur = duration_label(parse_policy_date(p_from), parse_policy_date(p_to))
    base = f"{p_from or '?'} → {p_to or '?'}"
    return f"{base} ({dur})" if dur else base


def evaluate_period_continuity_by_slot(slot_payloads: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Evaluate Existing -> target date continuity independently for each renewal slot."""
    ex_ps = (slot_payloads.get("existing_policy") or {}).get("policy_summary") or {}
    ex_to = parse_policy_date(ex_ps.get("period_to"))
    result: dict[str, dict[str, Any]] = {}
    for target in ("renewal_quotation", "renewal_policy"):
        if not ex_to or target not in slot_payloads:
            result[target] = {"text": None, "is_mismatch": False}
            continue
        rn_ps = (slot_payloads[target] or {}).get("policy_summary") or {}
        rn_from = parse_policy_date(rn_ps.get("period_from"))
        if not rn_from:
            result[target] = {"text": None, "is_mismatch": False}
            continue
        gap = (rn_from - ex_to).days
        if gap == 1:
            result[target] = {"text": "Continuous (+1d)", "is_mismatch": False}
        elif gap > 1:
            result[target] = {"text": f"Gap of {gap - 1}d!", "is_mismatch": True}
        else:
            result[target] = {"text": f"Overlaps by {abs(gap - 1)}d!", "is_mismatch": True}
    return result


def evaluate_quote_policy_period(slot_payloads: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Verify exact start/end date parity between Renewal Quotation and Renewal Policy."""
    qp = (slot_payloads.get("renewal_quotation") or {}).get("policy_summary") or {}
    pp = (slot_payloads.get("renewal_policy") or {}).get("policy_summary") or {}
    qf, qt = parse_policy_date(qp.get("period_from")), parse_policy_date(qp.get("period_to"))
    pf, pt = parse_policy_date(pp.get("period_from")), parse_policy_date(pp.get("period_to"))
    if qf and qt and pf and pt:
        bad = qf != pf or qt != pt
        return {"text": "Dates Differ vs Quote!" if bad else "Aligned", "is_mismatch": bad}
    return {"text": None, "is_mismatch": False}


def evaluate_period_continuity(
    slot_payloads: dict[str, dict[str, Any]],
    target_slot: str | None = None,
) -> tuple[str | None, bool]:
    """Legacy wrapper returning (delta_text, is_mismatch) for renewal continuity."""
    by_slot = evaluate_period_continuity_by_slot(slot_payloads)
    if target_slot:
        entry = by_slot.get(target_slot) or {"text": None, "is_mismatch": False}
        return entry["text"], bool(entry["is_mismatch"])
    for target in ("renewal_policy", "renewal_quotation"):
        if target in slot_payloads:
            entry = by_slot[target]
            return entry["text"], bool(entry["is_mismatch"])
    return None, False


def _clean_tokens_for_compare(val: Any) -> str:
    spaced = "".join(ch.lower() if ch.isalnum() else " " for ch in str(val or ""))
    return " ".join(spaced.split())


def _is_pure_money_string(raw: str) -> bool:
    stripped = raw.replace("RM", "").replace("MYR", "").replace("rm", "").replace("myr", "")
    return not any(ch.isalpha() for ch in stripped)


def classify_money_rounding_diff(
    left: Any,
    right: Any,
    *,
    max_rounding: Decimal = Decimal("0.05"),
) -> tuple[bool, Decimal | None]:
    """Return (is_minor_rounding, signed_diff) for pure RM amounts differing by 0.01..0.05."""
    s_left, s_right = str(left or "").strip(), str(right or "").strip()
    if not s_left or not s_right:
        return False, None
    if not _is_pure_money_string(s_left) or not _is_pure_money_string(s_right):
        return False, None
    dec_l, dec_r = parse_decimal_amount(s_left), parse_decimal_amount(s_right)
    if dec_l is None or dec_r is None:
        return False, None
    diff = (dec_r - dec_l).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    is_rounding = Decimal("0.00") < abs(diff) <= max_rounding
    return is_rounding, diff


def values_semantically_equal(left: Any, right: Any) -> bool:
    """Zero-regex comparison tolerant of spacing, punctuation, and RM currency formatting."""
    if left is None and right is None:
        return True
    s_left, s_right = str(left or "").strip(), str(right or "").strip()
    if not s_left or not s_right:
        return not s_left and not s_right
    dec_l, dec_r = parse_decimal_amount(s_left), parse_decimal_amount(s_right)
    if dec_l is not None and dec_r is not None:
        if _is_pure_money_string(s_left) and _is_pure_money_string(s_right):
            return dec_l.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) == dec_r.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if "→" not in s_left and "→" not in s_right:
        dt_l, dt_r = parse_policy_date(s_left), parse_policy_date(s_right)
        if dt_l is not None and dt_r is not None:
            return dt_l == dt_r
    if _clean_tokens_for_compare(s_left) == _clean_tokens_for_compare(s_right):
        return True
    return are_texts_trivially_equivalent(s_left, s_right)


def slot_location_no(payload: dict[str, Any]) -> str | None:
    """Extract Location No. from policy_summary or fallback locations list."""
    ps = payload.get("policy_summary") or {}
    loc_no = str(ps.get("location_no") or "").strip()
    if loc_no:
        return loc_no
    for loc in payload.get("locations_and_risks") or payload.get("locations_of_risk") or []:
        if isinstance(loc, dict) and str(loc.get("location_no") or "").strip():
            return str(loc["location_no"]).strip()
    return None


def _piam_display(ps: dict[str, Any]) -> str | None:
    code, tariff = ps.get("piam_code"), ps.get("tariff_group")
    if code and tariff:
        return f"{code} ({tariff})"
    return code or tariff


EXPECTED_TO_DIFFER_LABELS = frozenset({"Policy / Quote No."})

FIELD_KEY_BY_LABEL: dict[str, str] = {
    "Insurer": "insurer",
    "Policy / Quote No.": "policy_or_quote_no",
    "Policy Period": "policy_period",
    "Insured Name": "insured_name",
    "Interested Parties / Chargee": "interested_parties",
    "Product / Class": "policy_class",
    "Scope of Cover": "scope_of_cover",
    "Location No.": "location_no",
    "Situation of Risk": "situation_of_risk",
    "Construction": "construction_class",
    "Occupied As": "occupied_as",
    "PIAM / Trade Code": "piam_code",
    "Total Sum Insured": "sum_insured_totals",
    "Gross Premium": "gross_premium",
    "Service Tax": "service_tax_amount",
    "Stamp Duty": "stamp_duty",
    "Total Payable": "total_due",
}

FIELD_DIFF_SPECS: tuple[tuple[str, str, Any], ...] = (
    ("overview", "Insurer", lambda p: (p.get("policy_summary") or {}).get("insurer")),
    ("overview", "Policy / Quote No.", lambda p: (p.get("policy_summary") or {}).get("policy_or_quote_no")),
    ("overview", "Policy Period", lambda p: format_policy_period(p.get("policy_summary") or {})),
    ("overview", "Insured Name", lambda p: (p.get("policy_summary") or {}).get("insured_name")),
    ("overview", "Interested Parties / Chargee", lambda p: (p.get("policy_summary") or {}).get("interested_parties")),
    ("overview", "Product / Class", lambda p: (p.get("policy_summary") or {}).get("policy_class")),
    ("overview", "Scope of Cover", lambda p: (p.get("policy_summary") or {}).get("scope_of_cover")),
    ("risk", "Location No.", slot_location_no),
    ("risk", "Situation of Risk", lambda p: (p.get("policy_summary") or {}).get("risk_location")),
    ("risk", "Construction", lambda p: (p.get("policy_summary") or {}).get("construction_class")),
    ("risk", "Occupied As", lambda p: (p.get("policy_summary") or {}).get("occupied_as")),
    ("risk", "PIAM / Trade Code", lambda p: _piam_display(p.get("policy_summary") or {})),
    ("risk", "Total Sum Insured", lambda p: (p.get("policy_summary") or {}).get("total_sum_insured")),
    ("pricing", "Gross Premium", lambda p: (p.get("premium_breakdown") or {}).get("gross_premium")),
    ("pricing", "Service Tax", lambda p: (p.get("premium_breakdown") or {}).get("service_tax_amount")),
    ("pricing", "Stamp Duty", lambda p: (p.get("premium_breakdown") or {}).get("stamp_duty")),
    ("pricing", "Total Payable", lambda p: (p.get("premium_breakdown") or {}).get("total_payable") or (p.get("policy_summary") or {}).get("total_payable")),
)


def build_quote_input_sheet(
    slot_payloads: dict[str, dict[str, Any]],
    peril_diffs: list[dict[str, Any]],
) -> str:
    """Build copyable quotation input sheet anchored to Existing Policy."""
    ex = slot_payloads.get("existing_policy")
    if not ex:
        return ""
    ps, pb = ex.get("policy_summary") or {}, ex.get("premium_breakdown") or {}
    lines = [
        "=== NON-MOTOR QUOTATION INPUT SHEET (FROM EXISTING POLICY) ===",
        f"Existing Policy No. : {ps.get('policy_or_quote_no') or '-'}",
        f"Insurer             : {ps.get('insurer') or '-'}",
        f"Insured             : {ps.get('insured_name') or '-'}",
        f"Interested Parties  : {ps.get('interested_parties') or '-'}",
        f"Class / Scope       : {ps.get('policy_class') or '-'} | {ps.get('scope_of_cover') or '-'}",
        f"Expiring Period     : {ps.get('period_from') or '?'} to {ps.get('period_to') or '?'}",
        f"Location No.        : {slot_location_no(ex) or '-'}",
        f"Situation of Risk   : {ps.get('risk_location') or '-'}",
        f"Construction        : {ps.get('construction_class') or '-'}",
        f"Occupied As         : {ps.get('occupied_as') or '-'}",
        f"PIAM / Trade Code   : {_piam_display(ps) or '-'}",
        f"Total Sum Insured   : {ps.get('total_sum_insured') or '-'}",
        f"Prev Gross / Total  : {pb.get('gross_premium') or '-'} / {pb.get('total_payable') or ps.get('total_payable') or '-'}",
        "",
        "Property Items:",
    ]
    for item in ex.get("coverage_items") or []:
        lines.append(f"  - {item.get('item_no') or '-'} {item.get('title')}: {item.get('sum_insured') or '-'}")
    lines.extend(["", "Chargeable Perils to Carry Forward:"])
    for peril in peril_diffs:
        if peril.get("charge_type") == "chargeable" and (peril.get("values") or {}).get("existing_policy"):
            lines.append(f"  - {peril.get('canonical_code') or ''} {peril['title']}".strip())
    return "\n".join(lines)


__all__ = [
    "EXPECTED_TO_DIFFER_LABELS",
    "FIELD_DIFF_SPECS",
    "FIELD_KEY_BY_LABEL",
    "build_quote_input_sheet",
    "classify_money_rounding_diff",
    "evaluate_period_continuity",
    "evaluate_period_continuity_by_slot",
    "evaluate_quote_policy_period",
    "format_policy_period",
    "parse_decimal_amount",
    "parse_policy_date",
    "slot_location_no",
    "values_semantically_equal",
]
