"""Non-Motor Policy Upload & Confirm Ledger routes (`rl_nonmotor`)."""

from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, File, Query, UploadFile
from fastapi.responses import Response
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
from app.non_motor.intake import (
    add_files_to_batch,
    cancel_intake_batch,
    confirm_all_ready_items,
    create_intake_batch,
    delete_intake_batch,
    delete_intake_item,
    fetch_intake_item_pdf_bytes,
    get_intake_batch_detail,
    list_intake_batches,
    resolve_intake_item,
    start_intake_batch_processing,
    update_intake_item_fields,
)

intake_router = APIRouter(
    prefix="/intake",
    route_class=DecimalNumberAPIRoute,
    dependencies=[Depends(require_nonmotor_portal_user)],
)


class CreateIntakeBatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str | None = Field(default="Policy Upload", max_length=200)
    archive_fast_mode: bool = False


class ResolveIntakeItemRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: str = Field(..., min_length=1, max_length=32)
    target_session_id: str | None = Field(default=None, max_length=64)
    target_client_id: str | None = Field(default=None, max_length=64)
    target_program_id: str | None = Field(default=None, max_length=64)
    target_slot: str | None = Field(default=None, max_length=32)


class UpdateIntakeItemRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    detected_insured_name: str | None = Field(default=None, max_length=255)
    detected_policy_no: str | None = Field(default=None, max_length=120)
    detected_insurer_name: str | None = Field(default=None, max_length=160)
    detected_class_slug: str | None = Field(default=None, max_length=64)
    detected_period_from: date | None = None
    detected_period_to: date | None = None
    detected_doc_role: str | None = Field(default=None, max_length=36)
    target_slot: str | None = Field(default=None, max_length=32)


class ConfirmAllIntakeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    item_ids: list[str] | None = None
    trigger_extract: bool = False


@intake_router.get("/batches")
def non_motor_list_intake_batches(
    _auth: AuthContext = Depends(current_auth),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    """List recent Policy Upload batches."""
    return list_intake_batches(db)


@intake_router.get("/batches/{batch_id}")
def non_motor_get_intake_batch(
    batch_id: str,
    _auth: AuthContext = Depends(current_auth),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    """Return batch counters and all file items for a Policy Upload batch."""
    return get_intake_batch_detail(db, batch_id)


@intake_router.post("/batches")
def non_motor_create_intake_batch(
    payload: CreateIntakeBatchRequest,
    op: Any = Depends(require_nonmotor_operator),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    """Create a new staging batch for policy PDF uploads."""
    return create_intake_batch(
        db,
        label=payload.label,
        archive_fast_mode=payload.archive_fast_mode,
        user_id=str(op.id),
        user_email=op.email,
    )


@intake_router.delete("/batches/{batch_id}")
def non_motor_delete_intake_batch(
    batch_id: str,
    _op: Any = Depends(require_nonmotor_operator),
    settings: Settings = Depends(settings_dep),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    """Remove an upload batch and clean up any unreferenced PDFs."""
    return delete_intake_batch(db, settings, batch_id=batch_id)


@intake_router.post("/batches/{batch_id}/files")
async def non_motor_upload_intake_files(
    batch_id: str,
    files: list[UploadFile] = File(...),
    op: Any = Depends(require_nonmotor_operator),
    settings: Settings = Depends(settings_dep),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    """Accept a chunk of PDFs into staging with instant SHA-256 duplicate skip."""
    raw_pairs: list[tuple[str, bytes]] = []
    for f in files:
        raw_pairs.append((f.filename or "document.pdf", await f.read()))
    return add_files_to_batch(
        db,
        settings,
        batch_id=batch_id,
        files=raw_pairs,
        user_id=str(op.id),
        user_email=op.email,
    )


@intake_router.post("/batches/{batch_id}/start")
def non_motor_start_intake_batch(
    batch_id: str,
    op: Any = Depends(require_nonmotor_operator),
    settings: Settings = Depends(settings_dep),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    """Start or resume reading uploaded PDFs for confirmation (Option A)."""
    return start_intake_batch_processing(
        db,
        settings,
        batch_id=batch_id,
        actor_user_id=str(op.id),
        actor_email=op.email,
        run_sync=False,
        auto_route_high_confidence=False,
    )


@intake_router.post("/batches/{batch_id}/cancel")
def non_motor_cancel_intake_batch(
    batch_id: str,
    _op: Any = Depends(require_nonmotor_operator),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    """Cooperatively stop an active upload reading batch."""
    return cancel_intake_batch(db, batch_id)


@intake_router.post("/batches/{batch_id}/confirm-all")
def non_motor_confirm_all_intake_items(
    batch_id: str,
    payload: ConfirmAllIntakeRequest | None = None,
    op: Any = Depends(require_nonmotor_operator),
    settings: Settings = Depends(settings_dep),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    """Confirm selected or all ready files and add them to the Renewal Ledger / Archive."""
    return confirm_all_ready_items(
        db,
        settings,
        batch_id=batch_id,
        item_ids=payload.item_ids if payload else None,
        user_id=str(op.id),
        user_email=op.email,
        trigger_extract=bool(payload.trigger_extract) if payload else False,
    )


@intake_router.get("/items/{item_id}/pdf")
def non_motor_stream_intake_item_pdf(
    item_id: str,
    download: int = Query(default=0),
    _auth: AuthContext = Depends(current_auth),
    settings: Settings = Depends(settings_dep),
    db: Session = Depends(get_nonmotor_db),
) -> Response:
    """Preview or download an uploaded policy PDF before or after confirming it."""
    pdf_bytes, filename = fetch_intake_item_pdf_bytes(db, settings, item_id=item_id)
    safe_disp = filename.replace('"', "").replace("\r", "").replace("\n", "")
    mode = "attachment" if download else "inline"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'{mode}; filename="{safe_disp}"'},
    )


@intake_router.patch("/items/{item_id}")
def non_motor_update_intake_item(
    item_id: str,
    payload: UpdateIntakeItemRequest,
    _op: Any = Depends(require_nonmotor_operator),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    """Edit proposed client, policy number, insurer, tenure dates, type, or column before confirming."""
    sent = payload.model_fields_set
    kwargs: dict[str, Any] = {}
    if "detected_insured_name" in sent:
        kwargs["insured_name"] = payload.detected_insured_name
    if "detected_policy_no" in sent:
        kwargs["policy_no"] = payload.detected_policy_no
    if "detected_insurer_name" in sent:
        kwargs["insurer_name"] = payload.detected_insurer_name
    if "detected_class_slug" in sent:
        kwargs["class_slug"] = payload.detected_class_slug
    if "detected_period_from" in sent:
        kwargs["period_from"] = payload.detected_period_from
    if "detected_period_to" in sent:
        kwargs["period_to"] = payload.detected_period_to
    if "detected_doc_role" in sent:
        kwargs["detected_doc_role"] = payload.detected_doc_role
    if "target_slot" in sent:
        kwargs["target_slot"] = payload.target_slot
    return update_intake_item_fields(db, item_id=item_id, **kwargs)


@intake_router.delete("/items/{item_id}")
def non_motor_delete_intake_item(
    item_id: str,
    _op: Any = Depends(require_nonmotor_operator),
    settings: Settings = Depends(settings_dep),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    """Remove an uploaded PDF from the upload queue/history."""
    return delete_intake_item(db, settings, item_id=item_id)


@intake_router.post("/items/{item_id}/resolve")
def non_motor_resolve_intake_item(
    item_id: str,
    payload: ResolveIntakeItemRequest,
    op: Any = Depends(require_nonmotor_operator),
    settings: Settings = Depends(settings_dep),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    """Apply a 1-click confirmation action to a reviewed file."""
    return resolve_intake_item(
        db,
        settings,
        item_id=item_id,
        action=payload.action,
        target_session_id=payload.target_session_id,
        target_client_id=payload.target_client_id,
        target_program_id=payload.target_program_id,
        target_slot=payload.target_slot,
        user_id=str(op.id),
        user_email=op.email,
    )
