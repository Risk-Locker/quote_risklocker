"""Non-Motor Client Portfolio & Policy Program HTTP routes (`rl_nonmotor`)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.api.deps import (
    AuthContext,
    current_auth,
    require_nonmotor_operator,
    require_nonmotor_portal_user,
)
from app.api.routers.common import DecimalNumberAPIRoute
from app.non_motor.clients import (
    auto_link_unassigned_sessions,
    create_client,
    get_client_portfolio,
    link_session_to_client,
    list_clients,
    merge_clients,
    update_client,
)
from app.non_motor.db import get_nonmotor_db

clients_router = APIRouter(
    route_class=DecimalNumberAPIRoute,
    dependencies=[Depends(require_nonmotor_portal_user)],
)


class CreateClientRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: str = Field(..., min_length=1, max_length=255)
    brn_or_nric: str | None = Field(default=None, max_length=64)
    primary_contact_name: str | None = Field(default=None, max_length=160)
    primary_contact_email: str | None = Field(default=None, max_length=255)
    primary_contact_phone: str | None = Field(default=None, max_length=60)
    notes: str = Field(default="", max_length=4000)


class UpdateClientRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: str | None = Field(default=None, min_length=1, max_length=255)
    brn_or_nric: str | None = Field(default=None, max_length=64)
    primary_contact_name: str | None = Field(default=None, max_length=160)
    primary_contact_email: str | None = Field(default=None, max_length=255)
    primary_contact_phone: str | None = Field(default=None, max_length=60)
    notes: str | None = Field(default=None, max_length=4000)


class MergeClientsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_client_id: str = Field(..., min_length=1, max_length=64)
    target_client_id: str = Field(..., min_length=1, max_length=64)


class LinkSessionClientRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    client_id: str | None = Field(default=None, max_length=64)
    program_id: str | None = Field(default=None, max_length=64)
    cycle_year: int | None = Field(default=None, ge=1990, le=2100)


@clients_router.get("/clients")
def non_motor_list_clients(
    q: str | None = Query(default=None, max_length=120),
    _auth: AuthContext = Depends(current_auth),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    """List Non-Motor Client Accounts with active/archived counts and backend totals."""
    return list_clients(db, query=q)


@clients_router.get("/clients/{client_id}")
def non_motor_get_client_portfolio(
    client_id: str,
    _auth: AuthContext = Depends(current_auth),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    """Return a client's full policy programs and multi-year renewal timeline."""
    return get_client_portfolio(db, client_id)


@clients_router.post("/clients")
def non_motor_create_client(
    payload: CreateClientRequest,
    _op: Any = Depends(require_nonmotor_operator),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    """Create a new Non-Motor Client Account."""
    return create_client(
        db,
        display_name=payload.display_name,
        brn_or_nric=payload.brn_or_nric,
        primary_contact_name=payload.primary_contact_name,
        primary_contact_email=payload.primary_contact_email,
        primary_contact_phone=payload.primary_contact_phone,
        notes=payload.notes,
    )


@clients_router.post("/clients/merge")
def non_motor_merge_clients(
    payload: MergeClientsRequest,
    _op: Any = Depends(require_nonmotor_operator),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    """Merge duplicate client accounts safely into the target account."""
    return merge_clients(
        db,
        source_client_id=payload.source_client_id,
        target_client_id=payload.target_client_id,
    )


@clients_router.post("/clients/auto-link")
def non_motor_auto_link_clients(
    _op: Any = Depends(require_nonmotor_operator),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    """Group existing unassigned policies into Client Accounts and yearly timelines."""
    return auto_link_unassigned_sessions(db)


@clients_router.patch("/clients/{client_id}")
def non_motor_update_client(
    client_id: str,
    payload: UpdateClientRequest,
    _op: Any = Depends(require_nonmotor_operator),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    """Update a Non-Motor Client Account."""
    return update_client(
        db,
        client_id,
        display_name=payload.display_name,
        brn_or_nric=payload.brn_or_nric,
        primary_contact_name=payload.primary_contact_name,
        primary_contact_email=payload.primary_contact_email,
        primary_contact_phone=payload.primary_contact_phone,
        notes=payload.notes,
    )


@clients_router.patch("/sessions/{session_id}/link-client")
def non_motor_link_session_client(
    session_id: str,
    payload: LinkSessionClientRequest,
    _op: Any = Depends(require_nonmotor_operator),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    """Link or detach a Non-Motor policy cycle from a Client Account and Program."""
    return link_session_to_client(
        db,
        session_id=session_id,
        client_id=payload.client_id,
        program_id=payload.program_id,
        cycle_year=payload.cycle_year,
    )
