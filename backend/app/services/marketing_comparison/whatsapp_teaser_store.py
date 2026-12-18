"""Database persistence for WhatsApp teaser templates and per-comparison confirmed locking."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.core.audit import record_audit_event
from app.models.enums import Role
from app.models.tables import (
    User,
    WhatsAppTeaserTemplate,
    new_id,
)
from app.services.marketing_comparison.whatsapp_teaser_ai import generate_ai_teaser
from app.services.marketing_comparison.whatsapp_teaser_factpack import (
    BUILTIN_STYLE_MAP,
    build_teaser_fact_pack,
    normalize_pricing_precision,
    normalize_teaser_options,
    verify_teaser_numbers,
)
from app.services.marketing_comparison.whatsapp_teaser_renderer import (
    render_blueprint,
    render_builtin_teaser,
)


def _serialize_template(row: WhatsAppTeaserTemplate, current_user_id: str | None = None) -> dict[str, Any]:
    return {
        "id": row.id,
        "name": row.name,
        "description": row.description,
        "quote_mode": row.quote_mode,
        "scope": row.scope,
        "created_by_user_id": row.created_by_user_id,
        "is_owner": bool(current_user_id and row.created_by_user_id == current_user_id),
        "is_default_single": bool(row.is_default_single),
        "is_default_multi": bool(row.is_default_multi),
        "render_mode": row.render_mode,
        "template_body": row.template_body,
        "entry_block_body": row.entry_block_body or "",
        "style_config": dict(row.style_config or {}),
        "example_output": row.example_output,
        "usage_count": int(row.usage_count or 0),
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


def list_whatsapp_teaser_templates(db: Session, user: User) -> list[dict[str, Any]]:
    """Return all active team templates + current user's personal templates."""
    rows = list(
        db.scalars(
            select(WhatsAppTeaserTemplate)
            .where(
                WhatsAppTeaserTemplate.deleted_at.is_(None),
                or_(
                    WhatsAppTeaserTemplate.scope == "team",
                    WhatsAppTeaserTemplate.created_by_user_id == user.id,
                ),
            )
            .order_by(
                WhatsAppTeaserTemplate.is_default_multi.desc(),
                WhatsAppTeaserTemplate.is_default_single.desc(),
                WhatsAppTeaserTemplate.usage_count.desc(),
                WhatsAppTeaserTemplate.created_at.desc(),
            )
        ).all()
    )
    return [_serialize_template(r, user.id) for r in rows]


def resolve_default_template(
    db: Session,
    user: User | None,
    quote_mode: str,
) -> WhatsAppTeaserTemplate | None:
    """Resolve active default template for `single` or `multi` mode (Personal > Team > None)."""
    col = (
        WhatsAppTeaserTemplate.is_default_single
        if quote_mode == "single"
        else WhatsAppTeaserTemplate.is_default_multi
    )
    if user is not None:
        personal = db.scalars(
            select(WhatsAppTeaserTemplate)
            .where(
                WhatsAppTeaserTemplate.deleted_at.is_(None),
                WhatsAppTeaserTemplate.scope == "personal",
                WhatsAppTeaserTemplate.created_by_user_id == user.id,
                col.is_(True),
            )
            .limit(1)
        ).first()
        if personal:
            return personal

    return db.scalars(
        select(WhatsAppTeaserTemplate)
        .where(
            WhatsAppTeaserTemplate.deleted_at.is_(None),
            WhatsAppTeaserTemplate.scope == "team",
            col.is_(True),
        )
        .limit(1)
    ).first()


def _clear_conflicting_defaults(
    db: Session,
    *,
    scope: str,
    owner_user_id: str | None,
    clear_single: bool,
    clear_multi: bool,
    exclude_id: str | None = None,
) -> None:
    if not clear_single and not clear_multi:
        return
    stmt = select(WhatsAppTeaserTemplate).where(
        WhatsAppTeaserTemplate.deleted_at.is_(None),
        WhatsAppTeaserTemplate.scope == scope,
    )
    if scope == "personal":
        stmt = stmt.where(WhatsAppTeaserTemplate.created_by_user_id == owner_user_id)
    if exclude_id:
        stmt = stmt.where(WhatsAppTeaserTemplate.id != exclude_id)

    for row in db.scalars(stmt).all():
        if clear_single and row.is_default_single:
            row.is_default_single = False
        if clear_multi and row.is_default_multi:
            row.is_default_multi = False
    db.flush()


def create_whatsapp_teaser_template(
    db: Session,
    user: User,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Create a reusable cross-ledger WhatsApp teaser template."""
    name = str(payload.get("name") or "").strip()
    if not name:
        raise ValueError("Template name is required.")
    if len(name) > 80:
        raise ValueError("Template name must be 80 characters or fewer.")

    template_body = str(payload.get("template_body") or "").strip()
    if not template_body:
        raise ValueError("Template body cannot be empty.")

    quote_mode = str(payload.get("quote_mode") or "both").strip()
    if quote_mode not in {"single", "multi", "both"}:
        raise ValueError("Invalid quote_mode. Use 'single', 'multi', or 'both'.")

    scope = str(payload.get("scope") or "team").strip()
    if scope not in {"personal", "team"}:
        raise ValueError("Invalid scope. Use 'personal' or 'team'.")

    render_mode = str(payload.get("render_mode") or "hybrid").strip()
    if render_mode not in {"deterministic", "ai_styled", "hybrid"}:
        render_mode = "hybrid"

    is_def_single = bool(payload.get("is_default_single", False))
    is_def_multi = bool(payload.get("is_default_multi", False))
    if quote_mode == "single":
        is_def_multi = False
    elif quote_mode == "multi":
        is_def_single = False

    _clear_conflicting_defaults(
        db,
        scope=scope,
        owner_user_id=user.id,
        clear_single=is_def_single,
        clear_multi=is_def_multi,
    )

    row = WhatsAppTeaserTemplate(
        id=new_id(),
        name=name,
        description=(str(payload.get("description") or "").strip()[:240] or None),
        quote_mode=quote_mode,
        scope=scope,
        created_by_user_id=user.id,
        is_default_single=is_def_single,
        is_default_multi=is_def_multi,
        render_mode=render_mode,
        template_body=template_body,
        entry_block_body=str(payload.get("entry_block_body") or "").strip(),
        style_config=normalize_teaser_options(payload.get("style_config")),
        example_output=(str(payload.get("example_output") or "").strip() or None),
        usage_count=0,
    )
    db.add(row)
    record_audit_event(
        db,
        user.id,
        "whatsapp_teaser_template.create",
        "whatsapp_teaser_template",
        row.id,
        {"name": row.name, "scope": row.scope, "quote_mode": row.quote_mode},
    )
    db.commit()
    db.refresh(row)
    return _serialize_template(row, user.id)


def _assert_can_modify_template(row: WhatsAppTeaserTemplate, user: User) -> None:
    if row.scope == "personal" and row.created_by_user_id != user.id:
        raise PermissionError("You can only modify your own personal templates.")
    if row.scope == "team" and row.created_by_user_id not in {None, user.id}:
        if user.role not in {Role.DEV.value, Role.ADMIN.value, Role.STAFF.value}:
            raise PermissionError("Insufficient permissions to edit team template.")


def update_whatsapp_teaser_template(
    db: Session,
    user: User,
    template_id: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Update a saved WhatsApp teaser template."""
    row = db.get(WhatsAppTeaserTemplate, template_id)
    if not row or row.deleted_at is not None:
        raise KeyError("WhatsApp teaser template not found.")
    _assert_can_modify_template(row, user)

    if "name" in payload and payload["name"] is not None:
        name = str(payload["name"]).strip()
        if not name or len(name) > 80:
            raise ValueError("Template name must be between 1 and 80 characters.")
        row.name = name
    if "description" in payload:
        row.description = str(payload["description"] or "").strip()[:240] or None
    if "quote_mode" in payload and payload["quote_mode"] is not None:
        qm = str(payload["quote_mode"]).strip()
        if qm not in {"single", "multi", "both"}:
            raise ValueError("Invalid quote_mode.")
        row.quote_mode = qm
    if "scope" in payload and payload["scope"] is not None:
        sc = str(payload["scope"]).strip()
        if sc not in {"personal", "team"}:
            raise ValueError("Invalid scope.")
        row.scope = sc
    if "render_mode" in payload and payload["render_mode"] is not None:
        rm = str(payload["render_mode"]).strip()
        if rm in {"deterministic", "ai_styled", "hybrid"}:
            row.render_mode = rm
    if "template_body" in payload and payload["template_body"] is not None:
        tb = str(payload["template_body"]).strip()
        if not tb:
            raise ValueError("Template body cannot be empty.")
        row.template_body = tb
    if "entry_block_body" in payload and payload["entry_block_body"] is not None:
        row.entry_block_body = str(payload["entry_block_body"]).strip()
    if "style_config" in payload and payload["style_config"] is not None:
        row.style_config = normalize_teaser_options(payload["style_config"])
        flag_modified(row, "style_config")
    if "example_output" in payload:
        row.example_output = str(payload["example_output"] or "").strip() or None

    next_single = bool(payload["is_default_single"]) if "is_default_single" in payload else bool(row.is_default_single)
    next_multi = bool(payload["is_default_multi"]) if "is_default_multi" in payload else bool(row.is_default_multi)
    if row.quote_mode == "single":
        next_multi = False
    elif row.quote_mode == "multi":
        next_single = False

    _clear_conflicting_defaults(
        db,
        scope=row.scope,
        owner_user_id=row.created_by_user_id,
        clear_single=next_single,
        clear_multi=next_multi,
        exclude_id=row.id,
    )
    row.is_default_single = next_single
    row.is_default_multi = next_multi

    record_audit_event(
        db,
        user.id,
        "whatsapp_teaser_template.update",
        "whatsapp_teaser_template",
        row.id,
        {"name": row.name, "scope": row.scope},
    )
    db.commit()
    db.refresh(row)
    return _serialize_template(row, user.id)


def delete_whatsapp_teaser_template(db: Session, user: User, template_id: str) -> dict[str, Any]:
    """Soft-delete a saved WhatsApp teaser template."""
    row = db.get(WhatsAppTeaserTemplate, template_id)
    if not row or row.deleted_at is not None:
        raise KeyError("WhatsApp teaser template not found.")
    _assert_can_modify_template(row, user)

    row.is_default_single = False
    row.is_default_multi = False
    row.mark_deleted(0)
    record_audit_event(
        db,
        user.id,
        "whatsapp_teaser_template.delete",
        "whatsapp_teaser_template",
        row.id,
        {"name": row.name},
    )
    db.commit()
    return {"status": "deleted", "id": row.id}


def render_teaser_for_comparison(
    db: Session,
    user: User | None,
    comparison_data: dict[str, Any],
    *,
    selected_entry_ids: list[str] | None = None,
    template_id: str | None = None,
    builtin_style_id: str | None = None,
    options: dict[str, Any] | None = None,
    use_ai: bool = False,
    instruction: str = "",
    current_draft: str | None = None,
    previous_variants: list[str] | None = None,
    regenerate: bool = False,
) -> dict[str, Any]:
    """Render a WhatsApp teaser deterministically or via AI Stylist for any comparison ledger."""
    template_row: WhatsAppTeaserTemplate | None = None
    if template_id:
        cand = db.get(WhatsAppTeaserTemplate, template_id)
        if not cand or cand.deleted_at is not None:
            raise ValueError("Selected WhatsApp teaser template was not found.")
        if cand.scope == "personal" and user is not None and cand.created_by_user_id != user.id:
            raise PermissionError("Cannot use another user's personal template.")
        template_row = cand

    merged_opts = dict(options or {})
    if template_row is not None and not options:
        merged_opts = dict(template_row.style_config or {})
    elif builtin_style_id and builtin_style_id in BUILTIN_STYLE_MAP:
        style_def = BUILTIN_STYLE_MAP[builtin_style_id]["default_options"]
        merged_opts = {**style_def, **merged_opts, "format": builtin_style_id}

    norm_opts = normalize_teaser_options(merged_opts)
    pricing_precision = normalize_pricing_precision(norm_opts.get("pricing_precision"))
    fact_pack = build_teaser_fact_pack(
        comparison_data,
        selected_entry_ids=selected_entry_ids,
        pricing_precision=pricing_precision,
    )

    if template_row is not None:
        deterministic_text = render_blueprint(
            template_row.template_body,
            template_row.entry_block_body or "",
            fact_pack,
            norm_opts,
        )
        example_out = template_row.example_output
    else:
        deterministic_text = render_builtin_teaser(fact_pack, norm_opts)
        example_out = None

    style_adapted = False
    if template_row is not None and options:
        tpl_opts = normalize_teaser_options(template_row.style_config)
        style_adapted = any(
            norm_opts.get(k) != tpl_opts.get(k)
            for k in ("language", "tone", "audience")
        )

    should_ai = bool(use_ai or regenerate or instruction.strip() or norm_opts.get("custom_instruction") or style_adapted)
    if template_row is not None and template_row.render_mode == "ai_styled" and not current_draft:
        should_ai = True

    if should_ai:
        eff_instruction = instruction.strip()
        if style_adapted and not eff_instruction:
            eff_instruction = (
                f"Adapt this saved template message into language={norm_opts['language']}, "
                f"tone={norm_opts['tone']}, audience={norm_opts['audience']} while preserving its structure and exact RM figures."
            )
        fallback_candidate = (
            render_builtin_teaser(fact_pack, norm_opts)
            if (style_adapted and template_row is not None)
            else deterministic_text
        )
        ai_res = generate_ai_teaser(
            fact_pack,
            options=norm_opts,
            instruction=eff_instruction,
            current_draft=current_draft or deterministic_text,
            example_output=example_out,
            previous_variants=previous_variants,
            regenerate=regenerate,
            actor_user_id=user.id if user else None,
            fallback_text=fallback_candidate,
        )
        final_text = ai_res["teaser_text"]
        math_verified = ai_res["math_verified"]
        math_warnings = ai_res["math_warnings"]
        ai_used = ai_res["ai_used"]
        ai_fallback_reason = ai_res["ai_fallback_reason"]
        if style_adapted and not ai_used:
            ai_fallback_reason = "Adapted using built-in style for selected language/tone while AI is busy."
        source_mode = "ai" if ai_used else ("saved_template" if (template_row and not style_adapted) else "deterministic")
    else:
        final_text = deterministic_text
        ver = verify_teaser_numbers(final_text, fact_pack)
        math_verified = ver["math_verified"]
        math_warnings = ver["math_warnings"]
        ai_used = False
        ai_fallback_reason = None
        source_mode = "saved_template" if template_row else "deterministic"

    return {
        "teaser_text": final_text,
        "quote_mode": fact_pack["quote_mode"],
        "selected_entry_ids": [e["id"] for e in fact_pack["entries"]],
        "template_id": template_row.id if template_row else None,
        "builtin_style_id": None if template_row else norm_opts["format"],
        "options": norm_opts,
        "pricing_fingerprint": fact_pack["pricing_fingerprint"],
        "source_mode": source_mode,
        "ai_used": ai_used,
        "ai_fallback_reason": ai_fallback_reason,
        "math_verified": math_verified,
        "math_warnings": math_warnings,
    }
