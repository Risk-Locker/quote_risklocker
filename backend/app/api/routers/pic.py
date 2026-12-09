"""Person In Charge (PIC) & SubAgents API router."""

from __future__ import annotations

from typing import Any
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import current_user, require_motor_portal_user
from app.api.routers.common import DecimalNumberAPIRoute
from app.auth.rbac import require_role
from app.db.session import get_db
from app.domain.motor.money import q2
from app.models.enums import Role
from app.models.tables import User
from app.services.realtime_hub import publish_realtime_update
from app.services.pic_service import (
    create_pic,
    delete_pic,
    get_pic_detail,
    list_pics,
    update_pic,
)

router = APIRouter(prefix="/pics", tags=["person-in-charge"], route_class=DecimalNumberAPIRoute, dependencies=[Depends(require_motor_portal_user)])


class CreatePicRequest(BaseModel):
    name: str = Field(..., description="Full Name of the Person in Charge or SubAgent")
    type: str = Field("subagent", description="Role: subagent, client_self, company_personnel, external_contact")
    agency_group: str | None = Field(None, description="Agency team or group e.g. BNI, BNI_DJ")
    commission_rate: float = Field(0.0, description="Commission percentage (applicable to subagents)")
    phone: str | None = None
    whatsapp_number: str | None = Field(None, description="Direct WhatsApp number in international format e.g. +60123456789")
    email: str | None = None
    is_owner: bool = Field(False, description="Whether this PIC is the primary agency owner / default PIC")
    notes: str | None = None


class UpdatePicRequest(BaseModel):
    name: str | None = None
    type: str | None = None
    agency_group: str | None = None
    commission_rate: float | None = None
    phone: str | None = None
    whatsapp_number: str | None = None
    email: str | None = None
    is_owner: bool | None = None
    notes: str | None = None


@router.get("", response_model=list[dict[str, Any]])
def get_pics(
    type: str | None = Query(None, description="Filter by role type"),
    agency_group: str | None = Query(None, description="Filter by agency group"),
    search: str | None = Query(None, description="Search by name, agency, or phone"),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    """List all Persons In Charge / SubAgents with managed policy metrics."""
    return list_pics(db, pic_type=type, agency_group=agency_group, search=search)


@router.post("", status_code=status.HTTP_201_CREATED)
def add_pic(
    payload: CreatePicRequest,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    """Create a new Person In Charge or SubAgent."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    pic = create_pic(
        db,
        name=payload.name,
        pic_type=payload.type,
        agency_group=payload.agency_group,
        commission_rate=payload.commission_rate,
        phone=payload.phone,
        whatsapp_number=payload.whatsapp_number,
        email=payload.email,
        is_owner=payload.is_owner,
        notes=payload.notes,
    )
    publish_realtime_update(scope="ledger", resource_id="all", actor=user, summary="PIC created", extra_scopes=("clients",))
    return {
        "id": pic.id,
        "name": pic.name,
        "type": pic.type,
        "agency_group": pic.agency_group,
        "commission_rate": q2(pic.commission_rate),
        "phone": pic.phone,
        "whatsapp_number": pic.whatsapp_number,
        "email": pic.email,
        "is_owner": pic.is_owner,
        "notes": pic.notes,
    }


@router.get("/{pic_id}")
def get_single_pic(
    pic_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    """Get single PIC detail with assigned vehicle tenures."""
    data = get_pic_detail(db, pic_id)
    if not data:
        raise HTTPException(status_code=404, detail="Person in charge not found")
    return data


@router.patch("/{pic_id}")
def update_single_pic(
    pic_id: str,
    payload: UpdatePicRequest,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    """Update Person In Charge fields."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    pic = update_pic(
        db,
        pic_id,
        name=payload.name,
        pic_type=payload.type,
        agency_group=payload.agency_group,
        commission_rate=payload.commission_rate,
        phone=payload.phone,
        whatsapp_number=payload.whatsapp_number,
        email=payload.email,
        is_owner=payload.is_owner,
        notes=payload.notes,
    )
    if not pic:
        raise HTTPException(status_code=404, detail="Person in charge not found")
    publish_realtime_update(scope="ledger", resource_id="all", actor=user, summary="PIC updated", extra_scopes=("clients",))
    return {
        "id": pic.id,
        "name": pic.name,
        "type": pic.type,
        "agency_group": pic.agency_group,
        "commission_rate": q2(pic.commission_rate),
        "phone": pic.phone,
        "whatsapp_number": pic.whatsapp_number,
        "email": pic.email,
        "is_owner": pic.is_owner,
        "notes": pic.notes,
    }


@router.delete("/{pic_id}")
def remove_pic(
    pic_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    """Delete a Person In Charge record."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    success = delete_pic(db, pic_id)
    if not success:
        raise HTTPException(status_code=404, detail="Person in charge not found")
    publish_realtime_update(scope="ledger", resource_id="all", actor=user, summary="PIC deleted", extra_scopes=("clients",))
    return {"ok": True}
