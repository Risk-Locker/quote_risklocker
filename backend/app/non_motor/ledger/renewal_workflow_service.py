"""Quick-upload drop, stage verification sign-offs, and next-renewal chaining."""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError
from app.non_motor.ledger.cycle_and_stage_helper import archive_session_record, auto_archive_superseded_previous_session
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
    actor_user_id: str | None = None,
    auto_chain_next_renewal: bool = True,
) -> dict[str, Any]:
    """Sign off, undo, mark not-renewing, or reactivate a Non-Motor Ledger deal."""
    from app.non_motor.sessions.session_crud_service import get_active_session, get_session_detail

    clean_stage = (stage or "").strip().lower()
    if clean_stage not in (*VALID_WORKFLOW_STAGES, "reactivate"):
        raise AppError(f"Invalid workflow stage '{stage}'.", 400)
    session_obj = get_active_session(db, session_id)
    now = utcnow()
    if clean_stage == "quote_verified":
        session_obj.quote_verified_by, session_obj.quote_verified_at = actor_email, now
        session_obj.workflow_stage = "quote_verified"
    elif clean_stage == "quote_uploaded":
        session_obj.quote_verified_by, session_obj.quote_verified_at = None, None
        session_obj.workflow_stage = "quote_uploaded"
    elif clean_stage == "policy_uploaded":
        session_obj.policy_verified_by, session_obj.policy_verified_at = None, None
        session_obj.final_locked_at, session_obj.final_locked_by = None, None
        session_obj.is_historical_archive = False
        session_obj.archive_reason = None
        session_obj.archived_at = None
        session_obj.workflow_stage, session_obj.status = "policy_uploaded", "in_progress"
    elif clean_stage == "verified_complete":
        session_obj.policy_verified_by, session_obj.policy_verified_at = actor_email, now
        session_obj.final_locked_at, session_obj.final_locked_by = now, (actor_email or "Operator")
        session_obj.workflow_stage, session_obj.status = "verified_complete", "completed"
        auto_archive_superseded_previous_session(db, session_obj)
        if auto_chain_next_renewal:
            _ensure_next_renewal_cycle(db, session_obj, user_id=actor_user_id, user_email=actor_email)
            archive_session_record(session_obj, reason="superseded_by_renewal", now=now)
    elif clean_stage == "not_renewing":
        session_obj.is_historical_archive = False
        session_obj.archive_reason = None
        session_obj.archived_at = None
        session_obj.workflow_stage, session_obj.status = "not_renewing", "archived"
    elif clean_stage == "reactivate":
        session_obj.is_historical_archive = False
        session_obj.archive_reason = None
        session_obj.archived_at = None
        session_obj.workflow_stage, session_obj.status = "draft", "in_progress"
        db.flush()
        sync_session_ledger_fields(db, get_active_session(db, session_id))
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
            revision_number=1,
            delete_reason="manual",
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


def _ensure_next_renewal_cycle(
    db: Session,
    prev: NonMotorSession,
    *,
    user_id: str | None,
    user_email: str | None,
) -> NonMotorSession:
    from app.non_motor.domain.policy_identifiers import normalize_policy_no
    from app.non_motor.sessions.serializers import _active_docs_by_slot

    existing_child = db.scalar(select(NonMotorSession).where(NonMotorSession.previous_session_id == prev.id, NonMotorSession.deleted_at.is_(None)))
    if existing_child is not None:
        return existing_child
    rn_doc = _active_docs_by_slot(prev).get("renewal_policy")
    next_pol_no = prev.renewal_policy_no or prev.existing_policy_no
    new_sess = NonMotorSession(
        title=f"{prev.insured_name or prev.title} · Next Renewal"[:200], policy_class=prev.policy_class,
        notes=f"Chained from prior session ({prev.existing_policy_no or prev.title}).",
        status="in_progress" if rn_doc else "draft",
        workflow_stage="baseline_ready" if (rn_doc and rn_doc.extraction_status == "ready") else "draft",
        previous_session_id=prev.id,
        client_id=getattr(prev, "client_id", None),
        program_id=getattr(prev, "program_id", None),
        cycle_year=(
            prev.renewal_period_from.year
            if prev.renewal_period_from
            else ((int(prev.cycle_year) + 1) if getattr(prev, "cycle_year", None) else None)
        ),
        insured_name=prev.insured_name, insurer_name=prev.insurer_name,
        location_no=prev.location_no, risk_location_short=prev.risk_location_short, occupied_as=prev.occupied_as,
        piam_code=prev.piam_code, interested_parties=prev.interested_parties, risk_locations_count=int(prev.risk_locations_count or 1),
        assigned_pic_user_id=prev.assigned_pic_user_id, assigned_pic_name=prev.assigned_pic_name,
        created_by_user_id=user_id, created_by_email=user_email,
    )
    db.add(new_sess)
    db.flush()
    if rn_doc is not None:
        _clone_renewal_policy_doc(db, new_sess, rn_doc, user_id, user_email)
    elif next_pol_no:
        new_sess.existing_policy_no, new_sess.existing_period_from, new_sess.existing_period_to = next_pol_no[:120], prev.renewal_period_from, prev.renewal_period_to
        if prev.renewal_period_to and prev.renewal_period_to != prev.existing_period_to:
            new_sess.existing_policy_no_norm = normalize_policy_no(next_pol_no)
    return new_sess


def chain_next_renewal(
    db: Session,
    *,
    session_id: str,
    user_id: str | None,
    user_email: str | None,
) -> dict[str, Any]:
    """Create (or return existing) next renewal cycle linked via previous_session_id."""
    from app.non_motor.sessions.session_crud_service import get_active_session, get_session_detail

    prev = get_active_session(db, session_id)
    new_sess = _ensure_next_renewal_cycle(db, prev, user_id=user_id, user_email=user_email)
    db.commit()
    return get_session_detail(db, str(new_sess.id))
