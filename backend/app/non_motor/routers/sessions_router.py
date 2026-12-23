"""Non-Motor Portal Health, Session CRUD, Slot PDF & AI Comparison Routes (`rl_nonmotor`)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, File, Query, Response, UploadFile
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import (
    AuthContext,
    current_auth,
    require_nonmotor_operator,
    require_nonmotor_portal_user,
    settings_dep,
)
from app.api.routers.common import DecimalNumberAPIRoute
from app.auth.rbac import resolve_user_portal_roles
from app.non_motor.sessions.session_workspace_actions import (
    patch_session_row_override,
    set_session_final_lock,
    update_session_classes,
)
from app.core.config import Settings
from app.core.errors import AppError
from app.non_motor.comparison import build_amendment_report
from app.non_motor.comparison.pdf_annotator import build_annotated_diff_pdf
from app.non_motor.comparison.pdf_occurrence_finder import locate_text_boxes_in_pdf
from app.non_motor.db import get_nonmotor_db
from app.non_motor.extraction import get_non_motor_ai_status
from app.non_motor.extraction.page_telemetry import render_pdf_page_jpeg
from app.non_motor.models import NonMotorPortalMeta
from app.non_motor.sessions import (
    cancel_all_running_activity,
    cancel_slot_extraction,
    create_session,
    delete_session,
    fetch_slot_pdf_bytes,
    get_session_detail,
    list_non_motor_activity,
    remove_slot_document,
    smart_upload_session_documents,
    start_all_slots_extraction,
    start_session_ai_comparison,
    start_slot_extraction,
    swap_or_move_slot_document,
    update_session,
    upload_slot_document,
)

sessions_router = APIRouter(route_class=DecimalNumberAPIRoute, dependencies=[Depends(require_nonmotor_portal_user)])


class NonMotorSessionCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str | None = Field(default=None, max_length=200)
    policy_class: str | None = Field(default=None, max_length=80)
    notes: str | None = Field(default=None, max_length=10000)
    client_id: str | None = Field(default=None, max_length=64)
    client_name: str | None = Field(default=None, max_length=255)


class SlotSwapRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    from_slot: str = Field(..., min_length=1, max_length=40)
    to_slot: str = Field(..., min_length=1, max_length=40)


class NonMotorSessionUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str | None = Field(default=None, max_length=200)
    policy_class: str | None = Field(default=None, max_length=80)
    clear_policy_class: bool = False
    notes: str | None = Field(default=None, max_length=10000)
    status: str | None = Field(default=None, max_length=32)


@sessions_router.get("/health")
def non_motor_health(
    _auth: AuthContext = Depends(current_auth),
    settings: Settings = Depends(settings_dep),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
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


@sessions_router.get("/portal-summary")
def non_motor_portal_summary(
    auth: AuthContext = Depends(current_auth),
    settings: Settings = Depends(settings_dep),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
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


@sessions_router.get("/activity")
def non_motor_activity_feed(
    limit: int = Query(default=50, ge=1, le=100),
    _auth: AuthContext = Depends(current_auth),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    return list_non_motor_activity(db, limit=limit)


@sessions_router.post("/activity/cancel-all")
def non_motor_cancel_all_activity(
    _op: Any = Depends(require_nonmotor_operator),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    counts = cancel_all_running_activity(db)
    return {**counts, "activity": list_non_motor_activity(db, limit=80)}


@sessions_router.post("/sessions")
def non_motor_create_session(
    payload: NonMotorSessionCreateRequest,
    op: Any = Depends(require_nonmotor_operator),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    return create_session(
        db,
        title=payload.title,
        policy_class=payload.policy_class,
        notes=payload.notes,
        user_id=str(op.id),
        user_email=op.email,
        client_id=payload.client_id,
        client_name=payload.client_name,
    )


@sessions_router.get("/sessions/{session_id}")
def non_motor_get_session(session_id: str, _auth: AuthContext = Depends(current_auth), db: Session = Depends(get_nonmotor_db)) -> dict[str, Any]:
    return get_session_detail(db, session_id)


@sessions_router.patch("/sessions/{session_id}")
def non_motor_update_session(
    session_id: str,
    payload: NonMotorSessionUpdateRequest,
    _op: Any = Depends(require_nonmotor_operator),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    return update_session(db, session_id, title=payload.title, policy_class=payload.policy_class, notes=payload.notes, status=payload.status, clear_policy_class=payload.clear_policy_class)


@sessions_router.delete("/sessions/{session_id}")
def non_motor_delete_session(session_id: str, _op: Any = Depends(require_nonmotor_operator), db: Session = Depends(get_nonmotor_db)) -> dict[str, Any]:
    return delete_session(db, session_id)


@sessions_router.post("/sessions/{session_id}/documents/smart-upload")
async def non_motor_smart_upload_documents(
    session_id: str,
    files: list[UploadFile] = File(...),
    auto_extract: bool = Query(default=False),
    allow_overwrite: bool = Query(default=False),
    op: Any = Depends(require_nonmotor_operator),
    settings: Settings = Depends(settings_dep),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    loaded: list[tuple[str, bytes]] = []
    for f in files:
        raw_bytes = await f.read()
        loaded.append((f.filename or "document.pdf", raw_bytes))
    return smart_upload_session_documents(
        db,
        settings,
        session_id=session_id,
        files=loaded,
        user_id=str(op.id),
        user_email=op.email,
        allow_overwrite=allow_overwrite,
        auto_extract=auto_extract,
    )


@sessions_router.post("/sessions/{session_id}/documents/swap")
def non_motor_swap_slot_documents(
    session_id: str,
    payload: SlotSwapRequest,
    _op: Any = Depends(require_nonmotor_operator),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    return swap_or_move_slot_document(
        db,
        session_id=session_id,
        from_slot=payload.from_slot,
        to_slot=payload.to_slot,
    )


@sessions_router.post("/sessions/{session_id}/documents/{slot}")
async def non_motor_upload_document(
    session_id: str,
    slot: str,
    file: UploadFile = File(...),
    auto_extract: bool = Query(default=False),
    op: Any = Depends(require_nonmotor_operator),
    settings: Settings = Depends(settings_dep),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    raw_bytes = await file.read()
    return upload_slot_document(
        db,
        settings,
        session_id=session_id,
        slot=slot,
        filename=file.filename or "document.pdf",
        raw_bytes=raw_bytes,
        user_id=str(op.id),
        user_email=op.email,
        auto_extract=auto_extract,
    )


@sessions_router.delete("/sessions/{session_id}/documents/{slot}")
def non_motor_delete_document(session_id: str, slot: str, _op: Any = Depends(require_nonmotor_operator), db: Session = Depends(get_nonmotor_db)) -> dict[str, Any]:
    return remove_slot_document(db, session_id=session_id, slot=slot)


@sessions_router.get("/sessions/{session_id}/documents/{slot}/pdf")
def non_motor_stream_document_pdf(
    session_id: str,
    slot: str,
    _auth: AuthContext = Depends(current_auth),
    settings: Settings = Depends(settings_dep),
    db: Session = Depends(get_nonmotor_db),
) -> Response:
    pdf_bytes, filename = fetch_slot_pdf_bytes(db, settings, session_id=session_id, slot=slot)
    safe_disp = filename.replace('"', "")
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{safe_disp}"', "X-Content-Type-Options": "nosniff", "Cache-Control": "private, max-age=300"},
    )


@sessions_router.get("/sessions/{session_id}/documents/{slot}/pdf/annotated")
def non_motor_stream_annotated_pdf(
    session_id: str,
    slot: str,
    q: str = Query(default="", max_length=400),
    fallback_q: str = Query(default="", max_length=200),
    page: int | None = Query(default=None, ge=1),
    label: str = Query(default="", max_length=120),
    download: bool = Query(default=False),
    _auth: AuthContext = Depends(current_auth),
    settings: Settings = Depends(settings_dep),
    db: Session = Depends(get_nonmotor_db),
) -> Response:
    pdf_bytes, filename = fetch_slot_pdf_bytes(db, settings, session_id=session_id, slot=slot)
    session_detail = get_session_detail(db, session_id)
    annotated = build_annotated_diff_pdf(
        pdf_bytes,
        slot=slot,
        session_detail=session_detail,
        focus_query=q,
        focus_fallback_query=fallback_q,
        focus_page=page,
        focus_label=label,
    )
    safe_disp = filename.replace('"', "")
    disp_type = "attachment" if download else "inline"
    return Response(
        content=annotated,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'{disp_type}; filename="highlighted_{safe_disp}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, max-age=120",
        },
    )


@sessions_router.get("/sessions/{session_id}/documents/{slot}/pdf/page/{page_number}")
def non_motor_render_document_pdf_page(
    session_id: str,
    slot: str,
    page_number: int,
    scale: float = Query(default=2.0, ge=1.0, le=2.8),
    _auth: AuthContext = Depends(current_auth),
    settings: Settings = Depends(settings_dep),
    db: Session = Depends(get_nonmotor_db),
) -> Response:
    pdf_bytes, _filename = fetch_slot_pdf_bytes(db, settings, session_id=session_id, slot=slot)
    try:
        jpeg_bytes, total_pages, _w, _h = render_pdf_page_jpeg(pdf_bytes, page_number, scale=scale)
    except ValueError as exc:
        raise AppError(str(exc), 400) from exc
    return Response(
        content=jpeg_bytes,
        media_type="image/jpeg",
        headers={"Cache-Control": "private, max-age=300", "X-Content-Type-Options": "nosniff", "X-PDF-Total-Pages": str(total_pages)},
    )


@sessions_router.get("/sessions/{session_id}/documents/{slot}/pdf/locate")
def non_motor_locate_document_pdf_text(
    session_id: str,
    slot: str,
    q: str = Query(default="", max_length=400),
    fallback_q: str = Query(default="", max_length=200),
    page: int | None = Query(default=None, ge=1),
    _auth: AuthContext = Depends(current_auth),
    settings: Settings = Depends(settings_dep),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    pdf_bytes, _filename = fetch_slot_pdf_bytes(db, settings, session_id=session_id, slot=slot)
    return locate_text_boxes_in_pdf(pdf_bytes, q, fallback_query=fallback_q, preferred_page=page)


@sessions_router.post("/sessions/{session_id}/documents/{slot}/extract")
def non_motor_extract_document(
    session_id: str,
    slot: str,
    skip_triage: bool = Query(default=False),
    op: Any = Depends(require_nonmotor_operator),
    settings: Settings = Depends(settings_dep),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    return start_slot_extraction(
        db,
        settings,
        session_id=session_id,
        slot=slot,
        actor_user_id=str(op.id),
        skip_triage=skip_triage,
    )


@sessions_router.post("/sessions/{session_id}/documents/{slot}/cancel")
def non_motor_cancel_document_extraction(
    session_id: str,
    slot: str,
    _op: Any = Depends(require_nonmotor_operator),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    return cancel_slot_extraction(db, session_id=session_id, slot=slot)


@sessions_router.post("/sessions/{session_id}/cancel-all")
def non_motor_cancel_session_activity(
    session_id: str,
    _op: Any = Depends(require_nonmotor_operator),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    cancel_all_running_activity(db, session_id=session_id)
    return get_session_detail(db, session_id)


@sessions_router.post("/sessions/{session_id}/extract-all")
def non_motor_extract_all_documents(
    session_id: str,
    skip_triage: bool = Query(default=False),
    only_unextracted: bool = Query(default=False),
    op: Any = Depends(require_nonmotor_operator),
    settings: Settings = Depends(settings_dep),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    return start_all_slots_extraction(
        db,
        settings,
        session_id=session_id,
        actor_user_id=str(op.id),
        skip_triage=skip_triage,
        only_unextracted=only_unextracted,
    )


@sessions_router.get("/sessions/{session_id}/amendment-report")
def non_motor_get_amendment_report(
    session_id: str,
    pair: str = Query(default="auto", max_length=32),
    _auth: AuthContext = Depends(current_auth),
    settings: Settings = Depends(settings_dep),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    """Build copy-paste amendment table with multi-page PDF occurrence locations."""
    return build_amendment_report(db, settings, session_id=session_id, pair=pair)


@sessions_router.post("/sessions/{session_id}/compare")
def non_motor_run_ai_comparison(
    session_id: str,
    op: Any = Depends(require_nonmotor_operator),
    settings: Settings = Depends(settings_dep),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    return start_session_ai_comparison(db, settings, session_id=session_id, actor_user_id=str(op.id))


class SessionClassesPatchReq(BaseModel):
    model_config = ConfigDict(extra="forbid")
    class_ids: list[str] = Field(default_factory=list)


class SessionRowOverrideReq(BaseModel):
    model_config = ConfigDict(extra="forbid")
    row_key: str = Field(..., min_length=1, max_length=80)
    hidden: bool | None = None
    kept: bool | None = None
    fixed_values: dict[str, str | None] | None = None
    note: str | None = Field(default=None, max_length=500)
    clear: bool = False
    save_as_studio_hint: bool = False
    hint_instruction: str | None = Field(default=None, max_length=1500)
    auto_learn: bool = True


class SessionLockReq(BaseModel):
    model_config = ConfigDict(extra="forbid")
    locked: bool = True


@sessions_router.patch("/sessions/{session_id}/classes")
def non_motor_update_session_classes(
    session_id: str,
    payload: SessionClassesPatchReq,
    _op: Any = Depends(require_nonmotor_operator),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    return update_session_classes(db, session_id, payload.class_ids)


@sessions_router.patch("/sessions/{session_id}/row-overrides")
def non_motor_patch_row_override(
    session_id: str,
    payload: SessionRowOverrideReq,
    op: Any = Depends(require_nonmotor_operator),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    return patch_session_row_override(
        db,
        session_id,
        row_key=payload.row_key,
        hidden=payload.hidden,
        kept=payload.kept,
        fixed_values=payload.fixed_values,
        note=payload.note,
        clear=payload.clear,
        save_as_studio_hint=payload.save_as_studio_hint,
        hint_instruction=payload.hint_instruction,
        auto_learn=payload.auto_learn,
        actor_email=op.email,
    )


@sessions_router.post("/sessions/{session_id}/lock")
def non_motor_set_session_lock(
    session_id: str,
    payload: SessionLockReq,
    op: Any = Depends(require_nonmotor_operator),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    portal_roles = resolve_user_portal_roles(op)
    is_admin = str(getattr(op, "role", "")).lower() in ("admin", "dev") or portal_roles.get("non_motor") == "admin"
    return set_session_final_lock(
        db,
        session_id,
        locked=payload.locked,
        actor_email=op.email,
        is_admin=is_admin,
    )
