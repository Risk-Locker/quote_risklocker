"""Isolated Non-Motor portal API router (bound strictly to `rl_nonmotor` and `risklocker-nonmotor-pdfs`)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, File, Query, Response, UploadFile
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import AuthContext, current_auth, require_nonmotor_portal_user, settings_dep
from app.api.routers.common import DecimalNumberAPIRoute
from app.auth.rbac import resolve_user_portal_roles
from app.core.config import Settings
from app.non_motor.db import get_nonmotor_db
from app.non_motor.extraction import get_non_motor_ai_status
from app.non_motor.models import NonMotorPortalMeta
from app.non_motor.service import (
    clear_session_messages,
    create_session,
    delete_session,
    fetch_slot_pdf_bytes,
    get_session_detail,
    list_session_messages,
    list_sessions,
    remove_slot_document,
    send_session_chat_message,
    start_session_ai_comparison,
    start_slot_extraction,
    update_session,
    upload_slot_document,
)

router = APIRouter(
    prefix="/non-motor",
    tags=["non-motor"],
    route_class=DecimalNumberAPIRoute,
    dependencies=[Depends(require_nonmotor_portal_user)],
)


class NonMotorSessionCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, max_length=200)
    policy_class: str | None = Field(default=None, max_length=80)
    notes: str | None = Field(default=None, max_length=10000)


class NonMotorSessionUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, max_length=200)
    policy_class: str | None = Field(default=None, max_length=80)
    clear_policy_class: bool = False
    notes: str | None = Field(default=None, max_length=10000)
    status: str | None = Field(default=None, max_length=32)


class NonMotorSessionChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(..., min_length=1, max_length=4000)


@router.get("/health")
def non_motor_health(
    _auth: AuthContext = Depends(current_auth),
    settings: Settings = Depends(settings_dep),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    """Verify live isolated Non-Motor database connectivity, bucket, and AI key readiness."""
    meta = db.scalar(select(NonMotorPortalMeta).where(NonMotorPortalMeta.id == 1))
    return {
        "status": "Ready",
        "portal": "non_motor",
        "database_isolated": True,
        "schema_stage": meta.schema_stage if meta else "sessions_v2_ai_compare",
        "initialized_at": meta.initialized_at.isoformat() if meta and meta.initialized_at else None,
        "storage_bucket": getattr(settings, "non_motor_storage_bucket", "risklocker-nonmotor-pdfs"),
        "ai_engine": get_non_motor_ai_status(),
    }


@router.get("/portal-summary")
def non_motor_portal_summary(
    auth: AuthContext = Depends(current_auth),
    settings: Settings = Depends(settings_dep),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    """Return Non-Motor portal identity, isolated storage/DB status, and AI key status."""
    meta = db.scalar(select(NonMotorPortalMeta).where(NonMotorPortalMeta.id == 1))
    portal_roles = resolve_user_portal_roles(auth.user)
    return {
        "portal": "non_motor",
        "portal_role": portal_roles.get("non_motor", "none"),
        "mode": meta.schema_stage if meta else "sessions_v2_ai_compare",
        "user_email": auth.user.email,
        "storage_bucket": getattr(settings, "non_motor_storage_bucket", "risklocker-nonmotor-pdfs"),
        "database_isolated": True,
        "ai_engine": get_non_motor_ai_status(),
    }


@router.get("/sessions")
def non_motor_list_sessions(
    q: str | None = Query(default=None, max_length=120),
    _auth: AuthContext = Depends(current_auth),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    """List saved Non-Motor comparison sessions ordered by most recently updated."""
    return {"sessions": list_sessions(db, query=q)}


@router.post("/sessions")
def non_motor_create_session(
    payload: NonMotorSessionCreateRequest,
    auth: AuthContext = Depends(current_auth),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    """Create a fresh Non-Motor 3-slot comparison session."""
    return create_session(
        db,
        title=payload.title,
        policy_class=payload.policy_class,
        notes=payload.notes,
        user_id=str(auth.user.id),
        user_email=auth.user.email,
    )


@router.get("/sessions/{session_id}")
def non_motor_get_session(
    session_id: str,
    _auth: AuthContext = Depends(current_auth),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    """Fetch full Non-Motor session detail, 3 slot documents, and saved AI comparison."""
    return get_session_detail(db, session_id)


@router.patch("/sessions/{session_id}")
def non_motor_update_session(
    session_id: str,
    payload: NonMotorSessionUpdateRequest,
    _auth: AuthContext = Depends(current_auth),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    """Update a Non-Motor session's title, policy class, status, or notes."""
    return update_session(
        db,
        session_id,
        title=payload.title,
        policy_class=payload.policy_class,
        notes=payload.notes,
        status=payload.status,
        clear_policy_class=payload.clear_policy_class,
    )


@router.delete("/sessions/{session_id}")
def non_motor_delete_session(
    session_id: str,
    _auth: AuthContext = Depends(current_auth),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    """Soft-delete a Non-Motor comparison session."""
    return delete_session(db, session_id)


@router.post("/sessions/{session_id}/documents/{slot}")
async def non_motor_upload_document(
    session_id: str,
    slot: str,
    file: UploadFile = File(...),
    auth: AuthContext = Depends(current_auth),
    settings: Settings = Depends(settings_dep),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    """Upload or replace a PDF in one of the 3 comparison slots."""
    raw_bytes = await file.read()
    return upload_slot_document(
        db,
        settings,
        session_id=session_id,
        slot=slot,
        filename=file.filename or "document.pdf",
        raw_bytes=raw_bytes,
        user_id=str(auth.user.id),
        user_email=auth.user.email,
    )


@router.delete("/sessions/{session_id}/documents/{slot}")
def non_motor_delete_document(
    session_id: str,
    slot: str,
    _auth: AuthContext = Depends(current_auth),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    """Remove the active PDF from a Non-Motor comparison slot."""
    return remove_slot_document(db, session_id=session_id, slot=slot)


@router.get("/sessions/{session_id}/documents/{slot}/pdf")
def non_motor_stream_document_pdf(
    session_id: str,
    slot: str,
    _auth: AuthContext = Depends(current_auth),
    settings: Settings = Depends(settings_dep),
    db: Session = Depends(get_nonmotor_db),
) -> Response:
    """Stream the original uploaded PDF from the isolated Non-Motor bucket for inline viewing."""
    pdf_bytes, filename = fetch_slot_pdf_bytes(db, settings, session_id=session_id, slot=slot)
    safe_disp = filename.replace('"', "")
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'inline; filename="{safe_disp}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, max-age=300",
        },
    )


@router.post("/sessions/{session_id}/documents/{slot}/extract")
def non_motor_extract_document(
    session_id: str,
    slot: str,
    auth: AuthContext = Depends(current_auth),
    settings: Settings = Depends(settings_dep),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    """Trigger 2-Pass Pure Gemini Image Vision extraction for the uploaded PDF in a slot."""
    return start_slot_extraction(
        db,
        settings,
        session_id=session_id,
        slot=slot,
        actor_user_id=str(auth.user.id),
    )


@router.post("/sessions/{session_id}/compare")
def non_motor_run_ai_comparison(
    session_id: str,
    auth: AuthContext = Depends(current_auth),
    settings: Settings = Depends(settings_dep),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    """Run or refresh zero-regex AI semantic comparison across extracted slots."""
    return start_session_ai_comparison(
        db,
        settings,
        session_id=session_id,
        actor_user_id=str(auth.user.id),
    )


@router.get("/sessions/{session_id}/messages")
def non_motor_list_messages(
    session_id: str,
    _auth: AuthContext = Depends(current_auth),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    """List persisted chat messages for this Non-Motor session."""
    return {"messages": list_session_messages(db, session_id)}


@router.post("/sessions/{session_id}/chat")
def non_motor_send_chat(
    session_id: str,
    payload: NonMotorSessionChatRequest,
    auth: AuthContext = Depends(current_auth),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    """Ask the session-grounded Non-Motor AI assistant a question."""
    return send_session_chat_message(
        db,
        session_id=session_id,
        question=payload.question,
        user_id=str(auth.user.id),
    )


@router.delete("/sessions/{session_id}/messages")
def non_motor_clear_messages(
    session_id: str,
    _auth: AuthContext = Depends(current_auth),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    """Clear saved chat history for this Non-Motor session."""
    return clear_session_messages(db, session_id)
