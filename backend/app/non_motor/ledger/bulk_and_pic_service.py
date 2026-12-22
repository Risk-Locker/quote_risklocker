"""Non-Motor PIC directory, single-deal PIC assignment, and bulk ledger actions."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.auth.rbac import list_portal_staff_directory, resolve_portal_user_name
from app.core.errors import AppError
from app.non_motor.ledger.cycle_and_stage_helper import (
    archive_session_record,
    restore_archived_session_record,
)
from app.non_motor.ledger.ledger_sync_service import sync_session_ledger_fields
from app.non_motor.models import NonMotorSession, utcnow
from app.non_motor.sessions.session_crud_service import get_active_session, get_session_detail


def list_nonmotor_pics(primary_db: Session) -> list[dict[str, Any]]:
    """Return active staff/admin users who have Non-Motor portal access."""
    return list_portal_staff_directory(primary_db, "non_motor")


def _resolve_pic_identity(
    primary_db: Session | None,
    *,
    pic_user_id: str | None,
    pic_name: str | None,
) -> tuple[str | None, str | None]:
    clean_uid = (pic_user_id or "").strip()[:64] or None
    clean_name = (pic_name or "").strip()[:160] or None
    if clean_uid and primary_db is not None:
        resolved = resolve_portal_user_name(primary_db, clean_uid)
        if resolved:
            clean_name = resolved[:160]
    if not clean_uid and not clean_name:
        return None, None
    return clean_uid, clean_name


def assign_session_pic(
    db: Session,
    primary_db: Session | None,
    *,
    session_id: str,
    pic_user_id: str | None,
    pic_name: str | None,
) -> dict[str, Any]:
    """Assign or unassign PIC on a single Non-Motor session."""
    sess = get_active_session(db, session_id)
    uid, uname = _resolve_pic_identity(primary_db, pic_user_id=pic_user_id, pic_name=pic_name)
    sess.assigned_pic_user_id = uid
    sess.assigned_pic_name = uname
    sess.updated_at = utcnow()
    db.commit()
    return get_session_detail(db, session_id)


def _apply_bulk_action_to_session(
    db: Session,
    sess: NonMotorSession,
    *,
    action: str,
    uid: str | None,
    uname: str | None,
    now: Any,
) -> None:
    if action == "move_to_trash":
        sess.deleted_at = now
        for doc in sess.documents or []:
            if doc.deleted_at is None:
                doc.deleted_at = now
                doc.delete_reason = "session_deleted"
    elif action == "assign_pic":
        sess.assigned_pic_user_id = uid
        sess.assigned_pic_name = uname
    elif action == "mark_not_renewing":
        sess.workflow_stage = "not_renewing"
        sess.status = "archived"
    elif action == "archive":
        archive_session_record(sess, reason="manual_archive", now=now)
    elif action == "restore_from_archive":
        restore_archived_session_record(sess)
        if (sess.workflow_stage or "") == "not_renewing":
            sess.workflow_stage = "draft"
            db.flush()
            sync_session_ledger_fields(db, sess)
    elif action == "reactivate":
        sess.is_historical_archive = False
        sess.archive_reason = None
        sess.archived_at = None
        sess.workflow_stage = "draft"
        sess.status = "in_progress"
        db.flush()
        sync_session_ledger_fields(db, sess)
    sess.updated_at = now


def bulk_update_sessions(
    db: Session,
    primary_db: Session | None,
    *,
    session_ids: list[str],
    action: str,
    pic_user_id: str | None = None,
    pic_name: str | None = None,
) -> dict[str, Any]:
    """Execute bulk Non-Motor Ledger action across selected deals."""
    clean_action = (action or "").strip().lower()
    if clean_action not in ("move_to_trash", "assign_pic", "mark_not_renewing", "reactivate", "archive", "restore_from_archive"):
        raise AppError(f"Unsupported bulk action '{action}'.", 400)
    clean_ids = [str(x).strip() for x in session_ids if str(x).strip()]
    if not clean_ids:
        raise AppError("Select at least one deal.", 400)

    uid, uname = (
        _resolve_pic_identity(primary_db, pic_user_id=pic_user_id, pic_name=pic_name)
        if clean_action == "assign_pic"
        else (None, None)
    )
    rows = list(
        db.scalars(
            select(NonMotorSession)
            .options(selectinload(NonMotorSession.documents), selectinload(NonMotorSession.warnings))
            .where(NonMotorSession.id.in_(clean_ids), NonMotorSession.deleted_at.is_(None))
        ).all()
    )
    now = utcnow()
    for sess in rows:
        _apply_bulk_action_to_session(db, sess, action=clean_action, uid=uid, uname=uname, now=now)
    db.commit()
    return {"ok": True, "action": clean_action, "affected_count": len(rows)}
