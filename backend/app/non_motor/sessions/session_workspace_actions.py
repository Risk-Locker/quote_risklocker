"""Mutating workspace actions for Non-Motor session classes, row Fix/Hide/Keep overrides & final lock."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.core.errors import AppError
from app.non_motor.ledger.ledger_sync_service import sync_session_ledger_fields
from app.non_motor.models import VALID_SLOTS, utcnow
from app.non_motor.sessions.session_crud_service import get_active_session, get_session_detail
from app.non_motor.studio.studio_patterns_service import create_learned_pattern
from app.non_motor.studio_models import NonMotorInsuranceClass


def _assert_unlocked(sess: Any) -> None:
    if getattr(sess, "final_locked_at", None) is not None:
        locker = getattr(sess, "final_locked_by", None) or "an administrator"
        raise AppError(f"This comparison is locked by {locker}. Ask an admin to unlock it before editing.", 409)


def update_session_classes(
    db: Session,
    session_id: str,
    class_ids: list[str],
) -> dict[str, Any]:
    """Assign one or more separated Studio insurance classes to a session."""
    sess = get_active_session(db, session_id)
    _assert_unlocked(sess)
    wanted = [str(x).strip().lower() for x in (class_ids or []) if str(x).strip()]
    all_cls = list(db.scalars(select(NonMotorInsuranceClass).where(NonMotorInsuranceClass.is_active.is_(True))).all())
    matched = [c for c in all_cls if c.slug.lower() in wanted or str(c.id).lower() in wanted]
    if wanted and not matched:
        raise AppError("No matching active insurance classes found.", 400)
    sess.class_ids = [c.slug for c in matched]
    sess.policy_class = " + ".join(c.name for c in matched)[:80] if matched else sess.policy_class
    sess.updated_at = utcnow()
    flag_modified(sess, "class_ids")
    db.flush()
    sync_session_ledger_fields(db, sess)
    db.commit()
    return get_session_detail(db, session_id)


def patch_session_row_override(
    db: Session,
    session_id: str,
    *,
    row_key: str,
    hidden: bool | None = None,
    kept: bool | None = None,
    fixed_values: dict[str, str | None] | None = None,
    note: str | None = None,
    clear: bool = False,
    save_as_studio_hint: bool = False,
    hint_instruction: str | None = None,
    auto_learn: bool = True,
    actor_email: str | None = None,
) -> dict[str, Any]:
    """Persist per-row Hide / Keep / Inline Fix overrides (with Option A instant auto-learning)."""
    clean_key = str(row_key or "").strip()[:80]
    if not clean_key:
        raise AppError("row_key is required.", 400)
    sess = get_active_session(db, session_id)
    _assert_unlocked(sess)

    overrides = dict(getattr(sess, "row_overrides", None) or {})
    if clear:
        overrides.pop(clean_key, None)
    else:
        entry = dict(overrides.get(clean_key) or {})
        if hidden is not None:
            entry["hidden"] = bool(hidden)
        if kept is not None:
            entry["kept"] = bool(kept)
        if note is not None:
            entry["note"] = str(note).strip()[:500]
        if isinstance(fixed_values, dict):
            cur_fixed = dict(entry.get("fixed_values") or {})
            for slot, val in fixed_values.items():
                if slot not in VALID_SLOTS:
                    continue
                if val is None or not str(val).strip():
                    cur_fixed.pop(slot, None)
                else:
                    cur_fixed[slot] = str(val).strip()[:500]
            if cur_fixed:
                entry["fixed_values"] = cur_fixed
            else:
                entry.pop("fixed_values", None)
        entry["updated_by"] = actor_email
        entry["updated_at"] = utcnow().isoformat()
        overrides[clean_key] = entry

    sess.row_overrides = overrides
    sess.updated_at = utcnow()
    flag_modified(sess, "row_overrides")

    db.flush()
    if not clear and auto_learn:
        from app.non_motor.studio.auto_learning_service import (
            record_auto_learn_from_fix,
            record_auto_learn_from_keep,
        )
        if isinstance(fixed_values, dict) and any(str(v or "").strip() for v in fixed_values.values()):
            record_auto_learn_from_fix(db, sess, row_key=clean_key, fixed_values=fixed_values, note=note, actor_email=actor_email)
        elif kept is True:
            record_auto_learn_from_keep(db, sess, row_key=clean_key, actor_email=actor_email)

    if save_as_studio_hint and not clear and not (auto_learn and isinstance(fixed_values, dict) and any(str(v or "").strip() for v in fixed_values.values())):
        hint_text = str(hint_instruction or note or "").strip()
        if hint_text:
            first_slug = (sess.class_ids or [None])[0]
            cls_row = db.scalar(select(NonMotorInsuranceClass).where(NonMotorInsuranceClass.slug == first_slug)) if first_slug else None
            create_learned_pattern(
                db,
                class_id=str(cls_row.id) if cls_row else None,
                pattern_type="correction_example",
                field_key=clean_key,
                title=f"Review Hint: {clean_key}",
                instruction=hint_text[:1500],
                sample_evidence={"session_id": str(sess.id), "fixed_values": fixed_values or {}},
                status="pending_review",
                actor_email=actor_email,
            )

    db.flush()
    sync_session_ledger_fields(db, sess)
    db.commit()
    return get_session_detail(db, session_id)


def set_session_final_lock(
    db: Session,
    session_id: str,
    *,
    locked: bool,
    actor_email: str | None,
    is_admin: bool,
) -> dict[str, Any]:
    """Lock final reviewed comparison version; unlocking requires Non-Motor/Platform admin."""
    sess = get_active_session(db, session_id)
    if locked:
        sess.final_locked_at = utcnow()
        sess.final_locked_by = actor_email or "Operator"
    else:
        if not is_admin:
            raise AppError("Only a Non-Motor or Platform Administrator can unlock a locked comparison.", 403)
        sess.final_locked_at = None
        sess.final_locked_by = None
    sess.updated_at = utcnow()
    db.commit()
    return get_session_detail(db, session_id)
