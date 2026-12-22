"""DB-backed paced background worker for bulk mixed-PDF sorting (`rl_nonmotor`)."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import logging
import threading
from typing import Any, Callable

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.core.errors import AppError
from app.non_motor.db import get_nonmotor_engine
from app.non_motor.intake.intake_classifier import classify_intake_pdf
from app.non_motor.intake.intake_service import (
    _get_batch,
    _serialize_batch,
    attach_intake_item_to_session,
    recompute_batch_counts,
)
from app.non_motor.intake.timeline_linker import evaluate_intake_routing
from app.non_motor.ledger.benchmarks import load_nm_settings
from app.non_motor.models import NonMotorIntakeBatch, NonMotorIntakeItem, utcnow
from app.non_motor.studio.studio_patterns_service import list_insurer_profiles
from app.non_motor.studio.studio_service import list_studio_classes
from app.shared.text_utils import strip_nul_bytes
from app.storage.supabase import SupabaseStorage

logger = logging.getLogger(__name__)

MAX_CONCURRENT_INTAKE = 2
_active_batches_lock = threading.Lock()
_active_batch_ids: set[str] = set()

ClassifierFn = Callable[..., dict[str, Any]]


def _resolve_concurrency(db: Session) -> int:
    try:
        cfg = (load_nm_settings(db)).get("intake_pacing") or {}
        val = int(cfg.get("max_concurrent_files", MAX_CONCURRENT_INTAKE))
        return max(1, min(3, val))
    except Exception:
        return MAX_CONCURRENT_INTAKE


def _process_single_item(
    db: Session,
    settings: Settings,
    *,
    batch_id: str,
    item_id: str,
    actor_user_id: str | None,
    actor_email: str | None,
    studio_classes: list[dict[str, Any]],
    insurer_profiles: list[dict[str, Any]],
    classifier_fn: ClassifierFn,
    trigger_extract: bool,
    auto_route_high_confidence: bool = False,
) -> None:
    batch = _get_batch(db, batch_id, with_items=False)
    if batch.status == "cancelled":
        return
    item = db.get(NonMotorIntakeItem, item_id)
    if item is None or item.item_status not in ("queued", "classifying"):
        return

    item.item_status = "classifying"
    item.updated_at = utcnow()
    db.commit()

    try:
        if not item.storage_bucket or not item.object_key:
            raise RuntimeError("Missing stored PDF object.")
        pdf_bytes = SupabaseStorage(settings, bucket=item.storage_bucket).download_bytes(item.object_key)
        res = classifier_fn(
            pdf_bytes,
            filename=item.original_filename,
            studio_classes=studio_classes,
            insurer_profiles=insurer_profiles,
            actor_user_id=actor_user_id,
        )
    except Exception as exc:
        item = db.get(NonMotorIntakeItem, item_id)
        if item is not None:
            item.item_status = "failed"
            item.error_message = strip_nul_bytes(str(exc)[:500]) or "Failed to sort PDF."
            item.match_reason = "Could not process this file — please retry or upload directly."
            item.updated_at = utcnow()
            batch = _get_batch(db, batch_id, with_items=False)
            recompute_batch_counts(db, batch)
            db.commit()
        return

    batch = _get_batch(db, batch_id, with_items=False)
    if batch.status == "cancelled":
        return
    item = db.get(NonMotorIntakeItem, item_id)
    if item is None:
        return

    role = str(res.get("detected_doc_role") or "unknown")
    item.detected_doc_role = role
    item.detected_insured_name = strip_nul_bytes(res.get("insured_name"))
    item.detected_policy_no = strip_nul_bytes(res.get("policy_no"))
    item.detected_insurer_name = strip_nul_bytes(res.get("insurer_name"))
    item.detected_class_slug = strip_nul_bytes(res.get("class_slug"))
    item.detected_period_from = res.get("period_from")
    item.detected_period_to = res.get("period_to")
    if int(res.get("page_count") or 0) > 0:
        item.page_count = int(res["page_count"])

    if role in ("misfiled_motor", "receipt_or_invoice"):
        item.item_status = "rejected_non_scope"
        item.match_confidence = "high"
        item.match_reason = str(res.get("match_reason") or "Outside active Non-Motor Renewal Ledger scope.")
    elif role in ("endorsement", "unknown"):
        item.item_status = "needs_verification"
        item.match_confidence = "low"
        item.match_reason = str(res.get("match_reason") or "Needs quick staff check before filing.")
    else:
        routing = evaluate_intake_routing(
            db,
            detected_doc_role=role,
            insured_name=item.detected_insured_name,
            brn_or_nric=res.get("brn_or_nric"),
            policy_no=item.detected_policy_no,
            insurer_name=item.detected_insurer_name,
            class_slug=item.detected_class_slug,
            period_from=item.detected_period_from,
            period_to=item.detected_period_to,
            risk_location_short=res.get("risk_location_short"),
            insurer_profiles=insurer_profiles,
        )
        item.match_confidence = routing["confidence"]
        item.match_reason = routing["reason"]
        item.matched_client_id = routing["matched_client_id"]
        item.matched_program_id = routing["matched_program_id"]
        item.matched_session_id = routing["matched_session_id"]
        item.target_slot = routing["target_slot"]

        if auto_route_high_confidence and routing["confidence"] == "high" and routing["action"] in ("attach_slot", "create_cycle"):
            should_archive = bool(routing.get("should_archive"))
            attach_intake_item_to_session(
                db,
                settings,
                item=item,
                batch=batch,
                session_id=routing["matched_session_id"] if routing["action"] == "attach_slot" else None,
                slot=routing["target_slot"],
                archive=should_archive,
                archive_reason="expired_past_year" if should_archive else None,
                client_id=routing["matched_client_id"],
                program_id=routing["matched_program_id"],
                user_id=actor_user_id,
                user_email=actor_email,
                trigger_extract=trigger_extract,
            )
            item.item_status = "auto_routed"
        else:
            item.item_status = "needs_verification"

    item.updated_at = utcnow()
    recompute_batch_counts(db, batch)
    db.commit()


def _run_batch_coordinator(
    settings: Settings,
    *,
    batch_id: str,
    actor_user_id: str | None,
    actor_email: str | None,
    classifier_fn: ClassifierFn,
    trigger_extract: bool,
    auto_route_high_confidence: bool = False,
) -> None:
    engine = get_nonmotor_engine(settings)
    if engine is None:
        logger.error("Non-Motor engine unavailable for intake batch %s", batch_id)
        return
    factory = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    try:
        with factory() as prep_db:
            concurrency = _resolve_concurrency(prep_db)
            studio_classes = list_studio_classes(prep_db)
            insurer_profiles = list_insurer_profiles(prep_db)
            queued_ids = [
                str(i.id)
                for i in prep_db.scalars(
                    select(NonMotorIntakeItem).where(
                        NonMotorIntakeItem.batch_id == batch_id,
                        NonMotorIntakeItem.item_status.in_(("queued", "classifying")),
                    )
                ).all()
            ]

        def _worker(iid: str) -> None:
            with factory() as item_db:
                _process_single_item(
                    item_db,
                    settings,
                    batch_id=batch_id,
                    item_id=iid,
                    actor_user_id=actor_user_id,
                    actor_email=actor_email,
                    studio_classes=studio_classes,
                    insurer_profiles=insurer_profiles,
                    classifier_fn=classifier_fn,
                    trigger_extract=trigger_extract,
                    auto_route_high_confidence=auto_route_high_confidence,
                )

        with ThreadPoolExecutor(max_workers=concurrency) as pool:
            futs = [pool.submit(_worker, iid) for iid in queued_ids]
            for fut in as_completed(futs):
                try:
                    fut.result()
                except Exception:
                    logger.exception("Intake worker failed inside batch %s", batch_id)

        with factory() as done_db:
            batch = done_db.get(NonMotorIntakeBatch, batch_id)
            if batch is not None:
                recompute_batch_counts(done_db, batch)
                done_db.commit()
    finally:
        with _active_batches_lock:
            _active_batch_ids.discard(batch_id)


def start_intake_batch_processing(
    db: Session,
    settings: Settings,
    *,
    batch_id: str,
    actor_user_id: str | None,
    actor_email: str | None,
    run_sync: bool = False,
    classifier_fn: ClassifierFn | None = None,
    trigger_extract: bool = True,
    auto_route_high_confidence: bool = False,
) -> dict[str, Any]:
    """Start or resume paced sorting for uploaded PDFs (Option A: stages items for confirmation by default)."""
    batch = _get_batch(db, batch_id, with_items=True)
    if batch.status == "cancelled":
        raise AppError("This upload batch was cancelled.", 409)
    fn = classifier_fn or classify_intake_pdf

    # Recover any items left in 'classifying' across a restart back to 'queued'
    for item in batch.items or []:
        if item.item_status == "classifying":
            item.item_status = "queued"
            item.updated_at = utcnow()
    queued_ids = [str(i.id) for i in (batch.items or []) if i.item_status == "queued"]
    if not queued_ids:
        recompute_batch_counts(db, batch)
        db.commit()
        return _serialize_batch(_get_batch(db, batch_id), include_items=True)

    batch.status = "processing"
    batch.updated_at = utcnow()
    db.commit()

    if run_sync:
        studio_classes = list_studio_classes(db)
        insurer_profiles = list_insurer_profiles(db)
        for iid in queued_ids:
            _process_single_item(
                db,
                settings,
                batch_id=batch_id,
                item_id=iid,
                actor_user_id=actor_user_id,
                actor_email=actor_email,
                studio_classes=studio_classes,
                insurer_profiles=insurer_profiles,
                classifier_fn=fn,
                trigger_extract=trigger_extract,
                auto_route_high_confidence=auto_route_high_confidence,
            )
        batch = _get_batch(db, batch_id, with_items=True)
        recompute_batch_counts(db, batch)
        db.commit()
        return _serialize_batch(_get_batch(db, batch_id), include_items=True)

    with _active_batches_lock:
        if batch_id in _active_batch_ids:
            return _serialize_batch(_get_batch(db, batch_id), include_items=True)
        _active_batch_ids.add(batch_id)

    threading.Thread(
        target=_run_batch_coordinator,
        kwargs={
            "settings": settings,
            "batch_id": batch_id,
            "actor_user_id": actor_user_id,
            "actor_email": actor_email,
            "classifier_fn": fn,
            "trigger_extract": trigger_extract,
            "auto_route_high_confidence": auto_route_high_confidence,
        },
        daemon=True,
        name=f"nm-intake-{batch_id[:8]}",
    ).start()
    return _serialize_batch(_get_batch(db, batch_id), include_items=True)
