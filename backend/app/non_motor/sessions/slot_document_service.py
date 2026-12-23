"""Slot PDF upload, removal, and inline bucket streaming (`risklocker-nonmotor-pdfs`)."""

from __future__ import annotations

import re
import threading
from collections import OrderedDict
from typing import Any
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.core.config import Settings
from app.core.errors import AppError
from app.non_motor.ledger.cycle_and_stage_helper import reset_stale_slot_signoffs
from app.non_motor.ledger.ledger_sync_service import sync_session_ledger_fields
from app.non_motor.models import NonMotorSession, NonMotorSessionDocument, utcnow
from app.non_motor.sessions.session_crud_service import get_active_session, get_session_detail, validate_slot
from app.services.document_security import quarantined_sanitized_pdf
from app.storage.supabase import StorageError, StorageNotFound, SupabaseStorage

NON_MOTOR_MAX_PDF_BYTES = 35 * 1024 * 1024
_PDF_CACHE_MAX_ENTRIES = 32
_PDF_CACHE_MAX_BYTES = 150 * 1024 * 1024
_pdf_bytes_cache: OrderedDict[tuple[str, str, str], bytes] = OrderedDict()
_pdf_cache_total_bytes = 0
_pdf_cache_lock = threading.Lock()


def _cache_get_pdf(cache_key: tuple[str, str, str]) -> bytes | None:
    with _pdf_cache_lock:
        data = _pdf_bytes_cache.get(cache_key)
        if data is not None:
            _pdf_bytes_cache.move_to_end(cache_key)
        return data


def _cache_put_pdf(cache_key: tuple[str, str, str], pdf_bytes: bytes) -> None:
    global _pdf_cache_total_bytes
    size = len(pdf_bytes)
    if size <= 0 or size > _PDF_CACHE_MAX_BYTES:
        return
    with _pdf_cache_lock:
        prev = _pdf_bytes_cache.pop(cache_key, None)
        if prev is not None:
            _pdf_cache_total_bytes -= len(prev)
        while _pdf_bytes_cache and (
            len(_pdf_bytes_cache) >= _PDF_CACHE_MAX_ENTRIES
            or _pdf_cache_total_bytes + size > _PDF_CACHE_MAX_BYTES
        ):
            _, evicted = _pdf_bytes_cache.popitem(last=False)
            _pdf_cache_total_bytes -= len(evicted)
        _pdf_bytes_cache[cache_key] = pdf_bytes
        _pdf_cache_total_bytes += size


def _safe_filename(name: str) -> str:
    base = re.sub(r"[^A-Za-z0-9._-]+", "_", (name or "document.pdf").strip()).strip("._")
    if not base.lower().endswith(".pdf"):
        base = f"{base or 'document'}.pdf"
    return base[:180]


def _reset_session_comparison(session_obj: NonMotorSession, now: Any) -> None:
    session_obj.comparison_status = "idle"
    session_obj.comparison_error = None
    session_obj.comparison_payload = {}
    session_obj.comparison_meta = {}
    flag_modified(session_obj, "comparison_payload")
    flag_modified(session_obj, "comparison_meta")
    session_obj.updated_at = now


def _validate_and_scan_pdf(raw_bytes: bytes, filename: str, settings: Settings) -> tuple[bytes, int]:
    if not raw_bytes:
        raise AppError("Uploaded PDF file is empty.", 400)
    if len(raw_bytes) > NON_MOTOR_MAX_PDF_BYTES:
        raise AppError("PDF exceeds the 35 MB Non-Motor upload limit.", 413)
    if not (filename or "").lower().endswith(".pdf") and not raw_bytes[:5] == b"%PDF-":
        raise AppError("Only valid PDF documents are accepted.", 400)
    try:
        with quarantined_sanitized_pdf(raw_bytes, settings) as (clean_bytes, scan):
            return clean_bytes, int(scan.get("pages") or 0)
    except ValueError as exc:
        raise AppError(str(exc), 400) from exc


def _next_slot_revision(db: Session, session_id: str, slot: str) -> int:
    max_rev = db.scalar(
        select(func.max(NonMotorSessionDocument.revision_number)).where(
            NonMotorSessionDocument.session_id == session_id,
            NonMotorSessionDocument.slot == slot,
        )
    )
    return int(max_rev or 0) + 1


def _soft_retire_active_slot_docs(
    db: Session,
    session_id: str,
    slot: str,
    now: Any,
    *,
    delete_reason: str = "replaced_revision",
) -> bool:
    existing_docs = db.scalars(
        select(NonMotorSessionDocument).where(
            NonMotorSessionDocument.session_id == session_id,
            NonMotorSessionDocument.slot == slot,
            NonMotorSessionDocument.deleted_at.is_(None),
        )
    ).all()
    for prev in existing_docs:
        prev.deleted_at = now
        prev.delete_reason = delete_reason
    if existing_docs:
        db.flush()
    return bool(existing_docs)


def upload_slot_document(
    db: Session, settings: Settings, *, session_id: str, slot: str,
    filename: str, raw_bytes: bytes, user_id: str | None, user_email: str | None,
    auto_extract: bool = False,
) -> dict[str, Any]:
    from app.non_motor.sessions.extraction_orchestrator import (
        _assert_session_unlocked_for_extract,
        start_slot_extraction,
    )

    clean_slot = validate_slot(slot)
    session_obj = get_active_session(db, session_id)
    _assert_session_unlocked_for_extract(session_obj)
    clean_bytes, page_count = _validate_and_scan_pdf(raw_bytes, filename, settings)
    safe_name = _safe_filename(filename)
    bucket_name = (getattr(settings, "non_motor_storage_bucket", "risklocker-nonmotor-pdfs") or "risklocker-nonmotor-pdfs").strip()
    object_key = f"sessions/{session_obj.id}/{clean_slot}/{uuid4()}-{safe_name}"
    try:
        stored = SupabaseStorage(settings, bucket=bucket_name).upload_pdf(object_key, clean_bytes, max_bytes=NON_MOTOR_MAX_PDF_BYTES)
    except StorageError as exc:
        raise AppError(f"Failed to store Non-Motor PDF: {exc}", 502) from exc

    now = utcnow()
    next_rev = _next_slot_revision(db, session_obj.id, clean_slot)
    had_prior_doc = _soft_retire_active_slot_docs(db, session_obj.id, clean_slot, now, delete_reason="replaced_revision")
    db.add(
        NonMotorSessionDocument(
            session_id=session_obj.id, slot=clean_slot, original_filename=safe_name,
            storage_bucket=stored.bucket, object_key=stored.object_key, file_size_bytes=stored.size_bytes,
            sha256=stored.sha256, page_count=page_count, revision_number=next_rev, delete_reason="manual",
            extraction_status="uploaded", extraction_error=None, extracted_payload={}, extraction_meta={},
            uploaded_by_user_id=user_id, uploaded_by_email=user_email,
        )
    )
    if session_obj.status == "draft":
        session_obj.status = "in_progress"
    reset_stale_slot_signoffs(session_obj, clean_slot)
    if had_prior_doc or clean_slot == "existing_policy":
        _reset_session_comparison(session_obj, now)
    else:
        session_obj.updated_at = now
    db.flush()
    sync_session_ledger_fields(db, get_active_session(db, session_id))
    db.commit()
    if auto_extract:
        return start_slot_extraction(
            db,
            settings,
            session_id=session_id,
            slot=clean_slot,
            actor_user_id=user_id,
            run_sync=False,
            auto_compare=True,
        )
    return get_session_detail(db, session_id)


def remove_slot_document(db: Session, *, session_id: str, slot: str) -> dict[str, Any]:
    from app.non_motor.sessions.extraction_orchestrator import _assert_session_unlocked_for_extract

    clean_slot = validate_slot(slot)
    session_obj = get_active_session(db, session_id)
    _assert_session_unlocked_for_extract(session_obj)
    now = utcnow()
    active_doc = db.scalar(
        select(NonMotorSessionDocument).where(
            NonMotorSessionDocument.session_id == session_obj.id,
            NonMotorSessionDocument.slot == clean_slot,
            NonMotorSessionDocument.deleted_at.is_(None),
        )
    )
    if active_doc is None:
        raise AppError("No document uploaded in this slot.", 404)
    active_doc.deleted_at = now
    active_doc.delete_reason = "manual"
    reset_stale_slot_signoffs(session_obj, clean_slot)
    _reset_session_comparison(session_obj, now)
    db.flush()
    sync_session_ledger_fields(db, get_active_session(db, session_id))
    db.commit()
    return get_session_detail(db, session_id)


def fetch_slot_pdf_bytes(db: Session, settings: Settings, *, session_id: str, slot: str) -> tuple[bytes, str]:
    clean_slot = validate_slot(slot)
    get_active_session(db, session_id)
    doc = db.scalar(
        select(NonMotorSessionDocument).where(
            NonMotorSessionDocument.session_id == session_id,
            NonMotorSessionDocument.slot == clean_slot,
            NonMotorSessionDocument.deleted_at.is_(None),
        )
    )
    if doc is None:
        raise AppError("No PDF found for this slot.", 404)

    cache_key = (doc.storage_bucket or "", doc.object_key or "", doc.sha256 or "")
    cached = _cache_get_pdf(cache_key)
    if cached is not None:
        return cached, doc.original_filename

    storage = SupabaseStorage(settings, bucket=doc.storage_bucket)
    try:
        pdf_bytes = storage.download_bytes(doc.object_key)
    except StorageNotFound as exc:
        raise AppError("Stored PDF object could not be found in Non-Motor bucket.", 404) from exc
    except StorageError as exc:
        raise AppError(f"Could not download PDF: {exc}", 502) from exc
    _cache_put_pdf(cache_key, pdf_bytes)
    return pdf_bytes, doc.original_filename
