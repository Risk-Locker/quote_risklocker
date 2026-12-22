"""Cycle-safe policy conflict detection, sign-off resets, and workflow stage reconciliation."""

from __future__ import annotations

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.non_motor.models import VALID_ARCHIVE_REASONS, NonMotorSession, NonMotorSessionDocument, utcnow


def find_cycle_policy_conflict(
    db: Session,
    *,
    session_id: str,
    norm_policy_no: str,
    period_to: date | None,
) -> NonMotorSession | None:
    """Locate an active session in the same policy cycle matching (policy_no_norm, period_to)."""
    cond = (
        NonMotorSession.existing_period_to == period_to
        if period_to is not None
        else NonMotorSession.existing_period_to.is_(None)
    )
    return db.scalar(
        select(NonMotorSession).where(
            NonMotorSession.id != session_id,
            NonMotorSession.deleted_at.is_(None),
            NonMotorSession.existing_policy_no_norm == norm_policy_no,
            cond,
        )
    )


def reset_stale_slot_signoffs(session_obj: NonMotorSession, slot: str) -> None:
    """Clear stale Quote/Policy sign-offs when a slot PDF is replaced, removed, or swapped."""
    cur_stage = session_obj.workflow_stage or "draft"
    if slot == "existing_policy":
        session_obj.quote_verified_by, session_obj.quote_verified_at = None, None
        session_obj.policy_verified_by, session_obj.policy_verified_at = None, None
        if session_obj.status == "completed":
            session_obj.status = "in_progress"
        if cur_stage in ("quote_verified", "verified_complete"):
            session_obj.workflow_stage = "baseline_ready"
    elif slot == "renewal_quotation":
        session_obj.quote_verified_by, session_obj.quote_verified_at = None, None
        if cur_stage == "quote_verified":
            session_obj.workflow_stage = "quote_uploaded"
        elif cur_stage == "verified_complete":
            session_obj.policy_verified_by, session_obj.policy_verified_at = None, None
            session_obj.status = "in_progress"
            session_obj.workflow_stage = "policy_uploaded"
    elif slot == "renewal_policy":
        session_obj.policy_verified_by, session_obj.policy_verified_at = None, None
        if session_obj.status == "completed":
            session_obj.status = "in_progress"
        if cur_stage == "verified_complete":
            session_obj.workflow_stage = "policy_uploaded"


def archive_session_record(
    session_obj: NonMotorSession,
    *,
    reason: str,
    now=None,
) -> None:
    """Mark a session as Historical Archive without altering its workflow_stage."""
    clean_reason = (reason or "").strip().lower()
    if clean_reason not in VALID_ARCHIVE_REASONS:
        raise ValueError(f"Invalid archive reason '{reason}'.")
    session_obj.is_historical_archive = True
    session_obj.archive_reason = clean_reason
    session_obj.archived_at = now or utcnow()
    session_obj.status = "archived"


def restore_archived_session_record(session_obj: NonMotorSession) -> None:
    """Restore a Historical Archive session back to active Ledger visibility."""
    session_obj.is_historical_archive = False
    session_obj.archive_reason = None
    session_obj.archived_at = None
    session_obj.status = "completed" if session_obj.workflow_stage == "verified_complete" else "in_progress"


def auto_archive_superseded_previous_session(
    db: Session,
    current_session: NonMotorSession,
) -> NonMotorSession | None:
    """Archive the immediately linked prior cycle when its renewal is verified."""
    prev_id = getattr(current_session, "previous_session_id", None)
    if not prev_id:
        return None
    prev = db.scalar(
        select(NonMotorSession).where(
            NonMotorSession.id == prev_id,
            NonMotorSession.deleted_at.is_(None),
        )
    )
    if prev is None:
        return None
    if bool(getattr(prev, "is_historical_archive", False)) or (prev.workflow_stage or "") == "not_renewing":
        return None
    archive_session_record(prev, reason="superseded_by_renewal")
    return prev


def reconcile_workflow_stage(
    session_obj: NonMotorSession,
    slot_map: dict[str, NonMotorSessionDocument | None],
    ready_docs: dict[str, NonMotorSessionDocument],
) -> None:
    """Keep workflow_stage synchronized with active slots and verification timestamps."""
    if (session_obj.workflow_stage or "draft") == "not_renewing":
        return
    if slot_map.get("renewal_policy") is not None:
        session_obj.workflow_stage = "verified_complete" if session_obj.policy_verified_at else "policy_uploaded"
    elif slot_map.get("renewal_quotation") is not None:
        session_obj.workflow_stage = "quote_verified" if session_obj.quote_verified_at else "quote_uploaded"
    elif ready_docs.get("existing_policy") is not None:
        session_obj.workflow_stage = "baseline_ready"
    else:
        session_obj.workflow_stage = "draft"
    if getattr(session_obj, "is_historical_archive", False):
        session_obj.status = "archived"
        return
    if session_obj.workflow_stage != "verified_complete" and session_obj.status == "completed":
        session_obj.status = "in_progress"
