"""Non-blocking verification warning lifecycle (`nm_verification_warnings`)."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.core.errors import AppError
from app.non_motor.domain.policy_identifiers import normalize_policy_no
from app.non_motor.models import NonMotorSession, NonMotorVerificationWarning, utcnow


def upsert_auto_warning(
    db: Session,
    *,
    session_id: str,
    document_id: str | None,
    warning_type: str,
    severity: str,
    title: str,
    detail: str,
    conflicting_session_id: str | None = None,
    payload: dict[str, Any] | None = None,
) -> None:
    """Create or update an open deterministic verification warning without raising IntegrityError."""
    existing = db.scalar(
        select(NonMotorVerificationWarning).where(
            NonMotorVerificationWarning.session_id == session_id,
            NonMotorVerificationWarning.warning_type == warning_type,
            NonMotorVerificationWarning.status == "open",
        )
    )
    if existing:
        existing.severity = severity
        existing.title = title[:220]
        existing.detail = detail
        existing.document_id = document_id
        existing.conflicting_session_id = conflicting_session_id
        existing.payload = payload or {}
        flag_modified(existing, "payload")
        return
    db.add(
        NonMotorVerificationWarning(
            session_id=session_id,
            document_id=document_id,
            warning_type=warning_type,
            severity=severity,
            title=title[:220],
            detail=detail,
            conflicting_session_id=conflicting_session_id,
            payload=payload or {},
            status="open",
        )
    )


def close_auto_warning(db: Session, session_id: str, warning_type: str) -> None:
    """Resolve all open deterministic warnings of a given type once the underlying issue clears."""
    rows = list(
        db.scalars(
            select(NonMotorVerificationWarning).where(
                NonMotorVerificationWarning.session_id == session_id,
                NonMotorVerificationWarning.warning_type == warning_type,
                NonMotorVerificationWarning.status == "open",
            )
        ).all()
    )
    now = utcnow()
    for row in rows:
        row.status = "resolved"
        row.resolved_at = now


def _apply_policy_ref_override(db: Session, session_obj: NonMotorSession, override_policy_no: str) -> None:
    from app.non_motor.ledger.cycle_and_stage_helper import find_cycle_policy_conflict

    raw_override = override_policy_no.strip()[:120]
    norm_override = normalize_policy_no(raw_override)
    if not norm_override:
        raise AppError("Please enter a valid separate Policy Reference.", 400)
    dup = find_cycle_policy_conflict(
        db,
        session_id=str(session_obj.id),
        norm_policy_no=norm_override,
        period_to=session_obj.existing_period_to,
    )
    if dup:
        raise AppError(f"Policy Reference '{raw_override}' is also used by '{dup.title}'.", 409)
    session_obj.existing_policy_no = raw_override
    session_obj.existing_policy_no_norm = norm_override


def resolve_verification_warning(
    db: Session,
    warning_id: str,
    *,
    action: str,
    override_policy_no: str | None = None,
    actor_email: str | None = None,
    session_id: str | None = None,
) -> dict[str, Any]:
    """Dismiss, resolve, or apply a separate Policy Ref override for an open warning."""
    from app.non_motor.sessions.session_crud_service import get_active_session, get_session_detail

    warn = db.get(NonMotorVerificationWarning, warning_id)
    if warn is None or (session_id is not None and str(warn.session_id) != str(session_id)):
        raise AppError("Verification warning not found.", 404)
    clean_action = (action or "").strip().lower()
    if clean_action not in ("dismiss", "keep_separate_ref", "resolve"):
        raise AppError("Invalid warning resolution action.", 400)

    session_obj = get_active_session(db, str(warn.session_id))
    if clean_action == "keep_separate_ref" and override_policy_no:
        _apply_policy_ref_override(db, session_obj, override_policy_no)

    warn.status = "dismissed" if clean_action == "dismiss" else "resolved"
    warn.resolved_by_email = actor_email
    warn.resolved_at = utcnow()
    db.flush()
    open_warnings = db.scalars(
        select(NonMotorVerificationWarning).where(
            NonMotorVerificationWarning.session_id == session_obj.id,
            NonMotorVerificationWarning.status == "open",
        )
    ).all()
    session_obj.critical_alert_count = sum(1 for w in open_warnings if w.severity == "critical")
    db.commit()
    return get_session_detail(db, str(session_obj.id))
