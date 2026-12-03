"""WhatsApp Teaser Formatter for Underwriter Marketing Comparison."""

from __future__ import annotations

from decimal import ROUND_HALF_UP
from typing import Any, Callable
from sqlalchemy.orm import Session

from app.domain.motor.money import ZERO, q2, to_decimal


def _round_ringgit_half_up(value: Any) -> Any:
    return to_decimal(value, ZERO).to_integral_value(rounding=ROUND_HALF_UP)


def format_whatsapp_teaser_from_data(data: dict[str, Any]) -> str:
    """Format a clean, executive WhatsApp teaser message from raw comparison data dict."""
    tenure = data["tenure"]
    entries = data["entries"]

    plate = tenure["vehicle_no"]
    customer = tenure["customer_name"]
    model = tenure["vehicle_model"]
    period = tenure["coverage_period_formatted"]
    ncd = tenure.get("ncd_percentage")
    ncd_str = f"{ncd:.0f}%" if ncd is not None else "Not Detected"

    raw_cc = str(tenure.get("engine_cc") or "").strip()
    cc_suffix = f" ({raw_cc})" if raw_cc else ""
    lines = [
        f"🚗 *Insurance Renewal Comparison for {plate}*",
        f"👤 Customer: {customer}",
        f"🚘 Vehicle: {model}{cc_suffix}",
        f"📅 Period: {period} | NCD: {ncd_str}",
        f"🛣️ Roadtax and Runner fee : RM {q2(tenure['fixed_costs_total']):.2f}",
        "",
        "📋 *UNDERWRITER COMPARISON:*",
        "━━━━━━━━━━━━━━━━━━━━━━",
    ]

    for idx, e in enumerate(entries, 1):
        rec_tag = " ★ (RECOMMENDED)" if e.get("is_recommended") else ""
        val_tag = "Agreed Value" if e.get("valuation_type") == "agreed_value" or e.get("agreed_value") else "Not Applicable" if e.get("valuation_type") == "not_applicable" else "Market Value"
        betterment_tag = e.get("betterment_display") or ("Yes (0%)" if e.get("waiver_betterment") else "No")
        motor_p = to_decimal(
            e.get("rounded_motor_premium")
            if e.get("rounded_motor_premium") is not None
            else _round_ringgit_half_up(e.get("motor_premium", ZERO)),
            ZERO,
        )
        net_motor_p = to_decimal(
            e.get("rounded_net_motor_premium") if e.get("rounded_net_motor_premium") is not None else motor_p,
            ZERO,
        )
        tot_p = to_decimal(
            e.get("rounded_total_payable")
            if e.get("rounded_total_payable") is not None
            else _round_ringgit_half_up(e.get("total_payable", ZERO)),
            ZERO,
        )
        disc_pct = to_decimal(e.get("motor_discount_pct"), ZERO)
        disc = to_decimal(e.get("effective_discount"), ZERO)
        net_p = to_decimal(
            e.get("rounded_net_total_payable")
            if e.get("rounded_net_total_payable") is not None
            else max(ZERO, tot_p - _round_ringgit_half_up(disc)),
            ZERO,
        )

        if disc > ZERO:
            pct_str = f"{disc_pct.normalize():f}" if disc_pct != ZERO else "0"
            pct_lbl = f" ({pct_str}%)" if disc_pct > ZERO else ""
            motor_line = (
                f"   • Motor Insurance: RM {motor_p:,.2f} → *RM {net_motor_p:,.2f}* (-{pct_str}%)"
                if disc_pct > ZERO and net_motor_p < motor_p
                else f"   • Motor Insurance: RM {motor_p:,.2f}"
            )
            payable_lines = [
                f"   • Total Payable: RM {tot_p:,.2f}",
                f"   • Motor Discount{pct_lbl}: - RM {disc:,.2f}",
                f"   • *NET TOTAL PAYABLE: RM {net_p:,.2f}*",
            ]
        else:
            motor_line = f"   • Motor Insurance: RM {motor_p:,.2f}"
            payable_lines = [
                f"   • *TOTAL PAYABLE: RM {tot_p:,.2f}*",
            ]

        lines.extend([
            f"*{idx}. {e['company_name']}{rec_tag}*",
            f"   • Sum Insured: RM {q2(e['sum_insured']):,.2f} ({val_tag})",
            motor_line,
            *payable_lines,
            f"   • Towing: {e['towing_limit']}",
            f"   • Betterment Waiver: {betterment_tag} | Excess: RM {q2(e['excess']):.2f}",
            "",
        ])

    lines.append("━━━━━━━━━━━━━━━━━━━━━━")

    rec_winners = [e for e in entries if e.get("is_recommended")]
    if len(rec_winners) == 1:
        w = rec_winners[0]
        w_disc = to_decimal(w.get("effective_discount"), ZERO)
        if w_disc > ZERO:
            win_net = to_decimal(
                w.get("rounded_net_total_payable")
                if w.get("rounded_net_total_payable") is not None
                else max(ZERO, to_decimal(w.get("total_payable"), ZERO) - w_disc),
                ZERO,
            )
            lines.append(
                f"🏆 *Recommended Choice:* {w['company_name']} (Net: RM {win_net:,.2f})\n"
            )
        else:
            win_tot = to_decimal(
                w.get("rounded_total_payable")
                if w.get("rounded_total_payable") is not None
                else _round_ringgit_half_up(w.get("total_payable", ZERO)),
                ZERO,
            )
            lines.append(
                f"🏆 *Recommended Choice:* {w['company_name']} (Total: RM {win_tot:,.2f})\n"
            )
    elif len(rec_winners) > 1:
        winner_items = []
        for w in rec_winners:
            w_disc = to_decimal(w.get("effective_discount"), ZERO)
            if w_disc > ZERO:
                w_val = to_decimal(
                    w.get("rounded_net_total_payable")
                    if w.get("rounded_net_total_payable") is not None
                    else max(ZERO, to_decimal(w.get("total_payable"), ZERO) - w_disc),
                    ZERO,
                )
                winner_items.append(f"{w['company_name']} (Net RM {w_val:,.2f})")
            else:
                w_val = to_decimal(
                    w.get("rounded_total_payable")
                    if w.get("rounded_total_payable") is not None
                    else _round_ringgit_half_up(w.get("total_payable", ZERO)),
                    ZERO,
                )
                winner_items.append(f"{w['company_name']} (RM {w_val:,.2f})")
        lines.append(f"🏆 *Shortlisted Options ({len(rec_winners)}):* {', '.join(winner_items)}\n")

    lines.append(
        "💡 *Please let us know your preferred insurer so we can issue your official Risk-Locker quotation!*"
    )

    return "\n".join(lines)


def format_whatsapp_teaser(
    db: Session,
    tenure_id: str,
    get_comparison_fn: Callable[[Session, str], dict[str, Any]],
) -> str:
    """Format a clean, executive WhatsApp teaser message comparing all underwriters for client messaging."""
    data = get_comparison_fn(db, tenure_id)
    return format_whatsapp_teaser_from_data(data)
