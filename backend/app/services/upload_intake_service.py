"""Transactional intake for the canonical one-PDF upload workflow."""

from __future__ import annotations

import asyncio
import hashlib
import logging
import socket
from dataclasses import dataclass
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Any, Callable, ContextManager

from fastapi import UploadFile
from sqlalchemy import select, text
from sqlalchemy.orm import Session as DbSession

from app.core.config import Settings
from app.core.errors import AppError
from app.models.enums import AccountStatus, RecordStatus, StorageStatus
from app.models.tables import (
    Batch,
    Job,
    QuotationDraft,
    Session as QuotationSession,
    UploadedFile,
    User,
    new_id,
)
from app.services.document_security import quarantined_pdf
from app.services.file_validation import normalize_upload_to_pdf
from app.services.quotation_reference_service import generate_quotation_reference
from app.storage.supabase import StorageError, SupabaseStorage


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class QueuedUpload:
    """Canonical upload response before extraction finishes."""

    created: bool
    job: Job
    session: Any
    uploaded_file: Any
    draft: Any | None


def _source_key(now: datetime, session_id: str, uploaded_file_id: str) -> str:
    return f"source/{now:%Y}/{now:%m}/{session_id}/{uploaded_file_id}.pdf"


def _load_or_reference(db: DbSession, model: type, object_id: str | None) -> Any | None:
    if not object_id:
        return None
    get = getattr(db, "get", None)
    loaded = get(model, object_id) if callable(get) else None
    return loaded or SimpleNamespace(id=object_id)


def _existing_result(db: DbSession, job: Job) -> QueuedUpload:
    session = _load_or_reference(db, QuotationSession, job.session_id)
    uploaded_file = _load_or_reference(db, UploadedFile, job.uploaded_file_id)
    draft = None
    if session is not None:
        draft_id = getattr(session, "draft_id", None)
        draft = _load_or_reference(db, QuotationDraft, draft_id)
    return QueuedUpload(False, job, session, uploaded_file, draft)


def _validate_idempotency_key(value: str) -> str:
    key = value.strip()
    if not key or len(key) > 160:
        raise AppError("A non-empty Idempotency-Key of at most 160 characters is required.")
    return key


async def create_queued_upload(
    db: DbSession,
    settings: Settings,
    *,
    owner_id: str,
    upload: UploadFile,
    idempotency_key: str,
    enhanced_reading: bool = False,
    is_test: bool = False,
    tenure_id: str | None = None,
    document_type: str | None = None,
    document_mode: str | None = None,
    upload_run_id: str | None = None,
    priority: int = 100,
    replace_session_id: str | None = None,
    storage: SupabaseStorage | None = None,
    quarantine: Callable[[bytes, Settings], ContextManager[tuple[Any, dict]]] = quarantined_pdf,
) -> QueuedUpload:
    """Validate, scan, store, and enqueue one PDF as a single DB transaction.

    The object store cannot participate in the Postgres transaction. If the
    database commit fails, the just-uploaded object is reconciled immediately.
    """

    key = _validate_idempotency_key(idempotency_key)
    existing = db.scalar(
        select(Job).where(Job.job_type == "extract_pdf", Job.idempotency_key == key)
    )
    if existing is not None:
        if existing.owner_id != owner_id:
            raise AppError("This idempotency key is already in use.", status_code=409)
        return _existing_result(db, existing)

    data = await upload.read()
    try:
        filename, data, converted_from_image = normalize_upload_to_pdf(
            upload.filename,
            upload.content_type,
            data,
            settings.max_source_pdf_bytes,
        )

        # --- Pre-flight PDF Token Estimator ---
        from app.services.token_preflight_service import estimate_pdf_tokens

        preflight = estimate_pdf_tokens(data, filename=filename)
        if not preflight["is_eligible"]:
            raise AppError(
                preflight["warning"] or "PDF exceeds safe token limits for AI extraction",
                status_code=400,
            )
        token_estimate = preflight["estimated_tokens"]
        pdf_page_count = preflight["page_count"]
        # --------------------------------------

    except ValueError as exc:
        raise AppError(str(exc)) from exc

    clean_doc_mode = (document_mode or "").strip().lower()
    draft_opts: dict[str, Any] = {}
    if converted_from_image:
        draft_opts["converted_from_image"] = True
    if clean_doc_mode == "ref":
        draft_opts["is_referred_case"] = True
        draft_opts["upload_document_mode"] = "ref"
    elif clean_doc_mode == "covernote":
        document_type = "covernote"
        draft_opts["is_referred_case"] = False
        draft_opts["document_type_manual_override"] = "covernote"
        draft_opts["upload_document_mode"] = "covernote"
    elif clean_doc_mode == "quotation":
        document_type = "quotation"
        draft_opts["is_referred_case"] = False
        draft_opts["document_type_manual_override"] = "quotation"
        draft_opts["upload_document_mode"] = "quotation"

    # RL-DISABLED filename hard-deduplication — disabled 2026-09-09; preserve multi-quote sessions for agency comparison and bulk upload.

    storage_client = storage or SupabaseStorage(settings)
    stored_key: str | None = None
    now = datetime.now(timezone.utc)
    batch_id = new_id()
    uploaded_file_id = new_id()
    draft_id = new_id()
    session_id = new_id()
    job_id = new_id()

    try:
        with quarantine(data, settings) as (_quarantine_path, scan):
            object_key = _source_key(now, session_id, uploaded_file_id)
            try:
                stored = await asyncio.to_thread(storage_client.upload_pdf, object_key, data)
            except StorageError as exc:
                raise AppError("PDF storage is temporarily unavailable.", 503) from exc
            stored_key = stored.object_key
            storage_provider = "supabase"
            storage_bucket = getattr(stored, "bucket", None)
            storage_etag = getattr(stored, "etag", None)
            storage_sha = getattr(stored, "sha256", None) or hashlib.sha256(data).hexdigest()

        if is_test:
            from datetime import timedelta
            kl_now = now.astimezone(timezone(timedelta(hours=8)))
            q_ref = f"TEST-RL{kl_now:%y}{new_id()[:5].upper()}"
        else:
            q_ref = generate_quotation_reference(db, when=now)

        batch = Batch(
            id=batch_id,
            owner_id=owner_id,
            name=f"Upload: {filename}",
            status=RecordStatus.PREPARING.value,
            enhanced_reading_requested=enhanced_reading,
            is_test=is_test,
        )
        uploaded_file = UploadedFile(
            id=uploaded_file_id,
            batch_id=batch_id,
            owner_id=owner_id,
            original_filename=filename,
            content_type="application/pdf",
            storage_path=stored_key,
            storage_provider=storage_provider,
            storage_bucket=storage_bucket,
            storage_status=StorageStatus.AVAILABLE.value,
            storage_sha256=storage_sha,
            storage_etag=storage_etag,
            storage_stored_at=now,
            storage_expires_at=None,
            security_scan=scan,
            size_bytes=len(data),
            status=RecordStatus.PREPARING.value,
            enhanced_reading=enhanced_reading,
            is_test=is_test,
        )
        draft = QuotationDraft(
            id=draft_id,
            revision=1,
            uploaded_file_id=uploaded_file_id,
            owner_id=owner_id,
            status=RecordStatus.PREPARING.value,
            fields={
                "quotation_reference": {
                    "value": q_ref,
                    "status": "ready",
                    "warnings": [],
                    "message": ""
                }
            },
            scalar_decisions={},
            warnings=[],
            display_options=draft_opts,
        )
        session = QuotationSession(
            id=session_id,
            owner_id=owner_id,
            uploaded_file_id=uploaded_file_id,
            draft_id=draft_id,
            quotation_ref=q_ref,
            status=AccountStatus.ACTIVE.value,
            is_test=is_test,
            tenure_id=tenure_id,
            document_type=document_type or "quotation",
            upload_run_id=upload_run_id,
        )
        job = Job(
            id=job_id,
            owner_id=owner_id,
            session_id=session_id,
            uploaded_file_id=uploaded_file_id,
            upload_run_id=upload_run_id,
            job_type="extract_pdf",
            idempotency_key=key,
            state="queued",
            priority=int(priority),
            payload={
                "enhanced_reading": enhanced_reading,
                "is_test": is_test,
                "node_host": socket.gethostname(),
                "storage_provider": storage_provider,
                "tenure_id": tenure_id,
                "token_estimate": token_estimate,
                "page_count": pdf_page_count,
                "upload_run_id": upload_run_id,
            },
            result={},
            safe_error={},
            progress=0,
            attempt=0,
            max_attempts=3,
            available_at=now,
        )
        if replace_session_id:
            old_sess = db.get(QuotationSession, replace_session_id)
            if old_sess is not None:
                old_sess.status = "trash"
                old_jobs = list(
                    db.scalars(
                        select(Job).where(
                            Job.session_id == old_sess.id,
                            Job.state.in_(["queued", "paused_quota", "paused_user"]),
                            Job.cancelled_at.is_(None),
                        )
                    ).all()
                )
                for oj in old_jobs:
                    oj.state = "cancelled"
                    oj.phase = "replaced"
                    oj.cancelled_at = now
                    oj.completed_at = now
        # Insert in explicit dependency order. The session unit-of-work can
        # otherwise emit INSERTs in table-name order (batches, jobs, ...) and
        # violate the jobs->sessions foreign key.
        db.add(batch)
        db.flush()
        db.add(uploaded_file)
        db.flush()
        db.add(draft)
        db.flush()
        db.add(session)
        db.flush()
        db.add(job)
        db.commit()
        return QueuedUpload(True, job, session, uploaded_file, draft)
    except ValueError as exc:
        db.rollback()
        if stored_key:
            try:
                await asyncio.to_thread(storage_client.delete_pdf, stored_key)
            except Exception as cleanup_exc:
                logger.warning("Failed to reconcile orphaned PDF %s after ValueError: %s", stored_key, cleanup_exc)
        raise AppError(str(exc)) from exc
    except Exception:
        db.rollback()
        if stored_key:
            try:
                await asyncio.to_thread(storage_client.delete_pdf, stored_key)
            except Exception as cleanup_exc:
                logger.warning("Failed to reconcile orphaned PDF %s after intake failure: %s", stored_key, cleanup_exc)
        raise
