"""Quick-upload drop, stage verification sign-offs, and next-renewal chaining."""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError
from app.non_motor.ledger.ledger_sync_service import sync_session_ledger_fields
from app.non_motor.models import VALID_WORKFLOW_STAGES, NonMotorSession, NonMotorSessionDocument, utcnow


def quick_upload_existing_policy(
    db: Session,
    settings: Settings,
    *,
    filename: str,
    raw_bytes: bytes,
    policy_class: str | None,
    user_id: str | None,
    user_email: str | None,
    auto_extract: bool = True,
) -> dict[str, Any]:
    """Create a fresh Ledger session from an Existing Policy PDF drop and optionally start extraction."""
    from app.non_motor.sessions.extraction_orchestrator import start_slot_extraction
    from app.non_motor.sessions.session_crud_service import create_session, get_session_detail
    from app.non_motor.sessions.slot_document_service import upload_slot_document

    base_title = re.sub(r"\.pdf$", "", (filename or "Untitled Session").strip(), flags=re.IGNORECASE)[:180] or "Untitled Session"
    created = create_session(db, title=base_title, policy_class=policy_class, notes="", user_id=user_id, user_email=user_email)
    sid = created["id"]
    upload_slot_document(db, settings, session_id=sid, slot="existing_policy", filename=filename, raw_bytes=raw_bytes, user_id=user_id, user_email=user_email)
    if auto_extract:
        return start_slot_extraction(db, settings, session_id=sid, slot="existing_policy", actor_user_id=user_id, run_sync=False, auto_compare=True)
    return get_session_detail(db, sid)


def verify_session_stage(
    db: Session,
    session_id: str,
    *,
    stage: str,
    actor_email: str | None,
) -> dict[str, Any]:
    """Persist Quote Verified, Verified Complete, or Not Renewing sign-off metadata."""
    from app.non_motor.sessions.serializers import _active_docs_by_slot
    from app.non_motor.sessions.session_crud_service import get_active_session, get_session_detail

    clean_stage = (stage or "").strip().lower()
    if clean_stage not in VALID_WORKFLOW_STAGES:
        raise AppError(f"Invalid workflow stage '{stage}'.", 400)
    session_obj = get_active_session(db, session_id)
    now = utcnow()
    if clean_stage == "quote_verified":
        session_obj.quote_verified_by, session_obj.quote_verified_at = actor_email, now
        session_obj.workflow_stage = "quote_verified"
    elif clean_stage == "verified_complete":
        session_obj.policy_verified_by, session_obj.policy_verified_at = actor_email, now
        session_obj.workflow_stage, session_obj.status = "verified_complete", "completed"
    else:
        session_obj.workflow_stage = clean_stage
    session_obj.updated_at = now
    db.commit()
    return get_session_detail(db, session_id)


def _clone_renewal_policy_doc(
    db: Session,
    new_sess: NonMotorSession,
    rn_doc: NonMotorSessionDocument,
    user_id: str | None,
    user_email: str | None,
) -> None:
    from app.non_motor.sessions.session_crud_service import get_active_session

    db.add(
        NonMotorSessionDocument(
            session_id=new_sess.id,
            slot="existing_policy",
            original_filename=rn_doc.original_filename,
            storage_bucket=rn_doc.storage_bucket,
            object_key=rn_doc.object_key,
            file_size_bytes=rn_doc.file_size_bytes,
            sha256=rn_doc.sha256,
            page_count=rn_doc.page_count,
            extraction_status=rn_doc.extraction_status,
            extraction_error=rn_doc.extraction_error,
            extracted_payload=dict(rn_doc.extracted_payload or {}),
            extraction_meta=dict(rn_doc.extraction_meta or {}),
            uploaded_by_user_id=user_id,
            uploaded_by_email=user_email,
        )
    )
    db.flush()
    sync_session_ledger_fields(db, get_active_session(db, str(new_sess.id)))


def chain_next_renewal(
    db: Session,
    *,
    session_id: str,
    user_id: str | None,
    user_email: str | None,
) -> dict[str, Any]:
    """Create the next renewal cycle linked via previous_session_id without copying old diffs."""
    from app.non_motor.sessions.serializers import _active_docs_by_slot
    from app.non_motor.sessions.session_crud_service import get_active_session, get_session_detail

    prev = get_active_session(db, session_id)
    rn_doc = _active_docs_by_slot(prev).get("renewal_policy")
    next_pol_no = prev.renewal_policy_no or prev.existing_policy_no
    new_sess = NonMotorSession(
        title=f"{prev.insured_name or prev.title} · Next Renewal"[:200],
        policy_class=prev.policy_class,
        notes=f"Chained from prior session ({prev.existing_policy_no or prev.title}).",
        status="in_progress" if rn_doc else "draft",
        workflow_stage="baseline_ready" if (rn_doc and rn_doc.extraction_status == "ready") else "draft",
        previous_session_id=prev.id,
        insured_name=prev.insured_name,
        insurer_name=prev.insurer_name,
        location_no=prev.location_no,
        risk_location_short=prev.risk_location_short,
        occupied_as=prev.occupied_as,
        piam_code=prev.piam_code,
        created_by_user_id=user_id,
        created_by_email=user_email,
    )
    db.add(new_sess)
    db.flush()
    if rn_doc is not None:
        _clone_renewal_policy_doc(db, new_sess, rn_doc, user_id, user_email)
    elif next_pol_no:
        new_sess.existing_policy_no = next_pol_no
    db.commit()
    return get_session_detail(db, str(new_sess.id))
