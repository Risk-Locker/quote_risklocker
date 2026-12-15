"""Isolated Non-Motor Trash & Storage Purge Service (`rl_nonmotor`)."""

from __future__ import annotations

from datetime import datetime, timezone
import logging
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.orm import Session, selectinload

from app.core.config import Settings
from app.core.errors import AppError
from app.non_motor.domain.policy_identifiers import normalize_policy_no
from app.non_motor.ledger.ledger_sync_service import sync_session_ledger_fields
from app.non_motor.ledger.warnings_service import upsert_auto_warning
from app.non_motor.models import (
    NonMotorSession,
    NonMotorSessionDocument,
    NonMotorVerificationWarning,
    utcnow,
)
from app.non_motor.sessions.session_crud_service import get_active_session
from app.storage.supabase import SupabaseStorage

logger = logging.getLogger(__name__)


def _ts_epoch(dt: datetime | None) -> float:
    if dt is None:
        return 0.0
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc).timestamp()
    return dt.timestamp()


def _serialize_trashed_session(sess: NonMotorSession) -> dict[str, Any]:
    return {
        "id": str(sess.id),
        "title": sess.title,
        "existing_policy_no": sess.existing_policy_no,
        "insured_name": sess.insured_name,
        "policy_class": sess.policy_class,
        "deleted_at": sess.deleted_at.isoformat() if sess.deleted_at else None,
    }


def _serialize_trashed_doc(doc: NonMotorSessionDocument) -> dict[str, Any]:
    return {
        "id": str(doc.id),
        "session_id": str(doc.session_id),
        "slot": doc.slot,
        "original_filename": doc.original_filename,
        "page_count": int(doc.page_count or 0),
        "deleted_at": doc.deleted_at.isoformat() if doc.deleted_at else None,
    }


def list_nonmotor_trash(db: Session) -> dict[str, Any]:
    """List soft-deleted Non-Motor sessions and standalone deleted slot PDFs."""
    deleted_sessions = list(
        db.scalars(
            select(NonMotorSession)
            .where(NonMotorSession.deleted_at.is_not(None))
            .order_by(desc(NonMotorSession.deleted_at))
        ).all()
    )
    deleted_docs = list(
        db.scalars(
            select(NonMotorSessionDocument)
            .join(NonMotorSession, NonMotorSession.id == NonMotorSessionDocument.session_id)
            .where(NonMotorSessionDocument.deleted_at.is_not(None), NonMotorSession.deleted_at.is_(None))
            .order_by(desc(NonMotorSessionDocument.deleted_at))
        ).all()
    )
    return {
        "sessions": [_serialize_trashed_session(s) for s in deleted_sessions],
        "documents": [_serialize_trashed_doc(d) for d in deleted_docs],
    }


def _restore_session_documents(sess: NonMotorSession, deleted_ts: datetime | None) -> None:
    deleted_epoch = _ts_epoch(deleted_ts)
    restored_slots: set[str] = set()
    for d in sorted(sess.documents or [], key=lambda x: _ts_epoch(x.updated_at), reverse=True):
        if d.slot in restored_slots:
            continue
        if d.deleted_at is None or (deleted_ts is not None and abs(_ts_epoch(d.deleted_at) - deleted_epoch) < 5.0):
            d.deleted_at = None
            restored_slots.add(d.slot)


def _ensure_restore_duplicate_warning(
    db: Session, sess: NonMotorSession, conflict: NonMotorSession, norm_ex: str | None
) -> None:
    has_dup = db.scalar(
        select(NonMotorVerificationWarning).where(
            NonMotorVerificationWarning.session_id == sess.id,
            NonMotorVerificationWarning.warning_type == "duplicate_policy_no",
            NonMotorVerificationWarning.status == "open",
        )
    )
    if has_dup is not None:
        return
    raw_no = sess.existing_policy_no or norm_ex or ""
    upsert_auto_warning(
        db,
        session_id=str(sess.id),
        document_id=None,
        warning_type="duplicate_policy_no",
        severity="critical",
        title=f"Duplicate Existing Policy No.: {raw_no}",
        detail=f"Another active ledger session ('{conflict.title}') already owns Policy No. {raw_no}.",
        conflicting_session_id=str(conflict.id),
        payload={"policy_no": raw_no, "normalized": norm_ex, "existing_title": conflict.title},
    )
    db.flush()
    sess.critical_alert_count = int(sess.critical_alert_count or 0) + 1


def restore_trashed_session(db: Session, session_id: str) -> dict[str, Any]:
    """Restore a soft-deleted Non-Motor session after verifying Policy No uniqueness."""
    sess = db.scalar(
        select(NonMotorSession)
        .options(selectinload(NonMotorSession.documents))
        .where(NonMotorSession.id == session_id, NonMotorSession.deleted_at.is_not(None))
    )
    if sess is None:
        raise AppError("Deleted Non-Motor session not found.", 404)
    norm_ex = sess.existing_policy_no_norm or normalize_policy_no(sess.existing_policy_no)
    conflict = (
        db.scalar(
            select(NonMotorSession).where(
                NonMotorSession.id != sess.id,
                NonMotorSession.deleted_at.is_(None),
                NonMotorSession.existing_policy_no_norm == norm_ex,
            )
        )
        if norm_ex
        else None
    )
    if conflict:
        sess.existing_policy_no_norm = None
    deleted_ts = sess.deleted_at
    sess.deleted_at = None
    _restore_session_documents(sess, deleted_ts)
    sess.updated_at = utcnow()
    db.flush()
    sync_session_ledger_fields(db, sess)
    if conflict is not None:
        _ensure_restore_duplicate_warning(db, sess, conflict, norm_ex)
    db.commit()
    return {"ok": True, "id": str(sess.id), "duplicate_policy_warning": bool(conflict)}


def restore_trashed_document(db: Session, document_id: str) -> dict[str, Any]:
    """Restore a soft-deleted slot PDF, replacing any currently active PDF in that slot."""
    doc = db.scalar(
        select(NonMotorSessionDocument).where(
            NonMotorSessionDocument.id == document_id,
            NonMotorSessionDocument.deleted_at.is_not(None),
        )
    )
    if doc is None:
        raise AppError("Deleted PDF document not found.", 404)
    parent = get_active_session(db, str(doc.session_id))
    now = utcnow()
    for existing in parent.documents or []:
        if existing.id != doc.id and existing.slot == doc.slot and existing.deleted_at is None:
            existing.deleted_at = now
    db.flush()
    doc.deleted_at = None
    doc.updated_at = now
    db.flush()
    sync_session_ledger_fields(db, get_active_session(db, str(parent.id)))
    db.commit()
    return {"ok": True, "id": str(doc.id), "session_id": str(parent.id)}


def _delete_storage_objects_best_effort(settings: Settings, docs: list[NonMotorSessionDocument]) -> None:
    for d in docs:
        try:
            SupabaseStorage(settings, bucket=d.storage_bucket).delete_pdf(d.object_key)
        except Exception:
            logger.debug("Best-effort Non-Motor storage purge skipped for %s", d.object_key, exc_info=True)


def delete_trash_forever(
    db: Session,
    settings: Settings,
    *,
    entity_type: str,
    entity_id: str,
) -> dict[str, Any]:
    """Permanently purge one trashed session or document plus its bucket object."""
    kind = (entity_type or "").strip().lower()
    if kind == "session":
        sess = db.scalar(
            select(NonMotorSession)
            .options(selectinload(NonMotorSession.documents))
            .where(NonMotorSession.id == entity_id, NonMotorSession.deleted_at.is_not(None))
        )
        if sess is None:
            raise AppError("Deleted session not found.", 404)
        docs = list(sess.documents or [])
        db.delete(sess)
        db.commit()
        _delete_storage_objects_best_effort(settings, docs)
        return {"ok": True, "deleted": 1}
    if kind == "document":
        doc = db.scalar(
            select(NonMotorSessionDocument).where(
                NonMotorSessionDocument.id == entity_id,
                NonMotorSessionDocument.deleted_at.is_not(None),
            )
        )
        if doc is None:
            raise AppError("Deleted document not found.", 404)
        db.delete(doc)
        db.commit()
        _delete_storage_objects_best_effort(settings, [doc])
        return {"ok": True, "deleted": 1}
    raise AppError("Invalid trash entity type.", 400)


def empty_nonmotor_trash(db: Session, settings: Settings) -> dict[str, Any]:
    """Permanently delete all trashed Non-Motor sessions, documents, and stored PDFs."""
    del_sessions = list(
        db.scalars(
            select(NonMotorSession)
            .options(selectinload(NonMotorSession.documents))
            .where(NonMotorSession.deleted_at.is_not(None))
        ).all()
    )
    del_docs = list(
        db.scalars(
            select(NonMotorSessionDocument).where(NonMotorSessionDocument.deleted_at.is_not(None))
        ).all()
    )
    docs_to_purge = list(del_docs)
    session_ids = {s.id for s in del_sessions}
    for s in del_sessions:
        docs_to_purge.extend(s.documents or [])
        db.delete(s)
    for d in del_docs:
        if d.session_id not in session_ids:
            db.delete(d)
    db.commit()
    _delete_storage_objects_best_effort(settings, docs_to_purge)
    return {"ok": True, "sessions_deleted": len(del_sessions), "documents_deleted": len(del_docs)}
