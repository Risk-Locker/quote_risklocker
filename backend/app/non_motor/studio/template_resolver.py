"""Compose unified extraction/comparison blueprints across single or multi-class packages."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.non_motor.studio_models import NonMotorInsuranceClass, NonMotorTemplateSection

_UNIVERSAL_SECTION_SLUGS = frozenset({"identity", "financials"})


def resolve_blueprint_from_loaded_classes(
    loaded_classes: list[dict[str, Any]],
    class_slugs_or_ids: list[str],
) -> dict[str, Any]:
    """Pure in-memory blueprint composer from serialized Studio class dicts (zero DB coupling)."""
    wanted = [str(x).strip().lower() for x in (class_slugs_or_ids or []) if str(x).strip()]
    if not wanted or not loaded_classes:
        return {"classes": [], "sections": [], "must_check_keys": []}
    matched = [
        c for c in loaded_classes
        if c.get("is_active", True) and (str(c.get("slug") or "").lower() in wanted or str(c.get("id") or "").lower() in wanted)
    ]
    if not matched:
        return {"classes": [], "sections": [], "must_check_keys": []}

    universal_sections: list[dict[str, Any]] = []
    seen_universal: set[str] = set()
    class_sections: list[dict[str, Any]] = []
    must_check_keys: list[str] = []

    for c in matched:
        secs = sorted([s for s in (c.get("sections") or []) if s.get("is_active", True)], key=lambda s: (int(s.get("display_order") or 0), str(s.get("slug") or "")))
        for s in secs:
            rows = sorted([r for r in (s.get("rows") or []) if r.get("is_active", True)], key=lambda r: (int(r.get("display_order") or 0), str(r.get("field_key") or "")))
            s_rows = [
                {
                    "row_id": str(r["id"]) if r.get("id") else None,
                    "section_id": str(s["id"]) if s.get("id") else None,
                    "field_key": str(r["field_key"]), "label": str(r["label"]),
                    "value_type": str(r.get("value_type") or "text"),
                    "is_must_check": bool(r.get("is_must_check")),
                    "compare_mode": str(r.get("compare_mode") or "semantic"),
                    "hide_when_empty": bool(r.get("hide_when_empty", True)),
                    "ai_extraction_hint": str(r.get("ai_extraction_hint") or ""),
                    "is_active": bool(r.get("is_active", True)),
                    "class_slug": str(c["slug"]),
                }
                for r in rows
            ]
            s_slug = str(s.get("slug") or "")
            if s_slug in _UNIVERSAL_SECTION_SLUGS:
                if s_slug not in seen_universal:
                    seen_universal.add(s_slug)
                    universal_sections.append({
                        "section_id": str(s["id"]) if s.get("id") else None,
                        "slug": s_slug, "title": str(s["title"]),
                        "section_kind": str(s.get("section_kind") or "scalar_fields"),
                        "default_collapsed": bool(s.get("default_collapsed")),
                        "class_slug": "universal", "rows": s_rows,
                    })
                    for r in s_rows:
                        if r["is_must_check"] and r["field_key"] not in must_check_keys:
                            must_check_keys.append(r["field_key"])
                continue
            class_sections.append({
                "section_id": str(s["id"]) if s.get("id") else None,
                "slug": f"{c['slug']}:{s_slug}",
                "title": f"{c['name']} — {s['title']}" if len(matched) > 1 else str(s["title"]),
                "section_kind": str(s.get("section_kind") or "scalar_fields"),
                "default_collapsed": bool(s.get("default_collapsed")),
                "class_slug": str(c["slug"]), "rows": s_rows,
            })
            for r in s_rows:
                if r["is_must_check"] and r["field_key"] not in must_check_keys:
                    must_check_keys.append(r["field_key"])

    return {
        "classes": [{"id": str(c["id"]), "slug": str(c["slug"]), "name": str(c["name"])} for c in matched],
        "sections": [*universal_sections, *class_sections],
        "must_check_keys": must_check_keys,
    }


def resolve_blueprint_for_classes(
    db: Session,
    class_slugs_or_ids: list[str],
) -> dict[str, Any]:
    """Return ordered, deduplicated sections & rows for one or more active insurance classes (read-only)."""
    wanted = [str(x).strip().lower() for x in (class_slugs_or_ids or []) if str(x).strip()]
    stmt = (
        select(NonMotorInsuranceClass)
        .options(selectinload(NonMotorInsuranceClass.sections).selectinload(NonMotorTemplateSection.rows))
        .where(NonMotorInsuranceClass.is_active.is_(True))
        .order_by(NonMotorInsuranceClass.display_order.asc())
    )
    all_classes = list(db.scalars(stmt).all())
    matched = [
        c for c in all_classes
        if c.slug.lower() in wanted or str(c.id).lower() in wanted
    ]
    if not matched:
        return {"classes": [], "sections": [], "must_check_keys": []}

    universal_sections: list[dict[str, Any]] = []
    seen_universal_keys: set[str] = set()
    class_sections: list[dict[str, Any]] = []
    must_check_keys: list[str] = []

    for cls_obj in matched:
        ordered_secs = sorted(
            [s for s in (cls_obj.sections or []) if s.is_active],
            key=lambda s: (int(s.display_order or 0), s.slug),
        )
        for sec in ordered_secs:
            active_rows = sorted(
                [r for r in (sec.rows or []) if r.is_active],
                key=lambda r: (int(r.display_order or 0), r.field_key),
            )
            serialized_rows = [
                {
                    "row_id": str(r.id),
                    "section_id": str(sec.id),
                    "field_key": r.field_key,
                    "label": r.label,
                    "value_type": r.value_type,
                    "is_must_check": bool(r.is_must_check),
                    "compare_mode": r.compare_mode,
                    "hide_when_empty": bool(r.hide_when_empty),
                    "ai_extraction_hint": r.ai_extraction_hint or "",
                    "is_active": bool(r.is_active),
                    "class_slug": cls_obj.slug,
                }
                for r in active_rows
            ]
            if sec.slug in _UNIVERSAL_SECTION_SLUGS:
                if sec.slug not in seen_universal_keys:
                    seen_universal_keys.add(sec.slug)
                    universal_sections.append({
                        "section_id": str(sec.id),
                        "slug": sec.slug, "title": sec.title, "section_kind": sec.section_kind,
                        "default_collapsed": bool(sec.default_collapsed), "class_slug": "universal",
                        "rows": serialized_rows,
                    })
                    for r in serialized_rows:
                        if r["is_must_check"] and r["field_key"] not in must_check_keys:
                            must_check_keys.append(r["field_key"])
                continue
            class_sections.append({
                "section_id": str(sec.id),
                "slug": f"{cls_obj.slug}:{sec.slug}",
                "title": f"{cls_obj.name} — {sec.title}" if len(matched) > 1 else sec.title,
                "section_kind": sec.section_kind,
                "default_collapsed": bool(sec.default_collapsed),
                "class_slug": cls_obj.slug,
                "rows": serialized_rows,
            })
            for r in serialized_rows:
                if r["is_must_check"] and r["field_key"] not in must_check_keys:
                    must_check_keys.append(r["field_key"])

    return {
        "classes": [{"id": str(c.id), "slug": c.slug, "name": c.name} for c in matched],
        "sections": [*universal_sections, *class_sections],
        "must_check_keys": must_check_keys,
    }
