"""Deterministic pure-Decimal financial & Malaysian insurance tax auditor (zero regex)."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any

_TOL = Decimal("0.05")
_SI_TOL = Decimal("1.00")
_TWO_DP = Decimal("0.01")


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


def _q2(val: Decimal) -> Decimal:
    return val.quantize(_TWO_DP, rounding=ROUND_HALF_UP)


def _fmt(val: Decimal | None) -> str:
    return f"{_q2(val):,.2f}" if val is not None else "N/A"


def _check_service_tax(
    gross: Decimal | None,
    tax: Decimal | None,
    tax_pct: Decimal | None,
    checks: list[dict[str, Any]],
    issues: list[str],
) -> None:
    if gross is None or tax is None:
        return
    pct = tax_pct if tax_pct is not None else (Decimal("8") if tax > Decimal("0") else None)
    if pct is None or pct == Decimal("0"):
        return
    expected_tax = _q2(gross * pct / Decimal("100"))
    ok = abs(expected_tax - tax) <= _TOL
    checks.append({"name": "service_tax", "ok": ok, "expected": str(expected_tax), "actual": str(_q2(tax))})
    if not ok:
        issues.append(
            f"Service Tax mismatch: {_fmt(gross)} * {pct}% = {_fmt(expected_tax)} (Stamp Duty is excluded from Service Tax), extracted {_fmt(tax)}."
        )


def _check_total_payable(
    gross: Decimal | None,
    tax: Decimal | None,
    stamp: Decimal | None,
    adj: Decimal | None,
    total: Decimal | None,
    checks: list[dict[str, Any]],
    issues: list[str],
) -> None:
    if gross is None or total is None:
        return
    expected = _q2(gross + (tax or Decimal("0")) + (stamp or Decimal("0")) + (adj or Decimal("0")))
    ok = abs(expected - total) <= _TOL
    checks.append({"name": "total_payable", "ok": ok, "expected": str(expected), "actual": str(_q2(total))})
    if not ok:
        issues.append(
            f"Total Payable mismatch: Gross {_fmt(gross)} + Tax {_fmt(tax or Decimal('0'))} + Stamp {_fmt(stamp or Decimal('0'))} + Adj {_fmt(adj or Decimal('0'))} = {_fmt(expected)}, extracted {_fmt(total)}."
        )


def _check_gross_and_basic(
    basic: Decimal | None,
    ext: Decimal | None,
    disc: Decimal | None,
    gross: Decimal | None,
    items: list[dict[str, Any]],
    checks: list[dict[str, Any]],
    anomalies: list[str],
) -> None:
    if basic is not None and gross is not None:
        ext_val = ext or Decimal("0")
        if disc is not None:
            ok = abs((basic + ext_val - abs(disc)) - gross) <= _TOL or abs((basic + ext_val + abs(disc)) - gross) <= _TOL
            checks.append({"name": "gross_premium", "ok": ok, "expected": str(_q2(gross)), "actual": str(_q2(basic + ext_val))})
            if not ok:
                anomalies.append(f"gross_vs_components_mismatch: Basic {_fmt(basic)} + Ext {_fmt(ext_val)} vs Disc {_fmt(disc)} != Gross {_fmt(gross)}")
        elif gross < (basic + ext_val) - _TOL:
            diff = _q2((basic + ext_val) - gross)
            checks.append({"name": "gross_premium", "ok": False, "expected": str(_q2(gross)), "actual": str(_q2(basic + ext_val))})
            anomalies.append(f"missing_discount_or_rebate: Basic+Ext {_fmt(basic + ext_val)} exceeds Gross {_fmt(gross)} by {_fmt(diff)}")
        elif gross > (basic + ext_val) + _TOL:
            diff = _q2(gross - (basic + ext_val))
            checks.append({"name": "gross_premium", "ok": False, "expected": str(_q2(gross)), "actual": str(_q2(basic + ext_val))})
            anomalies.append(f"missing_extensions_or_loading: Gross {_fmt(gross)} exceeds Basic+Ext {_fmt(basic + ext_val)} by {_fmt(diff)}")

        if abs(basic - gross) <= _TOL and ext is None and disc is None:
            item_prems = [p for p in (parse_decimal_amount((it or {}).get("premium")) for it in items) if p is not None and p > Decimal("0")]
            if item_prems:
                prem_sum = _q2(sum(item_prems, Decimal("0")))
                if prem_sum < basic - _TOL:
                    anomalies.append(f"basic_equals_gross_anomaly: Item premiums sum {_fmt(prem_sum)} < Basic/Gross {_fmt(basic)}")


def _check_sum_insured(
    tsi: Decimal | None,
    items: list[dict[str, Any]],
    checks: list[dict[str, Any]],
    anomalies: list[str],
) -> None:
    if tsi is None:
        return
    item_sis = [si for si in (parse_decimal_amount((it or {}).get("sum_insured")) for it in items) if si is not None and si > Decimal("0")]
    if not item_sis:
        return
    si_sum = _q2(sum(item_sis, Decimal("0")))
    ok = abs(si_sum - tsi) <= _SI_TOL
    checks.append({"name": "sum_insured", "ok": ok, "expected": str(_q2(tsi)), "actual": str(si_sum)})
    if not ok:
        anomalies.append(f"sum_insured_mismatch: Property items sum {_fmt(si_sum)} != Total Sum Insured {_fmt(tsi)}")


def run_decimal_math_audit(payload: dict[str, Any]) -> dict[str, Any]:
    """Audit extracted Non-Motor financial figures strictly in Python Decimal."""
    ps = payload.get("policy_summary") if isinstance(payload.get("policy_summary"), dict) else {}
    pb = payload.get("premium_breakdown") if isinstance(payload.get("premium_breakdown"), dict) else {}
    items = [it for it in (payload.get("coverage_items") or []) if isinstance(it, dict)]

    basic = parse_decimal_amount(pb.get("basic_premium"))
    ext = parse_decimal_amount(pb.get("extensions_total"))
    disc = parse_decimal_amount(pb.get("discount_or_loading"))
    gross = parse_decimal_amount(pb.get("gross_premium"))
    tax_pct = parse_decimal_amount(pb.get("service_tax_pct"))
    tax = parse_decimal_amount(pb.get("service_tax_amount"))
    stamp = parse_decimal_amount(pb.get("stamp_duty"))
    adj = parse_decimal_amount(pb.get("adjustment_amount"))
    total = parse_decimal_amount(pb.get("total_payable") or ps.get("total_payable"))
    tsi = parse_decimal_amount(ps.get("total_sum_insured"))

    checks: list[dict[str, Any]] = []
    issues: list[str] = []
    anomalies: list[str] = []

    _check_service_tax(gross, tax, tax_pct, checks, issues)
    _check_total_payable(gross, tax, stamp, adj, total, checks, issues)
    _check_gross_and_basic(basic, ext, disc, gross, items, checks, anomalies)
    _check_sum_insured(tsi, items, checks, anomalies)

    verified = bool(total is not None and not issues and not anomalies)
    if total is None:
        summary_note = "No standalone total payable printed in extracted schedule."
    elif verified and gross is not None:
        pct_txt = f" ({tax_pct}%)" if tax_pct is not None else ""
        adj_txt = f" + Adj {_fmt(adj)}" if adj else ""
        summary_note = (
            f"Decimal math verified: Gross {_fmt(gross)} + Tax {_fmt(tax or Decimal('0'))}{pct_txt}"
            f" + Stamp {_fmt(stamp or Decimal('0'))}{adj_txt} = {_fmt(total)}"
        )
    elif verified:
        summary_note = f"Total payable {_fmt(total)} recorded (partial component breakdown)."
    else:
        summary_note = " | ".join([*issues, *anomalies])[:320]

    return {
        "verified": verified,
        "checks": checks,
        "issues": issues,
        "anomalies": anomalies,
        "summary_note": summary_note,
    }
