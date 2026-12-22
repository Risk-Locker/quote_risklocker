"""Option A Upload & Confirm review services: preview PDF, edit tenure/details, remove, confirm all."""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError
from app.non_motor.ams_models import VALID_INTAKE_DOC_ROLES
from app.non_motor.intake.intake_service import (
    _get_batch,
    _serialize_batch,
    attach_intake_item_to_session,
    recompute_batch_counts,
)
from app.non_motor.intake.timeline_linker import evaluate_intake_routing
from app.non_motor.models import (
    VALID_SLOTS,
    NonMotorIntakeBatch,
    NonMotorIntakeItem,
    NonMotorSessionDocument,
    utcnow,
)
from app.non_motor.studio.studio_patterns_service import list_insurer_profiles
from app.storage.supabase import StorageError, StorageNotFound, SupabaseStorage

_UNSET = object()


def _safe_delete_orphan_object(
    db: Session,
    settings: Settings,
    *,
    bucket: str | None,
    object_key: str | None,
    exclude_item_id: str | None = None,
    exclude_batch_id: str | None = None,
) -> None:
    """Best-effort delete of storage PDF only when no other item or active document references it."""
    if not bucket or not object_key:
        return
    item_q = select(func.count(NonMotorIntakeItem.id)).where(
        NonMotorIntakeItem.storage_bucket == bucket,
        NonMotorIntakeItem.object_key == object_key,
    )
    if exclude_item_id:
        item_q = item_q.where(NonMotorIntakeItem.id != exclude_item_id)
    if exclude_batch_id:
        item_q = item_q.where(NonMotorIntakeItem.batch_id != exclude_batch_id)
    if int(db.scalar(item_q) or 0) > 0:
        return

    doc_count = db.scalar(
        select(func.count(NonMotorSessionDocument.id)).where(
            NonMotorSessionDocument.storage_bucket == bucket,
            NonMotorSessionDocument.object_key == object_key,
            NonMotorSessionDocument.deleted_at.is_(None),
        )
    )
    if int(doc_count or 0) > 0:
        return

    try:
        SupabaseStorage(settings, bucket=bucket).delete_pdf(object_key)
    except StorageError:
        pass


def fetch_intake_item_pdf_bytes(
    db: Session,
    settings: Settings,
    *,
    item_id: str,
) -> tuple[bytes, str]:
    """Stream the original uploaded PDF bytes for a staged or confirmed intake item."""
    item = db.get(NonMotorIntakeItem, item_id)
    if item is None:
        raise AppError("Uploaded file record not found.", 404)
    if not item.storage_bucket or not item.object_key:
        raise AppError("No PDF file is stored for this item (it may have been skipped as a duplicate).", 404)
    try:
        pdf_bytes = SupabaseStorage(settings, bucket=item.storage_bucket).download_bytes(item.object_key)
    except StorageNotFound as exc:
        raise AppError("The stored PDF file could not be found.", 404) from exc
    except StorageError as exc:
        raise AppError(f"Could not read PDF file: {exc}", 502) from exc
    return pdf_bytes, item.original_filename or "document.pdf"


def update_intake_item_fields(
    db: Session,
    *,
    item_id: str,
    insured_name: Any = _UNSET,
    policy_no: Any = _UNSET,
    insurer_name: Any = _UNSET,
    class_slug: Any = _UNSET,
    period_from: Any = _UNSET,
    period_to: Any = _UNSET,
    detected_doc_role: Any = _UNSET,
    target_slot: Any = _UNSET,
) -> dict[str, Any]:
    """Persist staff edits to client, insurer, policy number, tenure, type, or target column."""
    item = db.get(NonMotorIntakeItem, item_id)
    if item is None:
        raise AppError("Uploaded file record not found.", 404)
    if item.item_status == "auto_routed":
        raise AppError("This file is already confirmed in the Ledger. Edit it directly inside the policy workspace.", 409)

    next_from = item.detected_period_from if period_from is _UNSET else period_from
    next_to = item.detected_period_to if period_to is _UNSET else period_to
    if next_from and next_to and next_to < next_from:
        raise AppError("Policy end date must be on or after the start date.", 400)

    if detected_doc_role is not _UNSET and detected_doc_role is not None:
        clean_role = str(detected_doc_role).strip()
        if clean_role not in VALID_INTAKE_DOC_ROLES:
            raise AppError(f"Unsupported document type '{clean_role}'.", 400)
        item.detected_doc_role = clean_role

    if target_slot is not _UNSET and target_slot is not None:
        clean_slot = str(target_slot).strip()
        if clean_slot not in VALID_SLOTS:
            raise AppError("Choose Existing Policy, Renewal Quote, or Renewal Policy.", 400)
        item.target_slot = clean_slot

    if insured_name is not _UNSET:
        item.detected_insured_name = (str(insured_name).strip()[:255] or None) if insured_name is not None else None
    if policy_no is not _UNSET:
        item.detected_policy_no = (str(policy_no).strip()[:120] or None) if policy_no is not None else None
    if insurer_name is not _UNSET:
        item.detected_insurer_name = (str(insurer_name).strip()[:160] or None) if insurer_name is not None else None
    if class_slug is not _UNSET:
        item.detected_class_slug = (str(class_slug).strip()[:64] or None) if class_slug is not None else None
    item.detected_period_from = next_from
    item.detected_period_to = next_to

    if item.item_status in ("needs_verification", "queued", "failed"):
        chosen_role = item.detected_doc_role
        chosen_slot = item.target_slot
        insurer_profiles = list_insurer_profiles(db)
        routing = evaluate_intake_routing(
            db,
            detected_doc_role=chosen_role,
            insured_name=item.detected_insured_name,
            brn_or_nric=None,
            policy_no=item.detected_policy_no,
            insurer_name=item.detected_insurer_name,
            class_slug=item.detected_class_slug,
            period_from=item.detected_period_from,
            period_to=item.detected_period_to,
            risk_location_short=None,
            insurer_profiles=insurer_profiles,
        )
        item.matched_client_id = routing["matched_client_id"]
        item.matched_program_id = routing["matched_program_id"]
        item.matched_session_id = routing["matched_session_id"]
        item.match_confidence = routing["confidence"]
        item.target_slot = chosen_slot or routing["target_slot"]
        item.match_reason = "Updated by staff — ready to confirm."
        if item.item_status in ("queued", "failed"):
            item.item_status = "needs_verification"
            item.error_message = None

    item.updated_at = utcnow()
    batch = _get_batch(db, str(item.batch_id), with_items=True)
    recompute_batch_counts(db, batch)
    db.commit()
    return _serialize_batch(_get_batch(db, str(batch.id)), include_items=True)


def delete_intake_item(
    db: Session,
    settings: Settings,
    *,
    item_id: str,
) -> dict[str, Any]:
    """Remove an uploaded file from the upload queue/history and clean up orphan storage PDF."""
    item = db.get(NonMotorIntakeItem, item_id)
    if item is None:
        raise AppError("Uploaded file record not found.", 404)
    batch_id = str(item.batch_id)
    bucket, okey = item.storage_bucket, item.object_key
    db.delete(item)
    db.flush()
    _safe_delete_orphan_object(db, settings, bucket=bucket, object_key=okey, exclude_item_id=item_id)
    batch = _get_batch(db, batch_id, with_items=True)
    recompute_batch_counts(db, batch)
    db.commit()
    return _serialize_batch(_get_batch(db, batch_id), include_items=True)


def delete_intake_batch(
    db: Session,
    settings: Settings,
    *,
    batch_id: str,
) -> dict[str, Any]:
    """Remove an upload batch and clean up any unreferenced stored PDFs."""
    batch = _get_batch(db, batch_id, with_items=True)
    refs = [(i.storage_bucket, i.object_key) for i in (batch.items or []) if i.storage_bucket and i.object_key]
    for bucket, okey in refs:
        _safe_delete_orphan_object(db, settings, bucket=bucket, object_key=okey, exclude_batch_id=batch_id)
    db.delete(batch)
    db.commit()
    return {"deleted": True, "batch_id": batch_id}


def _confirm_sort_key(item: NonMotorIntakeItem) -> tuple[date, int, str]:
    role_rank = {
        "past_policy": 0,
        "active_existing_policy": 1,
        "renewal_quote": 2,
        "issued_renewal_policy": 3,
    }.get(item.detected_doc_role, 4)
    return (item.detected_period_from or date(9999, 12, 31), role_rank, item.original_filename or "")


def confirm_all_ready_items(
    db: Session,
    settings: Settings,
    *,
    batch_id: str,
    item_ids: list[str] | None = None,
    user_id: str | None = None,
    user_email: str | None = None,
    trigger_extract: bool = True,
) -> dict[str, Any]:
    """Confirm selected or all pending items into the Renewal Ledger / Archive in chronological order."""
    batch = _get_batch(db, batch_id, with_items=True)
    wanted = {str(x) for x in item_ids} if item_ids else None
    pending = [
        i
        for i in (batch.items or [])
        if i.item_status == "needs_verification" and (wanted is None or str(i.id) in wanted)
    ]
    if not pending:
        raise AppError("No files are waiting to be confirmed.", 400)

    pending.sort(key=_confirm_sort_key)
    insurer_profiles = list_insurer_profiles(db)
    confirmed_count = 0

    for item in pending:
        if not item.storage_bucket or not item.object_key:
            continue
        routing = evaluate_intake_routing(
            db,
            detected_doc_role=item.detected_doc_role,
            insured_name=item.detected_insured_name,
            brn_or_nric=None,
            policy_no=item.detected_policy_no,
            insurer_name=item.detected_insurer_name,
            class_slug=item.detected_class_slug,
            period_from=item.detected_period_from,
            period_to=item.detected_period_to,
            risk_location_short=None,
            insurer_profiles=insurer_profiles,
        )
        is_archive = item.detected_doc_role == "past_policy" or bool(routing.get("should_archive"))
        target_slot = "existing_policy" if is_archive else (item.target_slot or routing.get("target_slot") or "existing_policy")
        attach_session_id = None if is_archive else (
            routing["matched_session_id"] if routing["action"] == "attach_slot" else str(item.matched_session_id) if item.matched_session_id else None
        )
        if not is_archive and target_slot == "existing_policy" and routing["action"] == "create_cycle":
            attach_session_id = None

        attach_intake_item_to_session(
            db,
            settings,
            item=item,
            batch=batch,
            session_id=attach_session_id,
            slot=target_slot,
            archive=is_archive,
            archive_reason="expired_past_year" if is_archive else None,
            client_id=routing["matched_client_id"] or (str(item.matched_client_id) if item.matched_client_id else None),
            program_id=routing["matched_program_id"] or (str(item.matched_program_id) if item.matched_program_id else None),
            user_id=user_id,
            user_email=user_email,
            trigger_extract=trigger_extract,
        )
        item.item_status = "auto_routed"
        item.match_reason = "Confirmed and added to Archive." if is_archive else "Confirmed and added to Ledger."
        item.updated_at = utcnow()
        confirmed_count += 1

    recompute_batch_counts(db, batch)
    db.commit()
    return {
        "batch": _serialize_batch(_get_batch(db, batch_id), include_items=True),
        "confirmed_count": confirmed_count,
    }
