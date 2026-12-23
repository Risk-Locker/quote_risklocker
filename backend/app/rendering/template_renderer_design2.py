"""Deterministic HTML/CSS rendering for Risklocker Motor Quotation Design 2.

Matches RISK LOCKER-QUOTATION DESIGN 2.pdf:
- Upper section: Left specs + Premium summary; Right free perks + Bank details & DuitNow badge/QR.
- Lower section: Unified 4-column matrix (Add-On Upgrades ++). Selected items float to the top
  with green checkmarks, unselected items follow with square checkboxes.
- Footer: Full-width solid red banner with company registration, address, and transparent white WhatsApp QR.
- Multi-Page Resilience: Keeps Page 1 locked at clean 794x1123 A4 geometry (slots 01-24) and appends
  structured Page 2+ continuation/Benefits Schedule sheets via `benefit_schedule_renderer` when >24 cards
  or `include_benefit_schedule` is enabled. Zero footer collision or clipping.
"""

from __future__ import annotations

import re
from decimal import Decimal
from html import escape
from typing import Any

from app.domain.motor.money import ZERO, q2, to_decimal

from app.rendering.benefit_schedule_renderer import (
    DEFAULT_AGENCY_NAME,
    DEFAULT_AGENCY_REG_NO,
    get_design2_asset_uris,
    render_design2_footer_html,
    render_design2_icon_svg,
    render_design2_schedule_pages,
    render_free_coverage_gift_svg,
    render_logo_text_badge_html,
)
from app.rendering.unified_addon_engine import (
    build_unified_matrix_cards,
    extract_free_coverage_items,
)


def _get_val(fields: dict, key: str, fallback: str = "") -> str:
    aliases = {
        "customer_name": ("customer_name", "insured_name"),
        "quotation_reference": ("quotation_reference", "quotation_ref", "quote_ref", "reference_no", "quote_no"),
        "valid_until": ("valid_until", "quotation_validity", "validity_date"),
        "issue_date": ("issue_date",),
        "vehicle_no": ("vehicle_no", "vehicle_plate", "car_plate", "plate_no"),
        "insurance_company": ("insurance_company", "company_name", "insurer_name"),
        "car_model": ("car_model",),
        "cover_period": ("cover_period",),
        "coverage_type": ("coverage_type",),
        "ncd_percent": ("ncd_percent", "ncd_percentage"),
        "valuation_type": ("valuation_type", "valuation_basis", "sum_insured_type"),
        "excess_amount": ("excess_amount", "policy_excess", "excess"),
        "coverage_amount": ("coverage_amount", "sum_insured", "market_value", "agreed_value"),
        "premium": ("premium", "coverage_premium", "basic_premium_vehicle"),
        "roadtax": ("roadtax", "road_tax_amount"),
        "runner_fee": ("service_fee", "runner_fee"),
        "total_amount": ("total_premium_adjusted", "total_amount", "gross_premium"),
    }
    candidates = aliases.get(key, (key,))
    for k in candidates:
        field = fields.get(k, {})
        val = field.get("value") if isinstance(field, dict) else field
        if val is not None and str(val).strip():
            s = str(val).strip()
            if key in {"quotation_reference"}:
                s = s.rstrip(" -:_/")
            return s
    return fallback


_FIELD_VISIBILITY_ALIASES: dict[str, tuple[str, ...]] = {
    "customer_name": ("customer_name", "insured_name", "policyholder_name", "client_name"),
    "quotation_reference": ("quotation_reference", "quotation_ref", "quote_ref", "reference_no", "quote_no"),
    "valid_until": ("valid_until", "quotation_validity", "validity_date", "expiry_date"),
    "vehicle_no": ("vehicle_no", "vehicle_plate", "car_plate", "plate_no", "registration_no"),
    "insurance_company": ("insurance_company", "company_name", "insurer_name"),
    "car_model": ("car_model", "vehicle_model"),
    "cover_period": ("cover_period",),
    "coverage_type": ("coverage_type",),
    "ncd_percent": ("ncd_percent", "ncd_percentage"),
    "valuation_type": ("valuation_type", "valuation_basis", "sum_insured_type"),
    "excess_amount": ("excess_amount", "policy_excess", "excess"),
    "coverage_amount": ("coverage_amount", "sum_insured", "market_value", "agreed_value"),
    "premium": ("premium", "coverage_premium", "basic_premium_vehicle"),
    "roadtax": ("roadtax", "road_tax_amount"),
    "runner_fee": ("service_fee", "runner_fee"),
    "quotation_discount": ("quotation_discount", "motor_discount_pct", "discount_amount", "effective_discount"),
    "total_amount": ("total_amount", "total_premium_adjusted", "gross_premium"),
}


def _get_field_visibility(field_visibility: dict[str, Any] | None, key: str) -> tuple[bool, bool]:
    """Return (hide_row, hide_value) for a quotation field key or any of its aliases."""
    if not isinstance(field_visibility, dict):
        return False, False
    for alias in _FIELD_VISIBILITY_ALIASES.get(key, (key,)):
        rule = field_visibility.get(alias)
        if isinstance(rule, dict):
            return bool(rule.get("hide_row")), bool(rule.get("hide_value"))
    return False, False


def _has_explicit_empty(fields: dict[str, Any], keys: tuple[str, ...]) -> bool:
    for k in keys:
        if k in fields:
            entry = fields.get(k)
            val = entry.get("value") if isinstance(entry, dict) else entry
            if val is not None and str(val).strip() == "":
                return True
            if isinstance(entry, dict) and entry.get("value") is None and entry.get("source") in {"manual", "manual_clear"}:
                return True
    return False


def _format_money(val: Any) -> str:
    if val is None or val == "":
        return ""
    s = str(val).strip()
    if s.upper() in {"N/A", "NA", "TBA", "TBD", "NIL", "-"}:
        return "N/A" if s.upper() == "NA" else s.upper()
    if s.upper().startswith("RM"):
        cleaned = re.sub(r"[^0-9.]", "", s)
        if cleaned:
            return f"RM {q2(cleaned):,.2f}"
        return s
    clean = re.sub(r"[^0-9.]", "", s)
    if not clean:
        return s
    return f"RM {q2(clean):,.2f}"


def _wrap_duitnow_qr(qr_uri: str) -> str:
    if not qr_uri:
        return (
            '<div style="width: 68px; height: 68px; background: #FFFFFF; border-radius: 4px; '
            'display: flex; align-items: center; justify-content: center; font-size: 7.5px; font-weight: 700; color: #64748B;">DuitNow QR</div>'
        )
    return f"""
    <div style="position: relative; width: 68px; height: 68px; padding: 4px; display: flex; align-items: center; justify-content: center; flex-shrink: 0;">
        <svg style="position:absolute;inset:0;width:68px;height:68px;pointer-events:none;" viewBox="0 0 68 68" fill="none">
            <path d="M2 14V4C2 2.9 2.9 2 4 2H14" stroke="#E11D48" stroke-width="2.2" stroke-linecap="round"/>
            <path d="M54 2H64C65.1 2 66 2.9 66 4V14" stroke="#E11D48" stroke-width="2.2" stroke-linecap="round"/>
            <path d="M2 54V64C2 65.1 2.9 66 4 66H14" stroke="#E11D48" stroke-width="2.2" stroke-linecap="round"/>
            <path d="M54 66H64C65.1 66 66 65.1 66 64V54" stroke="#E11D48" stroke-width="2.2" stroke-linecap="round"/>
        </svg>
        <img src="{qr_uri}" style="width: 58px; height: 58px; object-fit: contain; display: block;" alt="DuitNow QR" />
    </div>
    """


def render_design2_html(
    draft_fields: dict[str, Any],
    template_config: dict[str, Any] | None = None,
    render_context: dict[str, Any] | None = None,
    resolved_assets: dict[str, str] | None = None,
    db: Any = None,
) -> str:
    """Renders the complete HTML document for Risklocker Motor Quotation Design 2."""
    template_config = template_config or {}
    render_context = render_context or {}
    resolved_assets = resolved_assets or {}
    is_sample = bool(render_context.get("is_sample"))

    cust_name = _get_val(draft_fields, "customer_name", "Valued Customer" if is_sample else "")
    quote_ref = _get_val(draft_fields, "quotation_reference", "QT-PREVIEW" if is_sample else "")
    from app.domain.motor.quotation_validity import format_quotation_validity_display

    disp_opts = render_context.get("display_options") or {}
    field_vis = disp_opts.get("field_visibility") if isinstance(disp_opts.get("field_visibility"), dict) else {}

    def _vis_pair(k: str) -> tuple[bool, bool]:
        return _get_field_visibility(field_vis, k)

    raw_valid = _get_val(draft_fields, "valid_until", "")
    validity_display = (
        raw_valid.upper()
        if raw_valid.strip().upper() in {"N/A", "TBA"}
        else (format_quotation_validity_display(raw_valid) if raw_valid else "")
    )
    valid_hide_row, valid_hide_val = _vis_pair("valid_until")
    validity_header_row_html = (
        ""
        if (valid_hide_row or not validity_display)
        else (
            f'<span style="font-weight: 600; color: #334155;">Validity :</span>'
            f'<span style="font-weight: 700; color: #010000;">{"" if valid_hide_val else escape(validity_display)}</span>'
        )
    )
    raw_veh_plate = _get_val(draft_fields, "vehicle_no", "")
    veh_plate = raw_veh_plate or ("ABC 1234" if is_sample else "")
    insurer = _get_val(draft_fields, "insurance_company", "ETIQA GENERAL INSURANCE BERHAD" if is_sample else "")
    agency_acc_name = escape(_get_val(draft_fields, "agency_account_name") or template_config.get("agency_account_name") or "RISKLOCKER SDN. BHD.")
    bank_name = escape(_get_val(draft_fields, "bank_name") or template_config.get("bank_name") or "Hong Leong Bank")
    bank_acc = escape(_get_val(draft_fields, "bank_account_no") or template_config.get("bank_account_no") or "12300318500")
    raw_brand = _get_val(draft_fields, "car_brand", "")
    raw_model = _get_val(draft_fields, "car_model", "Tesla Model 3 Performance" if is_sample else "")
    if raw_brand and raw_model and not raw_model.lower().startswith(raw_brand.lower()):
        car_model = f"{raw_brand} {raw_model}"
    else:
        car_model = raw_model or raw_brand
    period = _get_val(draft_fields, "cover_period", "04-06-2026 TO 03-06-2027" if is_sample else "")
    cov_type = _get_val(draft_fields, "coverage_type", "Comprehensive" if is_sample else "")
    ncd_raw = _get_val(draft_fields, "ncd_percent", "25.00%" if is_sample else "")
    ncd = (
        ncd_raw
        if ("%" in ncd_raw or ncd_raw.strip().upper() in {"N/A", "NA", "TBA", "-"})
        else f"{ncd_raw}%"
    ) if ncd_raw else ""
    val_type = _get_val(draft_fields, "valuation_type", "Market Value" if is_sample else "")
    excess_cleared = _has_explicit_empty(draft_fields, ("excess_amount", "policy_excess", "excess"))
    excess = _get_val(draft_fields, "excess_amount", "" if excess_cleared else "RM 0.00")
    sum_cleared = _has_explicit_empty(draft_fields, ("coverage_amount", "sum_insured", "market_value", "agreed_value"))
    sum_insured = _get_val(
        draft_fields,
        "coverage_amount",
        "" if sum_cleared else ("RM 198,000.00" if is_sample else "RM 0.00"),
    )
    lang_mode = str(
        template_config.get("language_mode")
        or disp_opts.get("language_mode")
        or _get_val(draft_fields, "language_mode", "")
        or "bilingual"
    ).strip().lower()
    is_english_only = lang_mode in {"en", "english", "english_only"}
    hide_addon_upgrades = bool(
        template_config.get("hide_addon_upgrades")
        or disp_opts.get("hide_addon_upgrades")
    )
    max_free_items = int(template_config.get("max_free_items") or 6)
    max_addon_slots = 0 if hide_addon_upgrades else int(template_config.get("max_addon_slots") or 24)
    checkbox_layout = str(template_config.get("checkbox_layout") or "bottom").strip().lower()
    is_right_rail = checkbox_layout == "right_rail"
    is_free8_compact = max_free_items >= 8
    card_min_h = 54 if is_right_rail else 68
    grid_gap = "4.5px 6px" if is_right_rail else "5px 6.5px"
    free_grid_pad = "10px 14px 8px 14px" if is_free8_compact else "14px 14px 10px 14px"
    free_grid_gap = "8px 10px" if is_free8_compact else "12px 10px"
    bank_pad = "6px 14px 9px 14px" if is_free8_compact else "8px 14px 12px 14px"
    mid_divider_margin = "8px 0 7px 0" if is_free8_compact else "12px 0 9px 0"
    raw_page_h = (template_config.get("page_profile") or {}).get("height") or (template_config.get("canvas") or {}).get("height")
    page_height = int(to_decimal(raw_page_h, ZERO)) if raw_page_h else (580 if hide_addon_upgrades else 1123)

    inc_rt = disp_opts.get("include_road_tax") is not False and _get_val(draft_fields, "include_road_tax", "true").lower() not in {"false", "0", "no"}
    inc_rf = disp_opts.get("include_runner_fee") is not False and _get_val(draft_fields, "include_runner_fee", "true").lower() not in {"false", "0", "no"}

    premium = _get_val(draft_fields, "premium", "RM 5,328.10" if is_sample else "RM 0.00")
    roadtax = _get_val(draft_fields, "roadtax", "RM 40.00" if is_sample else "RM 0.00") if inc_rt else "0.00"
    runner = _get_val(draft_fields, "runner_fee", "RM 0.00") if inc_rf else "0.00"
    ctx_adjusted_total = str(render_context.get("total_premium_adjusted") or "").strip()
    total_payable = ctx_adjusted_total or _get_val(draft_fields, "total_amount", "RM 5,447.30" if is_sample else "RM 0.00")

    from decimal import Decimal
    from app.domain.motor.currency_rounding import apply_5sen_ceiling_rounding
    from app.domain.motor.discount_calculator import calculate_motor_discount

    round_tot = bool(disp_opts.get("round_total", False))
    disc_pct_raw = _get_val(draft_fields, "motor_discount_pct", "")
    disc_flat_raw = _get_val(draft_fields, "quotation_discount", "")
    disc_bd = calculate_motor_discount(premium, disc_pct_raw or 0, disc_flat_raw or 0)
    has_discount = disc_bd.effective_discount > Decimal("0.00")
    prem_label_width = "214px" if has_discount else "186px"
    disc_hide_row, disc_hide_val = _vis_pair("quotation_discount")
    discount_row_html = ""
    if has_discount and not disc_hide_row:
        discount_display = "" if disc_hide_val else _format_money(f"{disc_bd.effective_discount:.2f}")
        discount_label = "Discount" if is_english_only else "Discount / 折扣"
        discount_row_html = (
            f'<div class="spec-row"><div class="spec-label" style="width: {prem_label_width};">{escape(discount_label)}</div>'
            f'<div class="spec-colon">:</div>'
            f'<div class="spec-value" style="white-space: nowrap;">{escape(discount_display)}</div></div>'
        )
    displayed_premium = f"{disc_bd.net_motor_premium:.2f}" if has_discount else premium

    rt_num = q2(re.sub(r"[^0-9.]", "", roadtax or "0") or "0") if inc_rt else ZERO
    rf_num = q2(re.sub(r"[^0-9.]", "", runner or "0") or "0") if inc_rf else ZERO
    rt_combined = f"RM {rt_num + rf_num:,.2f}"

    if round_tot:
        clean_disp_prem = re.sub(r"[^0-9.-]", "", str(displayed_premium or ""))
        if clean_disp_prem:
            rounded_prem_dec = apply_5sen_ceiling_rounding(clean_disp_prem)
            displayed_premium = f"{rounded_prem_dec:.2f}"
        else:
            rounded_prem_dec = ZERO

        draft_meta = render_context.get("draft") or {}
        scalar_decisions = (
            draft_meta.get("scalar_decisions")
            if isinstance(draft_meta, dict)
            else getattr(draft_meta, "scalar_decisions", None)
        ) or {}
        is_manual_tot = (
            isinstance(scalar_decisions.get("total_amount"), dict)
            and scalar_decisions["total_amount"].get("decision") == "edit"
        )
        if ctx_adjusted_total:
            clean_ctx_tot = re.sub(r"[^0-9.-]", "", ctx_adjusted_total)
            if clean_ctx_tot:
                total_payable = f"{apply_5sen_ceiling_rounding(clean_ctx_tot):.2f}"
        elif not is_manual_tot and rounded_prem_dec > ZERO:
            total_payable = f"{apply_5sen_ceiling_rounding(rounded_prem_dec + rt_num + rf_num):.2f}"
        else:
            clean_raw_tot = re.sub(r"[^0-9.-]", "", str(total_payable or ""))
            if clean_raw_tot:
                total_payable = f"{apply_5sen_ceiling_rounding(clean_raw_tot):.2f}"

    assets = get_design2_asset_uris(
        insurer,
        template_config,
        resolved_assets,
        db,
        logo_override=disp_opts.get("insurer_logo_override"),
    )
    rl_logo_uri = assets["rl_logo_uri"]
    insurer_logo_uri = assets["insurer_logo_uri"]
    insurer_logo_text = assets.get("insurer_logo_text", "")
    duitnow_badge_uri = assets["duitnow_badge_uri"]
    duitnow_qr_uri = assets["duitnow_qr_uri"]
    whatsapp_qr_uri = assets["whatsapp_qr_uri"]

    current_benefits = list(render_context.get("current_benefits") or [])
    available_addons = list(render_context.get("available_addons") or [])

    v_type = _get_val(draft_fields, "vehicle_type", "Car")

    # Extract Box 1 Free Added Coverage items strictly 1:1 (zero hardcoded fallback perks)
    free_items = extract_free_coverage_items(
        current_benefits,
        insurer_name=insurer,
        limit=max_free_items,
        vehicle_type=v_type,
        car_model=car_model,
        fields=draft_fields,
    )

    free_items_html = ""
    for fi in free_items[:max_free_items]:
        ftitle = escape(fi.get("title") or "Free Coverage")
        fdesc = escape(fi.get("description") or "")
        free_items_html += f"""
        <div style="display: flex; align-items: flex-start; gap: 6px;">
            <div style="flex-shrink: 0; margin-top: 2px;">
                <svg width="15" height="15" viewBox="0 0 24 24"><circle cx="12" cy="12" r="10" fill="#5ABA00"/><path d="m8.2 12.2 2.5 2.5 5-5.2" stroke="#FFF" stroke-width="2.5" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg>
            </div>
            <div style="min-width: 0;">
                <div style="font-size: 11.4px; font-weight: 700; color: #0F172A; line-height: 1.18;">{ftitle}</div>
                {f'<div style="font-size: 9.8px; font-weight: 400; color: #334155; line-height: 1.24; margin-top: 2px; overflow: hidden; display: -webkit-box; -webkit-line-clamp: 4; -webkit-box-orient: vertical;">{fdesc}</div>' if fdesc else ''}
            </div>
        </div>
        """

    if not free_items_html:
        free_items_html = '<div style="grid-column: 1 / -1; font-size: 9.8px; color: #52525B;">Standard comprehensive policy benefits included under underwriter terms.</div>'

    # Unified Add-On Matrix (Selected float to top 01..k, unselected follow)
    raw_sel = render_context.get("selected_ids")
    selected_ids = set(raw_sel) if raw_sel else None
    fill_to_slots = int(
        render_context.get("fill_to_slots")
        or template_config.get("fill_to_slots")
        or (render_context.get("display_options") or {}).get("fill_to_slots")
        or 0
    )
    cov_type_d2 = _get_val(draft_fields, "coverage_type", "").lower()
    is_non_comp_d2 = any(k in cov_type_d2 for k in ("third party", "tpft", "tpo")) and "comprehensive" not in cov_type_d2
    bet_ctx_d2 = render_context.get("betterment_policy_context") if isinstance(render_context.get("betterment_policy_context"), dict) else None
    exclude_bet_d2 = is_non_comp_d2 or bool(bet_ctx_d2 and bet_ctx_d2.get("placement") == "hidden")
    addon_cards = build_unified_matrix_cards(
        active_benefits=current_benefits,
        available_addons=available_addons,
        selected_ids=selected_ids,
        fill_to_slots=fill_to_slots,
        max_slots=max_addon_slots,
        insurer_name=insurer,
        vehicle_type=v_type,
        car_model=car_model,
        fields=draft_fields,
        exclude_betterment=exclude_bet_d2,
    )

    page1_cards = addon_cards[:max_addon_slots]

    addon_grid_html = ""
    for card in page1_cards:
        is_sel = card["is_selected"]
        serial = card["serial_number"]
        title = escape(card["title"])
        desc = escape(card.get("description") or "")
        val = escape(card.get("value") or "")
        # Always render the bespoke crisp 2D line-art SVG vector icon for Design 2
        # (Rejecting raster 3D images/logos from database asset slots to maintain 1:1 parity with quotation_A9243A)
        icon_size = 34 if is_right_rail else 38
        icon_media_html = render_design2_icon_svg(card.get("icon_hint", "generic"), size=icon_size)

        indicator_html = (
            '<svg width="20" height="20" viewBox="0 0 22 22" aria-hidden="true" style="transform: skewX(-6deg); filter: drop-shadow(0 1px 1px rgba(21,128,61,0.18));">'
            '<rect x="1.5" y="3" width="15.5" height="15.5" rx="3.5" fill="#DCFCE7" stroke="#16A34A" stroke-width="2.0"/>'
            '<path d="M4.8 11.2 L9.2 15.4 L20.2 2.2" stroke="#15803D" stroke-width="3.2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'
            '</svg>'
            if is_sel
            else '<div style="width: 13.5px; height: 13.5px; border: 1.8px solid #64748B; border-radius: 3px; background: #FFFFFF;"></div>'
        )

        if is_right_rail:
            addon_grid_html += f"""
        <div class="d2-card">
            <div style="flex: 0 0 34px; display: flex; align-items: center; justify-content: center; padding-left: 2px;">
                {icon_media_html}
            </div>
            <div style="flex: 1; min-width: 0; padding: 3.5px 2px 3.5px 1.5px; display: flex; flex-direction: column; justify-content: center;">
                <div style="font-size: 11.8px; font-weight: 700; color: #0F172A; line-height: 1.15; word-break: break-word; white-space: pre-line;">{title}</div>
                {f'<div style="font-size: 11.0px; font-weight: 700; color: #15803D; margin-top: 1px; line-height: 1.15; word-break: break-word;">{val}</div>' if val else ''}
                {f'<div style="font-size: 10.0px; font-weight: 500; color: #1E293B; line-height: 1.17; margin-top: 1.5px; letter-spacing: -0.25px; word-break: break-word; white-space: pre-line;">{desc}</div>' if desc else ''}
            </div>
            <div style="flex: 0 0 22px; padding: 3.5px 4px 3.5px 0; display: flex; flex-direction: column; justify-content: space-between; align-items: flex-end;">
                <div style="font-size: 9.4px; font-weight: 700; color: #475569; flex-shrink: 0; line-height: 1;">{escape(serial)}</div>
                <div style="flex-shrink: 0;">{indicator_html}</div>
            </div>
        </div>
        """
        else:
            addon_grid_html += f"""
        <div class="d2-card">
            <div style="flex: 0 0 36px; display: flex; align-items: center; justify-content: center; padding-left: 2px;">
                {icon_media_html}
            </div>
            <div style="flex: 1; min-width: 0; padding: 3.5px 4px 3px 1.5px; display: flex; flex-direction: column; justify-content: space-between;">
                <div style="min-height: 0;">
                    <div style="display: flex; justify-content: space-between; align-items: flex-start; gap: 2px;">
                        <div style="font-size: 11.8px; font-weight: 700; color: #0F172A; line-height: 1.15; word-break: break-word; white-space: pre-line;">{title}</div>
                        <div style="font-size: 9.4px; font-weight: 700; color: #475569; flex-shrink: 0; line-height: 1; padding-top: 1px;">{escape(serial)}</div>
                    </div>
                    {f'<div style="font-size: 11.0px; font-weight: 700; color: #15803D; margin-top: 1px; line-height: 1.15; word-break: break-word;">{val}</div>' if val else ''}
                    {f'<div style="font-size: 10.0px; font-weight: 500; color: #1E293B; line-height: 1.17; margin-top: 1.5px; letter-spacing: -0.25px; word-break: break-word; white-space: pre-line;">{desc}</div>' if desc else ''}
                </div>
                <div style="display: flex; justify-content: flex-end; align-items: center; margin-top: auto; padding-top: 1px; flex-shrink: 0;">
                    {indicator_html}
                </div>
            </div>
        </div>
        """

    footer_agency_name = (
        _get_val(draft_fields, "agency_name")
        or _get_val(draft_fields, "agency_account_name")
        or str(template_config.get("agency_name") or template_config.get("agency_account_name") or "").strip()
        or DEFAULT_AGENCY_NAME
    )
    footer_reg_no = _get_val(draft_fields, "agency_reg_no") or template_config.get("agency_reg_no") or DEFAULT_AGENCY_REG_NO
    footer_html = render_design2_footer_html(
        whatsapp_qr_uri,
        agency_name=footer_agency_name,
        agency_reg_no=footer_reg_no,
    )
    gift_svg = render_free_coverage_gift_svg(width=28, height=24)

    insurer_badge_html = (
        render_logo_text_badge_html(insurer_logo_text)
        if insurer_logo_text
        else (
            f'<img src="{insurer_logo_uri}" style="max-height: 38px; max-width: 132px; width: auto; height: auto; object-fit: contain; display: block;" alt="{escape(insurer)}" />'
            if insurer_logo_uri
            else f'<div style="font-size: 12px; font-weight: 900; color: #0F172A; text-transform: uppercase;">{escape(insurer.split(" ")[0])}</div>'
        )
    )

    duitnow_badge_html = (
        f'<img src="{duitnow_badge_uri}" style="height: 45px; width: auto; object-fit: contain; display: block;" alt="DuitNow" />'
        if duitnow_badge_uri
        else '<div style="font-size: 10px; font-weight: 900; color: #E11D48;">DuitNow</div>'
    )

    display_opts = render_context.get("display_options") or {}
    include_schedule = False if hide_addon_upgrades else bool(
        display_opts.get("include_benefit_schedule")
        or render_context.get("include_benefit_schedule")
        or len(addon_cards) > max_addon_slots
    )
    schedule_pages_html = ""
    overflow_banner = ""
    if include_schedule:
        overflow_start = max_addon_slots if len(addon_cards) > max_addon_slots else 0
        sched_pages = render_design2_schedule_pages(
            draft_fields,
            template_config=template_config,
            render_context=render_context,
            resolved_assets=resolved_assets,
            db=db,
            addon_cards=addon_cards,
            overflow_start_index=overflow_start,
            start_page_num=2,
        )
        schedule_pages_html = "\n".join(sched_pages)

    lbl_veh_title = 'Vehicle Information' if is_english_only else 'Vehicle Information <span style="font-size: 14.0px; font-weight: 600; color: #544F4E;">车辆资料</span>'
    lbl_customer = "Customer" if is_english_only else "Customer / 客户姓名"
    lbl_period = "Period Of Insurance" if is_english_only else "Period Of Insurance / 保障期限"
    lbl_cov_type = "Coverage Type" if is_english_only else "Coverage Type / 保障种类"
    lbl_car_model = "Car Model" if is_english_only else "Car Model / 车型"
    lbl_ncd = "NCD" if is_english_only else "NCD / 无索偿折扣"
    lbl_val_type = "Valuation Type" if is_english_only else "Valuation Type / 估价方式"
    lbl_excess = "Policy Excess" if is_english_only else "Policy Excess / 自负额"
    lbl_sum_insured = "Vehicle Sum Insured" if is_english_only else "Vehicle Sum Insured / 车辆保额"
    lbl_prem_title = 'Premium Summary' if is_english_only else 'Premium Summary <span style="font-size: 14.0px; font-weight: 600; color: #544F4E;">保费</span>'
    if has_discount:
        lbl_ins_prem = "Insurance Premium (after discount)" if is_english_only else "Insurance Premium / 保费 (after discount)"
    else:
        lbl_ins_prem = "Insurance Premium" if is_english_only else "Insurance Premium / 保费"
    lbl_roadtax_runner = "Roadtax and Runner Fee" if is_english_only else "Roadtax and Runner Fee / 路税及服务费"
    lbl_total_payable = "TOTAL PAYABLE :" if is_english_only else "TOTAL PAYABLE 应付总额 :"
    lbl_bank_title = 'Company Bank Details' if is_english_only else 'Company Bank Details <span style="font-size: 10.2px; font-weight: 700; color: #544F4E;">公司银行戶口</span>'

    lower_addon_section_html = "" if hide_addon_upgrades else f"""
        <!-- Structural Hairline 3: Mid-Page Horizontal Divider -->
        <div style="height: 1px; background: #64748B; margin: {mid_divider_margin}; flex-shrink: 0;"></div>

        <!-- Lower Section: Add-On Upgrades ++ -->
        <div style="flex: 1 1 auto; min-height: 0; display: flex; flex-direction: column;">
            <div style="display: flex; justify-content: space-between; align-items: baseline; margin-bottom: 8px;">
                <div style="font-size: 24.5px; font-weight: 900; letter-spacing: -0.4px; line-height: 1;">
                    <span style="color: #E52320;">Add-On</span> <span style="color: #1D1D1B;">Upgrades</span> <span style="color: #E52320;">++</span>
                </div>
                <div style="font-size: 11.2px; font-weight: 700; font-style: italic; font-family: var(--d2-font-notes); color: #353331; letter-spacing: 0.2px; text-transform: uppercase;">
                    ADDITIONAL PROTECTION FOR GREATER PEACE OF MIND
                </div>
            </div>

            <div style="display: grid; grid-template-columns: repeat(4, 1fr); grid-auto-rows: minmax({card_min_h}px, auto); gap: {grid_gap};">
                {addon_grid_html}
            </div>
            {overflow_banner}
        </div>
    """

    def _header_pair(lbl: str, val: str, vis_key: str, *, upper: bool = False) -> str:
        hr, hv = _vis_pair(vis_key)
        if hr:
            return ""
        extra_css = "; text-transform: uppercase;" if upper else ""
        shown = "" if hv else escape(val)
        return (
            f'<span style="font-weight: 600; color: #334155;">{escape(lbl)}</span>'
            f'<span style="font-weight: 700; color: #010000;{extra_css}">{shown}</span>'
        )

    def _spec_row(lbl: str, val: str, vis_key: str, *, label_width: str = "") -> str:
        hr, hv = _vis_pair(vis_key)
        if hr:
            return ""
        w_style = f' style="width: {label_width};"' if label_width else ""
        shown = "" if hv else escape(val)
        return f'<div class="spec-row"><div class="spec-label"{w_style}>{lbl}</div><div class="spec-colon">:</div><div class="spec-value">{shown}</div></div>'

    rt_hr, rt_hv = _vis_pair("roadtax")
    rf_hr, rf_hv = _vis_pair("runner_fee")
    rt_row_hidden = rt_hr or rf_hr
    rt_val_hidden = rt_hv or rf_hv
    roadtax_row_html = (
        ""
        if rt_row_hidden
        else (
            f'<div class="spec-row"><div class="spec-label" style="width: {prem_label_width};">{lbl_roadtax_runner}</div>'
            f'<div class="spec-colon">:</div>'
            f'<div class="spec-value">{"" if rt_val_hidden else escape(rt_combined)}</div></div>'
        )
    )
    tot_hr, tot_hv = _vis_pair("total_amount")
    total_row_html = (
        ""
        if tot_hr
        else (
            f'<div style="display: flex; align-items: baseline; gap: 8px; margin-top: 12px;">'
            f'<div style="font-size: 13.8px; font-weight: 700; color: #E52320; white-space: nowrap;">{lbl_total_payable}</div>'
            f'<div style="font-size: 22px; font-weight: 800; color: #E52320; letter-spacing: -0.4px; line-height: 1; white-space: nowrap;">{"" if tot_hv else escape(_format_money(total_payable))}</div>'
            f'</div>'
        )
    )

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>Motor Insurance Quotation - {escape(quote_ref)}</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Noto+Sans+SC:wght@300;400;500;700;900&display=swap" rel="stylesheet">
<style>
:root {{
    --d2-font-body: 'Helvetica', 'Helvetica Light', -apple-system, BlinkMacSystemFont, Arial, 'Source Han Sans CN', 'Source Han Sans SC', 'Noto Sans SC', 'SimSun', sans-serif;
    --d2-font-heading: 'Helvetica Bold', 'Helvetica', Arial, 'Source Han Sans SC', 'Source Han Sans CN', 'Noto Sans SC', sans-serif;
    --d2-font-notes: 'Calibri Italic', 'Calibri', 'Helvetica', Arial, 'Source Han Sans CN', sans-serif;
}}
@page {{ size: 794px {page_height}px; margin: 0; }}
* {{ box-sizing: border-box; -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
body {{
    margin: 0;
    padding: 0;
    width: 794px;
    font-family: var(--d2-font-body);
    color: #0F172A;
    background: #FFFFFF;
}}
.d2-page {{
    width: 794px;
    height: {page_height}px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    background: #FFFFFF;
    color: #0F172A;
    font-family: var(--d2-font-body);
    overflow: hidden;
    page-break-after: always;
    break-after: page;
}}
.d2-page:last-child {{
    page-break-after: auto;
    break-after: auto;
}}
.d2-main {{
    flex: 1 1 auto;
    min-height: 0;
    padding: 18px 38px 8px 38px;
    display: flex;
    flex-direction: column;
}}
.d2-footer {{
    flex: 0 0 98px;
    height: 98px;
    background: #E52320;
    color: #FFFFFF;
    padding: 0 38px;
    display: flex;
    justify-content: space-between;
    align-items: center;
}}
.spec-row {{
    display: flex;
    align-items: flex-end;
    font-size: 10.6px;
    padding: 4px 0 2.5px 0;
    min-height: 22.5px;
}}
.spec-label {{
    width: 186px;
    white-space: nowrap;
    font-weight: 400;
    color: #334155;
    flex-shrink: 0;
    padding-bottom: 2px;
}}
.spec-colon {{
    width: 14px;
    text-align: center;
    color: #475569;
    flex-shrink: 0;
    padding-bottom: 2px;
}}
.spec-value {{
    font-size: 10.8px;
    font-weight: 600;
    color: #0F172A;
    word-break: break-word;
    flex-grow: 1;
    border-bottom: 1px solid #334155;
    padding-bottom: 2px;
    line-height: 1.2;
}}
.d2-card {{
    border-radius: 6px;
    background: #F8F9FC;
    box-shadow: 0 1px 2px rgba(15, 23, 42, 0.045);
    display: flex;
    align-items: stretch;
    min-height: {card_min_h}px;
    height: auto;
}}
</style>
</head>
<body data-d2-root="1">

<div class="d2-page">
    <div class="d2-main">
        <!-- Header -->
        <div style="display: flex; justify-content: space-between; align-items: center;">
            <div style="display: flex; align-items: center;">
                {f'<img src="{rl_logo_uri}" style="height: 46px; max-width: 215px; object-fit: contain; display: block;" alt="RISK LOCKER" />' if rl_logo_uri else '<div style="font-size: 24px; font-weight: 900; color: #0F172A; letter-spacing: -0.5px;">RISK LOCKEЯ</div>'}
            </div>
            <div style="display: flex; align-items: center; gap: 14px;">
                <div style="text-align: right;">
                    <div style="font-size: 17.3px; font-weight: 800; letter-spacing: -0.3px; line-height: 1.15;">
                        <span style="color: #535353; font-weight: 700;">Motor Insurance</span>
                        <span style="color: #94A3B8; font-weight: 300; margin: 0 2px;">|</span>
                        <span style="color: #E52320; font-weight: 800;">Quotation</span>
                    </div>
                    <div style="display: grid; grid-template-columns: auto auto; justify-content: end; column-gap: 6px; row-gap: 1px; margin-top: 3px; font-size: 9.2px; line-height: 1.3;">
                        {_header_pair("Quotation Ref :", quote_ref, "quotation_reference")}
                        {validity_header_row_html}
                        {_header_pair("Vehicle No :", veh_plate, "vehicle_no")}
                        {_header_pair("Insurer :", insurer, "insurance_company", upper=True)}
                    </div>
                </div>
                <div style="display: flex; align-items: center; justify-content: flex-end;">{insurer_badge_html}</div>
            </div>
        </div>

        <!-- Structural Hairline 1: Header Bottom Divider -->
        <div style="height: 1px; background: #64748B; margin: 9px 0 11px 0; flex-shrink: 0;"></div>

        <!-- Upper Section: 2 Columns separated by Vertical Center Hairline -->
        <div style="display: flex; align-items: stretch;">
            <!-- Left Column: Specs + Premium Summary -->
            <div style="flex: 1.02; padding-right: 18px; display: flex; flex-direction: column; justify-content: space-between;">
                <div>
                    <div style="font-size: 15.0px; font-weight: 700; color: #E52320; margin-bottom: 5px; line-height: 1.2;">
                        {lbl_veh_title}
                    </div>
                    {_spec_row(lbl_customer, cust_name, "customer_name")}
                    {_spec_row(lbl_period, period, "cover_period")}
                    {_spec_row(lbl_cov_type, cov_type, "coverage_type")}
                    {_spec_row(lbl_car_model, car_model, "car_model")}
                    {_spec_row(lbl_ncd, ncd, "ncd_percent")}
                    {_spec_row(lbl_val_type, val_type, "valuation_type")}
                    {_spec_row(lbl_excess, _format_money(excess), "excess_amount")}
                    {_spec_row(lbl_sum_insured, _format_money(sum_insured), "coverage_amount")}
                </div>

                <div style="margin-top: 10px;">
                    <div style="font-size: 15.0px; font-weight: 700; color: #E52320; margin-bottom: 4px; line-height: 1.2;">
                        {lbl_prem_title}
                    </div>
                    {discount_row_html}
                    {_spec_row(lbl_ins_prem, _format_money(displayed_premium), "premium", label_width=prem_label_width)}
                    {roadtax_row_html}
                    {total_row_html}
                </div>
            </div>

            <!-- Structural Hairline 2: Vertical Center Divider -->
            <div style="width: 1px; background: #64748B; flex-shrink: 0;"></div>

            <!-- Right Column: Unified Soft Grey Container (#F8F9FC) -->
            <div style="flex: 0.98; padding-left: 18px; display: flex; flex-direction: column;">
                <div style="flex: 1; background: #F8F9FC; border-radius: 10px; overflow: hidden; display: flex; flex-direction: column; justify-content: space-between;">
                    <div>
                        <div style="background: #E52320; color: #FFFFFF; height: 40px; padding: 0 15px; font-size: 12.2px; font-weight: 700; display: flex; align-items: center; gap: 9px;">
                            {gift_svg}
                            <span>{(f'<span style="text-transform: uppercase;">{escape(insurer.split(" ")[0])}</span> ' if insurer else '')}Free Added Coverage</span>
                        </div>
                        <div style="padding: {free_grid_pad}; display: grid; grid-template-columns: 1fr 1fr; gap: {free_grid_gap}; align-content: start;">
                            {free_items_html}
                        </div>
                    </div>

                    <div style="padding: {bank_pad}; display: flex; justify-content: space-between; align-items: flex-end; gap: 6px;">
                        <div style="min-width: 0; flex: 1;">
                            <div style="font-size: 11.4px; font-weight: 800; color: #E52320; margin-bottom: 4px; line-height: 1.2; white-space: nowrap;">
                                {lbl_bank_title}
                            </div>
                            <div style="font-size: 11.8px; font-weight: 800; color: #0F172A; line-height: 1.28;">{agency_acc_name}</div>
                            <div style="font-size: 11.5px; font-weight: 400; color: #1E293B; line-height: 1.28;">{bank_name}</div>
                            <div style="font-size: 11.8px; font-weight: 400; color: #1E293B; letter-spacing: 0.2px; line-height: 1.28;">{bank_acc}</div>
                        </div>
                        <div style="display: flex; align-items: center; gap: 6px; flex-shrink: 0;">
                            {duitnow_badge_html}
                            {_wrap_duitnow_qr(duitnow_qr_uri)}
                        </div>
                    </div>
                </div>
            </div>
        </div>

        {lower_addon_section_html}
    </div>

    {footer_html}
</div>

{schedule_pages_html}

</body>
</html>"""
