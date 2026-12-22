"""Background 2-pass Gemini Vision extraction orchestrator (`rl_nonmotor`)."""

from __future__ import annotations

import inspect
import logging
import threading
import time
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.orm.attributes import flag_modified

from app.core.config import Settings
from app.core.errors import AppError
from app.non_motor.db import get_nonmotor_engine
from app.non_motor.extraction import OPERATIVE_BATCH_SIZE, TRIAGE_BATCH_SIZE, extract_non_motor_pdf_with_vision
from app.non_motor.ledger.benchmarks import get_historical_benchmarks, load_clause_rules
from app.non_motor.ledger.ledger_sync_service import sync_session_ledger_fields
from app.non_motor.models import NonMotorSessionDocument, utcnow
from app.non_motor.sessions.comparison_orchestrator import _run_background_ai_comparison, start_session_ai_comparison
from app.non_motor.sessions.serializers import serialize_session_detail
from app.non_motor.sessions.session_crud_service import get_active_session, validate_slot
from app.shared.text_utils import strip_nul_bytes
from app.storage.supabase import SupabaseStorage

logger = logging.getLogger(__name__)
# Enterprise concurrency cap: allow 2 PDFs extracting simultaneously while additional clicked PDFs queue safely
_DOC_EXTRACTION_SEMAPHORE = threading.BoundedSemaphore(2)


def _update_doc_progress(factory: sessionmaker, document_id: str, fields: dict[str, Any]) -> None:
    try:
        with factory() as prog_db:
            doc = prog_db.get(NonMotorSessionDocument, document_id)
            if doc is None or doc.deleted_at is not None or doc.extraction_status != "extracting":
                return
            meta = dict(doc.extraction_meta or {}) if isinstance(doc.extraction_meta, dict) else {}
            prev_prog = dict(meta.get("progress") or {}) if isinstance(meta.get("progress"), dict) else {}
            prev_prog.update(fields)
            meta["progress"] = prev_prog
            doc.extraction_meta = meta
            doc.updated_at = utcnow()
            flag_modified(doc, "extraction_meta")
            prog_db.commit()
    except Exception:
        logger.debug("Ignoring Non-Motor progress update error for doc %s", document_id, exc_info=True)


def _build_extract_kwargs(
    factory: sessionmaker,
    session_id: str,
    filename: str,
    slot: str,
    actor_user_id: str | None,
    progress_cb: Any,
    skip_triage: bool = False,
    archive_fast_mode: bool = False,
) -> dict[str, Any]:
    kwargs: dict[str, Any] = {"filename": filename, "slot": slot, "actor_user_id": actor_user_id}
    try:
        sig_params = inspect.signature(extract_non_motor_pdf_with_vision).parameters
        if "on_progress" in sig_params:
            kwargs["on_progress"] = progress_cb
        if "skip_triage" in sig_params:
            kwargs["skip_triage"] = bool(skip_triage)
        if "archive_fast_mode" in sig_params:
            kwargs["archive_fast_mode"] = bool(archive_fast_mode)
        if any(k in sig_params for k in ("historical_benchmarks", "clause_rules", "studio_context")):
            with factory() as prep_db:
                if "historical_benchmarks" in sig_params:
                    kwargs["historical_benchmarks"] = get_historical_benchmarks(prep_db)
                if "clause_rules" in sig_params:
                    kwargs["clause_rules"] = load_clause_rules(prep_db)
                if "studio_context" in sig_params:
                    from app.non_motor.models import NonMotorSession
                    from app.non_motor.studio.studio_service import get_studio_bootstrap

                    boot = get_studio_bootstrap(prep_db)
                    sess_row = prep_db.get(NonMotorSession, session_id)
                    kwargs["studio_context"] = {
                        "studio_classes": boot.get("classes") or [],
                        "insurer_profiles": boot.get("insurer_profiles") or [],
                        "learned_patterns": boot.get("learned_patterns") or [],
                        "session_class_ids": list(getattr(sess_row, "class_ids", None) or []),
                    }
    except (TypeError, ValueError):
        pass
    return kwargs


def _mark_comparison_queued(sess: Any) -> bool:
    active_docs = [d for d in (sess.documents or []) if d.deleted_at is None]
    if any(d.extraction_status == "extracting" for d in active_docs):
        return False
    ready_cnt = sum(1 for d in active_docs if d.extraction_status == "ready")
    if ready_cnt < 2 or sess.comparison_status == "running":
        return False
    sess.comparison_status = "running"
    sess.comparison_error = None
    comp_meta = dict(sess.comparison_meta or {}) if isinstance(sess.comparison_meta, dict) else {}
    comp_meta["progress"] = {
        "stage": "comparing",
        "stage_label": "Comparing policies & preparing summary...",
        "progress_pct": 25,
        "started_at": utcnow().isoformat(),
        "estimated_total_seconds": 16,
    }
    sess.comparison_meta = comp_meta
    flag_modified(sess, "comparison_meta")
    return True


def _persist_extraction_success(
    factory: sessionmaker,
    session_id: str,
    document_id: str,
    payload: dict[str, Any],
    meta: dict[str, Any] | None,
    duration_seconds: float,
    auto_compare: bool,
) -> bool:
    should_compare = False
    with factory() as bg_db:
        doc = bg_db.get(NonMotorSessionDocument, document_id)
        if doc is not None and doc.deleted_at is None:
            prev_prog = (doc.extraction_meta or {}).get("progress") if isinstance(doc.extraction_meta, dict) else {}
            started_at = prev_prog.get("started_at") if isinstance(prev_prog, dict) else None
            final_meta = dict(meta or {})
            final_meta["duration_seconds"] = duration_seconds
            final_meta["progress"] = {
                "stage": "ready",
                "stage_label": "Extraction complete",
                "progress_pct": 100,
                "started_at": started_at,
                "completed_at": utcnow().isoformat(),
                "duration_seconds": duration_seconds,
                "pages_total": final_meta.get("total_pages"),
                "pages_selected": final_meta.get("pages_scanned"),
                "pages_skipped_boilerplate": final_meta.get("pages_skipped_boilerplate", 0),
            }
            doc.extracted_payload = strip_nul_bytes(payload)
            doc.extraction_meta = strip_nul_bytes(final_meta)
            doc.extraction_status, doc.extraction_error, doc.updated_at = "ready", None, utcnow()
            flag_modified(doc, "extracted_payload")
            flag_modified(doc, "extraction_meta")
            bg_db.flush()
            sess = get_active_session(bg_db, session_id)
            sync_session_ledger_fields(bg_db, sess)
            sess.updated_at = utcnow()
            should_compare = auto_compare and _mark_comparison_queued(sess)
            bg_db.commit()
    return should_compare


def _persist_extraction_failure(factory: sessionmaker, document_id: str, exc: Exception) -> None:
    try:
        with factory() as bg_db:
            doc = bg_db.get(NonMotorSessionDocument, document_id)
            if doc is not None and doc.deleted_at is None:
                doc.extraction_status = "failed"
                doc.extraction_error = strip_nul_bytes(str(exc)[:600]) or "AI Vision extraction failed."
                doc.updated_at = utcnow()
                bg_db.commit()
    except Exception:
        logger.exception("Could not persist failed extraction state for doc %s", document_id)


def _run_background_extraction(
    settings: Settings,
    *,
    session_id: str,
    document_id: str,
    slot: str,
    storage_bucket: str,
    object_key: str,
    filename: str,
    actor_user_id: str | None,
    auto_compare: bool = True,
    skip_triage: bool = False,
    archive_fast_mode: bool = False,
) -> None:
    engine = get_nonmotor_engine(settings)
    if engine is None:
        logger.error("Non-Motor engine unavailable for background extraction of doc %s", document_id)
        return
    factory = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    started_mono = time.monotonic()
    progress_cb = lambda fields: _update_doc_progress(factory, document_id, fields)

    try:
        progress_cb({"stage": "queued", "stage_label": "Queued — waiting for an open reading slot...", "progress_pct": 8})
        with _DOC_EXTRACTION_SEMAPHORE:
            started_mono = time.monotonic()
            progress_cb({"stage": "downloading", "stage_label": "Preparing PDF from secure storage...", "progress_pct": 12})
            pdf_bytes = SupabaseStorage(settings, bucket=storage_bucket).download_bytes(object_key)
            kwargs = _build_extract_kwargs(factory, session_id, filename, slot, actor_user_id, progress_cb, skip_triage=skip_triage, archive_fast_mode=archive_fast_mode)
            payload, meta = extract_non_motor_pdf_with_vision(pdf_bytes, **kwargs)
            duration_seconds = round(float((meta or {}).get("duration_seconds") or (time.monotonic() - started_mono)), 1)
            should_compare = _persist_extraction_success(factory, session_id, document_id, payload, meta, duration_seconds, auto_compare)
    except Exception as exc:
        logger.warning("Non-Motor Vision extraction failed for doc %s (%s): %s", document_id, filename, exc)
        _persist_extraction_failure(factory, document_id, exc)
        return

    if should_compare:
        _run_background_ai_comparison(settings, session_id=session_id, actor_user_id=actor_user_id)


def _estimate_extraction_seconds(db: Session, pages_total: int, *, skip_triage: bool = False) -> int:
    bench = get_historical_benchmarks(db)
    needs_triage = (not skip_triage) and pages_total >= 13
    est_triage_chunks = ((min(pages_total, 100) + TRIAGE_BATCH_SIZE - 1) // TRIAGE_BATCH_SIZE) if needs_triage else 0
    est_op_pages = max(1, min(pages_total, 20) if not skip_triage else pages_total)
    est_op_batches = max(1, (est_op_pages + OPERATIVE_BATCH_SIZE - 1) // OPERATIVE_BATCH_SIZE)
    return max(4, round(est_triage_chunks * bench.get("sec_per_triage_chunk", 3.5) + est_op_batches * bench.get("sec_per_operative_batch", 5.5) + 1.5))


def _mark_doc_extracting(db: Session, session_obj: NonMotorSession, doc: NonMotorSessionDocument, *, skip_triage: bool = False) -> None:
    now = utcnow()
    pages_total = int(doc.page_count or 0)
    est_seconds = _estimate_extraction_seconds(db, pages_total, skip_triage=skip_triage)
    existing_meta = dict(doc.extraction_meta or {}) if isinstance(doc.extraction_meta, dict) else {}
    existing_meta["progress"] = {
        "stage": "queued", "stage_label": "Starting PDF extraction...", "progress_pct": 5,
        "started_at": now.isoformat(), "pages_total": pages_total,
        "estimated_total_seconds": est_seconds, "estimated_remaining_seconds": est_seconds,
    }
    doc.extraction_status, doc.extraction_error, doc.extraction_meta, doc.updated_at = "extracting", None, existing_meta, now
    session_obj.updated_at = now
    flag_modified(doc, "extraction_meta")
    db.commit()


def _assert_session_unlocked_for_extract(session_obj: Any) -> None:
    if getattr(session_obj, "final_locked_at", None) is not None:
        locker = getattr(session_obj, "final_locked_by", None) or "an administrator"
        raise AppError(f"This comparison is locked by {locker}. Unlock it before re-detecting PDFs.", 409)


def start_slot_extraction(
    db: Session, settings: Settings, *, session_id: str, slot: str, actor_user_id: str | None,
    run_sync: bool = False, auto_compare: bool = True, skip_triage: bool = False,
    archive_fast_mode: bool = False,
) -> dict[str, Any]:
    clean_slot = validate_slot(slot)
    session_obj = get_active_session(db, session_id)
    _assert_session_unlocked_for_extract(session_obj)
    doc = db.scalar(select(NonMotorSessionDocument).where(NonMotorSessionDocument.session_id == session_obj.id, NonMotorSessionDocument.slot == clean_slot, NonMotorSessionDocument.deleted_at.is_(None)))
    if doc is None:
        raise AppError("Upload a PDF in this column before extracting.", 404)
    _mark_doc_extracting(db, session_obj, doc, skip_triage=skip_triage)
    kwargs = {
        "settings": settings, "session_id": str(session_obj.id), "document_id": str(doc.id),
        "slot": clean_slot, "storage_bucket": doc.storage_bucket, "object_key": doc.object_key,
        "filename": doc.original_filename, "actor_user_id": actor_user_id,
        "auto_compare": auto_compare, "skip_triage": skip_triage, "archive_fast_mode": archive_fast_mode,
    }
    if run_sync:
        _run_background_extraction(**kwargs)
    else:
        threading.Thread(target=_run_background_extraction, kwargs=kwargs, daemon=True, name=f"nm-extract-{str(doc.id)[:8]}").start()
    return serialize_session_detail(get_active_session(db, session_id))


def start_all_slots_extraction(
    db: Session, settings: Settings, *, session_id: str, actor_user_id: str | None,
    skip_triage: bool = False, run_sync: bool = False, only_unextracted: bool = False,
) -> dict[str, Any]:
    """Extract unextracted PDFs or re-detect all active uploaded PDF slots on an unlocked deal."""
    from app.non_motor.sessions.session_crud_service import get_session_detail

    session_obj = get_active_session(db, session_id)
    _assert_session_unlocked_for_extract(session_obj)
    active_docs = [d for d in (session_obj.documents or []) if d.deleted_at is None]
    if only_unextracted:
        active_docs = [d for d in active_docs if d.extraction_status in ("uploaded", "failed")]
        if not active_docs:
            raise AppError("All uploaded PDFs have already been extracted.", 400)
    elif not active_docs:
        raise AppError("Upload at least one PDF before running Re-detect All.", 400)
    slot_order = {"existing_policy": 0, "renewal_quotation": 1, "renewal_policy": 2}
    active_docs.sort(key=lambda d: slot_order.get(d.slot, 99))
    for doc in active_docs:
        _mark_doc_extracting(db, session_obj, doc, skip_triage=skip_triage)
    for doc in active_docs:
        kwargs = {
            "settings": settings, "session_id": str(session_obj.id), "document_id": str(doc.id),
            "slot": doc.slot, "storage_bucket": doc.storage_bucket, "object_key": doc.object_key,
            "filename": doc.original_filename, "actor_user_id": actor_user_id,
            "auto_compare": True, "skip_triage": skip_triage,
        }
        if run_sync:
            _run_background_extraction(**kwargs)
        else:
            threading.Thread(target=_run_background_extraction, kwargs=kwargs, daemon=True, name=f"nm-extract-{str(doc.id)[:8]}").start()
    return get_session_detail(db, session_id)
