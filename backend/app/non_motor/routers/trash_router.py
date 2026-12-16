"""Isolated Non-Motor Trash HTTP Router (`rl_nonmotor`)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.api.deps import (
    AuthContext,
    current_auth,
    require_nonmotor_operator,
    require_nonmotor_portal_admin,
    require_nonmotor_portal_user,
    settings_dep,
)
from app.api.routers.common import DecimalNumberAPIRoute
from app.core.config import Settings
from app.non_motor.db import get_nonmotor_db
from app.non_motor.trash import (
    bulk_delete_trash_forever,
    bulk_restore_trash,
    delete_trash_forever,
    empty_nonmotor_trash,
    list_nonmotor_trash,
    restore_trashed_document,
    restore_trashed_session,
)

trash_router = APIRouter(
    route_class=DecimalNumberAPIRoute,
    dependencies=[Depends(require_nonmotor_portal_user)],
)


class NonMotorTrashDeleteForeverRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    entity_type: str = Field(..., min_length=1, max_length=32)
    entity_id: str = Field(..., min_length=1, max_length=64)


class NonMotorTrashBulkItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    entity_type: str = Field(..., min_length=1, max_length=32)
    entity_id: str = Field(..., min_length=1, max_length=64)


class NonMotorTrashBulkRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[NonMotorTrashBulkItem] = Field(..., min_length=1, max_length=200)


@trash_router.get("/trash")
def non_motor_trash_list(
    _auth: AuthContext = Depends(current_auth),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    return list_nonmotor_trash(db)


@trash_router.post("/trash/sessions/{session_id}/restore")
def non_motor_trash_restore_session(
    session_id: str,
    _op: Any = Depends(require_nonmotor_operator),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    return restore_trashed_session(db, session_id)


@trash_router.post("/trash/documents/{document_id}/restore")
def non_motor_trash_restore_document(
    document_id: str,
    _op: Any = Depends(require_nonmotor_operator),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    return restore_trashed_document(db, document_id)


@trash_router.post("/trash/delete-forever")
def non_motor_trash_delete_forever(
    payload: NonMotorTrashDeleteForeverRequest,
    _admin: Any = Depends(require_nonmotor_portal_admin),
    settings: Settings = Depends(settings_dep),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    return delete_trash_forever(db, settings, entity_type=payload.entity_type, entity_id=payload.entity_id)


@trash_router.post("/trash/empty")
def non_motor_trash_empty(
    _admin: Any = Depends(require_nonmotor_portal_admin),
    settings: Settings = Depends(settings_dep),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    return empty_nonmotor_trash(db, settings)


@trash_router.post("/trash/bulk-restore")
def non_motor_trash_bulk_restore(
    payload: NonMotorTrashBulkRequest,
    _op: Any = Depends(require_nonmotor_operator),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    return bulk_restore_trash(db, items=[item.model_dump() for item in payload.items])


@trash_router.post("/trash/bulk-delete-forever")
def non_motor_trash_bulk_delete_forever(
    payload: NonMotorTrashBulkRequest,
    _admin: Any = Depends(require_nonmotor_portal_admin),
    settings: Settings = Depends(settings_dep),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    return bulk_delete_trash_forever(db, settings, items=[item.model_dump() for item in payload.items])
