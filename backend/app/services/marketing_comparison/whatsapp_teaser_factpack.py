"""Authoritative Decimal Fact-Pack builder, option normalization, and numeric verifier."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import hashlib
import json
import re
from typing import Any

from app.domain.motor.currency_rounding import (
    apply_bnm_cash_rounding,
    apply_whole_ringgit_rounding,
)
from app.domain.motor.discount_calculator import calculate_motor_discount
from app.domain.motor.money import ZERO, q2, to_decimal

_TWO_DP = Decimal("0.01")
_HUNDRED = Decimal("100.00")
_SST_RATE = Decimal("0.08")
_STAMP_DUTY = Decimal("10.00")
_RM_RE = re.compile(r"RM\s*([\d,]+(?:\.\d{1,2})?)", re.IGNORECASE)
_TOKEN_RE = re.compile(r"\{\{([a-z0-9_]+)\}\}")

VALID_FORMATS = ("executive_points", "short_ping", "conversational", "value_pitch")
VALID_TONES = ("friendly", "professional", "direct", "casual")
VALID_AUDIENCES = ("client", "corporate", "subagent")
VALID_LANGUAGES = ("en", "bm", "manglish", "zh", "en_bm")
VALID_EMOJI_LEVELS = ("none", "clean", "expressive")
VALID_ROADTAX_MODES = ("auto", "combined", "split", "hide")
VALID_DISCOUNT_MODES = ("show_savings", "net_only")
VALID_CTA_MODES = ("ask_preference", "ready_confirm", "pdf_attached", "none")
VALID_PRICING_PRECISIONS = ("exact", "5cent", "whole")

BUILTIN_TEASER_STYLES: list[dict[str, Any]] = [
    {
        "id": "executive_points",
        "name": "Point-by-Point",
        "description": "Structured WhatsApp bold summary with clear figures, benefits, and totals.",
        "default_options": {
            "format": "executive_points",
            "tone": "professional",
            "include_perils": False,
            "include_specs": True,
            "include_yoy": True,
            "include_recommendation": True,
        },
    },
    {
        "id": "short_ping",
        "name": "Short & Direct",
        "description": "Fast 4-7 line renewal ping focused on net payable and key essentials.",
        "default_options": {
            "format": "short_ping",
            "tone": "direct",
            "include_perils": False,
            "include_specs": False,
            "include_yoy": False,
            "include_recommendation": True,
        },
    },
    {
        "id": "conversational",
        "name": "Conversational",
        "description": "Warm, human-written message that feels personally typed rather than automated.",
        "default_options": {
            "format": "conversational",
            "tone": "friendly",
            "include_perils": True,
            "include_specs": False,
            "include_yoy": True,
            "include_recommendation": True,
        },
    },
    {
        "id": "value_pitch",
        "name": "Value Highlight",
        "description": "Highlights coverage edges (Agreed Value, Flood, Towing, Betterment, YoY savings).",
        "default_options": {
            "format": "value_pitch",
            "tone": "friendly",
            "include_perils": True,
            "include_specs": True,
            "include_yoy": True,
            "include_recommendation": True,
        },
    },
]

BUILTIN_STYLE_MAP: dict[str, dict[str, Any]] = {s["id"]: s for s in BUILTIN_TEASER_STYLES}

ALLOWED_TEMPLATE_TOKENS: list[dict[str, str]] = [
    {"token": "customer_name", "scope": "ledger", "label": "Customer Name"},
    {"token": "plate", "scope": "ledger", "label": "Plate No"},
    {"token": "vehicle_model", "scope": "ledger", "label": "Vehicle Model"},
    {"token": "engine_cc", "scope": "ledger", "label": "Engine CC / kW"},
    {"token": "vehicle_line", "scope": "ledger", "label": "Model + CC"},
    {"token": "period", "scope": "ledger", "label": "Coverage Period"},
    {"token": "ncd", "scope": "ledger", "label": "NCD %"},
    {"token": "roadtax_runner_total", "scope": "ledger", "label": "Roadtax + Runner"},
    {"token": "roadtax_amount", "scope": "ledger", "label": "Roadtax Only"},
    {"token": "runner_fee_amount", "scope": "ledger", "label": "Runner Fee Only"},
    {"token": "roadtax_line", "scope": "ledger", "label": "Roadtax Line (Auto-omits 0)"},
    {"token": "yoy_line", "scope": "ledger", "label": "YoY Comparison Line"},
    {"token": "quote_count", "scope": "ledger", "label": "Selected Quote Count"},
    {"token": "header_title", "scope": "ledger", "label": "Adaptive Single/Multi Header"},
    {"token": "entries_block", "scope": "ledger", "label": "Insurer Options Block"},
    {"token": "recommended_summary", "scope": "ledger", "label": "Recommended Footer"},
    {"token": "cta_line", "scope": "ledger", "label": "Closing CTA"},
    {"token": "index", "scope": "entry", "label": "Option #"},
    {"token": "entry_prefix", "scope": "entry", "label": "Adaptive Option # Prefix"},
    {"token": "company_name", "scope": "entry", "label": "Insurer Name"},
    {"token": "display_company_name", "scope": "entry", "label": "Insurer Name (Disambiguated)"},
    {"token": "rec_tag", "scope": "entry", "label": "Recommended Tag"},
    {"token": "sum_insured", "scope": "entry", "label": "Sum Insured"},
    {"token": "valuation_type", "scope": "entry", "label": "Agreed / Market Value"},
    {"token": "motor_premium", "scope": "entry", "label": "Motor Insurance"},
    {"token": "net_motor_premium", "scope": "entry", "label": "Net Motor Insurance"},
    {"token": "total_payable", "scope": "entry", "label": "Gross Total Payable"},
    {"token": "net_total_payable", "scope": "entry", "label": "Net Total Payable"},
    {"token": "final_payable", "scope": "entry", "label": "Effective Final Payable"},
    {"token": "discount_amount", "scope": "entry", "label": "Discount RM"},
    {"token": "discount_pct", "scope": "entry", "label": "Discount %"},
    {"token": "discount_line", "scope": "entry", "label": "Discount Line (Auto-omits 0)"},
    {"token": "towing_limit", "scope": "entry", "label": "Towing Limit"},
    {"token": "betterment", "scope": "entry", "label": "Betterment Waiver"},
    {"token": "excess", "scope": "entry", "label": "Excess"},
    {"token": "perils_summary", "scope": "entry", "label": "Key Add-ons / Perils"},
    {"token": "perils_line", "scope": "entry", "label": "Add-ons Line (Respects Toggle)"},
    {"token": "specs_line", "scope": "entry", "label": "Towing/Betterment/Excess Line"},
    {"token": "coverage_type", "scope": "entry", "label": "Coverage Type"},
    {"token": "roadtax_included_tag", "scope": "entry", "label": "Roadtax/Runner Included Tag"},
    {"token": "no_perils_motor_premium", "scope": "entry", "label": "Motor Insurance (No Perils)"},
    {"token": "no_perils_total_payable", "scope": "entry", "label": "Total Payable (No Perils)"},
    {"token": "no_perils_line", "scope": "entry", "label": "No-Perils Costing Line (Respects Toggle)"},
    {"token": "no_perils_section", "scope": "ledger", "label": "Basic-Only (No Perils) Section (Respects Toggle)"},
]
ALLOWED_TOKEN_SET: set[str] = {item["token"] for item in ALLOWED_TEMPLATE_TOKENS}


def normalize_pricing_precision(raw: Any) -> str:
    """Normalize rounding mode ('exact', '5cent', 'whole') across comparison & preview callers."""
    val = str(raw or "exact").strip().lower()
    if val in {"bnm5", "rounded_5cent"}:
        return "5cent"
    if val in {"whole_ringgit", "rounded_ringgit"}:
        return "whole"
    if val not in VALID_PRICING_PRECISIONS:
        return "exact"
    return val


def _apply_precision(value: Decimal, pricing_precision: str) -> Decimal:
    """Quantize monetary value according to the active pricing_precision mode."""
    if pricing_precision == "5cent":
        return apply_bnm_cash_rounding(value)
    if pricing_precision == "whole":
        return apply_whole_ringgit_rounding(value)
    return q2(value)


def _round_ringgit_half_up(value: Any) -> Decimal:
    return to_decimal(value, ZERO).to_integral_value(rounding=ROUND_HALF_UP)


def _fmt_rm(value: Any) -> str:
    return f"RM {q2(to_decimal(value, ZERO)):,.2f}"


def _norm_rm_token(raw_num: str) -> Decimal | None:
    try:
        return Decimal(raw_num.replace(",", "").strip()).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError):
        return None


def normalize_teaser_options(raw: dict[str, Any] | None = None) -> dict[str, Any]:
    """Normalize client/template teaser customization options with safe defaults."""
    opts = dict(raw or {})
    fmt = str(opts.get("format") or "executive_points").strip()
    if fmt not in VALID_FORMATS:
        fmt = "executive_points"

    tone = str(
        opts.get("tone")
        or ("direct" if fmt == "short_ping" else "friendly" if fmt in {"conversational", "value_pitch"} else "professional")
    ).strip()
    if tone not in VALID_TONES:
        tone = "professional"

    audience = str(opts.get("audience") or "client").strip()
    if audience not in VALID_AUDIENCES:
        audience = "client"

    language = str(opts.get("language") or "en").strip()
    if language not in VALID_LANGUAGES:
        language = "en"

    emoji_default = "none" if audience == "corporate" else "clean"
    emoji_level = str(opts.get("emoji_level") or emoji_default).strip()
    if emoji_level not in VALID_EMOJI_LEVELS:
        emoji_level = emoji_default

    roadtax_mode = str(opts.get("roadtax_mode") or "auto").strip()
    if roadtax_mode not in VALID_ROADTAX_MODES:
        roadtax_mode = "auto"

    discount_mode = str(opts.get("discount_mode") or "show_savings").strip()
    if discount_mode not in VALID_DISCOUNT_MODES:
        discount_mode = "show_savings"

    cta_mode = str(opts.get("cta_mode") or "ask_preference").strip()
    if cta_mode not in VALID_CTA_MODES:
        cta_mode = "ask_preference"

    def _bool(key: str, default: bool) -> bool:
        val = opts.get(key)
        return default if val is None else bool(val)

    return {
        "format": fmt,
        "tone": tone,
        "audience": audience,
        "language": language,
        "emoji_level": emoji_level,
        "roadtax_mode": roadtax_mode,
        "discount_mode": discount_mode,
        "include_perils": _bool("include_perils", fmt in {"value_pitch"}),
        "include_no_perils": _bool("include_no_perils", False),
        "include_specs": _bool("include_specs", fmt in {"executive_points", "value_pitch"}),
        "include_yoy": _bool("include_yoy", fmt in {"conversational", "value_pitch"}),
        "include_recommendation": _bool("include_recommendation", True),
        "cta_mode": cta_mode,
        "pricing_precision": normalize_pricing_precision(opts.get("pricing_precision")),
        "custom_instruction": str(opts.get("custom_instruction") or "").strip()[:500],
    }


def _extract_entry_perils(entry: dict[str, Any]) -> list[str]:
    """Collect clean human-readable key add-ons/perils from comparison entry dict."""
    items: list[str] = []
    seen: set[str] = set()

    def _add(label: str) -> None:
        clean = label.strip()
        if not clean:
            return
        key = clean.lower()
        if key not in seen:
            seen.add(key)
            items.append(clean)

    sp = str(entry.get("special_perils") or "").strip().lower()
    if sp in {"yes", "included", "true", "covered"}:
        _add("Special Perils (Flood)")

    ws = to_decimal(entry.get("windscreen_sum_insured"), ZERO)
    if ws > ZERO:
        _add(f"Windscreen ({_fmt_rm(ws)})")

    for p in entry.get("detailed_perils") or []:
        if not isinstance(p, dict):
            continue
        pname = str(p.get("name") or "").strip()
        if not pname:
            continue
        low = pname.lower()
        if "betterment" in low or "towing" in low:
            continue
        cov = str(p.get("coverage_limit") or "").strip()
        if "windscreen" in low and ws > ZERO:
            continue
        if "special perils" in low or "flood" in low:
            _add("Special Perils (Flood)")
        elif cov:
            _add(f"{pname} ({cov})")
        else:
            _add(pname)

    from app.services.marketing_comparison.dynamic_addons import (
        DYNAMIC_ADDON_BY_KEY,
        sanitize_extra_addons_map,
    )

    extra = sanitize_extra_addons_map(entry.get("extra_addons") or {}, allow_custom=True)
    if isinstance(extra, dict):
        label_map = {
            "strike_riot": "Strike, Riot & Civil Commotion",
            "ehailing": "E-Hailing Cover",
            "key_care": "Key Care",
            "cart": "Compensation for Assessed Repair Time (CART)",
        }
        for k, v in extra.items():
            if str(v or "").strip().lower() in {"yes", "included", "true"}:
                lbl = (
                    label_map.get(k)
                    or (DYNAMIC_ADDON_BY_KEY[k]["default_title"] if k in DYNAMIC_ADDON_BY_KEY else None)
                    or str(k).replace("custom:", "").replace("_", " ").replace("-", " ").title()
                )
                _add(lbl)

    if not items:
        raw_fmt = str(entry.get("canonical_perils_formatted") or "").strip()
        if raw_fmt and raw_fmt.lower() not in {"none", "nil", "-", "standard"}:
            for part in raw_fmt.split(","):
                p_clean = part.strip()
                if p_clean and "betterment" not in p_clean.lower() and "towing" not in p_clean.lower():
                    _add(p_clean)

    return items[:6]


def _resolve_valuation_label(entry: dict[str, Any]) -> str:
    vt = str(entry.get("valuation_type") or "").strip().lower()
    if vt == "agreed_value" or entry.get("agreed_value"):
        return "Agreed Value"
    if vt == "not_applicable":
        return "Not Applicable"
    return "Market Value"


def _pick_precision_value(
    entry: dict[str, Any],
    *,
    exact_val: Decimal,
    pricing_precision: str,
    five_cent_key: str,
    whole_key: str,
) -> Decimal:
    """Pick exact, 5-sen ceiling, or whole-ringgit ceiling value consistently with the UI matrix."""
    if pricing_precision == "5cent":
        pre = entry.get(five_cent_key)
        return q2(to_decimal(pre, ZERO)) if pre is not None else apply_bnm_cash_rounding(exact_val)
    if pricing_precision == "whole":
        pre = entry.get(whole_key)
        return q2(to_decimal(pre, ZERO)) if pre is not None else apply_whole_ringgit_rounding(exact_val)
    return q2(exact_val)


def _build_entry_fact(
    entry: dict[str, Any],
    idx: int,
    disambiguated_name: str,
    *,
    eff_rt: Decimal,
    eff_rf: Decimal,
    fixed_costs_total: Decimal,
    tenure_ncd: Decimal | None,
    pricing_precision: str,
) -> dict[str, Any]:
    motor_raw = q2(
        to_decimal(
            entry.get("exact_motor_premium")
            if entry.get("exact_motor_premium") is not None
            else entry.get("motor_premium"),
            ZERO,
        )
    )
    disc_pct = to_decimal(entry.get("motor_discount_pct"), ZERO)
    disc = to_decimal(entry.get("effective_discount"), ZERO)
    net_motor_raw = q2(
        to_decimal(
            entry.get("net_motor_premium") if entry.get("net_motor_premium") is not None else motor_raw,
            ZERO,
        )
    )
    tot_raw = q2(
        to_decimal(
            entry.get("exact_total_payable")
            if entry.get("exact_total_payable") is not None
            else entry.get("total_payable"),
            ZERO,
        )
    )
    net_tot_raw = q2(
        to_decimal(
            entry.get("net_total_payable")
            if entry.get("net_total_payable") is not None
            else max(ZERO, tot_raw - disc),
            ZERO,
        )
    )

    motor_p = _pick_precision_value(
        entry,
        exact_val=motor_raw,
        pricing_precision=pricing_precision,
        five_cent_key="bnm_5cent_motor_premium",
        whole_key="whole_motor_premium",
    )
    net_motor_p = _pick_precision_value(
        entry,
        exact_val=net_motor_raw,
        pricing_precision=pricing_precision,
        five_cent_key="bnm_5cent_net_motor_premium",
        whole_key="whole_net_motor_premium",
    )
    tot_p = _pick_precision_value(
        entry,
        exact_val=tot_raw,
        pricing_precision=pricing_precision,
        five_cent_key="bnm_5cent_total_payable",
        whole_key="whole_total_payable",
    )
    net_p = _pick_precision_value(
        entry,
        exact_val=net_tot_raw,
        pricing_precision=pricing_precision,
        five_cent_key="bnm_5cent_net_total_payable",
        whole_key="whole_net_total_payable",
    )
    final_p = net_p if disc > ZERO else tot_p

    # Pure Decimal Basic - NCD + 8% SST + RM 10.00 Stamp Duty recalculation (without perils/add-ons)
    basic_raw = q2(
        to_decimal(
            entry.get("basic_figure_amount")
            if entry.get("basic_figure_amount") is not None
            else entry.get("basic_premium"),
            ZERO,
        )
    )
    raw_entry_ncd = entry.get("ncd_percentage")
    eff_ncd = to_decimal(raw_entry_ncd if raw_entry_ncd is not None else tenure_ncd, ZERO)
    eff_ncd = max(ZERO, min(_HUNDRED, eff_ncd))

    has_no_perils_option = False
    np_ncd_amt: Decimal | None = None
    np_gross_prem: Decimal | None = None
    np_sst_amt: Decimal | None = None
    np_motor_p: Decimal | None = None
    np_motor_exact: Decimal | None = None
    np_net_motor_p: Decimal | None = None
    np_tot_p: Decimal | None = None
    np_tot_exact: Decimal | None = None
    np_net_tot_p: Decimal | None = None
    np_final_p: Decimal | None = None
    np_disc_amt: Decimal | None = None
    np_savings_motor: Decimal | None = None
    np_savings_total: Decimal | None = None

    if basic_raw > ZERO:
        ncd_amt = q2(basic_raw * eff_ncd / _HUNDRED)
        gross_np = max(ZERO, q2(basic_raw - ncd_amt))
        sst_np = q2(gross_np * _SST_RATE)
        motor_np_exact = q2(gross_np + sst_np + _STAMP_DUTY)
        if motor_np_exact < (motor_raw - Decimal("0.05")):
            has_no_perils_option = True
            tot_np_exact = q2(motor_np_exact + fixed_costs_total)
            raw_flat = entry.get("discount")
            if raw_flat is not None:
                flat_disc = q2(to_decimal(raw_flat, ZERO))
            elif disc > ZERO and disc_pct <= ZERO:
                flat_disc = q2(disc)
            else:
                flat_disc = ZERO
            np_disc_bd = calculate_motor_discount(motor_np_exact, disc_pct, flat_disc)
            net_motor_np_exact = q2(np_disc_bd.net_motor_premium)
            net_tot_np_exact = q2(np_disc_bd.net_total_payable(eff_rt, eff_rf))

            np_ncd_amt = ncd_amt
            np_gross_prem = gross_np
            np_sst_amt = sst_np
            np_motor_exact = motor_np_exact
            np_tot_exact = tot_np_exact
            np_motor_p = _apply_precision(motor_np_exact, pricing_precision)
            np_net_motor_p = _apply_precision(net_motor_np_exact, pricing_precision)
            np_tot_p = _apply_precision(tot_np_exact, pricing_precision)
            np_net_tot_p = _apply_precision(net_tot_np_exact, pricing_precision)
            np_disc_amt = q2(np_disc_bd.effective_discount)
            np_final_p = np_net_tot_p if np_disc_amt > ZERO else np_tot_p
            eff_curr_motor = net_motor_p if disc > ZERO else motor_p
            eff_np_motor = np_net_motor_p if np_disc_amt > ZERO else np_motor_p
            np_savings_motor = max(ZERO, q2(eff_curr_motor - eff_np_motor))
            np_savings_total = max(ZERO, q2(final_p - np_final_p))

    sum_insured = q2(to_decimal(entry.get("sum_insured"), ZERO))
    excess = q2(to_decimal(entry.get("excess"), ZERO))
    val_label = _resolve_valuation_label(entry)
    betterment_tag = entry.get("betterment_display") or ("Yes (0%)" if entry.get("waiver_betterment") else "No")
    towing_limit = str(entry.get("towing_limit") or "Standard").strip()
    perils = _extract_entry_perils(entry)
    windscreen_si = q2(to_decimal(entry.get("windscreen_sum_insured"), ZERO))
    has_discount = disc > ZERO

    pct_str = f"{disc_pct.normalize():f}" if disc_pct > ZERO else "0"
    cov_type = str(entry.get("coverage_type") or "").strip() or (
        "Third Party" if val_label == "Not Applicable" and sum_insured == ZERO else "Comprehensive"
    )

    return {
        "index": idx,
        "id": str(entry.get("id") or f"entry-{idx}"),
        "session_id": entry.get("session_id"),
        "company_name": str(entry.get("company_name") or "Insurer"),
        "display_company_name": disambiguated_name,
        "is_recommended": bool(entry.get("is_recommended")),
        "is_takaful": bool(entry.get("is_takaful")),
        "version": entry.get("version") or 1,
        "quotation_ref": entry.get("quotation_ref") or entry.get("source_quotation_no"),
        "sum_insured": sum_insured,
        "valuation_type": val_label,
        "coverage_type": cov_type,
        "motor_premium": motor_p,
        "exact_motor_premium": motor_raw,
        "net_motor_premium": net_motor_p,
        "total_payable": tot_p,
        "exact_total_payable": tot_raw,
        "net_total_payable": net_p,
        "final_payable": final_p,
        "has_discount": has_discount,
        "discount_amount": q2(disc),
        "discount_pct": disc_pct,
        "discount_pct_str": pct_str,
        "has_no_perils_option": has_no_perils_option,
        "no_perils_basic_premium": basic_raw if basic_raw > ZERO else None,
        "no_perils_ncd_amount": np_ncd_amt,
        "no_perils_gross_premium": np_gross_prem,
        "no_perils_sst_amount": np_sst_amt,
        "no_perils_motor_premium": np_motor_p,
        "no_perils_exact_motor_premium": np_motor_exact,
        "no_perils_net_motor_premium": np_net_motor_p,
        "no_perils_total_payable": np_tot_p,
        "no_perils_exact_total_payable": np_tot_exact,
        "no_perils_net_total_payable": np_net_tot_p,
        "no_perils_final_payable": np_final_p,
        "no_perils_discount_amount": np_disc_amt,
        "no_perils_savings_motor": np_savings_motor,
        "no_perils_savings_total": np_savings_total,
        "towing_limit": towing_limit,
        "betterment": betterment_tag,
        "waiver_betterment": bool(entry.get("waiver_betterment")),
        "excess": excess,
        "perils": perils,
        "perils_summary": ", ".join(perils),
        "windscreen_sum_insured": windscreen_si,
        "notes": str(entry.get("ranking_explanation") or entry.get("notes") or "").strip(),
    }


def _collect_allowed_rms(fact_pack: dict[str, Any], raw_data: dict[str, Any]) -> set[Decimal]:
    """Build authoritative set of valid RM figures across all rounding modes for numeric verification."""
    allowed: set[Decimal] = {ZERO}
    tenure = raw_data.get("tenure") or {}

    def _add_all_roundings(val: Any) -> None:
        if val is None:
            return
        d = to_decimal(val, ZERO)
        allowed.add(q2(d))
        allowed.add(apply_bnm_cash_rounding(d))
        allowed.add(apply_whole_ringgit_rounding(d))
        allowed.add(_round_ringgit_half_up(d))

    def _scan_text_rms(text: Any) -> None:
        if not text:
            return
        for m in _RM_RE.findall(str(text)):
            dec = _norm_rm_token(m)
            if dec is not None:
                _add_all_roundings(dec)

    for val in (
        tenure.get("fixed_costs_total"),
        tenure.get("road_tax"),
        tenure.get("runner_fee"),
        fact_pack.get("fixed_costs_total"),
        fact_pack.get("road_tax"),
        fact_pack.get("runner_fee"),
        fact_pack.get("prev_total_payable"),
        fact_pack.get("yoy_savings_abs"),
    ):
        _add_all_roundings(val)

    rt_6m = q2(to_decimal(tenure.get("road_tax"), ZERO) / Decimal("2"))
    if rt_6m > ZERO:
        _add_all_roundings(rt_6m)

    for raw_e in fact_pack.get("_raw_selected_entries") or []:
        for key in (
            "sum_insured", "motor_premium", "rounded_motor_premium", "bnm_5cent_motor_premium",
            "whole_motor_premium", "exact_motor_premium", "net_motor_premium", "rounded_net_motor_premium",
            "bnm_5cent_net_motor_premium", "whole_net_motor_premium", "total_payable", "rounded_total_payable",
            "bnm_5cent_total_payable", "whole_total_payable", "exact_total_payable", "net_total_payable",
            "rounded_net_total_payable", "bnm_5cent_net_total_payable", "whole_net_total_payable",
            "effective_discount", "discount", "motor_discount_amount", "excess", "road_tax",
            "runner_fee", "windscreen_sum_insured", "basic_figure_amount", "basic_premium",
        ):
            _add_all_roundings(raw_e.get(key))
        for txt_key in ("canonical_perils_formatted", "towing_limit", "ranking_explanation", "notes"):
            _scan_text_rms(raw_e.get(txt_key))
        for p in raw_e.get("detailed_perils") or []:
            if isinstance(p, dict):
                _add_all_roundings(p.get("premium_cost"))
                _scan_text_rms(p.get("name"))
                _scan_text_rms(p.get("coverage_limit"))

    for e in fact_pack.get("entries") or []:
        for key in (
            "sum_insured", "motor_premium", "exact_motor_premium", "net_motor_premium",
            "total_payable", "exact_total_payable", "net_total_payable", "final_payable",
            "discount_amount", "excess", "windscreen_sum_insured",
            "no_perils_basic_premium", "no_perils_ncd_amount", "no_perils_gross_premium",
            "no_perils_sst_amount", "no_perils_motor_premium", "no_perils_exact_motor_premium",
            "no_perils_net_motor_premium", "no_perils_total_payable", "no_perils_exact_total_payable",
            "no_perils_net_total_payable", "no_perils_final_payable", "no_perils_discount_amount",
            "no_perils_savings_motor", "no_perils_savings_total",
        ):
            _add_all_roundings(e.get(key))
        if e.get("has_no_perils_option"):
            _add_all_roundings(_STAMP_DUTY)
        for txt_key in ("notes", "towing_limit", "perils_summary"):
            _scan_text_rms(e.get(txt_key))
        for peril_txt in e.get("perils") or []:
            _scan_text_rms(peril_txt)

    return allowed


def build_teaser_fact_pack(
    data: dict[str, Any],
    selected_entry_ids: list[str] | None = None,
    *,
    pricing_precision: str = "exact",
) -> dict[str, Any]:
    """Convert raw marketing comparison data into an authoritative Decimal Fact Pack."""
    norm_precision = normalize_pricing_precision(pricing_precision)
    tenure = data.get("tenure") or {}
    all_entries = list(data.get("entries") or [])
    visible_entries = [e for e in all_entries if not e.get("is_hidden")]
    if not visible_entries and all_entries:
        visible_entries = list(all_entries)

    if selected_entry_ids:
        wanted = {str(eid) for eid in selected_entry_ids if eid}
        selected_raw = [e for e in all_entries if str(e.get("id") or "") in wanted]
        if not selected_raw:
            selected_raw = visible_entries
    else:
        selected_raw = visible_entries

    raw_rt = q2(to_decimal(tenure.get("road_tax"), ZERO))
    raw_rf = q2(to_decimal(tenure.get("runner_fee"), ZERO))
    inc_rt = bool(tenure.get("include_road_tax", True))
    inc_rf = bool(tenure.get("include_runner_fee", True))
    eff_rt = raw_rt if inc_rt else ZERO
    eff_rf = raw_rf if inc_rf else ZERO
    fixed_total = q2(to_decimal(tenure.get("fixed_costs_total"), eff_rt + eff_rf))
    if tenure.get("fixed_costs_total") is not None and eff_rt == ZERO and eff_rf == ZERO and fixed_total > ZERO:
        eff_rt = fixed_total
        inc_rt = True

    ncd_raw = tenure.get("ncd_percentage")
    tenure_ncd_dec = to_decimal(ncd_raw, ZERO) if ncd_raw is not None else None
    ncd_str = f"{tenure_ncd_dec:.0f}%" if tenure_ncd_dec is not None else ""
    raw_cc = str(tenure.get("engine_cc") or "").strip()

    name_counts: dict[str, int] = {}
    for e in selected_raw:
        cname = str(e.get("company_name") or "Insurer")
        name_counts[cname] = name_counts.get(cname, 0) + 1

    seen_disambig: dict[str, int] = {}
    entry_facts: list[dict[str, Any]] = []
    for idx, e in enumerate(selected_raw, 1):
        cname = str(e.get("company_name") or "Insurer")
        disp = cname
        if name_counts.get(cname, 0) > 1:
            seen_disambig[cname] = seen_disambig.get(cname, 0) + 1
            val_short = "AV" if (e.get("valuation_type") == "agreed_value" or e.get("agreed_value")) else "MV"
            sp = str(e.get("special_perils") or "").strip().lower() in {"yes", "included", "true"}
            tag_parts = [val_short]
            if sp:
                tag_parts.append("Flood")
            candidate_disp = f"{cname} ({' + '.join(tag_parts)})"
            existing_names = {ef["display_company_name"] for ef in entry_facts}
            if candidate_disp in existing_names:
                candidate_disp = f"{cname} (Option {seen_disambig[cname]})"
            disp = candidate_disp
        entry_facts.append(
            _build_entry_fact(
                e,
                idx,
                disp,
                eff_rt=eff_rt,
                eff_rf=eff_rf,
                fixed_costs_total=fixed_total,
                tenure_ncd=tenure_ncd_dec,
                pricing_precision=norm_precision,
            )
        )

    quote_mode = "single" if len(entry_facts) == 1 else "multi"

    prev_pol = data.get("previous_policy") or {}
    prev_total = q2(to_decimal(prev_pol.get("total_payable"), ZERO)) if prev_pol else ZERO
    prev_insurer = str(prev_pol.get("insurer") or "").strip() if prev_pol else ""
    yoy_savings_abs = ZERO
    yoy_direction = ""
    if prev_total > ZERO and entry_facts:
        best_target = min(
            (e for e in entry_facts if e["is_recommended"]),
            key=lambda x: x["final_payable"],
            default=min(entry_facts, key=lambda x: x["final_payable"]),
        )
        diff = q2(prev_total - best_target["final_payable"])
        if diff > ZERO:
            yoy_savings_abs = diff
            yoy_direction = "lower"
        elif diff < ZERO:
            yoy_savings_abs = abs(diff)
            yoy_direction = "higher"

    rec_winners = [e for e in entry_facts if e["is_recommended"]]
    raw_plate = str(tenure.get("vehicle_no") or "").strip()
    is_undetected = bool(tenure.get("is_plate_undetected"))
    display_plate = "N/A" if (is_undetected or not raw_plate or raw_plate.upper() in {"UNPLATED", "UNKNOWN", "NONE", "NA", "N/A"}) else raw_plate
    fp_payload = {
        "plate": display_plate,
        "fixed_total": str(fixed_total),
        "eff_rt": str(eff_rt),
        "eff_rf": str(eff_rf),
        "ncd": ncd_str,
        "entries": [
            {
                "id": e["id"],
                "company": e["company_name"],
                "si": str(e["sum_insured"]),
                "motor": str(e["motor_premium"]),
                "tot": str(e["total_payable"]),
                "disc": str(e["discount_amount"]),
                "net": str(e["net_total_payable"]),
                "rec": e["is_recommended"],
            }
            for e in entry_facts
        ],
    }
    pricing_fingerprint = hashlib.sha256(json.dumps(fp_payload, sort_keys=True).encode("utf-8")).hexdigest()

    fact_pack: dict[str, Any] = {
        "tenure_id": str(tenure.get("id") or ""),
        "plate": display_plate,
        "customer_name": str(tenure.get("customer_name") or "").strip(),
        "vehicle_model": str(tenure.get("vehicle_model") or "Motor Vehicle").strip(),
        "engine_cc": raw_cc,
        "period": str(tenure.get("coverage_period_formatted") or "").strip(),
        "ncd_percentage": tenure_ncd_dec,
        "ncd_str": ncd_str,
        "road_tax": eff_rt,
        "runner_fee": eff_rf,
        "include_road_tax": inc_rt,
        "include_runner_fee": inc_rf,
        "fixed_costs_total": fixed_total,
        "pricing_precision": norm_precision,
        "quote_mode": quote_mode,
        "quote_count": len(entry_facts),
        "entries": entry_facts,
        "recommended_entries": rec_winners,
        "prev_insurer": prev_insurer,
        "prev_total_payable": prev_total,
        "yoy_savings_abs": yoy_savings_abs,
        "yoy_direction": yoy_direction,
        "pricing_fingerprint": pricing_fingerprint,
        "_raw_selected_entries": selected_raw,
    }
    fact_pack["allowed_rm_amounts"] = _collect_allowed_rms(fact_pack, data)
    return fact_pack


def verify_teaser_numbers(text: str, fact_pack: dict[str, Any]) -> dict[str, Any]:
    """Verify every RM amount in generated teaser text against the authoritative Fact Pack."""
    allowed: set[Decimal] = fact_pack.get("allowed_rm_amounts") or set()
    warnings: list[str] = []
    for raw_num in _RM_RE.findall(text or ""):
        dec = _norm_rm_token(raw_num)
        if dec is None:
            warnings.append(f"Unparseable amount: RM {raw_num}")
            continue
        if dec not in allowed:
            warnings.append(f"RM {dec:,.2f} does not match matrix figures")

    plate = str(fact_pack.get("plate") or "").strip()
    if plate and re.sub(r"\s+", "", plate.upper()) not in re.sub(r"\s+", "", (text or "").upper()):
        warnings.append(f"Vehicle plate {plate} not mentioned in message")

    return {"math_verified": len(warnings) == 0, "math_warnings": warnings}
