"""Per-comparison confirmed WhatsApp teaser locking, studio bootstrap, and quick copy."""

from __future__ import annotations

from copy import deepcopy
from typing import Any, Callable

from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.core.audit import record_audit_event
from app.domain.motor.money import ZERO, q2, to_decimal
from app.models.tables import (
    InsuranceTenure,
    TenureWhatsAppTeaser,
    User,
    WhatsAppTeaserTemplate,
    utcnow,
)
from app.services.marketing_comparison.whatsapp_teaser_factpack import (
    ALLOWED_TEMPLATE_TOKENS,
    BUILTIN_TEASER_STYLES,
    build_teaser_fact_pack,
    normalize_pricing_precision,
    normalize_teaser_options,
    verify_teaser_numbers,
)
from app.services.marketing_comparison.whatsapp_teaser_renderer import (
    render_blueprint,
    render_builtin_teaser,
)
from app.services.marketing_comparison.whatsapp_teaser_store import (
    list_whatsapp_teaser_templates,
    render_teaser_for_comparison,
    resolve_default_template,
)


def _serialize_confirmed_teaser(
    row: TenureWhatsAppTeaser,
    current_fact_pack: dict[str, Any],
    db: Session,
) -> dict[str, Any]:
    confirmer_name: str | None = None
    if row.confirmed_by_user_id:
        u = db.get(User, row.confirmed_by_user_id)
        confirmer_name = u.name if u else None
    is_stale = bool(row.pricing_fingerprint != current_fact_pack["pricing_fingerprint"])
    return {
        "tenure_id": row.tenure_id,
        "teaser_text": row.teaser_text,
        "quote_mode": row.quote_mode,
        "selected_entry_ids": list(row.selected_entry_ids or []),
        "template_id": row.template_id,
        "builtin_style_id": row.builtin_style_id,
        "options_snapshot": dict(row.options_snapshot or {}),
        "pricing_fingerprint": row.pricing_fingerprint,
        "source_mode": row.source_mode,
        "confirmed_by_user_id": row.confirmed_by_user_id,
        "confirmed_by_name": confirmer_name,
        "confirmed_at": row.confirmed_at.isoformat() if row.confirmed_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
        "is_stale": is_stale,
    }


def get_confirmed_tenure_teaser(
    db: Session,
    tenure_id: str,
    comparison_data: dict[str, Any],
) -> dict[str, Any] | None:
    """Fetch confirmed WhatsApp teaser for a comparison ledger with stale-price check."""
    row = db.get(TenureWhatsAppTeaser, tenure_id)
    if not row:
        return None
    sel_ids = [str(x) for x in (row.selected_entry_ids or []) if x]
    snap_precision = normalize_pricing_precision((row.options_snapshot or {}).get("pricing_precision"))
    fp_pack = build_teaser_fact_pack(
        comparison_data,
        selected_entry_ids=sel_ids or None,
        pricing_precision=snap_precision,
    )
    return _serialize_confirmed_teaser(row, fp_pack, db)


def confirm_tenure_whatsapp_teaser(
    db: Session,
    user: User,
    tenure_id: str,
    comparison_data: dict[str, Any],
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Lock/confirm a generated WhatsApp teaser for a comparison until user generates a new one."""
    tenure = db.get(InsuranceTenure, tenure_id)
    if not tenure:
        raise ValueError(f"Tenure {tenure_id} not found")

    teaser_text = str(payload.get("teaser_text") or "").strip()
    if not teaser_text:
        raise ValueError("Teaser text cannot be empty.")

    sel_ids = [str(x) for x in (payload.get("selected_entry_ids") or []) if x]
    norm_opts = normalize_teaser_options(payload.get("options"))
    fact_pack = build_teaser_fact_pack(
        comparison_data,
        selected_entry_ids=sel_ids or None,
        pricing_precision=norm_opts["pricing_precision"],
    )
    resolved_ids = [e["id"] for e in fact_pack["entries"]]
    quote_mode = fact_pack["quote_mode"]

    template_id = payload.get("template_id")
    if template_id:
        tpl = db.get(WhatsAppTeaserTemplate, str(template_id))
        if tpl and tpl.deleted_at is None:
            tpl.usage_count = int(tpl.usage_count or 0) + 1
        else:
            template_id = None

    source_mode = str(payload.get("source_mode") or "deterministic")
    if source_mode not in {"deterministic", "ai", "manual_edit", "saved_template"}:
        source_mode = "deterministic"

    row = db.get(TenureWhatsAppTeaser, tenure_id)
    now = utcnow()
    if row is None:
        row = TenureWhatsAppTeaser(
            tenure_id=tenure_id,
            teaser_text=teaser_text,
            quote_mode=quote_mode,
            selected_entry_ids=resolved_ids,
            template_id=template_id,
            builtin_style_id=payload.get("builtin_style_id"),
            options_snapshot=normalize_teaser_options(payload.get("options")),
            pricing_fingerprint=fact_pack["pricing_fingerprint"],
            source_mode=source_mode,
            confirmed_by_user_id=user.id,
            confirmed_at=now,
            updated_at=now,
        )
        db.add(row)
    else:
        row.teaser_text = teaser_text
        row.quote_mode = quote_mode
        row.selected_entry_ids = resolved_ids
        flag_modified(row, "selected_entry_ids")
        row.template_id = template_id
        row.builtin_style_id = payload.get("builtin_style_id")
        row.options_snapshot = normalize_teaser_options(payload.get("options"))
        flag_modified(row, "options_snapshot")
        row.pricing_fingerprint = fact_pack["pricing_fingerprint"]
        row.source_mode = source_mode
        row.confirmed_by_user_id = user.id
        row.confirmed_at = now
        row.updated_at = now

    tenure.last_activity_at = now
    record_audit_event(
        db,
        user.id,
        "comparison.whatsapp_teaser.confirm",
        "insurance_tenure",
        tenure_id,
        {
            "quote_mode": quote_mode,
            "entry_count": len(resolved_ids),
            "template_id": template_id,
            "source_mode": source_mode,
        },
    )
    db.commit()
    db.refresh(row)
    return _serialize_confirmed_teaser(row, fact_pack, db)


def clear_confirmed_tenure_whatsapp_teaser(
    db: Session,
    user: User,
    tenure_id: str,
) -> dict[str, Any]:
    """Unlock/clear the confirmed WhatsApp teaser for a comparison ledger."""
    row = db.get(TenureWhatsAppTeaser, tenure_id)
    if row is not None:
        db.delete(row)
        record_audit_event(
            db,
            user.id,
            "comparison.whatsapp_teaser.clear",
            "insurance_tenure",
            tenure_id,
            {},
        )
        db.commit()
    return {"status": "cleared", "tenure_id": tenure_id}


def get_whatsapp_teaser_studio_state(
    db: Session,
    user: User,
    tenure_id: str,
    get_comparison_fn: Callable[[Session, str], dict[str, Any]],
    *,
    initial_session_id: str | None = None,
    pricing_precision: str | None = None,
) -> dict[str, Any]:
    """Pure read-only bootstrap payload for the WhatsApp Teaser Studio."""
    norm_precision = normalize_pricing_precision(pricing_precision)
    data = get_comparison_fn(db, tenure_id)
    tenure = data.get("tenure") or {}
    all_entries = list(data.get("entries") or [])
    visible_entries = [e for e in all_entries if not e.get("is_hidden")]
    if not visible_entries and all_entries:
        visible_entries = list(all_entries)

    initial_selected_ids: list[str] | None = None
    if initial_session_id:
        matched = [
            str(e["id"])
            for e in visible_entries
            if e.get("session_id") == initial_session_id and e.get("id")
        ]
        if matched:
            initial_selected_ids = matched

    confirmed = get_confirmed_tenure_teaser(db, tenure_id, data)
    templates = list_whatsapp_teaser_templates(db, user)

    target_ids = initial_selected_ids or (
        confirmed["selected_entry_ids"] if (confirmed and not initial_session_id and confirmed.get("selected_entry_ids")) else None
    )
    active_precision = (
        normalize_pricing_precision((confirmed.get("options_snapshot") or {}).get("pricing_precision"))
        if (confirmed and not initial_session_id and not pricing_precision)
        else norm_precision
    )
    fact_pack = build_teaser_fact_pack(
        data,
        selected_entry_ids=target_ids,
        pricing_precision=active_precision,
    )
    default_tpl = resolve_default_template(db, user, fact_pack["quote_mode"])

    if confirmed and not initial_session_id:
        conf_opts = normalize_teaser_options(confirmed.get("options_snapshot"))
        conf_fp_pack = build_teaser_fact_pack(
            data,
            selected_entry_ids=target_ids,
            pricing_precision=conf_opts["pricing_precision"],
        )
        initial_render = {
            "teaser_text": confirmed["teaser_text"],
            "quote_mode": confirmed["quote_mode"],
            "selected_entry_ids": confirmed["selected_entry_ids"],
            "template_id": confirmed["template_id"],
            "builtin_style_id": confirmed["builtin_style_id"],
            "options": conf_opts,
            "pricing_fingerprint": confirmed["pricing_fingerprint"],
            "source_mode": confirmed["source_mode"],
            "ai_used": confirmed["source_mode"] == "ai",
            "ai_fallback_reason": None,
            **verify_teaser_numbers(confirmed["teaser_text"], conf_fp_pack),
        }
    else:
        init_opts_override: dict[str, Any] = {"pricing_precision": norm_precision}
        if initial_session_id:
            init_opts_override["cta_mode"] = "pdf_attached"
        if default_tpl and default_tpl.style_config:
            init_opts_override = {**dict(default_tpl.style_config), **init_opts_override}
        initial_render = render_teaser_for_comparison(
            db,
            user,
            data,
            selected_entry_ids=target_ids,
            template_id=default_tpl.id if default_tpl else None,
            builtin_style_id=None if default_tpl else "executive_points",
            options=init_opts_override,
            use_ai=False,
        )

    sub_info = tenure.get("subagent") or {}
    subagent_wa = sub_info.get("whatsapp_number") if sub_info.get("mode") == "subagent" else None
    client_phone = tenure.get("phone")

    from decimal import Decimal
    from datetime import datetime as _dt

    plate_disp = (tenure.get("vehicle_no") or "").strip() or "-"
    owner_disp = (tenure.get("customer_name") or "").strip() or "-"
    ic_disp = (tenure.get("formatted_ic") or tenure.get("ic_no") or "").strip() or "-"
    cov_end_raw = tenure.get("coverage_end_date")
    expiry_fmt = ""
    if cov_end_raw:
        try:
            dt_end = _dt.fromisoformat(str(cov_end_raw).replace("Z", "+00:00"))
            expiry_fmt = dt_end.strftime("%d/%m/%Y")
        except Exception:
            pass
    if not expiry_fmt:
        cp_fmt = str(tenure.get("coverage_period_formatted") or "")
        if " - " in cp_fmt:
            expiry_fmt = cp_fmt.split(" - ", 1)[-1].strip()
    expiry_fmt = expiry_fmt or "-"

    rt_12m = q2(to_decimal(tenure.get("road_tax"), ZERO))
    rt_6m = q2(rt_12m / Decimal("2"))

    def _build_rt_msg(period_label: str, est_amount: Decimal | None) -> str:
        lines = [
            f"Vehicle Registration Number : {plate_disp}",
            f"Vehicle Owner Name : {owner_disp}",
            f"Vehicle Owner ID : {ic_disp}",
            f"Insurance Expiry : {expiry_fmt}",
            f"Roadtax for {period_label}",
        ]
        if est_amount is not None and est_amount > ZERO:
            lines.append(f"Estimated Roadtax RM{est_amount:.2f}")
        return "\n".join(lines)

    roadtax_presets = {
        "12m": _build_rt_msg("12 months", rt_12m),
        "6m": _build_rt_msg("6 months", rt_6m),
        "max": _build_rt_msg("Maximum Period", None),
    }

    return {
        "tenure": {
            "id": tenure.get("id") or tenure_id,
            "vehicle_no": tenure.get("vehicle_no") or "",
            "customer_name": tenure.get("customer_name") or "",
            "customer_ic_no": ic_disp if ic_disp != "-" else "",
            "vehicle_model": tenure.get("vehicle_model") or "Motor Vehicle",
            "engine_cc": tenure.get("engine_cc") or "",
            "coverage_end_date": cov_end_raw,
            "insurance_expiry_formatted": expiry_fmt if expiry_fmt != "-" else "",
            "coverage_period_formatted": tenure.get("coverage_period_formatted") or "",
            "ncd_percentage": tenure.get("ncd_percentage"),
            "fixed_costs_total": q2(to_decimal(tenure.get("fixed_costs_total"), ZERO)),
            "road_tax": rt_12m,
            "road_tax_12m": rt_12m,
            "road_tax_6m": rt_6m,
            "runner_fee": q2(to_decimal(tenure.get("runner_fee"), ZERO)),
            "include_road_tax": bool(tenure.get("include_road_tax", True)),
            "include_runner_fee": bool(tenure.get("include_runner_fee", True)),
        },
        "roadtax_presets": roadtax_presets,
        "whatsapp_contacts": {
            "client_name": tenure.get("customer_name") or "",
            "client_phone": client_phone,
            "subagent_name": sub_info.get("subagent_name") if sub_info.get("mode") == "subagent" else None,
            "subagent_whatsapp": subagent_wa,
        },
        "entries": [
            {
                "id": e["id"],
                "session_id": e["session_id"],
                "company_name": e["company_name"],
                "display_company_name": e["display_company_name"],
                "is_recommended": e["is_recommended"],
                "sum_insured": q2(e["sum_insured"]),
                "valuation_type": e["valuation_type"],
                "final_payable": q2(e["final_payable"]),
                "has_discount": e["has_discount"],
                "discount_amount": q2(e["discount_amount"]),
                "has_no_perils_option": e["has_no_perils_option"],
                "no_perils_motor_premium": q2(e["no_perils_motor_premium"]) if e["no_perils_motor_premium"] is not None else None,
                "no_perils_final_payable": q2(e["no_perils_final_payable"]) if e["no_perils_final_payable"] is not None else None,
                "perils": e["perils"],
            }
            for e in build_teaser_fact_pack(data, selected_entry_ids=None, pricing_precision=norm_precision)["entries"]
        ],
        "all_entries_count": len(all_entries),
        "hidden_entries_count": sum(1 for e in all_entries if e.get("is_hidden")),
        "has_previous_policy": bool(fact_pack["prev_total_payable"] > ZERO),
        "confirmed": confirmed,
        "builtin_styles": deepcopy(BUILTIN_TEASER_STYLES),
        "templates": templates,
        "allowed_tokens": deepcopy(ALLOWED_TEMPLATE_TOKENS),
        "resolved_default_template_id": default_tpl.id if default_tpl else None,
        "initial_render": initial_render,
    }


def get_quick_whatsapp_teaser(
    db: Session,
    tenure_id: str,
    get_comparison_fn: Callable[[Session, str], dict[str, Any]],
    user: User | None = None,
    pricing_precision: str | None = None,
) -> dict[str, Any]:
    """Read-only endpoint payload: returns confirmed teaser if locked, else default template render."""
    data = get_comparison_fn(db, tenure_id)
    confirmed = get_confirmed_tenure_teaser(db, tenure_id, data)
    if confirmed:
        return {
            "status": "success",
            "teaser_text": confirmed["teaser_text"],
            "is_confirmed": True,
            "is_stale": confirmed["is_stale"],
            "confirmed_at": confirmed["confirmed_at"],
            "quote_mode": confirmed["quote_mode"],
            "template_id": confirmed["template_id"],
        }

    norm_precision = normalize_pricing_precision(pricing_precision)
    fact_pack = build_teaser_fact_pack(data, pricing_precision=norm_precision)
    default_tpl = resolve_default_template(db, user, fact_pack["quote_mode"])
    if default_tpl:
        tpl_opts = {**(default_tpl.style_config or {}), "pricing_precision": norm_precision}
        text = render_blueprint(
            default_tpl.template_body,
            default_tpl.entry_block_body or "",
            fact_pack,
            tpl_opts,
        )
        tpl_id = default_tpl.id
    else:
        text = render_builtin_teaser(fact_pack, {"format": "executive_points", "pricing_precision": norm_precision})
        tpl_id = None

    return {
        "status": "success",
        "teaser_text": text,
        "is_confirmed": False,
        "is_stale": False,
        "confirmed_at": None,
        "quote_mode": fact_pack["quote_mode"],
        "template_id": tpl_id,
    }
