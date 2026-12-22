"""Non-Motor Studio CRUD services for class-scoped clause rules, insurer profiles & learned patterns."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.core.errors import AppError
from app.non_motor.extraction.clause_classifier import normalize_clause_code
from app.non_motor.models import VALID_CHARGE_TYPES, NonMotorClauseRule, utcnow
from app.non_motor.studio_models import (
    VALID_PATTERN_STATUSES,
    VALID_PATTERN_TYPES,
    NonMotorInsuranceClass,
    NonMotorInsurerProfile,
    NonMotorLearnedPattern,
)


def list_insurer_profiles(db: Session) -> list[dict[str, Any]]:
    """Return all active insurer profiles ordered by name (read-only)."""
    rows = db.scalars(
        select(NonMotorInsurerProfile)
        .where(NonMotorInsurerProfile.is_active.is_(True))
        .order_by(NonMotorInsurerProfile.name.asc())
    ).all()
    return [serialize_insurer_profile(p) for p in rows]


def serialize_insurer_profile(p: NonMotorInsurerProfile) -> dict[str, Any]:
    return {
        "id": str(p.id), "slug": p.slug, "name": p.name,
        "aliases": list(p.aliases or []), "producer_hints": list(p.producer_hints or []),
        "layout_notes": p.layout_notes or "", "is_active": bool(p.is_active),
    }


def serialize_learned_pattern(
    pt: NonMotorLearnedPattern,
    insurer_name: str | None = None,
    class_name: str | None = None,
) -> dict[str, Any]:
    return {
        "id": str(pt.id),
        "insurer_profile_id": str(pt.insurer_profile_id) if pt.insurer_profile_id else None,
        "insurer_name": insurer_name or "All Insurers",
        "class_id": str(pt.class_id) if pt.class_id else None,
        "class_name": class_name or "All Classes",
        "producer_signature": pt.producer_signature or "",
        "pattern_type": pt.pattern_type,
        "field_key": pt.field_key,
        "title": pt.title,
        "instruction": pt.instruction,
        "sample_evidence": dict(pt.sample_evidence or {}),
        "status": pt.status,
        "created_by_email": pt.created_by_email,
        "approved_by_email": pt.approved_by_email,
    }


def _slug_simple(raw: str) -> str:
    buf: list[str] = []
    prev_us = False
    for ch in str(raw or "").strip().lower():
        if ch.isalnum():
            buf.append(ch)
            prev_us = False
        elif not prev_us and buf:
            buf.append("_")
            prev_us = True
    return "".join(buf).strip("_")[:64] or "insurer"


def upsert_studio_clause_rule(
    db: Session, *, rule_id: str | None = None, class_id: str | None = None,
    insurer_slug: str | None = None, code: str, aliases: list[str] | None = None,
    title: str = "", charge_type: str = "chargeable", match_base_prefix: bool = False,
    notes: str = "", is_active: bool = True,
) -> None:
    clean_code = (code or "").strip().upper()[:40]
    norm_code = normalize_clause_code(clean_code)
    if not clean_code or not norm_code:
        raise AppError("Clause/Peril code is required.", 400)
    clean_type = (charge_type or "chargeable").strip().lower()
    if clean_type not in VALID_CHARGE_TYPES:
        raise AppError("Invalid charge_type.", 400)
    if class_id and db.get(NonMotorInsuranceClass, class_id) is None:
        raise AppError("Selected insurance class not found.", 404)
    clean_ins = (insurer_slug or "").strip().lower()[:64] or None
    clean_aliases = [normalize_clause_code(a) for a in (aliases or []) if normalize_clause_code(a)]

    row = db.get(NonMotorClauseRule, rule_id) if rule_id else None
    if row is None and not rule_id:
        row = db.scalar(
            select(NonMotorClauseRule).where(
                NonMotorClauseRule.class_id == class_id,
                NonMotorClauseRule.insurer_slug == clean_ins,
                NonMotorClauseRule.normalized_code == norm_code,
            )
        )
    if row is None:
        db.add(NonMotorClauseRule(
            class_id=class_id, insurer_slug=clean_ins, code=clean_code, normalized_code=norm_code,
            aliases=clean_aliases, title=title.strip()[:200], charge_type=clean_type,
            match_base_prefix=bool(match_base_prefix), notes=notes.strip(), is_active=bool(is_active),
        ))
    else:
        row.class_id = class_id
        row.insurer_slug = clean_ins
        row.code = clean_code
        row.normalized_code = norm_code
        row.aliases = clean_aliases
        row.title = title.strip()[:200]
        row.charge_type = clean_type
        row.match_base_prefix = bool(match_base_prefix)
        row.notes = notes.strip()
        row.is_active = bool(is_active)
        row.updated_at = utcnow()
        flag_modified(row, "aliases")
    db.commit()


def delete_studio_clause_rule(db: Session, rule_id: str) -> None:
    row = db.get(NonMotorClauseRule, rule_id)
    if row is None:
        raise AppError("Clause rule not found.", 404)
    db.delete(row)
    db.commit()


def upsert_insurer_profile(
    db: Session, *, profile_id: str | None = None, name: str, slug: str | None = None,
    aliases: list[str] | None = None, producer_hints: list[str] | None = None,
    layout_notes: str = "", is_active: bool = True,
) -> None:
    clean_name = (name or "").strip()[:160]
    if not clean_name:
        raise AppError("Insurer profile name is required.", 400)
    clean_slug = _slug_simple(slug or clean_name)
    clean_aliases = [str(a).strip() for a in (aliases or []) if str(a).strip()]
    clean_producers = [str(p).strip() for p in (producer_hints or []) if str(p).strip()]
    row = db.get(NonMotorInsurerProfile, profile_id) if profile_id else None
    if row is None and not profile_id:
        row = db.scalar(select(NonMotorInsurerProfile).where(NonMotorInsurerProfile.slug == clean_slug))
    if row is None:
        db.add(NonMotorInsurerProfile(
            slug=clean_slug, name=clean_name, aliases=clean_aliases,
            producer_hints=clean_producers, layout_notes=layout_notes.strip(), is_active=bool(is_active),
        ))
    else:
        row.name = clean_name
        row.aliases = clean_aliases
        row.producer_hints = clean_producers
        row.layout_notes = layout_notes.strip()
        row.is_active = bool(is_active)
        row.updated_at = utcnow()
        flag_modified(row, "aliases")
        flag_modified(row, "producer_hints")
    db.commit()


def delete_insurer_profile(db: Session, profile_id: str) -> None:
    row = db.get(NonMotorInsurerProfile, profile_id)
    if row is None:
        raise AppError("Insurer profile not found.", 404)
    db.delete(row)
    db.commit()


def create_learned_pattern(
    db: Session, *, insurer_profile_id: str | None = None, class_id: str | None = None,
    producer_signature: str = "", pattern_type: str = "field_hint", field_key: str | None = None,
    title: str, instruction: str, sample_evidence: dict[str, Any] | None = None,
    status: str = "approved", actor_email: str | None = None,
) -> None:
    pt = (pattern_type or "field_hint").strip().lower()
    st = (status or "approved").strip().lower()
    if pt not in VALID_PATTERN_TYPES:
        raise AppError("Invalid pattern_type.", 400)
    if st not in VALID_PATTERN_STATUSES:
        raise AppError("Invalid pattern status.", 400)
    clean_title, clean_instr = title.strip()[:180], instruction.strip()
    if not clean_title or not clean_instr:
        raise AppError("Pattern title and instruction are required.", 400)
    db.add(NonMotorLearnedPattern(
        insurer_profile_id=insurer_profile_id or None, class_id=class_id or None,
        producer_signature=producer_signature.strip()[:160], pattern_type=pt,
        field_key=(field_key or "").strip()[:80] or None, title=clean_title, instruction=clean_instr,
        sample_evidence=sample_evidence or {}, status=st,
        created_by_email=actor_email, approved_by_email=actor_email if st == "approved" else None,
    ))
    db.commit()


def update_learned_pattern_status(
    db: Session, pattern_id: str, *, status: str, actor_email: str | None = None,
) -> None:
    st = (status or "").strip().lower()
    if st not in VALID_PATTERN_STATUSES:
        raise AppError("Invalid pattern status.", 400)
    row = db.get(NonMotorLearnedPattern, pattern_id)
    if row is None:
        raise AppError("Learned pattern not found.", 404)
    row.status = st
    if st == "approved":
        row.approved_by_email = actor_email
    row.updated_at = utcnow()
    db.commit()


def delete_learned_pattern(db: Session, pattern_id: str) -> None:
    row = db.get(NonMotorLearnedPattern, pattern_id)
    if row is None:
        raise AppError("Learned pattern not found.", 404)
    db.delete(row)
    db.commit()
