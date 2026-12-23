"""Standalone & Attached Multi-Page Benefits Schedule Renderer for Risklocker.

Supports Phase 4 (Benefits & Endorsements Schedule) and Design 2 multi-page overflow:
- Exports shared Risklocker Design 2 brand assets (horizontal logo, DuitNow badge, pink QR,
  transparent white WhatsApp QR), full 24-icon SVG library, and shared footer banner.
- Renders structured `<div class="d2-page">...</div>` A4 sheets detailing overflow add-ons (25+),
  included coverages, selected endorsements, and optional upgrades with full descriptions.
"""

from __future__ import annotations

import base64
from io import BytesIO
import logging
import math
import mimetypes
import re
from html import escape
from pathlib import Path
from typing import Any

from PIL import Image, ImageChops

from app.rendering.design2_icons import (
    render_design2_icon_svg,
    render_free_coverage_gift_svg,
)
from app.rendering.unified_addon_engine import (
    build_unified_matrix_cards,
    extract_free_coverage_items,
    format_addon_value,
)
from app.services.template_assets import asset_data_uri, find_asset_by_hint

ROOT = Path(__file__).resolve().parents[3]
logger = logging.getLogger(__name__)

DEFAULT_AGENCY_NAME = "RISKLOCKER SDN. BHD."
DEFAULT_AGENCY_REG_NO = "202301041962(1535879-U)"

_COMPANY_ASSET_CANDIDATES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("mmip", ("frontend/public/assets/companies/mmip.png",)),
    ("malaysian motor insurance pool", ("frontend/public/assets/companies/mmip.png",)),
    ("malaysia motor insurance pool", ("frontend/public/assets/companies/mmip.png",)),
    ("kurnia", ("frontend/public/assets/companies/kurnia.png",)),
    ("etiqa", ("frontend/public/assets/companies/etiqa.png", "assets/Company logos/etiqa insurance logo.png")),
    ("amassurance", ("frontend/public/assets/companies/amassurance.webp", "assets/Company logos/AmAssurance logo.webp")),
    ("amgen", ("frontend/public/assets/companies/amassurance.webp", "assets/Company logos/AmAssurance logo.webp")),
    ("sompo", ("frontend/public/assets/companies/sompo.jpeg", "assets/Company logos/berjaya sompo insurance logo.jpeg")),
    ("liberty", ("frontend/public/assets/companies/liberty.png", "assets/Company logos/Liberty Insurance logo.png")),
    ("lonpac", ("frontend/public/assets/companies/lonpac.png", "assets/Company logos/Lonpac Insurance logo.png")),
    ("qbe", ("frontend/public/assets/companies/qbe.jpg", "assets/Company logos/QBE Insurance logo.jpg")),
    ("takaful", ("frontend/public/assets/companies/takaful.png", "assets/Company logos/Takaful Malaysia logo.png")),
    ("tune", ("frontend/public/assets/companies/tune.png", "assets/Company logos/tune portect logo.png")),
)


def _trim_image_padding_data_uri(data_uri: str, padding: int = 2) -> str:
    """Crops excessive transparent/white padding from raster data URIs using pure Pillow."""
    if not data_uri or not data_uri.startswith("data:image/"):
        return data_uri
    header, _, b64_payload = data_uri.partition(",")
    if not b64_payload or "svg" in header.lower():
        return data_uri
    try:
        raw = base64.b64decode(b64_payload)
        with Image.open(BytesIO(raw)) as im:
            rgba = im.convert("RGBA")
            r, g, b, alpha = rgba.split()
            alpha_mask = alpha.point(lambda p: 255 if p > 20 else 0)
            non_white = ImageChops.lighter(
                ImageChops.lighter(r.point(lambda p: 255 if p < 245 else 0), g.point(lambda p: 255 if p < 245 else 0)),
                b.point(lambda p: 255 if p < 245 else 0),
            )
            bbox = ImageChops.darker(alpha_mask, non_white).getbbox()
            if not bbox:
                return data_uri
            h, w = rgba.height, rgba.width
            x0 = max(0, bbox[0] - padding)
            y0 = max(0, bbox[1] - padding)
            x1 = min(w, bbox[2] + padding)
            y1 = min(h, bbox[3] + padding)
            if (x1 - x0) >= 0.92 * w and (y1 - y0) >= 0.92 * h:
                return data_uri
            cropped = rgba.crop((x0, y0, x1, y1))
            out = BytesIO()
            cropped.save(out, format="PNG", optimize=True)
            encoded = base64.b64encode(out.getvalue()).decode("ascii")
            return f"data:image/png;base64,{encoded}"
    except Exception as exc:
        logger.debug("Skipping image padding trim due to unreadable image payload: %s", exc)
        return data_uri


def _local_file_data_uri(rel_path: str) -> str:
    p = ROOT / rel_path
    if not p.exists() or not p.is_file():
        return ""
    mime = mimetypes.guess_type(p.name)[0] or "image/png"
    encoded = base64.b64encode(p.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{encoded}"


def get_company_logo_data_uri(insurer_name: str) -> str:
    """Resolve curated horizontal insurer logo matching live UI canvas before legacy masters."""
    norm = (insurer_name or "").lower()
    for key, rel_paths in _COMPANY_ASSET_CANDIDATES:
        if key not in norm:
            continue
        for rel_path in rel_paths:
            uri = _local_file_data_uri(rel_path)
            if uri:
                return _trim_image_padding_data_uri(uri)
    return ""


def get_design2_asset_uris(
    insurer: str,
    template_config: dict[str, Any] | None = None,
    resolved_assets: dict[str, str] | None = None,
    db: Any = None,
    logo_override: dict[str, Any] | None = None,
) -> dict[str, str]:
    """Resolves official Design 2 assets: horizontal RL logo, insurer logo (or custom text), DuitNow badge + QR, WhatsApp QR."""
    from app.domain.logo_override import extract_logo_override_asset_id, extract_logo_override_text

    template_config = template_config or {}
    resolved_assets = resolved_assets or {}
    cfg_assets = template_config.get("assets") or {}

    # 1. Risklocker Horizontal Black Logo (prioritize pre-trimmed asset shared with frontend canvas)
    rl_logo_uri = ""
    for rl_rel_path in (
        "frontend/public/assets/brand/logo-horizontal-black.png",
        "assets/RL Logo/risklocker logo horizontal square with black text good for white bg.png",
        "assets/RL Logo/RISKLOCKER LOGO-02 horizontal square with black text good for white bg.png",
    ):
        rl_logo_uri = _local_file_data_uri(rl_rel_path)
        if rl_logo_uri:
            rl_logo_uri = _trim_image_padding_data_uri(rl_logo_uri)
            break
    if not rl_logo_uri:
        rl_id = cfg_assets.get("risklocker_logo") or "e9685e1f-ac95-410c-a2e9-eccb7ca35d5f"
        rl_logo_uri = resolved_assets.get("risklocker_logo") or resolved_assets.get(rl_id) or ""
        if not rl_logo_uri:
            rl_aid = find_asset_by_hint(db, ["horizontal", "risklocker"]) or rl_id
            rl_logo_uri = resolved_assets.get(rl_aid) or (asset_data_uri(db, rl_aid) if rl_aid else "")
        if rl_logo_uri:
            rl_logo_uri = _trim_image_padding_data_uri(rl_logo_uri)

    # 2. DuitNow Badge + Clean Pink DuitNow QR
    duitnow_badge_uri = _local_file_data_uri("assets/duitnow/Duit Now Logo Vector.svg .png")
    if not duitnow_badge_uri:
        duitnow_badge_uri = _local_file_data_uri("frontend/public/assets/duitnow_badge.png")

    duitnow_qr_uri = _local_file_data_uri("assets/QR/qr.jpeg")
    if not duitnow_qr_uri:
        duitnow_qr_uri = _local_file_data_uri("frontend/public/assets/duitnow_qr.jpeg")

    # 3. Transparent White Footer WhatsApp QR
    whatsapp_qr_uri = _local_file_data_uri("assets/QR/whatsapp_qr.png")
    if not whatsapp_qr_uri:
        whatsapp_qr_uri = _local_file_data_uri("frontend/public/assets/whatsapp_qr.png")
    if not whatsapp_qr_uri:
        whatsapp_qr_uri = duitnow_qr_uri

    # 4. Insurer Logo (respect per-quote override: text -> asset -> studio/local fallback)
    insurer_logo_text = extract_logo_override_text(logo_override)
    override_asset_id = extract_logo_override_asset_id(logo_override)
    insurer_logo_uri = ""
    if insurer_logo_text:
        insurer_logo_uri = ""
    elif override_asset_id:
        insurer_logo_uri = (
            resolved_assets.get(override_asset_id)
            or resolved_assets.get("insurer_logo")
            or (asset_data_uri(db, override_asset_id) if db is not None else "")
            or ""
        )
    else:
        ins_id = cfg_assets.get("insurer_logo") or ""
        insurer_logo_uri = resolved_assets.get("insurer_logo") or (resolved_assets.get(ins_id) if ins_id else "") or ""
        if not insurer_logo_uri and insurer:
            insurer_logo_uri = get_company_logo_data_uri(insurer)
        if not insurer_logo_uri and insurer:
            norm_ins = insurer.lower()
            hint = (
                "mmip" if ("mmip" in norm_ins or "motor insurance pool" in norm_ins) else
                "kurnia" if "kurnia" in norm_ins else
                "etiqa" if "etiqa" in norm_ins else
                "amgen" if ("amassurance" in norm_ins or "amgen" in norm_ins) else
                "sompo" if "sompo" in norm_ins else
                "lonpac" if "lonpac" in norm_ins else
                "liberty" if "liberty" in norm_ins else
                "qbe" if "qbe" in norm_ins else
                "takaful" if "takaful" in norm_ins else
                "tune" if "tune" in norm_ins else "insurer"
            )
            ins_aid = find_asset_by_hint(db, [hint, "logo"])
            insurer_logo_uri = resolved_assets.get(ins_aid) or (asset_data_uri(db, ins_aid) if ins_aid else "")

    if insurer_logo_uri:
        insurer_logo_uri = _trim_image_padding_data_uri(insurer_logo_uri)

    return {
        "rl_logo_uri": rl_logo_uri,
        "insurer_logo_uri": insurer_logo_uri,
        "insurer_logo_text": insurer_logo_text,
        "duitnow_badge_uri": duitnow_badge_uri,
        "duitnow_qr_uri": duitnow_qr_uri,
        "whatsapp_qr_uri": whatsapp_qr_uri,
    }


def render_design2_footer_html(
    whatsapp_qr_uri: str,
    agency_name: str = DEFAULT_AGENCY_NAME,
    agency_reg_no: str = DEFAULT_AGENCY_REG_NO,
) -> str:
    """Shared full-width Risklocker red footer bar (108px, 3-column with vertical white dividers)."""
    qr_img = (
        f'<img src="{whatsapp_qr_uri}" style="width: 64px; height: 64px; object-fit: contain; display: block; flex-shrink: 0;" alt="WhatsApp QR" />'
        if whatsapp_qr_uri
        else '<div style="width: 64px; height: 64px; border: 1.5px solid #FFF; color: #FFF; font-size: 8px; display: flex; align-items: center; justify-content: center; font-weight: 800; flex-shrink: 0;">QR</div>'
    )
    return f"""
    <div class="d2-footer">
        <div style="min-width: 0;">
            <div style="font-size: 14.5px; font-weight: 800; letter-spacing: 0.1px; line-height: 1.1;">{escape(agency_name)}</div>
            <div style="font-size: 6.8px; font-weight: 500; opacity: 0.92; margin-top: 2px; margin-bottom: 6px;">{escape(agency_reg_no)}</div>
            <div style="font-size: 11.2px; font-weight: 500; display: flex; align-items: center; gap: 6px; line-height: 1.3;">
                <svg width="12" height="12" viewBox="0 0 24 24" fill="currentColor" style="flex-shrink: 0;"><path d="M20 4H4c-1.1 0-1.99.9-1.99 2L2 18c0 1.1.9 2 2 2h16c1.1 0 2-.9 2-2V6c0-1.1-.9-2-2-2zm0 4l-8 5-8-5V6l8 5 8-5v2z"/></svg>
                <span>admin@risklocker.com</span>
            </div>
            <div style="font-size: 11.2px; font-weight: 500; display: flex; align-items: center; gap: 6px; margin-top: 2px; line-height: 1.3;">
                <svg width="12" height="12" viewBox="0 0 24 24" fill="currentColor" style="flex-shrink: 0;"><path d="M4 21h16v-2h-1V9h-5V4H5v15H4v2zm3-15h5v13H7V6zm7 5h3v8h-3v-8zM9 8h1.5v2H9V8zm0 3.5h1.5v2H9v-2zm0 3.5h1.5v2H9v-2z"/></svg>
                <span>011 1011 6880 ( Office )</span>
            </div>
        </div>
        <div style="width: 1px; height: 46px; background: rgba(255, 255, 255, 0.72); flex-shrink: 0;"></div>
        <div style="font-size: 11px; font-weight: 600; line-height: 1.35; display: flex; align-items: flex-start; gap: 7px;">
            <svg width="14" height="18" viewBox="0 0 24 24" fill="currentColor" style="flex-shrink: 0; margin-top: 1px;"><path d="M12 2C8.13 2 5 5.13 5 9c0 5.25 7 13 7 13s7-7.75 7-13c0-3.87-3.13-7-7-7zm0 9.5c-1.38 0-2.5-1.12-2.5-2.5s1.12-2.5 2.5-2.5 2.5 1.12 2.5 2.5-1.12 2.5-2.5 2.5z"/></svg>
            <div>
                No. 77-02, Jalan Setia Tropika 1/8,<br/>
                Taman Setia Tropika,<br/>
                81200 Johor Bahru, Johor.
            </div>
        </div>
        <div style="width: 1px; height: 46px; background: rgba(255, 255, 255, 0.72); flex-shrink: 0;"></div>
        <div style="display: flex; align-items: center; gap: 10px;">
            {qr_img}
            <div>
                <div style="font-size: 10.5px; font-weight: 800; line-height: 1.2;">Scan For<br/>More Information</div>
                <div style="font-size: 9px; font-weight: 600; font-style: italic; opacity: 0.96; margin-top: 3px;">Contact Us On Whatsapp</div>
            </div>
        </div>
    </div>
    """


def _extract_field(fields: dict[str, Any], keys: tuple[str, ...], fallback: str = "") -> str:
    for k in keys:
        f = fields.get(k)
        val = f.get("value") if isinstance(f, dict) else f
        if val is not None and str(val).strip():
            return str(val).strip()
    return fallback


def _format_price_badge(item: dict[str, Any]) -> tuple[str, str]:
    """Returns (badge_text, css_style_suffix)."""
    if item.get("cost_status") == "bundle_included" or item.get("is_bundle_effect"):
        return ("", "")
    if item.get("cost_status") == "included" or item.get("is_pure_default"):
        return ("INCLUDED FOC", "background:#ECFDF5;color:#15803D;border:1px solid #A7F3D0;")
    price = item.get("price") or item.get("optional_price")
    val = price.get("amount") if isinstance(price, dict) else price
    if val is None and isinstance(price, dict):
        val = price.get("value")
    try:
        num = float(re.sub(r"[^0-9.]", "", str(val or "0")) or "0")
    except Exception:
        num = 0.0
    if item.get("is_selected"):
        if num > 0:
            return (f"ADDED · RM {num:,.2f}", "background:#FEF2F2;color:#B91C1C;border:1px solid #FECACA;")
        return ("SELECTED", "background:#ECFDF5;color:#15803D;border:1px solid #A7F3D0;")
    if num > 0:
        return (f"OPTIONAL · +RM {num:,.2f}", "background:#F8FAFC;color:#475569;border:1px solid #E2E8F0;")
    return ("OPTIONAL ADD-ON", "background:#F8FAFC;color:#475569;border:1px solid #E2E8F0;")


def _sched_vis(field_vis: dict[str, Any] | None, aliases: tuple[str, ...]) -> tuple[bool, bool]:
    if not isinstance(field_vis, dict):
        return False, False
    for a in aliases:
        rule = field_vis.get(a)
        if isinstance(rule, dict):
            return bool(rule.get("hide_row")), bool(rule.get("hide_value"))
    return False, False


def render_logo_text_badge_html(text: str, *, compact: bool = False) -> str:
    """Shared HTML badge for per-quote custom insurer logo text (Design 2 parity)."""
    cleaned = " ".join(str(text or "").strip().split())
    if not cleaned:
        return ""
    length = len(cleaned)
    if compact:
        fs = "11px" if length <= 5 else ("9.5px" if length <= 10 else "8px")
        height = "28px"
        max_w = "92px"
        pad = "0 7px"
    else:
        fs = "13px" if length <= 5 else ("11px" if length <= 10 else "9.5px")
        height = "34px"
        max_w = "132px"
        pad = "0 10px"
    return (
        f'<div style="display: inline-flex; align-items: center; justify-content: center; '
        f'min-width: 44px; max-width: {max_w}; height: {height}; padding: {pad}; '
        f'border: 1.5px solid #0F172A; border-radius: 6px; background: #FFFFFF; color: #0F172A; '
        f'font-size: {fs}; font-weight: 800; letter-spacing: 0.03em; line-height: 1.1; '
        f'text-align: center; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; '
        f'box-sizing: border-box;">{escape(cleaned)}</div>'
    )


def _render_schedule_header(
    rl_logo_uri: str,
    insurer_logo_uri: str,
    insurer: str,
    quote_ref: str,
    veh_plate: str,
    cust_name: str,
    page_num: int,
    total_pages: int,
    field_vis: dict[str, Any] | None = None,
    insurer_logo_text: str = "",
) -> str:
    q_hr, q_hv = _sched_vis(field_vis, ("quotation_reference", "quotation_ref", "quote_ref"))
    c_hr, c_hv = _sched_vis(field_vis, ("customer_name", "insured_name", "client_name"))
    v_hr, v_hv = _sched_vis(field_vis, ("vehicle_no", "vehicle_plate", "car_plate", "plate_no"))
    i_hr, i_hv = _sched_vis(field_vis, ("insurance_company", "company_name", "insurer_name"))

    meta_parts: list[str] = []
    if not c_hr:
        meta_parts.append(f'Client: <strong style="color:#0F172A;">{"" if c_hv else escape(cust_name)}</strong>')
    if not v_hr:
        meta_parts.append(f'Vehicle: <strong style="color:#0F172A;">{"" if v_hv else escape(veh_plate)}</strong>')
    if not i_hr:
        meta_parts.append(f'Insurer: <strong style="color:#0F172A;">{"" if i_hv else escape(insurer.upper())}</strong>')
    meta_parts.append(f"Sheet {page_num}/{total_pages}")
    ref_segment = "" if q_hr else f'<span style="color: #E52320;"> | {"" if q_hv else escape(quote_ref)}</span>'

    return f"""
    <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px; border-bottom: 1.5px solid #E2E8F0; padding-bottom: 8px;">
        <div style="display: flex; align-items: center; gap: 10px;">
            {f'<img src="{rl_logo_uri}" style="height: 30px; max-width: 150px; object-fit: contain;" alt="RISK LOCKER" />' if rl_logo_uri else '<div style="font-size: 18px; font-weight: 900; color: #0F172A;">RISK LOCKEЯ</div>'}
        </div>
        <div style="text-align: right; flex-grow: 1; padding: 0 12px;">
            <div style="font-size: 13px; font-weight: 900; letter-spacing: -0.2px;">
                <span style="color: #0F172A;">Benefits &amp; Endorsements Schedule</span>
                {ref_segment}
            </div>
            <div style="font-size: 8px; font-weight: 600; color: #475569; margin-top: 2px;">
                {" · ".join(meta_parts)}
            </div>
        </div>
        <div>
            {render_logo_text_badge_html(insurer_logo_text, compact=True) if insurer_logo_text else (f'<img src="{insurer_logo_uri}" style="height: 30px; max-width: 90px; object-fit: contain;" alt="{escape(insurer)}" />' if insurer_logo_uri else '')}
        </div>
    </div>
    """


def render_design2_schedule_pages(
    draft_fields: dict[str, Any],
    template_config: dict[str, Any] | None = None,
    render_context: dict[str, Any] | None = None,
    resolved_assets: dict[str, str] | None = None,
    db: Any = None,
    *,
    addon_cards: list[dict[str, Any]] | None = None,
    overflow_start_index: int = 24,
    start_page_num: int = 2,
) -> list[str]:
    """Builds A4 `<div class="d2-page">` sheets for Page 2+ Benefits Schedule & overflow cards."""
    template_config = template_config or {}
    render_context = render_context or {}
    is_sample = bool(render_context.get("is_sample"))
    disp_opts = render_context.get("display_options") or {}
    field_vis = disp_opts.get("field_visibility") if isinstance(disp_opts.get("field_visibility"), dict) else {}
    quote_ref = _extract_field(draft_fields, ("quotation_reference", "quotation_ref", "quote_ref"), "QT-PREVIEW" if is_sample else "").rstrip(" -:_/")
    veh_plate = _extract_field(draft_fields, ("vehicle_no", "vehicle_plate", "car_plate"), "ABC 1234" if is_sample else "")
    cust_name = _extract_field(draft_fields, ("customer_name", "insured_name"), "VALUED CLIENT" if is_sample else "")
    insurer = _extract_field(draft_fields, ("insurance_company", "company_name", "insurer_name"), "ETIQA GENERAL INSURANCE BERHAD" if is_sample else "")

    assets = get_design2_asset_uris(
        insurer,
        template_config,
        resolved_assets,
        db,
        logo_override=disp_opts.get("insurer_logo_override"),
    )
    current_benefits = list(render_context.get("current_benefits") or [])
    available_addons = list(render_context.get("available_addons") or [])

    v_type = _extract_field(draft_fields, ("vehicle_type",), "Car")
    car_model = _extract_field(draft_fields, ("car_model",), "")

    if addon_cards is None:
        cov_type_bs = _extract_field(draft_fields, ("coverage_type",), "").lower()
        is_non_comp_bs = any(k in cov_type_bs for k in ("third party", "tpft", "tpo")) and "comprehensive" not in cov_type_bs
        bet_ctx_bs = render_context.get("betterment_policy_context") if isinstance(render_context.get("betterment_policy_context"), dict) else None
        exclude_bet_bs = is_non_comp_bs or bool(bet_ctx_bs and bet_ctx_bs.get("placement") == "hidden")
        addon_cards = build_unified_matrix_cards(
            active_benefits=current_benefits,
            available_addons=available_addons,
            fill_to_slots=0,
            insurer_name=insurer,
            vehicle_type=v_type,
            car_model=car_model,
            fields=draft_fields,
            exclude_betterment=exclude_bet_bs,
        )

    overflow_cards = addon_cards[overflow_start_index:] if len(addon_cards) > overflow_start_index else []
    free_items = extract_free_coverage_items(
        current_benefits,
        insurer_name=insurer,
        limit=12,
        vehicle_type=v_type,
        car_model=car_model,
        fields=draft_fields,
    )
    selected_cards = [c for c in addon_cards if c.get("is_selected")]
    optional_cards = [c for c in addon_cards if not c.get("is_selected")]

    # Build structured schedule rows (Active/Selected first, then Optional Upgrades)
    active_rows: list[dict[str, Any]] = []
    for fi in free_items:
        active_rows.append(
            {
                "title": fi["title"],
                "description": fi.get("description") or "Standard underwriter complimentary coverage.",
                "value": "",
                "icon_hint": "generic",
                "badge_text": "INCLUDED FOC",
                "badge_css": "background:#ECFDF5;color:#15803D;border:1px solid #A7F3D0;",
            }
        )
    for sc in selected_cards:
        badge_txt, badge_css = _format_price_badge(sc)
        active_rows.append(
            {
                "title": sc["title"],
                "description": sc.get("description") or "",
                "value": sc.get("value") or "",
                "icon_hint": sc.get("icon_hint") or "generic",
                "badge_text": badge_txt,
                "badge_css": badge_css,
            }
        )

    # Render overflow grid HTML if cards > 24 exist (matches Page 1 horizontal #F8F9FC card geometry)
    overflow_html = ""
    if overflow_cards:
        ov_cards_html = ""
        for card in overflow_cards:
            is_sel = card["is_selected"]
            asset_id = card.get("asset_id")
            asset_uri = resolved_assets.get(str(asset_id)) if (asset_id and resolved_assets) else None
            if not asset_uri and asset_id and db:
                try:
                    from app.services.template_assets import asset_data_uri
                    asset_uri = asset_data_uri(db, str(asset_id))
                    if asset_uri and resolved_assets is not None:
                        resolved_assets[str(asset_id)] = asset_uri
                except Exception:
                    asset_uri = None
            if asset_uri:
                icon_media = f'<img src="{asset_uri}" style="width:36px;height:36px;object-fit:contain;display:block;" alt="{escape(card["title"])}" />'
            else:
                icon_media = render_design2_icon_svg(card.get("icon_hint", "generic"), size=36)
            indicator = (
                '<svg width="14" height="14" viewBox="0 0 24 24"><circle cx="12" cy="12" r="10" fill="#5ABA00"/><path d="m8.2 12.2 2.5 2.5 5-5.2" stroke="#FFF" stroke-width="2.6" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg>'
                if is_sel
                else '<div style="width:10.5px;height:10.5px;border:1.8px solid #677184;border-radius:1.5px;background:#FFF;"></div>'
            )
            val = escape(card.get("value") or "")
            ov_cards_html += f"""
            <div style="background:#F8F9FC;border-radius:6px;box-shadow:0 1px 2px rgba(15,23,42,0.05);height:68px;display:flex;align-items:stretch;overflow:hidden;">
                <div style="flex:0 0 38px;display:flex;align-items:center;justify-content:center;padding-left:3px;">{icon_media}</div>
                <div style="flex:1;min-width:0;padding:4px 7px 4px 2px;display:flex;flex-direction:column;justify-content:space-between;position:relative;">
                    <div>
                        <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:3px;">
                            <div style="font-size:8.6px;font-weight:750;color:#0F172A;line-height:1.14;padding-top:1px;overflow:hidden;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;">{escape(card['title'])}</div>
                            <div style="font-size:7.2px;font-weight:600;color:#94A3B8;flex-shrink:0;line-height:1;">{escape(card['serial_number'])}</div>
                        </div>
                        {f'<div style="font-size:7.8px;font-weight:800;color:#15803D;margin-top:1px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">{val}</div>' if val else ''}
                        <div style="font-size:7.4px;color:#334155;line-height:1.18;margin-top:1px;overflow:hidden;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;">{escape(card.get('description') or '')}</div>
                    </div>
                    <div style="display:flex;justify-content:flex-end;align-items:center;">{indicator}</div>
                </div>
            </div>
            """
        overflow_html = f"""
        <div style="margin-bottom: 10px;">
            <div style="display:flex;justify-content:space-between;align-items:center;border-bottom:1px solid #64748B;padding-bottom:3px;margin-bottom:7px;">
                <div style="font-size:11px;font-weight:900;color:#E52320;">Add-On Upgrades <span style="color:#1E293B;">++</span> <span style="font-size:9.5px;color:#64748B;font-weight:700;">(Continued Slots {escape(overflow_cards[0]['serial_number'])}–{escape(overflow_cards[-1]['serial_number'])})</span></div>
                <div style="font-size:7.2px;font-weight:700;font-style:italic;color:#353331;">EXTENDED COVERAGE OPTIONS</div>
            </div>
            <div style="display:grid;grid-template-columns:repeat(4,1fr);gap:7px 8px;">
                {ov_cards_html}
            </div>
        </div>
        """

    def _row_html(row: dict[str, Any], idx: int) -> str:
        icon_svg = render_design2_icon_svg(row.get("icon_hint", "generic"), size=20)
        val = format_addon_value(row.get("value"))
        return f"""
        <div style="display:flex;align-items:flex-start;justify-content:space-between;gap:10px;padding:6px 8px;border:1px solid #E2E8F0;border-radius:6px;background:#FFFFFF;">
            <div style="display:flex;align-items:flex-start;gap:8px;min-width:0;flex:1;">
                <div style="width:26px;height:26px;border-radius:5px;background:#F8F9FC;border:1px solid #E2E8F0;display:flex;align-items:center;justify-content:center;flex-shrink:0;margin-top:1px;">
                    {icon_svg}
                </div>
                <div style="min-width:0;flex:1;">
                    <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
                        <span style="font-size:8px;font-weight:800;color:#94A3B8;">#{idx:02d}</span>
                        <span style="font-size:9.8px;font-weight:800;color:#0F172A;white-space:pre-line;">{escape(row['title'])}</span>
                        {f'<span style="font-size:8.6px;font-weight:800;color:#15803D;background:#ECFDF5;padding:1px 5px;border-radius:4px;">{escape(val)}</span>' if val else ''}
                    </div>
                    <div style="font-size:8.2px;color:#334155;line-height:1.28;margin-top:2px;white-space:pre-line;">{escape(row.get('description') or 'Subject to master policy terms and endorsements.')}</div>
                </div>
            </div>
            <div style="flex-shrink:0;">
                {f'<span style="font-size:7.6px;font-weight:800;padding:2px 6px;border-radius:4px;white-space:nowrap;{row["badge_css"]}">{escape(row["badge_text"])}</span>' if row.get("badge_text") else ""}
            </div>
        </div>
        """

    # Fit cleanly on Sheet 2 without footer collision (accounting for 108px taller footer -> 875px budget)
    overflow_grid_rows = math.ceil(len(overflow_cards) / 4) if overflow_cards else 0
    overflow_h = overflow_grid_rows * 75 + (34 if overflow_cards else 0)
    shown_active = active_rows[:12]
    remaining_active = active_rows[12:]
    active_grid_rows = math.ceil(len(shown_active) / 2) if shown_active else 0
    active_h = active_grid_rows * 50 + (32 if shown_active else 0)
    remaining_budget = max(0, 875 - overflow_h - active_h - 28)
    opt_limit = max(0, (remaining_budget // 42) * 2)

    active_section = ""
    if shown_active:
        rows_markup = "".join(_row_html(r, i) for i, r in enumerate(shown_active, start=1))
        active_section = f"""
        <div style="margin-bottom: 12px;">
            <div style="display:flex;justify-content:space-between;align-items:center;border-bottom:1.5px solid #0F172A;padding-bottom:3px;margin-bottom:6px;">
                <div style="font-size:11px;font-weight:900;color:#0F172A;">Active Coverages &amp; Selected Endorsements <span style="color:#E52320;">({len(active_rows)})</span></div>
                <div style="font-size:7px;font-weight:700;color:#64748B;">FULL POLICY TERMS &amp; LIMITS</div>
            </div>
            <div style="display:grid;grid-template-columns:1fr 1fr;gap:5px 8px;">
                {rows_markup}
            </div>
        </div>
        """

    opt_chunk = optional_cards[:opt_limit]
    opt_section = ""
    if opt_chunk:
        opt_rows = ""
        for oc in opt_chunk:
            badge_txt, badge_css = _format_price_badge(oc)
            val = format_addon_value(oc.get("value"))
            opt_rows += f"""
            <div style="display:flex;align-items:flex-start;justify-content:space-between;gap:6px;padding:4px 7px;border:1px solid #F1F5F9;border-radius:5px;background:#F8FAFC;">
                <div style="display:flex;align-items:flex-start;gap:6px;min-width:0;flex:1;">
                    <div style="flex-shrink:0;margin-top:1px;">{render_design2_icon_svg(oc.get('icon_hint', 'generic'), size=18)}</div>
                    <div style="min-width:0;">
                        <div style="font-size:8.5px;font-weight:700;color:#0F172A;">{escape(oc['serial_number'])} · {escape(oc['title'])} {f'<span style="color:#15803D;">({escape(val)})</span>' if val else ''}</div>
                        <div style="font-size:7.4px;color:#475569;line-height:1.25;">{escape(oc.get('description') or '')}</div>
                    </div>
                </div>
                <span style="font-size:7.0px;font-weight:700;padding:1.5px 4.5px;border-radius:3px;white-space:nowrap;{badge_css}">{escape(badge_txt)}</span>
            </div>
            """
        opt_section = f"""
        <div style="margin-bottom: 6px;">
            <div style="display:flex;justify-content:space-between;align-items:center;border-bottom:1px solid #CBD5E1;padding-bottom:2px;margin-bottom:5px;">
                <div style="font-size:10px;font-weight:800;color:#334155;">Optional Add-On Upgrades Reference <span style="font-weight:600;color:#64748B;">({len(optional_cards)} Available)</span></div>
                <div style="font-size:6.8px;font-weight:700;color:#94A3B8;">ASK YOUR ADVISOR TO INCLUDE ANY RIDER</div>
            </div>
            <div style="display:grid;grid-template-columns:1fr 1fr;gap:4px 8px;">
                {opt_rows}
            </div>
        </div>
        """

    remaining_opt = optional_cards[opt_limit:]
    cont_chunks: list[tuple[list[dict[str, Any]], list[dict[str, Any]]]] = []
    if remaining_active or remaining_opt:
        # First continuation sheet starts with any remaining active rows (usually empty) + optional slice
        rem_act = list(remaining_active)
        rem_opt = list(remaining_opt)
        while rem_act or rem_opt:
            act_take = rem_act[:12]
            rem_act = rem_act[12:]
            act_h_cont = (math.ceil(len(act_take) / 2) * 50 + 34) if act_take else 0
            opt_cap = max(8, ((840 - act_h_cont - 32) // 44) * 2)
            opt_take = rem_opt[:opt_cap]
            rem_opt = rem_opt[opt_cap:]
            cont_chunks.append((act_take, opt_take))

    total_pages = start_page_num + len(cont_chunks)

    agency_name = (
        _extract_field(draft_fields, ("agency_name", "agency_account_name"))
        or template_config.get("agency_name")
        or template_config.get("agency_account_name")
        or DEFAULT_AGENCY_NAME
    )
    agency_reg_no = (
        _extract_field(draft_fields, ("agency_reg_no",))
        or template_config.get("agency_reg_no")
        or DEFAULT_AGENCY_REG_NO
    )
    footer_html = render_design2_footer_html(
        assets["whatsapp_qr_uri"],
        agency_name=agency_name,
        agency_reg_no=agency_reg_no,
    )
    pages: list[str] = []

    page1_sched = f"""
    <div class="d2-page">
        <div class="d2-main">
            {_render_schedule_header(assets['rl_logo_uri'], assets['insurer_logo_uri'], insurer, quote_ref, veh_plate, cust_name, start_page_num, total_pages, field_vis=field_vis, insurer_logo_text=assets.get('insurer_logo_text', ''))}
            {overflow_html}
            {active_section}
            {opt_section}
        </div>
        {footer_html}
    </div>
    """
    pages.append(page1_sched)

    for offset, (act_slice, opt_slice) in enumerate(cont_chunks, start=1):
        cont_active_html = ""
        if act_slice:
            cont_act_rows = "".join(_row_html(r, i) for i, r in enumerate(act_slice, start=13 + (offset - 1) * 12))
            cont_active_html = f"""
            <div style="margin-bottom: 10px;">
                <div style="display:flex;justify-content:space-between;align-items:center;border-bottom:1.5px solid #0F172A;padding-bottom:3px;margin-bottom:6px;">
                    <div style="font-size:10.5px;font-weight:900;color:#0F172A;">Active Coverages &amp; Selected Endorsements (Continued)</div>
                    <div style="font-size:7px;font-weight:700;color:#64748B;">FULL POLICY TERMS &amp; LIMITS</div>
                </div>
                <div style="display:grid;grid-template-columns:1fr 1fr;gap:5px 8px;">{cont_act_rows}</div>
            </div>
            """

        cont_opt_html = ""
        if opt_slice:
            rem_rows = ""
            for oc in opt_slice:
                badge_txt, badge_css = _format_price_badge(oc)
                val = format_addon_value(oc.get("value"))
                rem_rows += f"""
                <div style="display:flex;align-items:flex-start;justify-content:space-between;gap:6px;padding:4px 7px;border:1px solid #E2E8F0;border-radius:5px;background:#FFF;">
                    <div style="display:flex;align-items:flex-start;gap:7px;min-width:0;flex:1;">
                        <div style="flex-shrink:0;margin-top:1px;">{render_design2_icon_svg(oc.get('icon_hint', 'generic'), size=18)}</div>
                        <div style="min-width:0;">
                            <div style="font-size:8.5px;font-weight:700;color:#0F172A;">{escape(oc['serial_number'])} · {escape(oc['title'])} {f'<span style="color:#15803D;">({escape(val)})</span>' if val else ''}</div>
                            <div style="font-size:7.4px;color:#475569;line-height:1.25;">{escape(oc.get('description') or '')}</div>
                        </div>
                    </div>
                    <span style="font-size:7.0px;font-weight:700;padding:1.5px 4.5px;border-radius:3px;white-space:nowrap;{badge_css}">{escape(badge_txt)}</span>
                </div>
                """
            cont_opt_html = f"""
            <div>
                <div style="display:flex;justify-content:space-between;align-items:center;border-bottom:1.5px solid #0F172A;padding-bottom:3px;margin-bottom:6px;">
                    <div style="font-size:10.5px;font-weight:800;color:#334155;">Optional Add-On Upgrades Reference (Continued)</div>
                    <div style="font-size:7px;font-weight:700;color:#64748B;">COMPLETE ENDORSEMENT DIRECTORY</div>
                </div>
                <div style="display:grid;grid-template-columns:1fr 1fr;gap:4px 8px;">
                    {rem_rows}
                </div>
            </div>
            """

        pages.append(f"""
        <div class="d2-page">
            <div class="d2-main">
                {_render_schedule_header(assets['rl_logo_uri'], assets['insurer_logo_uri'], insurer, quote_ref, veh_plate, cust_name, start_page_num + offset, total_pages, insurer_logo_text=assets.get('insurer_logo_text', ''))}
                {cont_active_html}
                {cont_opt_html}
            </div>
            {footer_html}
        </div>
        """)

    return pages


DESIGN2_PAGE_CSS = """
.d2-page {
    width: 794px;
    height: 1123px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    background: #FFFFFF;
    color: #0F172A;
    font-family: 'Helvetica', 'Helvetica Light', -apple-system, BlinkMacSystemFont, Arial, 'Source Han Sans CN', 'Source Han Sans SC', 'Noto Sans SC', 'SimSun', sans-serif;
    overflow: hidden;
    page-break-after: always;
    break-after: page;
}
.d2-page:last-child {
    page-break-after: auto;
    break-after: auto;
}
.d2-main {
    flex: 1 1 auto;
    min-height: 0;
    padding: 28px 44px 16px 44px;
    display: flex;
    flex-direction: column;
}
.d2-footer {
    flex: 0 0 108px;
    height: 108px;
    background: #E52320;
    color: #FFFFFF;
    padding: 0 44px;
    display: flex;
    justify-content: space-between;
    align-items: center;
}
"""


def render_benefit_schedule_html(
    draft_fields: dict[str, Any],
    template_config: dict[str, Any] | None = None,
    render_context: dict[str, Any] | None = None,
    resolved_assets: dict[str, str] | None = None,
    db: Any = None,
) -> str:
    """Renders a standalone full HTML document for the Benefits & Endorsements Schedule."""
    is_sample = bool((render_context or {}).get("is_sample"))
    quote_ref = _extract_field(draft_fields, ("quotation_reference", "quotation_ref", "quote_ref"), "QT-PREVIEW" if is_sample else "").rstrip(" -:_/")
    pages = render_design2_schedule_pages(
        draft_fields=draft_fields,
        template_config=template_config,
        render_context=render_context,
        resolved_assets=resolved_assets,
        db=db,
        start_page_num=1,
    )
    pages_html = "\n".join(pages)
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>Benefits & Endorsements Schedule - {escape(quote_ref)}</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Noto+Sans+SC:wght@300;400;500;700;900&display=swap" rel="stylesheet">
<style>
@page {{ size: 794px 1123px; margin: 0; }}
* {{ box-sizing: border-box; -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
body {{
    margin: 0;
    padding: 0;
    width: 794px;
    font-family: 'Helvetica', 'Helvetica Light', -apple-system, BlinkMacSystemFont, Arial, 'Source Han Sans CN', 'Source Han Sans SC', 'Noto Sans SC', 'SimSun', sans-serif;
    color: #0F172A;
    background: #FFFFFF;
}}
.d2-page {{
    width: 794px;
    height: 1123px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    background: #FFFFFF;
    color: #0F172A;
    font-family: 'Helvetica', 'Helvetica Light', -apple-system, BlinkMacSystemFont, Arial, 'Source Han Sans CN', 'Source Han Sans SC', 'Noto Sans SC', 'SimSun', sans-serif;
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
    padding: 28px 44px 16px 44px;
    display: flex;
    flex-direction: column;
}}
.d2-footer {{
    flex: 0 0 108px;
    height: 108px;
    background: #E52320;
    color: #FFFFFF;
    padding: 0 44px;
    display: flex;
    justify-content: space-between;
    align-items: center;
}}
</style>
</head>
<body>
{pages_html}
</body>
</html>"""
