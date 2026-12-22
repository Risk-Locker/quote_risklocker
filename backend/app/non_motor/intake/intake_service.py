"""Bulk mixed-PDF Intake batch CRUD, SHA-256 dedupe, slot attachment & Verification Gate actions."""

from __future__ import annotations

import hashlib
from typing import Any
from uuid import uuid4

from sqlalchemy import desc, select
from sqlalchemy.orm import Session, selectinload

from app.core.config import Settings
from app.core.errors import AppError
from app.non_motor.clients.client_portfolio_service import find_or_create_client, find_or_create_program
from app.non_motor.domain.flexible_dates import compute_duration_days, format_duration_label
from app.non_motor.domain.policy_identifiers import normalize_policy_no
from app.non_motor.intake.timeline_linker import relink_program_chronology
from app.non_motor.ledger.cycle_and_stage_helper import (
    archive_session_record,
    find_cycle_policy_conflict,
    reset_stale_slot_signoffs,
)
from app.non_motor.models import (
    VALID_SLOTS,
    NonMotorIntakeBatch,
    NonMotorIntakeItem,
    NonMotorSession,
    NonMotorSessionDocument,
    utcnow,
)
from app.non_motor.sessions.slot_document_service import (
    NON_MOTOR_MAX_PDF_BYTES,
    _next_slot_revision,
    _reset_session_comparison,
    _safe_filename,
    _soft_retire_active_slot_docs,
    _validate_and_scan_pdf,
)
from app.storage.supabase import StorageError, SupabaseStorage


def _serialize_item(item: NonMotorIntakeItem) -> dict[str, Any]:
    dur_days = compute_duration_days(item.detected_period_from, item.detected_period_to)
    return {
        "id": str(item.id),
        "batch_id": str(item.batch_id),
        "original_filename": item.original_filename,
        "sha256": item.sha256,
        "file_size_bytes": int(item.file_size_bytes or 0),
        "page_count": int(item.page_count or 0),
        "has_pdf": bool(item.storage_bucket and item.object_key),
        "tenure_label": format_duration_label(dur_days) if dur_days is not None else None,
        "item_status": item.item_status,
        "detected_doc_role": item.detected_doc_role,
        "detected_insured_name": item.detected_insured_name,
        "detected_policy_no": item.detected_policy_no,
        "detected_insurer_name": item.detected_insurer_name,
        "detected_class_slug": item.detected_class_slug,
        "detected_period_from": item.detected_period_from.isoformat() if item.detected_period_from else None,
        "detected_period_to": item.detected_period_to.isoformat() if item.detected_period_to else None,
        "match_confidence": item.match_confidence,
        "match_reason": item.match_reason or "",
        "matched_client_id": str(item.matched_client_id) if item.matched_client_id else None,
        "matched_program_id": str(item.matched_program_id) if item.matched_program_id else None,
        "matched_session_id": str(item.matched_session_id) if item.matched_session_id else None,
        "target_slot": item.target_slot,
        "error_message": item.error_message,
        "created_at": item.created_at.isoformat() if item.created_at else None,
        "updated_at": item.updated_at.isoformat() if item.updated_at else None,
    }


def _serialize_batch(batch: NonMotorIntakeBatch, *, include_items: bool = False) -> dict[str, Any]:
    out = {
        "id": str(batch.id),
        "label": batch.label,
        "archive_fast_mode": bool(batch.archive_fast_mode),
        "status": batch.status,
        "total_files": int(batch.total_files or 0),
        "duplicate_count": int(batch.duplicate_count or 0),
        "processed_count": int(batch.processed_count or 0),
        "needs_review_count": int(batch.needs_review_count or 0),
        "archive_routed_count": int(batch.archive_routed_count or 0),
        "active_routed_count": int(batch.active_routed_count or 0),
        "rejected_count": int(batch.rejected_count or 0),
        "created_by_email": batch.created_by_email,
        "created_at": batch.created_at.isoformat() if batch.created_at else None,
        "updated_at": batch.updated_at.isoformat() if batch.updated_at else None,
        "completed_at": batch.completed_at.isoformat() if batch.completed_at else None,
    }
    if include_items:
        items = sorted(batch.items or [], key=lambda x: (x.created_at or utcnow(), x.original_filename))
        out["items"] = [_serialize_item(i) for i in items]
    return out


def recompute_batch_counts(db: Session, batch: NonMotorIntakeBatch) -> None:
    """Recompute all batch counters and status directly from persisted queue rows."""
    items = list(
        db.scalars(select(NonMotorIntakeItem).where(NonMotorIntakeItem.batch_id == batch.id)).all()
    )
    dup = sum(1 for i in items if i.item_status == "duplicate_skipped")
    auto_ok = [i for i in items if i.item_status == "auto_routed"]
    review = sum(1 for i in items if i.item_status == "needs_verification")
    rejected = sum(1 for i in items if i.item_status == "rejected_non_scope")
    failed = sum(1 for i in items if i.item_status == "failed")
    queued_or_busy = sum(1 for i in items if i.item_status in ("queued", "classifying"))
    archive_routed = sum(1 for i in auto_ok if i.detected_doc_role == "past_policy")
    active_routed = len(auto_ok) - archive_routed

    batch.total_files = len(items)
    batch.duplicate_count = dup
    batch.processed_count = len(auto_ok) + review + rejected + failed
    batch.needs_review_count = review
    batch.archive_routed_count = archive_routed
    batch.active_routed_count = active_routed
    batch.rejected_count = rejected

    if batch.status != "cancelled":
        if queued_or_busy > 0 and batch.status == "processing":
            pass
        elif queued_or_busy == 0 and items:
            if review > 0:
                batch.status = "needs_review"
            else:
                batch.status = "completed"
                batch.completed_at = batch.completed_at or utcnow()
    batch.updated_at = utcnow()


def _get_batch(db: Session, batch_id: str, *, with_items: bool = True) -> NonMotorIntakeBatch:
    stmt = select(NonMotorIntakeBatch).where(NonMotorIntakeBatch.id == batch_id)
    if with_items:
        stmt = stmt.options(selectinload(NonMotorIntakeBatch.items))
    batch = db.scalar(stmt)
    if batch is None:
        raise AppError("Bulk upload batch not found.", 404)
    return batch


def create_intake_batch(
    db: Session,
    *,
    label: str | None = None,
    archive_fast_mode: bool = False,
    user_id: str | None = None,
    user_email: str | None = None,
) -> dict[str, Any]:
    clean_label = (label or "").strip()[:200] or "Policy Upload"
    batch = NonMotorIntakeBatch(
        label=clean_label,
        archive_fast_mode=bool(archive_fast_mode),
        status="staging",
        created_by_user_id=user_id,
        created_by_email=user_email,
    )
    db.add(batch)
    db.commit()
    return _serialize_batch(_get_batch(db, str(batch.id)), include_items=True)


def list_intake_batches(db: Session) -> dict[str, Any]:
    rows = list(
        db.scalars(
            select(NonMotorIntakeBatch).order_by(desc(NonMotorIntakeBatch.created_at)).limit(40)
        ).all()
    )
    return {"batches": [_serialize_batch(b, include_items=False) for b in rows]}


def get_intake_batch_detail(db: Session, batch_id: str) -> dict[str, Any]:
    batch = _get_batch(db, batch_id, with_items=True)
    recompute_batch_counts(db, batch)
    return _serialize_batch(batch, include_items=True)


def _find_existing_duplicate_reason(db: Session, batch_id: str, sha256: str) -> str | None:
    existing_doc = db.scalar(
        select(NonMotorSessionDocument)
        .options(selectinload(NonMotorSessionDocument.session))
        .where(
            NonMotorSessionDocument.sha256 == sha256,
            NonMotorSessionDocument.deleted_at.is_(None),
        )
        .limit(1)
    )
    if existing_doc is not None:
        title = existing_doc.session.title if existing_doc.session else existing_doc.original_filename
        return f"Already uploaded in '{title}' — skipped duplicate."

    existing_item = db.scalar(
        select(NonMotorIntakeItem)
        .where(
            NonMotorIntakeItem.sha256 == sha256,
            NonMotorIntakeItem.item_status.notin_(("duplicate_skipped", "failed", "rejected_non_scope")),
        )
        .limit(1)
    )
    if existing_item is not None:
        if str(existing_item.batch_id) == str(batch_id):
            return f"Duplicate of '{existing_item.original_filename}' in this upload — skipped."
        return f"Already queued in an earlier bulk upload ('{existing_item.original_filename}') — skipped."
    return None


def add_files_to_batch(
    db: Session,
    settings: Settings,
    *,
    batch_id: str,
    files: list[tuple[str, bytes]],
    user_id: str | None = None,
    user_email: str | None = None,
) -> dict[str, Any]:
    _ = user_id, user_email
    batch = _get_batch(db, batch_id, with_items=True)
    if batch.status == "cancelled":
        raise AppError("This bulk upload batch was cancelled.", 409)
    if not files:
        raise AppError("Select at least one PDF file to upload.", 400)

    bucket_name = (
        getattr(settings, "non_motor_storage_bucket", "risklocker-nonmotor-pdfs")
        or "risklocker-nonmotor-pdfs"
    ).strip()
    storage = SupabaseStorage(settings, bucket=bucket_name)
    added_results: list[dict[str, Any]] = []

    for orig_name, raw_bytes in files:
        safe_name = _safe_filename(orig_name)
        try:
            scan_out = _validate_and_scan_pdf(raw_bytes, orig_name, settings)
            if isinstance(scan_out, tuple):
                raw_bytes, page_count = scan_out
            else:
                page_count = int(scan_out)
        except AppError as exc:
            bad_item = NonMotorIntakeItem(
                batch_id=batch.id,
                original_filename=safe_name,
                sha256=hashlib.sha256(raw_bytes or b"").hexdigest(),
                file_size_bytes=len(raw_bytes or b""),
                page_count=0,
                item_status="failed",
                detected_doc_role="unknown",
                match_confidence="low",
                match_reason=exc.message,
                error_message=exc.message,
            )
            db.add(bad_item)
            db.flush()
            added_results.append(_serialize_item(bad_item))
            continue

        sha = hashlib.sha256(raw_bytes).hexdigest()
        dup_reason = _find_existing_duplicate_reason(db, str(batch.id), sha)
        if dup_reason:
            dup_item = NonMotorIntakeItem(
                batch_id=batch.id,
                original_filename=safe_name,
                sha256=sha,
                file_size_bytes=len(raw_bytes),
                page_count=page_count,
                storage_bucket=None,
                object_key=None,
                item_status="duplicate_skipped",
                detected_doc_role="unknown",
                match_confidence="high",
                match_reason=dup_reason,
            )
            db.add(dup_item)
            db.flush()
            added_results.append(_serialize_item(dup_item))
            continue

        object_key = f"intake/{batch.id}/{uuid4()}-{safe_name}"
        try:
            stored = storage.upload_pdf(object_key, raw_bytes, max_bytes=NON_MOTOR_MAX_PDF_BYTES)
        except StorageError as exc:
            raise AppError(f"Failed to upload '{safe_name}': {exc}", 502) from exc

        item = NonMotorIntakeItem(
            batch_id=batch.id,
            original_filename=safe_name,
            sha256=stored.sha256 or sha,
            file_size_bytes=int(stored.size_bytes or len(raw_bytes)),
            page_count=page_count,
            storage_bucket=stored.bucket,
            object_key=stored.object_key,
            item_status="queued",
            detected_doc_role="unknown",
            match_confidence="low",
            match_reason="Waiting in sorting queue.",
        )
        db.add(item)
        db.flush()
        added_results.append(_serialize_item(item))

    recompute_batch_counts(db, batch)
    db.commit()
    return {
        "batch": _serialize_batch(_get_batch(db, str(batch.id)), include_items=True),
        "uploaded_items": added_results,
    }


def cancel_intake_batch(db: Session, batch_id: str) -> dict[str, Any]:
    batch = _get_batch(db, batch_id, with_items=True)
    batch.status = "cancelled"
    batch.updated_at = utcnow()
    db.commit()
    return _serialize_batch(_get_batch(db, batch_id), include_items=True)


def attach_intake_item_to_session(
    db: Session,
    settings: Settings,
    *,
    item: NonMotorIntakeItem,
    batch: NonMotorIntakeBatch,
    session_id: str | None = None,
    slot: str = "existing_policy",
    archive: bool = False,
    archive_reason: str | None = None,
    client_id: str | None = None,
    program_id: str | None = None,
    user_id: str | None = None,
    user_email: str | None = None,
    trigger_extract: bool = True,
) -> NonMotorSession:
    """Create or attach a queued intake PDF into a Non-Motor session + timeline."""
    clean_slot = slot if slot in VALID_SLOTS else "existing_policy"
    if not item.storage_bucket or not item.object_key:
        raise AppError("This file has no stored PDF available to attach.", 400)

    resolved_client_id = client_id or (str(item.matched_client_id) if item.matched_client_id else None)
    if not resolved_client_id and item.detected_insured_name:
        client_obj, _ = find_or_create_client(db, display_name=item.detected_insured_name)
        resolved_client_id = str(client_obj.id)

    norm_pol = normalize_policy_no(item.detected_policy_no)
    resolved_prog_id = program_id or (str(item.matched_program_id) if item.matched_program_id else None)
    if not resolved_prog_id and resolved_client_id:
        prog_obj, _ = find_or_create_program(
            db,
            client_id=resolved_client_id,
            class_slug=item.detected_class_slug,
            master_policy_no_norm=norm_pol,
            insurer_name=item.detected_insurer_name,
            risk_location_short=None,
            fallback_name=item.detected_class_slug or "Commercial Policy",
        )
        resolved_prog_id = str(prog_obj.id)

    sess: NonMotorSession | None = None
    if session_id:
        sess = db.scalar(
            select(NonMotorSession)
            .options(selectinload(NonMotorSession.documents))
            .where(NonMotorSession.id == session_id, NonMotorSession.deleted_at.is_(None))
        )
        if sess is None:
            raise AppError("Target policy deal not found.", 404)
    else:
        cycle_year = (
            item.detected_period_from.year
            if item.detected_period_from
            else (item.detected_period_to.year if item.detected_period_to else None)
        )
        safe_norm_pol = norm_pol
        if safe_norm_pol and clean_slot == "existing_policy":
            conflict = find_cycle_policy_conflict(db, session_id="", norm_policy_no=safe_norm_pol, period_to=item.detected_period_to)
            if conflict is not None:
                safe_norm_pol = None
        title_parts = [p for p in (item.detected_insured_name, item.detected_policy_no or item.original_filename) if p]
        sess = NonMotorSession(
            title=" · ".join(title_parts)[:200] or item.original_filename[:200],
            policy_class=(item.detected_class_slug or "")[:80] or None,
            class_ids=[item.detected_class_slug] if item.detected_class_slug else [],
            status="archived" if archive else "in_progress",
            workflow_stage="draft",
            existing_policy_no=item.detected_policy_no[:120] if (item.detected_policy_no and clean_slot == "existing_policy") else None,
            existing_policy_no_norm=safe_norm_pol if clean_slot == "existing_policy" else None,
            renewal_quote_no=item.detected_policy_no[:120] if (item.detected_policy_no and clean_slot == "renewal_quotation") else None,
            renewal_policy_no=item.detected_policy_no[:120] if (item.detected_policy_no and clean_slot == "renewal_policy") else None,
            insured_name=item.detected_insured_name,
            insurer_name=item.detected_insurer_name,
            existing_period_from=item.detected_period_from if clean_slot == "existing_policy" else None,
            existing_period_to=item.detected_period_to if clean_slot == "existing_policy" else None,
            renewal_period_from=item.detected_period_from if clean_slot != "existing_policy" else None,
            renewal_period_to=item.detected_period_to if clean_slot != "existing_policy" else None,
            client_id=resolved_client_id,
            program_id=resolved_prog_id,
            cycle_year=cycle_year,
            created_by_user_id=user_id,
            created_by_email=user_email,
        )
        db.add(sess)
        db.flush()

    now = utcnow()
    next_rev = _next_slot_revision(db, str(sess.id), clean_slot)
    _soft_retire_active_slot_docs(db, str(sess.id), clean_slot, now, delete_reason="replaced_revision")
    db.add(
        NonMotorSessionDocument(
            session_id=str(sess.id),
            slot=clean_slot,
            original_filename=item.original_filename,
            storage_bucket=item.storage_bucket,
            object_key=item.object_key,
            file_size_bytes=int(item.file_size_bytes or 0),
            sha256=item.sha256,
            page_count=int(item.page_count or 0),
            revision_number=next_rev,
            delete_reason="manual",
            extraction_status="uploaded",
            extraction_error=None,
            extracted_payload={},
            extraction_meta={},
            uploaded_by_user_id=user_id,
            uploaded_by_email=user_email,
        )
    )
    if resolved_client_id and not sess.client_id:
        sess.client_id = resolved_client_id
    if resolved_prog_id and not sess.program_id:
        sess.program_id = resolved_prog_id
    if archive:
        archive_session_record(sess, reason=archive_reason or "expired_past_year", now=now)
    reset_stale_slot_signoffs(sess, clean_slot)
    _reset_session_comparison(sess, now)
    db.flush()

    if sess.program_id:
        relink_program_chronology(db, str(sess.program_id))

    item.matched_client_id = str(sess.client_id) if sess.client_id else resolved_client_id
    item.matched_program_id = str(sess.program_id) if sess.program_id else resolved_prog_id
    item.matched_session_id = str(sess.id)
    item.target_slot = clean_slot
    item.updated_at = now
    db.flush()

    if trigger_extract:
        from app.non_motor.sessions.extraction_orchestrator import start_slot_extraction

        start_slot_extraction(
            db,
            settings,
            session_id=str(sess.id),
            slot=clean_slot,
            actor_user_id=user_id,
            run_sync=False,
            auto_compare=not archive,
            archive_fast_mode=bool(batch.archive_fast_mode and archive),
        )
    return sess


def resolve_intake_item(
    db: Session,
    settings: Settings,
    *,
    item_id: str,
    action: str,
    target_session_id: str | None = None,
    target_client_id: str | None = None,
    target_program_id: str | None = None,
    target_slot: str | None = None,
    user_id: str | None = None,
    user_email: str | None = None,
    trigger_extract: bool = True,
) -> dict[str, Any]:
    """Resolve an uncertain intake item using one of the 5 plain-English Verification Gate actions."""
    item = db.get(NonMotorIntakeItem, item_id)
    if item is None:
        raise AppError("Uploaded file record not found.", 404)
    batch = _get_batch(db, str(item.batch_id), with_items=True)
    clean_action = (action or "").strip().lower()
    if clean_action not in ("confirm_link", "create_new", "file_in_archive", "switch_slot", "skip"):
        raise AppError(f"Unsupported action '{action}'.", 400)

    if clean_action == "skip":
        item.item_status = "rejected_non_scope"
        item.match_reason = "Skipped by staff."
        item.updated_at = utcnow()
    elif clean_action == "switch_slot":
        clean_slot = (target_slot or "").strip().lower()
        if clean_slot not in VALID_SLOTS:
            raise AppError("Choose Existing Policy, Renewal Quote, or Renewal Policy.", 400)
        item.target_slot = clean_slot
        item.match_reason = f"Column switched to {clean_slot.replace('_', ' ').title()} — click Confirm Link or Create New to finish."
        item.updated_at = utcnow()
    elif clean_action == "confirm_link":
        sid = target_session_id or (str(item.matched_session_id) if item.matched_session_id else None)
        slot = target_slot or item.target_slot or "existing_policy"
        attach_intake_item_to_session(
            db, settings, item=item, batch=batch,
            session_id=sid, slot=slot, archive=False,
            client_id=target_client_id, program_id=target_program_id,
            user_id=user_id, user_email=user_email, trigger_extract=trigger_extract,
        )
        item.item_status = "auto_routed"
        item.match_reason = "Confirmed and added to Ledger."
    elif clean_action == "create_new":
        slot = target_slot or item.target_slot or "existing_policy"
        attach_intake_item_to_session(
            db, settings, item=item, batch=batch,
            session_id=None, slot=slot, archive=False,
            client_id=target_client_id, program_id=None,
            user_id=user_id, user_email=user_email, trigger_extract=trigger_extract,
        )
        item.item_status = "auto_routed"
        item.match_reason = "Confirmed and created as a new Ledger deal."
    elif clean_action == "file_in_archive":
        item.detected_doc_role = "past_policy"
        attach_intake_item_to_session(
            db, settings, item=item, batch=batch,
            session_id=None, slot="existing_policy",
            archive=True, archive_reason="expired_past_year",
            client_id=target_client_id, program_id=target_program_id,
            user_id=user_id, user_email=user_email, trigger_extract=trigger_extract,
        )
        item.item_status = "auto_routed"
        item.match_reason = "Confirmed and added to Archive."

    recompute_batch_counts(db, batch)
    db.commit()
    return _serialize_batch(_get_batch(db, str(batch.id)), include_items=True)
