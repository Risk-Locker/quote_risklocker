"""Bulk Trash Restore & Purge Helpers (`rl_nonmotor`)."""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.config import Settings
from app.core.errors import AppError
from app.non_motor.models import NonMotorSession, NonMotorSessionDocument
from app.non_motor.trash.trash_service import (
    delete_trash_forever,
    restore_trashed_document,
    restore_trashed_session,
)
from app.storage.supabase import SupabaseStorage

logger = logging.getLogger(__name__)


def delete_storage_objects_best_effort(settings: Settings, docs: list[NonMotorSessionDocument]) -> None:
    """Remove PDF blobs from Supabase Storage without failing DB purge on missing objects."""
    for d in docs:
        try:
            SupabaseStorage(settings, bucket=d.storage_bucket).delete_pdf(d.object_key)
        except Exception:
            logger.debug("Best-effort Non-Motor storage purge skipped for %s", d.object_key, exc_info=True)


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
    delete_storage_objects_best_effort(settings, docs_to_purge)
    return {"ok": True, "sessions_deleted": len(del_sessions), "documents_deleted": len(del_docs)}


def bulk_restore_trash(db: Session, *, items: list[dict[str, str]]) -> dict[str, Any]:
    """Restore multiple trashed Non-Motor deals or slot PDFs."""
    if not items:
        raise AppError("Select at least one trashed item.", 400)
    restored = 0
    duplicate_warnings = 0
    swapped_slots = 0
    for item in items:
        kind = (item.get("entity_type") or "").strip().lower()
        eid = (item.get("entity_id") or "").strip()
        if not eid:
            continue
        if kind == "session":
            res = restore_trashed_session(db, eid)
            restored += 1
            if res.get("duplicate_policy_warning"):
                duplicate_warnings += 1
        elif kind == "document":
            res = restore_trashed_document(db, eid)
            restored += 1
            if res.get("swapped_active"):
                swapped_slots += 1
        else:
            raise AppError(f"Invalid trash entity type '{kind}'.", 400)
    return {
        "ok": True,
        "restored": restored,
        "duplicate_policy_warnings": duplicate_warnings,
        "swapped_slots": swapped_slots,
    }


def bulk_delete_trash_forever(
    db: Session,
    settings: Settings,
    *,
    items: list[dict[str, str]],
) -> dict[str, Any]:
    """Permanently purge multiple trashed Non-Motor deals or slot PDFs."""
    if not items:
        raise AppError("Select at least one trashed item.", 400)
    deleted = 0
    for item in items:
        kind = (item.get("entity_type") or "").strip().lower()
        eid = (item.get("entity_id") or "").strip()
        if not eid:
            continue
        delete_trash_forever(db, settings, entity_type=kind, entity_id=eid)
        deleted += 1
    return {"ok": True, "deleted": deleted}
