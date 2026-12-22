"""Non-Motor Studio CRUD services for classes, template sections, and rows (`rl_nonmotor`)."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload
from sqlalchemy.orm.attributes import flag_modified

from app.core.errors import AppError
from app.non_motor.models import NonMotorClauseRule, NonMotorSession, utcnow
from app.non_motor.studio.studio_patterns_service import (
    serialize_insurer_profile,
    serialize_learned_pattern,
)
from app.non_motor.studio_models import (
    VALID_COMPARE_MODES,
    VALID_SECTION_KINDS,
    VALID_VALUE_TYPES,
    NonMotorInsuranceClass,
    NonMotorInsurerProfile,
    NonMotorLearnedPattern,
    NonMotorTemplateRow,
    NonMotorTemplateSection,
)


def slugify_key(raw: str, *, max_len: int = 64, fallback: str = "custom_item") -> str:
    """Create a deterministic snake_case slug/field_key without regex."""
    buf: list[str] = []
    prev_us = False
    for ch in str(raw or "").strip().lower():
        if ch.isalnum():
            buf.append(ch)
            prev_us = False
        elif not prev_us and buf:
            buf.append("_")
            prev_us = True
    clean = "".join(buf).strip("_")[:max_len]
    return clean or fallback


def _serialize_row(r: NonMotorTemplateRow) -> dict[str, Any]:
    return {
        "id": str(r.id), "section_id": str(r.section_id), "field_key": r.field_key, "label": r.label,
        "value_type": r.value_type, "is_must_check": bool(r.is_must_check), "compare_mode": r.compare_mode,
        "hide_when_empty": bool(r.hide_when_empty), "ai_extraction_hint": r.ai_extraction_hint or "",
        "display_order": int(r.display_order or 0), "is_system": bool(r.is_system), "is_active": bool(r.is_active),
    }


def _serialize_section(s: NonMotorTemplateSection) -> dict[str, Any]:
    rows = sorted(s.rows or [], key=lambda x: (int(x.display_order or 0), x.field_key))
    return {
        "id": str(s.id), "class_id": str(s.class_id), "slug": s.slug, "title": s.title,
        "section_kind": s.section_kind, "display_order": int(s.display_order or 0),
        "default_collapsed": bool(s.default_collapsed), "is_active": bool(s.is_active),
        "rows": [_serialize_row(r) for r in rows],
    }


def _serialize_class(c: NonMotorInsuranceClass) -> dict[str, Any]:
    sections = sorted(c.sections or [], key=lambda x: (int(x.display_order or 0), x.slug))
    return {
        "id": str(c.id), "slug": c.slug, "name": c.name, "category_group": c.category_group,
        "description": c.description or "", "detection_hints": list(c.detection_hints or []),
        "is_active": bool(c.is_active), "display_order": int(c.display_order or 0),
        "sections": [_serialize_section(s) for s in sections],
    }


def list_studio_classes(db: Session) -> list[dict[str, Any]]:
    """Return all insurance classes with nested ordered sections and rows (read-only)."""
    stmt = (
        select(NonMotorInsuranceClass)
        .options(selectinload(NonMotorInsuranceClass.sections).selectinload(NonMotorTemplateSection.rows))
        .order_by(NonMotorInsuranceClass.display_order.asc(), NonMotorInsuranceClass.name.asc())
    )
    return [_serialize_class(c) for c in db.scalars(stmt).all()]


def get_studio_bootstrap(db: Session) -> dict[str, Any]:
    """Return full Non-Motor Studio payload (classes, clause rules, insurer profiles, learned patterns)."""
    classes = list_studio_classes(db)
    slug_by_id = {c["id"]: c["slug"] for c in classes}
    name_by_id = {c["id"]: c["name"] for c in classes}
    rules = list(db.scalars(select(NonMotorClauseRule).order_by(NonMotorClauseRule.code.asc())).all())
    profiles = list(db.scalars(select(NonMotorInsurerProfile).order_by(NonMotorInsurerProfile.name.asc())).all())
    patterns = list(db.scalars(select(NonMotorLearnedPattern).order_by(NonMotorLearnedPattern.created_at.desc())).all())
    prof_name_by_id = {str(p.id): p.name for p in profiles}
    return {
        "classes": classes,
        "clause_rules": [
            {
                "id": str(r.id), "class_id": str(r.class_id) if r.class_id else None,
                "class_slug": slug_by_id.get(str(r.class_id)) if r.class_id else None,
                "class_name": name_by_id.get(str(r.class_id), "Global") if r.class_id else "Global",
                "insurer_slug": r.insurer_slug, "code": r.code, "normalized_code": r.normalized_code,
                "aliases": list(r.aliases or []), "title": r.title, "charge_type": r.charge_type,
                "match_base_prefix": bool(r.match_base_prefix), "notes": r.notes or "", "is_active": bool(r.is_active),
            }
            for r in rules
        ],
        "insurer_profiles": [serialize_insurer_profile(p) for p in profiles],
        "learned_patterns": [
            serialize_learned_pattern(pt, prof_name_by_id.get(str(pt.insurer_profile_id)), name_by_id.get(str(pt.class_id)))
            for pt in patterns
        ],
    }


def _unique_slug(db: Session, model: Any, base_slug: str, scope_filter: Any = None, col_name: str = "slug") -> str:
    candidate = base_slug
    idx = 2
    col = getattr(model, col_name)
    while True:
        q = select(model.id).where(col == candidate)
        if scope_filter is not None:
            q = q.where(scope_filter)
        if db.scalar(q.limit(1)) is None:
            return candidate
        candidate = f"{base_slug[:58]}_{idx}"
        idx += 1


def create_insurance_class(
    db: Session, *, name: str, slug: str | None = None, category_group: str = "commercial",
    description: str = "", detection_hints: list[str] | None = None, display_order: int = 100,
) -> dict[str, Any]:
    """Create a new separated insurance class with an empty Identity/Financials base."""
    clean_name = name.strip()[:120]
    if not clean_name:
        raise AppError("Insurance class name is required.", 400)
    clean_slug = _unique_slug(db, NonMotorInsuranceClass, slugify_key(slug or clean_name, fallback="custom_class"))
    hints = [str(h).strip().lower() for h in (detection_hints or []) if str(h).strip()]
    cls_obj = NonMotorInsuranceClass(
        slug=clean_slug, name=clean_name, category_group=category_group.strip()[:60] or "commercial",
        description=description.strip(), detection_hints=hints, display_order=int(display_order), is_active=True,
    )
    db.add(cls_obj)
    db.flush()
    db.add(NonMotorTemplateSection(
        class_id=cls_obj.id, slug="core_details", title="Key Coverage Details",
        section_kind="scalar_fields", display_order=10, default_collapsed=False, is_active=True,
    ))
    db.commit()
    return get_studio_bootstrap(db)


def update_insurance_class(db: Session, class_id: str, patch: dict[str, Any]) -> dict[str, Any]:
    cls_obj = db.get(NonMotorInsuranceClass, class_id)
    if cls_obj is None:
        raise AppError("Insurance class not found.", 404)
    if "name" in patch and patch["name"] is not None:
        cls_obj.name = str(patch["name"]).strip()[:120] or cls_obj.name
    if "category_group" in patch and patch["category_group"] is not None:
        cls_obj.category_group = str(patch["category_group"]).strip()[:60] or cls_obj.category_group
    if "description" in patch and patch["description"] is not None:
        cls_obj.description = str(patch["description"]).strip()
    if "detection_hints" in patch and patch["detection_hints"] is not None:
        cls_obj.detection_hints = [str(h).strip().lower() for h in patch["detection_hints"] if str(h).strip()]
        flag_modified(cls_obj, "detection_hints")
    if "is_active" in patch and patch["is_active"] is not None:
        cls_obj.is_active = bool(patch["is_active"])
    if "display_order" in patch and patch["display_order"] is not None:
        cls_obj.display_order = int(patch["display_order"])
    cls_obj.updated_at = utcnow()
    db.commit()
    return get_studio_bootstrap(db)


def delete_insurance_class(db: Session, class_id: str) -> dict[str, Any]:
    cls_obj = db.get(NonMotorInsuranceClass, class_id)
    if cls_obj is None:
        raise AppError("Insurance class not found.", 404)
    active_sessions = db.scalars(select(NonMotorSession).where(NonMotorSession.deleted_at.is_(None))).all()
    if any(cls_obj.slug in (s.class_ids or []) or cls_obj.id in (s.class_ids or []) for s in active_sessions):
        raise AppError("Cannot delete a class currently used by active sessions. Deactivate it instead.", 409)
    db.delete(cls_obj)
    db.commit()
    return get_studio_bootstrap(db)


def create_template_section(
    db: Session, *, class_id: str, title: str, section_kind: str = "scalar_fields",
    default_collapsed: bool = False,
) -> dict[str, Any]:
    cls_obj = db.get(NonMotorInsuranceClass, class_id)
    if cls_obj is None:
        raise AppError("Insurance class not found.", 404)
    clean_kind = section_kind.strip().lower()
    if clean_kind not in VALID_SECTION_KINDS:
        raise AppError("Invalid section_kind.", 400)
    clean_title = title.strip()[:140]
    if not clean_title:
        raise AppError("Section title is required.", 400)
    slug = _unique_slug(db, NonMotorTemplateSection, slugify_key(clean_title, fallback="section"), NonMotorTemplateSection.class_id == class_id)
    existing = list(db.scalars(select(NonMotorTemplateSection.display_order).where(NonMotorTemplateSection.class_id == class_id)).all())
    next_order = (max(existing) + 10) if existing else 10
    db.add(NonMotorTemplateSection(
        class_id=class_id, slug=slug, title=clean_title, section_kind=clean_kind,
        display_order=next_order, default_collapsed=bool(default_collapsed), is_active=True,
    ))
    db.commit()
    return get_studio_bootstrap(db)


def update_template_section(db: Session, section_id: str, patch: dict[str, Any]) -> dict[str, Any]:
    sec = db.get(NonMotorTemplateSection, section_id)
    if sec is None:
        raise AppError("Template section not found.", 404)
    if "title" in patch and patch["title"] is not None:
        sec.title = str(patch["title"]).strip()[:140] or sec.title
    if "section_kind" in patch and patch["section_kind"] is not None:
        ck = str(patch["section_kind"]).strip().lower()
        if ck not in VALID_SECTION_KINDS:
            raise AppError("Invalid section_kind.", 400)
        sec.section_kind = ck
    if "default_collapsed" in patch and patch["default_collapsed"] is not None:
        sec.default_collapsed = bool(patch["default_collapsed"])
    if "is_active" in patch and patch["is_active"] is not None:
        sec.is_active = bool(patch["is_active"])
    sec.updated_at = utcnow()
    db.commit()
    return get_studio_bootstrap(db)


def delete_template_section(db: Session, section_id: str) -> dict[str, Any]:
    sec = db.get(NonMotorTemplateSection, section_id)
    if sec is None:
        raise AppError("Template section not found.", 404)
    db.delete(sec)
    db.commit()
    return get_studio_bootstrap(db)


def reorder_template_sections(db: Session, class_id: str, ordered_ids: list[str]) -> dict[str, Any]:
    sections = {str(s.id): s for s in db.scalars(select(NonMotorTemplateSection).where(NonMotorTemplateSection.class_id == class_id)).all()}
    for idx, sid in enumerate(ordered_ids, start=1):
        if sid in sections:
            sections[sid].display_order = idx * 10
            sections[sid].updated_at = utcnow()
    db.commit()
    return get_studio_bootstrap(db)


def create_template_row(
    db: Session, *, section_id: str, label: str, field_key: str | None = None,
    value_type: str = "text", is_must_check: bool = False, compare_mode: str = "semantic",
    hide_when_empty: bool = True, ai_extraction_hint: str = "",
) -> dict[str, Any]:
    sec = db.get(NonMotorTemplateSection, section_id)
    if sec is None:
        raise AppError("Template section not found.", 404)
    clean_label = label.strip()[:160]
    if not clean_label:
        raise AppError("Row label is required.", 400)
    vt = value_type.strip().lower()
    cm = compare_mode.strip().lower()
    if vt not in VALID_VALUE_TYPES:
        raise AppError("Invalid value_type.", 400)
    if cm not in VALID_COMPARE_MODES:
        raise AppError("Invalid compare_mode.", 400)
    fk = _unique_slug(db, NonMotorTemplateRow, slugify_key(field_key or clean_label, max_len=80, fallback="custom_field"), NonMotorTemplateRow.section_id == section_id, col_name="field_key")
    existing = list(db.scalars(select(NonMotorTemplateRow.display_order).where(NonMotorTemplateRow.section_id == section_id)).all())
    next_order = (max(existing) + 10) if existing else 10
    db.add(NonMotorTemplateRow(
        section_id=section_id, field_key=fk, label=clean_label, value_type=vt,
        is_must_check=bool(is_must_check), compare_mode=cm, hide_when_empty=bool(hide_when_empty),
        ai_extraction_hint=ai_extraction_hint.strip(), display_order=next_order, is_system=False, is_active=True,
    ))
    db.commit()
    return get_studio_bootstrap(db)


def update_template_row(db: Session, row_id: str, patch: dict[str, Any]) -> dict[str, Any]:
    row = db.get(NonMotorTemplateRow, row_id)
    if row is None:
        raise AppError("Template row not found.", 404)
    if "label" in patch and patch["label"] is not None:
        row.label = str(patch["label"]).strip()[:160] or row.label
    if "value_type" in patch and patch["value_type"] is not None:
        vt = str(patch["value_type"]).strip().lower()
        if vt not in VALID_VALUE_TYPES:
            raise AppError("Invalid value_type.", 400)
        row.value_type = vt
    if "compare_mode" in patch and patch["compare_mode"] is not None:
        cm = str(patch["compare_mode"]).strip().lower()
        if cm not in VALID_COMPARE_MODES:
            raise AppError("Invalid compare_mode.", 400)
        row.compare_mode = cm
    for bool_field in ("is_must_check", "hide_when_empty", "is_active"):
        if bool_field in patch and patch[bool_field] is not None:
            setattr(row, bool_field, bool(patch[bool_field]))
    if "ai_extraction_hint" in patch and patch["ai_extraction_hint"] is not None:
        row.ai_extraction_hint = str(patch["ai_extraction_hint"]).strip()
    row.updated_at = utcnow()
    db.commit()
    return get_studio_bootstrap(db)


def delete_template_row(db: Session, row_id: str) -> dict[str, Any]:
    row = db.get(NonMotorTemplateRow, row_id)
    if row is None:
        raise AppError("Template row not found.", 404)
    db.delete(row)
    db.commit()
    return get_studio_bootstrap(db)


def reorder_template_rows(db: Session, section_id: str, ordered_ids: list[str]) -> dict[str, Any]:
    rows = {str(r.id): r for r in db.scalars(select(NonMotorTemplateRow).where(NonMotorTemplateRow.section_id == section_id)).all()}
    for idx, rid in enumerate(ordered_ids, start=1):
        if rid in rows:
            rows[rid].display_order = idx * 10
            rows[rid].updated_at = utcnow()
    db.commit()
    return get_studio_bootstrap(db)
