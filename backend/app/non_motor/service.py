"""Isolated business logic for Non-Motor Sessions, 3-Column PDFs, AI Comparison & Chat (`rl_nonmotor`)."""

from __future__ import annotations

from decimal import Decimal
import inspect
import logging
import re
import threading
import time
from typing import Any
from uuid import uuid4

from sqlalchemy import asc, delete, desc, or_, select
from sqlalchemy.orm import Session, selectinload
from sqlalchemy.orm.attributes import flag_modified

from app.core.config import Settings
from app.core.errors import AppError
from app.non_motor.ai_compare import run_ai_semantic_comparison, run_non_motor_session_chat
from app.non_motor.db import get_nonmotor_engine
from app.non_motor.extraction import (
    extract_non_motor_pdf_with_vision,
    parse_decimal_amount,
)
from app.non_motor.models import (
    VALID_SESSION_STATUSES,
    VALID_SLOTS,
    NonMotorSession,
    NonMotorSessionDocument,
    NonMotorSessionMessage,
    utcnow,
)
from app.services.document_security import quarantined_pdf
from app.storage.supabase import StorageError, StorageNotFound, SupabaseStorage

logger = logging.getLogger(__name__)

NON_MOTOR_MAX_PDF_BYTES = 35 * 1024 * 1024  # 35 MB for 13–30+ page commercial packs


def _safe_filename(name: str) -> str:
    base = re.sub(r"[^A-Za-z0-9._-]+", "_", (name or "document.pdf").strip()).strip("._")
    if not base.lower().endswith(".pdf"):
        base = f"{base or 'document'}.pdf"
    return base[:180]


def _serialize_doc_summary(doc: NonMotorSessionDocument | None) -> dict[str, Any] | None:
    if doc is None:
        return None
    return {
        "id": str(doc.id),
        "slot": doc.slot,
        "original_filename": doc.original_filename,
        "page_count": int(doc.page_count or 0),
        "file_size_bytes": int(doc.file_size_bytes or 0),
        "extraction_status": doc.extraction_status,
        "updated_at": doc.updated_at.isoformat() if doc.updated_at else None,
    }


def _serialize_doc_detail(doc: NonMotorSessionDocument | None) -> dict[str, Any] | None:
    if doc is None:
        return None
    return {
        "id": str(doc.id),
        "session_id": str(doc.session_id),
        "slot": doc.slot,
        "original_filename": doc.original_filename,
        "storage_bucket": doc.storage_bucket,
        "file_size_bytes": int(doc.file_size_bytes or 0),
        "sha256": doc.sha256,
        "page_count": int(doc.page_count or 0),
        "extraction_status": doc.extraction_status,
        "extraction_error": doc.extraction_error,
        "extracted_payload": doc.extracted_payload or {},
        "extraction_meta": doc.extraction_meta or {},
        "uploaded_by_email": doc.uploaded_by_email,
        "created_at": doc.created_at.isoformat() if doc.created_at else None,
        "updated_at": doc.updated_at.isoformat() if doc.updated_at else None,
    }


def _serialize_message(msg: NonMotorSessionMessage) -> dict[str, Any]:
    return {
        "id": str(msg.id),
        "session_id": str(msg.session_id),
        "role": msg.role,
        "content": msg.content,
        "citations": msg.citations or [],
        "created_at": msg.created_at.isoformat() if msg.created_at else None,
    }


def _active_docs_by_slot(session_obj: NonMotorSession) -> dict[str, NonMotorSessionDocument | None]:
    slot_map: dict[str, NonMotorSessionDocument | None] = {slot: None for slot in VALID_SLOTS}
    for doc in session_obj.documents or []:
        if doc.deleted_at is None and doc.slot in slot_map:
            slot_map[doc.slot] = doc
    return slot_map


def _norm_whitespace(val: Any) -> str:
    txt = str(val or "").strip()
    return " ".join(txt.split()).lower() if txt else ""


def _compute_comparison_summary(
    slot_docs: dict[str, NonMotorSessionDocument | None],
    saved_ai_comparison: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute pure-Decimal financial deltas + clean baseline rows, enriched with saved AI semantic comparison."""
    ready_slots = {
        slot: doc
        for slot, doc in slot_docs.items()
        if doc is not None and doc.extraction_status == "ready" and isinstance(doc.extracted_payload, dict)
    }
    if len(ready_slots) < 2:
        return {
            "available": False,
            "ready_slots": list(ready_slots.keys()),
            "metrics": [],
            "field_diffs": [],
            "ai_comparison": None,
        }

    def _summary_of(slot: str) -> dict[str, Any]:
        doc = ready_slots.get(slot)
        return (doc.extracted_payload.get("policy_summary") or {}) if doc else {}

    def _premium_of(slot: str) -> dict[str, Any]:
        doc = ready_slots.get(slot)
        return (doc.extracted_payload.get("premium_breakdown") or {}) if doc else {}

    existing_s = _summary_of("existing_policy")
    quote_s = _summary_of("renewal_quotation")
    renewal_s = _summary_of("renewal_policy")

    def _delta_pair(label: str, left_val: Any, right_val: Any, pair_label: str) -> dict[str, Any] | None:
        left_dec = parse_decimal_amount(left_val)
        right_dec = parse_decimal_amount(right_val)
        if left_dec is None or right_dec is None:
            return None
        diff = (right_dec - left_dec).quantize(Decimal("0.01"))
        pct = None
        if left_dec > Decimal("0.00"):
            pct = float(((diff / left_dec) * Decimal("100")).quantize(Decimal("0.1")))
        return {
            "label": label,
            "pair": pair_label,
            "left_formatted": f"RM {left_dec:,.2f}",
            "right_formatted": f"RM {right_dec:,.2f}",
            "delta_formatted": f"{'+' if diff > 0 else ''}RM {diff:,.2f}",
            "delta_pct": pct,
            "direction": "up" if diff > 0 else ("down" if diff < 0 else "same"),
        }

    metrics: list[dict[str, Any]] = []
    if "existing_policy" in ready_slots and "renewal_quotation" in ready_slots:
        m1 = _delta_pair("Total Payable", existing_s.get("total_payable"), quote_s.get("total_payable"), "Existing → Quote")
        m2 = _delta_pair("Sum Insured", existing_s.get("total_sum_insured"), quote_s.get("total_sum_insured"), "Existing → Quote")
        if m1:
            metrics.append(m1)
        if m2:
            metrics.append(m2)
    if "renewal_quotation" in ready_slots and "renewal_policy" in ready_slots:
        m3 = _delta_pair("Total Payable", quote_s.get("total_payable"), renewal_s.get("total_payable"), "Quote → Policy")
        m4 = _delta_pair("Sum Insured", quote_s.get("total_sum_insured"), renewal_s.get("total_sum_insured"), "Quote → Policy")
        if m3:
            metrics.append(m3)
        if m4:
            metrics.append(m4)
    elif "existing_policy" in ready_slots and "renewal_policy" in ready_slots:
        m5 = _delta_pair("Total Payable", existing_s.get("total_payable"), renewal_s.get("total_payable"), "Existing → Policy")
        if m5:
            metrics.append(m5)

    def _val_for(slot: str, fn: Any) -> str | None:
        if slot not in ready_slots:
            return None
        v = fn(_summary_of(slot), _premium_of(slot))
        if v is None:
            return None
        s = str(v).strip()
        return s or None

    field_specs: list[tuple[str, str, Any]] = [
        ("overview", "Insurer", lambda ps, _pb: ps.get("insurer")),
        ("overview", "Policy / Quote No.", lambda ps, _pb: ps.get("policy_or_quote_no")),
        (
            "overview",
            "Policy Period",
            lambda ps, _pb: f"{ps.get('period_from')} to {ps.get('period_to')}"
            if (ps.get("period_from") or ps.get("period_to"))
            else None,
        ),
        ("overview", "Insured Name", lambda ps, _pb: ps.get("insured_name")),
        ("overview", "Interested Parties / Chargee", lambda ps, _pb: ps.get("interested_parties")),
        ("overview", "Product / Class", lambda ps, _pb: ps.get("policy_class")),
        ("overview", "Scope of Cover", lambda ps, _pb: ps.get("scope_of_cover")),
        ("risk", "Situation of Risk", lambda ps, _pb: ps.get("risk_location")),
        ("risk", "Construction Class", lambda ps, _pb: ps.get("construction_class")),
        ("risk", "Occupied As", lambda ps, _pb: ps.get("occupied_as")),
        ("risk", "PIAM / Trade Code", lambda ps, _pb: ps.get("piam_code") or ps.get("tariff_group")),
        ("risk", "Basic Rate", lambda ps, _pb: ps.get("basic_rate")),
        ("risk", "Total Sum Insured", lambda ps, _pb: ps.get("total_sum_insured")),
        ("pricing", "Gross Premium", lambda _ps, pb: pb.get("gross_premium")),
        ("pricing", "Service Tax", lambda _ps, pb: pb.get("service_tax_amount")),
        ("pricing", "Stamp Duty", lambda _ps, pb: pb.get("stamp_duty")),
        ("pricing", "Adjustment Amount", lambda _ps, pb: pb.get("adjustment_amount")),
        ("pricing", "Total Payable", lambda ps, pb: pb.get("total_payable") or ps.get("total_payable")),
    ]

    field_diffs: list[dict[str, Any]] = []
    for section, label, getter in field_specs:
        values = {slot: _val_for(slot, getter) for slot in VALID_SLOTS}
        ready_norms = [_norm_whitespace(values[s]) for s in VALID_SLOTS if s in ready_slots]
        changed = len(set(ready_norms)) > 1 and any(ready_norms)
        if any(values.values()):
            field_diffs.append(
                {
                    "section": section,
                    "label": label,
                    "values": values,
                    "changed": changed,
                }
            )

    ai_comp = saved_ai_comparison if isinstance(saved_ai_comparison, dict) and saved_ai_comparison else None
    return {
        "available": True,
        "ready_slots": list(ready_slots.keys()),
        "metrics": metrics,
        "field_diffs": field_diffs,
        "ai_comparison": ai_comp,
    }


def serialize_session_list_item(session_obj: NonMotorSession) -> dict[str, Any]:
    slot_map = _active_docs_by_slot(session_obj)
    uploaded_count = sum(1 for d in slot_map.values() if d is not None)
    ready_count = sum(1 for d in slot_map.values() if d is not None and d.extraction_status == "ready")
    return {
        "id": str(session_obj.id),
        "title": session_obj.title,
        "policy_class": session_obj.policy_class,
        "status": session_obj.status,
        "comparison_status": session_obj.comparison_status,
        "notes": session_obj.notes or "",
        "created_by_email": session_obj.created_by_email,
        "created_at": session_obj.created_at.isoformat() if session_obj.created_at else None,
        "updated_at": session_obj.updated_at.isoformat() if session_obj.updated_at else None,
        "uploaded_count": uploaded_count,
        "ready_count": ready_count,
        "slots": {slot: _serialize_doc_summary(doc) for slot, doc in slot_map.items()},
    }


def serialize_session_detail(session_obj: NonMotorSession) -> dict[str, Any]:
    slot_map = _active_docs_by_slot(session_obj)
    uploaded_count = sum(1 for d in slot_map.values() if d is not None)
    ready_count = sum(1 for d in slot_map.values() if d is not None and d.extraction_status == "ready")
    return {
        "id": str(session_obj.id),
        "title": session_obj.title,
        "policy_class": session_obj.policy_class,
        "status": session_obj.status,
        "comparison_status": session_obj.comparison_status,
        "comparison_error": session_obj.comparison_error,
        "comparison_payload": session_obj.comparison_payload or {},
        "comparison_meta": session_obj.comparison_meta or {},
        "notes": session_obj.notes or "",
        "created_by_email": session_obj.created_by_email,
        "created_at": session_obj.created_at.isoformat() if session_obj.created_at else None,
        "updated_at": session_obj.updated_at.isoformat() if session_obj.updated_at else None,
        "uploaded_count": uploaded_count,
        "ready_count": ready_count,
        "documents": {slot: _serialize_doc_detail(doc) for slot, doc in slot_map.items()},
        "comparison_summary": _compute_comparison_summary(slot_map, session_obj.comparison_payload),
    }


def _get_active_session(db: Session, session_id: str) -> NonMotorSession:
    stmt = (
        select(NonMotorSession)
        .options(selectinload(NonMotorSession.documents))
        .where(NonMotorSession.id == session_id, NonMotorSession.deleted_at.is_(None))
        .execution_options(populate_existing=True)
    )
    obj = db.scalar(stmt)
    if obj is None:
        raise AppError("Non-Motor session not found.", 404)
    return obj


def _validate_slot(slot: str) -> str:
    cleaned = (slot or "").strip().lower()
    if cleaned not in VALID_SLOTS:
        raise AppError(f"Invalid document slot '{slot}'. Expected one of {', '.join(VALID_SLOTS)}.", 400)
    return cleaned


def list_sessions(db: Session, *, query: str | None = None) -> list[dict[str, Any]]:
    stmt = (
        select(NonMotorSession)
        .options(selectinload(NonMotorSession.documents))
        .where(NonMotorSession.deleted_at.is_(None))
    )
    q = (query or "").strip()
    if q:
        like_q = f"%{q}%"
        stmt = stmt.where(
            or_(
                NonMotorSession.title.ilike(like_q),
                NonMotorSession.policy_class.ilike(like_q),
                NonMotorSession.notes.ilike(like_q),
            )
        )
    stmt = stmt.order_by(desc(NonMotorSession.updated_at))
    rows = db.scalars(stmt).all()
    return [serialize_session_list_item(r) for r in rows]


def create_session(
    db: Session,
    *,
    title: str | None,
    policy_class: str | None,
    notes: str | None,
    user_id: str | None,
    user_email: str | None,
) -> dict[str, Any]:
    clean_title = (title or "").strip()[:200] or "Untitled Session"
    clean_class = (policy_class or "").strip()[:80] or None
    clean_notes = (notes or "").strip()
    session_obj = NonMotorSession(
        title=clean_title,
        policy_class=clean_class,
        notes=clean_notes,
        status="draft",
        comparison_status="idle",
        created_by_user_id=user_id,
        created_by_email=user_email,
    )
    db.add(session_obj)
    db.commit()
    db.refresh(session_obj)
    return serialize_session_detail(_get_active_session(db, str(session_obj.id)))


def get_session_detail(db: Session, session_id: str) -> dict[str, Any]:
    return serialize_session_detail(_get_active_session(db, session_id))


def update_session(
    db: Session,
    session_id: str,
    *,
    title: str | None = None,
    policy_class: str | None = None,
    notes: str | None = None,
    status: str | None = None,
    clear_policy_class: bool = False,
) -> dict[str, Any]:
    session_obj = _get_active_session(db, session_id)
    if title is not None:
        clean_title = title.strip()[:200]
        if not clean_title:
            raise AppError("Session title cannot be empty.", 400)
        session_obj.title = clean_title
    if clear_policy_class:
        session_obj.policy_class = None
    elif policy_class is not None:
        session_obj.policy_class = policy_class.strip()[:80] or None
    if notes is not None:
        session_obj.notes = notes
    if status is not None:
        clean_status = status.strip().lower()
        if clean_status not in VALID_SESSION_STATUSES:
            raise AppError("Invalid session status.", 400)
        session_obj.status = clean_status
    session_obj.updated_at = utcnow()
    db.commit()
    return serialize_session_detail(_get_active_session(db, session_id))


def delete_session(db: Session, session_id: str) -> dict[str, Any]:
    session_obj = _get_active_session(db, session_id)
    now = utcnow()
    session_obj.deleted_at = now
    for doc in session_obj.documents or []:
        if doc.deleted_at is None:
            doc.deleted_at = now
    db.commit()
    return {"ok": True, "id": str(session_obj.id)}


def upload_slot_document(
    db: Session,
    settings: Settings,
    *,
    session_id: str,
    slot: str,
    filename: str,
    raw_bytes: bytes,
    user_id: str | None,
    user_email: str | None,
) -> dict[str, Any]:
    clean_slot = _validate_slot(slot)
    session_obj = _get_active_session(db, session_id)

    if not raw_bytes:
        raise AppError("Uploaded PDF file is empty.", 400)
    if len(raw_bytes) > NON_MOTOR_MAX_PDF_BYTES:
        raise AppError("PDF exceeds the 35 MB Non-Motor upload limit.", 413)
    if not (filename or "").lower().endswith(".pdf") and not raw_bytes[:5] == b"%PDF-":
        raise AppError("Only valid PDF documents are accepted.", 400)

    try:
        with quarantined_pdf(raw_bytes, settings) as (_path, scan):
            page_count = int(scan.get("pages") or 0)
    except ValueError as exc:
        raise AppError(str(exc), 400) from exc

    safe_name = _safe_filename(filename)
    bucket_name = (getattr(settings, "non_motor_storage_bucket", "risklocker-nonmotor-pdfs") or "risklocker-nonmotor-pdfs").strip()
    object_key = f"sessions/{session_obj.id}/{clean_slot}/{uuid4()}-{safe_name}"

    storage = SupabaseStorage(settings, bucket=bucket_name)
    try:
        stored = storage.upload_pdf(object_key, raw_bytes, max_bytes=NON_MOTOR_MAX_PDF_BYTES)
    except StorageError as exc:
        raise AppError(f"Failed to store Non-Motor PDF: {exc}", 502) from exc

    now = utcnow()
    existing_docs = db.scalars(
        select(NonMotorSessionDocument).where(
            NonMotorSessionDocument.session_id == session_obj.id,
            NonMotorSessionDocument.slot == clean_slot,
            NonMotorSessionDocument.deleted_at.is_(None),
        )
    ).all()
    for prev in existing_docs:
        prev.deleted_at = now
    if existing_docs:
        db.flush()

    doc = NonMotorSessionDocument(
        session_id=session_obj.id,
        slot=clean_slot,
        original_filename=safe_name,
        storage_bucket=stored.bucket,
        object_key=stored.object_key,
        file_size_bytes=stored.size_bytes,
        sha256=stored.sha256,
        page_count=page_count,
        extraction_status="uploaded",
        extraction_error=None,
        extracted_payload={},
        extraction_meta={},
        uploaded_by_user_id=user_id,
        uploaded_by_email=user_email,
    )
    db.add(doc)
    if session_obj.status == "draft":
        session_obj.status = "in_progress"
    session_obj.comparison_status = "idle"
    session_obj.comparison_error = None
    session_obj.comparison_payload = {}
    session_obj.comparison_meta = {}
    flag_modified(session_obj, "comparison_payload")
    flag_modified(session_obj, "comparison_meta")
    session_obj.updated_at = now
    db.commit()
    return serialize_session_detail(_get_active_session(db, session_id))


def remove_slot_document(db: Session, *, session_id: str, slot: str) -> dict[str, Any]:
    clean_slot = _validate_slot(slot)
    session_obj = _get_active_session(db, session_id)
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
    session_obj.comparison_status = "idle"
    session_obj.comparison_error = None
    session_obj.comparison_payload = {}
    session_obj.comparison_meta = {}
    flag_modified(session_obj, "comparison_payload")
    flag_modified(session_obj, "comparison_meta")
    session_obj.updated_at = now
    db.commit()
    return serialize_session_detail(_get_active_session(db, session_id))


def fetch_slot_pdf_bytes(db: Session, settings: Settings, *, session_id: str, slot: str) -> tuple[bytes, str]:
    clean_slot = _validate_slot(slot)
    _get_active_session(db, session_id)
    doc = db.scalar(
        select(NonMotorSessionDocument).where(
            NonMotorSessionDocument.session_id == session_id,
            NonMotorSessionDocument.slot == clean_slot,
            NonMotorSessionDocument.deleted_at.is_(None),
        )
    )
    if doc is None:
        raise AppError("No PDF found for this slot.", 404)

    storage = SupabaseStorage(settings, bucket=doc.storage_bucket)
    try:
        pdf_bytes = storage.download_bytes(doc.object_key)
    except StorageNotFound as exc:
        raise AppError("Stored PDF object could not be found in Non-Motor bucket.", 404) from exc
    except StorageError as exc:
        raise AppError(f"Could not download PDF: {exc}", 502) from exc
    return pdf_bytes, doc.original_filename


def _run_background_ai_comparison(
    settings: Settings,
    *,
    session_id: str,
    actor_user_id: str | None,
) -> None:
    from sqlalchemy.orm import sessionmaker

    engine = get_nonmotor_engine(settings)
    if engine is None:
        logger.error("Non-Motor engine unavailable for background AI comparison of session %s", session_id)
        return
    factory = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    started_mono = time.monotonic()

    try:
        with factory() as bg_db:
            sess = _get_active_session(bg_db, session_id)
            slot_map = _active_docs_by_slot(sess)
            slot_payloads = {
                s: doc.extracted_payload
                for s, doc in slot_map.items()
                if doc is not None and doc.extraction_status == "ready" and isinstance(doc.extracted_payload, dict)
            }
            if len(slot_payloads) < 2:
                sess.comparison_status = "idle"
                sess.comparison_error = None
                bg_db.commit()
                return
            session_title = sess.title

        comp_payload, comp_meta = run_ai_semantic_comparison(
            slot_payloads,
            session_title=session_title,
            actor_user_id=actor_user_id,
        )
        duration_seconds = round(float(comp_meta.get("duration_seconds") or (time.monotonic() - started_mono)), 1)
        with factory() as bg_db:
            sess = bg_db.get(NonMotorSession, session_id)
            if sess is not None and sess.deleted_at is None:
                prev_progress = (sess.comparison_meta or {}).get("progress") if isinstance(sess.comparison_meta, dict) else {}
                started_at = prev_progress.get("started_at") if isinstance(prev_progress, dict) else None
                merged_meta = dict(comp_meta or {})
                merged_meta["duration_seconds"] = duration_seconds
                merged_meta["progress"] = {
                    "stage": "ready",
                    "stage_label": "AI review ready",
                    "progress_pct": 100,
                    "started_at": started_at,
                    "completed_at": utcnow().isoformat(),
                    "duration_seconds": duration_seconds,
                }
                sess.comparison_payload = comp_payload
                sess.comparison_meta = merged_meta
                sess.comparison_status = "ready"
                sess.comparison_error = None
                sess.updated_at = utcnow()
                flag_modified(sess, "comparison_payload")
                flag_modified(sess, "comparison_meta")
                bg_db.commit()
    except Exception as exc:
        logger.warning("Non-Motor AI comparison failed for session %s: %s", session_id, exc)
        try:
            with factory() as bg_db:
                sess = bg_db.get(NonMotorSession, session_id)
                if sess is not None and sess.deleted_at is None:
                    sess.comparison_status = "failed"
                    sess.comparison_error = str(exc)[:600] or "AI semantic comparison failed."
                    sess.updated_at = utcnow()
                    bg_db.commit()
        except Exception:
            logger.exception("Could not persist failed AI comparison state for session %s", session_id)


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
) -> None:
    from sqlalchemy.orm import sessionmaker

    engine = get_nonmotor_engine(settings)
    if engine is None:
        logger.error("Non-Motor engine unavailable for background extraction of doc %s", document_id)
        return
    factory = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    started_mono = time.monotonic()

    def _update_doc_progress(fields: dict[str, Any]) -> None:
        try:
            with factory() as prog_db:
                d = prog_db.get(NonMotorSessionDocument, document_id)
                if d is not None and d.deleted_at is None and d.extraction_status == "extracting":
                    meta = dict(d.extraction_meta or {}) if isinstance(d.extraction_meta, dict) else {}
                    prev_prog = dict(meta.get("progress") or {}) if isinstance(meta.get("progress"), dict) else {}
                    prev_prog.update(fields)
                    meta["progress"] = prev_prog
                    d.extraction_meta = meta
                    d.updated_at = utcnow()
                    flag_modified(d, "extraction_meta")
                    prog_db.commit()
        except Exception:
            logger.debug("Ignoring Non-Motor progress update error for doc %s", document_id, exc_info=True)

    should_compare = False
    try:
        _update_doc_progress({
            "stage": "downloading",
            "stage_label": "Downloading PDF from secure storage...",
            "progress_pct": 10,
        })
        storage = SupabaseStorage(settings, bucket=storage_bucket)
        pdf_bytes = storage.download_bytes(object_key)
        extract_kwargs: dict[str, Any] = {
            "filename": filename,
            "slot": slot,
            "actor_user_id": actor_user_id,
        }
        try:
            if "on_progress" in inspect.signature(extract_non_motor_pdf_with_vision).parameters:
                extract_kwargs["on_progress"] = _update_doc_progress
        except (TypeError, ValueError):
            pass

        payload, meta = extract_non_motor_pdf_with_vision(pdf_bytes, **extract_kwargs)
        duration_seconds = round(float((meta or {}).get("duration_seconds") or (time.monotonic() - started_mono)), 1)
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
                }
                doc.extracted_payload = payload
                doc.extraction_meta = final_meta
                doc.extraction_status = "ready"
                doc.extraction_error = None
                doc.updated_at = utcnow()
                flag_modified(doc, "extracted_payload")
                flag_modified(doc, "extraction_meta")
                sess = bg_db.get(NonMotorSession, session_id)
                if sess is not None and sess.deleted_at is None:
                    sess.updated_at = utcnow()
                    if auto_compare:
                        ready_cnt = sum(
                            1
                            for d in (sess.documents or [])
                            if d.deleted_at is None and d.extraction_status == "ready"
                        )
                        if ready_cnt >= 2:
                            sess.comparison_status = "running"
                            sess.comparison_error = None
                            comp_meta = dict(sess.comparison_meta or {}) if isinstance(sess.comparison_meta, dict) else {}
                            comp_meta["progress"] = {
                                "stage": "comparing",
                                "stage_label": "Comparing documents & preparing AI review...",
                                "progress_pct": 25,
                                "started_at": utcnow().isoformat(),
                                "estimated_total_seconds": 22,
                            }
                            sess.comparison_meta = comp_meta
                            flag_modified(sess, "comparison_meta")
                            should_compare = True
                bg_db.commit()
    except Exception as exc:
        logger.warning("Non-Motor Vision extraction failed for doc %s (%s): %s", document_id, filename, exc)
        try:
            with factory() as bg_db:
                doc = bg_db.get(NonMotorSessionDocument, document_id)
                if doc is not None and doc.deleted_at is None:
                    doc.extraction_status = "failed"
                    doc.extraction_error = str(exc)[:600] or "AI Vision extraction failed."
                    doc.updated_at = utcnow()
                    bg_db.commit()
        except Exception:
            logger.exception("Could not persist failed extraction state for doc %s", document_id)
        return

    if should_compare:
        _run_background_ai_comparison(
            settings,
            session_id=session_id,
            actor_user_id=actor_user_id,
        )


def start_slot_extraction(
    db: Session,
    settings: Settings,
    *,
    session_id: str,
    slot: str,
    actor_user_id: str | None,
    run_sync: bool = False,
    auto_compare: bool = True,
) -> dict[str, Any]:
    clean_slot = _validate_slot(slot)
    session_obj = _get_active_session(db, session_id)
    doc = db.scalar(
        select(NonMotorSessionDocument).where(
            NonMotorSessionDocument.session_id == session_obj.id,
            NonMotorSessionDocument.slot == clean_slot,
            NonMotorSessionDocument.deleted_at.is_(None),
        )
    )
    if doc is None:
        raise AppError("Upload a PDF in this column before extracting.", 404)

    now = utcnow()
    pages_total = int(doc.page_count or 0)
    est_seconds = max(18, min(95, 14 + (pages_total or 4) * 3))
    existing_meta = dict(doc.extraction_meta or {}) if isinstance(doc.extraction_meta, dict) else {}
    existing_meta["progress"] = {
        "stage": "queued",
        "stage_label": "Starting PDF extraction...",
        "progress_pct": 5,
        "started_at": now.isoformat(),
        "pages_total": pages_total,
        "estimated_total_seconds": est_seconds,
    }
    doc.extraction_status = "extracting"
    doc.extraction_error = None
    doc.extraction_meta = existing_meta
    doc.updated_at = now
    session_obj.updated_at = now
    flag_modified(doc, "extraction_meta")
    db.commit()

    kwargs = {
        "settings": settings,
        "session_id": str(session_obj.id),
        "document_id": str(doc.id),
        "slot": clean_slot,
        "storage_bucket": doc.storage_bucket,
        "object_key": doc.object_key,
        "filename": doc.original_filename,
        "actor_user_id": actor_user_id,
        "auto_compare": auto_compare,
    }
    if run_sync:
        _run_background_extraction(**kwargs)
    else:
        t = threading.Thread(
            target=_run_background_extraction,
            kwargs=kwargs,
            daemon=True,
            name=f"nm-extract-{str(doc.id)[:8]}",
        )
        t.start()

    return serialize_session_detail(_get_active_session(db, session_id))


def start_session_ai_comparison(
    db: Session,
    settings: Settings,
    *,
    session_id: str,
    actor_user_id: str | None,
    run_sync: bool = False,
) -> dict[str, Any]:
    session_obj = _get_active_session(db, session_id)
    slot_map = _active_docs_by_slot(session_obj)
    ready_count = sum(1 for d in slot_map.values() if d is not None and d.extraction_status == "ready")
    if ready_count < 2:
        raise AppError("Extract at least 2 documents before running AI comparison.", 400)

    now = utcnow()
    comp_meta = dict(session_obj.comparison_meta or {}) if isinstance(session_obj.comparison_meta, dict) else {}
    comp_meta["progress"] = {
        "stage": "comparing",
        "stage_label": "Analyzing differences, risks & client summary...",
        "progress_pct": 25,
        "started_at": now.isoformat(),
        "estimated_total_seconds": 22,
    }
    session_obj.comparison_status = "running"
    session_obj.comparison_error = None
    session_obj.comparison_meta = comp_meta
    session_obj.updated_at = now
    flag_modified(session_obj, "comparison_meta")
    db.commit()

    if run_sync:
        _run_background_ai_comparison(
            settings,
            session_id=str(session_obj.id),
            actor_user_id=actor_user_id,
        )
    else:
        t = threading.Thread(
            target=_run_background_ai_comparison,
            kwargs={
                "settings": settings,
                "session_id": str(session_obj.id),
                "actor_user_id": actor_user_id,
            },
            daemon=True,
            name=f"nm-compare-{str(session_obj.id)[:8]}",
        )
        t.start()

    return serialize_session_detail(_get_active_session(db, session_id))


def list_session_messages(db: Session, session_id: str) -> list[dict[str, Any]]:
    _get_active_session(db, session_id)
    rows = db.scalars(
        select(NonMotorSessionMessage)
        .where(NonMotorSessionMessage.session_id == session_id)
        .order_by(asc(NonMotorSessionMessage.created_at))
    ).all()
    return [_serialize_message(r) for r in rows]


def send_session_chat_message(
    db: Session,
    *,
    session_id: str,
    question: str,
    user_id: str | None,
) -> dict[str, Any]:
    clean_q = (question or "").strip()
    if not clean_q:
        raise AppError("Please enter a question for the session assistant.", 400)

    session_obj = _get_active_session(db, session_id)
    slot_map = _active_docs_by_slot(session_obj)
    slot_payloads = {
        slot: doc.extracted_payload
        for slot, doc in slot_map.items()
        if doc is not None and doc.extraction_status == "ready" and isinstance(doc.extracted_payload, dict)
    }

    prior_rows = db.scalars(
        select(NonMotorSessionMessage)
        .where(NonMotorSessionMessage.session_id == session_id)
        .order_by(asc(NonMotorSessionMessage.created_at))
    ).all()
    history = [{"role": r.role, "content": r.content} for r in prior_rows]

    user_msg = NonMotorSessionMessage(
        session_id=session_obj.id,
        role="user",
        content=clean_q,
        citations=[],
        created_by_user_id=user_id,
    )
    db.add(user_msg)
    db.flush()

    answer_text, citations = run_non_motor_session_chat(
        clean_q,
        history=history,
        session_title=session_obj.title,
        slot_payloads=slot_payloads,
        comparison_payload=session_obj.comparison_payload,
        actor_user_id=user_id,
    )

    assistant_msg = NonMotorSessionMessage(
        session_id=session_obj.id,
        role="assistant",
        content=answer_text,
        citations=citations,
        created_by_user_id=user_id,
    )
    db.add(assistant_msg)
    session_obj.updated_at = utcnow()
    db.commit()

    return {
        "reply": _serialize_message(assistant_msg),
        "messages": list_session_messages(db, session_id),
    }


def clear_session_messages(db: Session, session_id: str) -> dict[str, Any]:
    _get_active_session(db, session_id)
    db.execute(delete(NonMotorSessionMessage).where(NonMotorSessionMessage.session_id == session_id))
    db.commit()
    return {"ok": True, "messages": []}
