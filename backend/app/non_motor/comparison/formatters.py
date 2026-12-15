"""Pure date, period continuity, field-spec, and quote-sheet formatters for Non-Motor comparison."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from app.non_motor.extraction.batch_merger import parse_decimal_amount

_DATE_FORMATS: tuple[str, ...] = (
    "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%Y-%m-%d", "%Y/%m/%d",
    "%d %b %Y", "%d %B %Y", "%d-%b-%Y", "%d-%b-%y", "%m/%d/%Y",
)


def parse_policy_date(raw: str | None) -> date | None:
    """Parse Malaysian and ISO policy dates flexibly without importing ledger services."""
    txt = str(raw or "").strip()
    if not txt:
        return None
    txt = txt.split("T")[0].strip()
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


def evaluate_period_continuity(slot_payloads: dict[str, dict[str, Any]]) -> tuple[str | None, bool]:
    """Return (delta_text, is_mismatch) checking Existing -> Renewal date continuity."""
    ex_ps = (slot_payloads.get("existing_policy") or {}).get("policy_summary") or {}
    ex_to = parse_policy_date(ex_ps.get("period_to"))
    if not ex_to:
        return None, False
    for target in ("renewal_policy", "renewal_quotation"):
        if target not in slot_payloads:
            continue
        rn_ps = (slot_payloads[target] or {}).get("policy_summary") or {}
        rn_from = parse_policy_date(rn_ps.get("period_from"))
        if not rn_from:
            return None, False
        gap = (rn_from - ex_to).days
        if gap == 1:
            return "Continuous (+1d)", False
        return (f"Gap of {gap - 1}d!" if gap > 1 else f"Overlaps by {abs(gap - 1)}d!"), True
    return None, False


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
    ("risk", "Construction Class", lambda p: (p.get("policy_summary") or {}).get("construction_class")),
    ("risk", "Occupied As", lambda p: (p.get("policy_summary") or {}).get("occupied_as")),
    ("risk", "PIAM / Trade Code", lambda p: _piam_display(p.get("policy_summary") or {})),
    ("risk", "Basic Rate", lambda p: (p.get("policy_summary") or {}).get("basic_rate")),
    ("risk", "Total Sum Insured", lambda p: (p.get("policy_summary") or {}).get("total_sum_insured")),
    ("pricing", "Gross Premium", lambda p: (p.get("premium_breakdown") or {}).get("gross_premium")),
    ("pricing", "Service Tax", lambda p: (p.get("premium_breakdown") or {}).get("service_tax_amount")),
    ("pricing", "Stamp Duty", lambda p: (p.get("premium_breakdown") or {}).get("stamp_duty")),
    ("pricing", "Adjustment Amount", lambda p: (p.get("premium_breakdown") or {}).get("adjustment_amount")),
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
    "FIELD_DIFF_SPECS",
    "build_quote_input_sheet",
    "evaluate_period_continuity",
    "format_policy_period",
    "parse_decimal_amount",
    "slot_location_no",
]
