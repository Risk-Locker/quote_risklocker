"""Non-Motor Renewal Ledger, Quick-Upload, Stage Sign-Off & Warning Routes (`rl_nonmotor`)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.api.deps import (
    AuthContext,
    current_auth,
    require_nonmotor_operator,
    require_nonmotor_portal_user,
    settings_dep,
)
from app.api.routers.common import DecimalNumberAPIRoute
from app.core.config import Settings
from app.non_motor.db import get_nonmotor_db
from app.non_motor.ledger import (
    chain_next_renewal,
    quick_upload_existing_policy,
    resolve_verification_warning,
    verify_session_stage,
)
from app.non_motor.sessions import list_sessions_ledger

ledger_router = APIRouter(
    route_class=DecimalNumberAPIRoute,
    dependencies=[Depends(require_nonmotor_portal_user)],
)


class NonMotorVerifyStageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    stage: str = Field(..., min_length=1, max_length=32)


class NonMotorWarningResolveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: str = Field(..., min_length=1, max_length=32)
    override_policy_no: str | None = Field(default=None, max_length=120)


@ledger_router.get("/sessions")
def non_motor_list_sessions(
    q: str | None = Query(default=None, max_length=120),
    urgency: str | None = Query(default=None, max_length=40),
    stage: str | None = Query(default=None, max_length=40),
    _auth: AuthContext = Depends(current_auth),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    """List saved Non-Motor Ledger sessions with counts, expiry urgencies, and filters."""
    return list_sessions_ledger(db, query=q, urgency=urgency, stage=stage)


@ledger_router.get("/ledger")
def non_motor_get_ledger(
    q: str | None = Query(default=None, max_length=120),
    urgency: str | None = Query(default=None, max_length=40),
    stage: str | None = Query(default=None, max_length=40),
    _auth: AuthContext = Depends(current_auth),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    """List Non-Motor Renewal Ledger deals with urgency buckets and thresholds."""
    return list_sessions_ledger(db, query=q, urgency=urgency, stage=stage)


@ledger_router.post("/sessions/quick-upload")
async def non_motor_quick_upload_session(
    file: UploadFile = File(...),
    policy_class: str | None = Form(default=None),
    auto_extract: bool = Form(default=True),
    op: Any = Depends(require_nonmotor_operator),
    settings: Settings = Depends(settings_dep),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    """Quick-drop an Existing Policy PDF straight from the Ledger to create & extract a session."""
    raw_bytes = await file.read()
    return quick_upload_existing_policy(
        db,
        settings,
        filename=file.filename or "existing_policy.pdf",
        raw_bytes=raw_bytes,
        policy_class=policy_class,
        user_id=str(op.id),
        user_email=op.email,
        auto_extract=auto_extract,
    )


@ledger_router.post("/sessions/{session_id}/verify-stage")
def non_motor_verify_stage(
    session_id: str,
    payload: NonMotorVerifyStageRequest,
    op: Any = Depends(require_nonmotor_operator),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    """Sign off Quote Verified, Verified Complete, or Not Renewing on a Non-Motor Ledger deal."""
    return verify_session_stage(db, session_id, stage=payload.stage, actor_email=op.email)


@ledger_router.post("/sessions/{session_id}/chain-next-renewal")
def non_motor_chain_next_renewal(
    session_id: str,
    op: Any = Depends(require_nonmotor_operator),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    """Create next renewal session chained from a completed policy."""
    return chain_next_renewal(db, session_id=session_id, user_id=str(op.id), user_email=op.email)


@ledger_router.post("/sessions/{session_id}/warnings/{warning_id}/resolve")
def non_motor_resolve_session_warning(
    session_id: str,
    warning_id: str,
    payload: NonMotorWarningResolveRequest,
    op: Any = Depends(require_nonmotor_operator),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    """Dismiss or resolve a session-scoped Non-Motor verification warning."""
    return resolve_verification_warning(
        db,
        warning_id,
        action=payload.action,
        override_policy_no=payload.override_policy_no,
        actor_email=op.email,
        session_id=session_id,
    )


@ledger_router.post("/warnings/{warning_id}/resolve")
def non_motor_resolve_warning(
    warning_id: str,
    payload: NonMotorWarningResolveRequest,
    op: Any = Depends(require_nonmotor_operator),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    """Dismiss or resolve a Non-Motor verification warning."""
    return resolve_verification_warning(
        db,
        warning_id,
        action=payload.action,
        override_policy_no=payload.override_policy_no,
        actor_email=op.email,
    )
