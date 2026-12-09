"""Subagents & Corporate Fleet Assignment API router."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import current_user, ensure_trusted_origin, require_motor_portal_user, settings_dep
from app.api.routers.common import DecimalNumberAPIRoute
from app.auth.rbac import require_role
from app.core.config import Settings
from app.core.errors import AppError
from app.db.session import get_db
from app.domain.motor.money import q2
from app.models.enums import Role
from app.models.tables import (
    AIVerificationFinding,
    CustomerAccount,
    InsuranceTenure,
    Session as SessionModel,
    TrackedVehicle,
    User,
)
from app.core.audit import record_audit_event
from app.services.realtime_hub import publish_realtime_update
from app.services.subagent_service import (
    assign_company_subagent,
    assign_vehicle_to_company,
    create_company_account,
    create_subagent,
    delete_subagent,
    get_subagent_detail,
    list_company_fleets,
    list_subagents,
    update_subagent,
)

router = APIRouter(prefix="/subagents", tags=["subagents"], route_class=DecimalNumberAPIRoute, dependencies=[Depends(require_motor_portal_user)])

_ALLOWED_ROLES = (Role.DEV, Role.ADMIN, Role.STAFF)


class CreateSubagentRequest(BaseModel):
    name: str = Field(..., min_length=1, description="Subagent display name")
    whatsapp_number: str | None = Field(None, description="WhatsApp number")
    phone: str | None = None
    email: str | None = None
    agency_group: str | None = None
    commission_rate: float = 0.0
    notes: str | None = None


class UpdateSubagentRequest(BaseModel):
    name: str | None = None
    whatsapp_number: str | None = None
    phone: str | None = None
    email: str | None = None
    agency_group: str | None = None
    commission_rate: float | None = None
    notes: str | None = None


class AssignCompanySubagentRequest(BaseModel):
    mode: str = Field(..., description="unassigned | subagent | individual")
    subagent_id: str | None = None


class CreateCompanyAccountRequest(BaseModel):
    name: str = Field(..., min_length=1)
    id_number: str | None = None
    phone: str | None = None
    email: str | None = None
    address: str | None = None
    subagent_mode: str = "unassigned"
    subagent_id: str | None = None


class AssignVehicleCompanyRequest(BaseModel):
    customer_id: str
    inherit_company_subagent: bool = True


@router.get("", response_model=list[dict[str, Any]])
def get_subagents_route(
    search: str | None = Query(None),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> list[dict[str, Any]]:
    _ = user
    return list_subagents(db, search=search)


@router.post("", status_code=status.HTTP_201_CREATED)
def create_subagent_route(
    payload: CreateSubagentRequest,
    x_client_tab_id: str | None = Header(default=None, alias="X-Client-Tab-Id"),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    require_role(user, *_ALLOWED_ROLES)
    sa = create_subagent(
        db,
        name=payload.name,
        whatsapp_number=payload.whatsapp_number,
        phone=payload.phone,
        email=payload.email,
        agency_group=payload.agency_group,
        commission_rate=payload.commission_rate,
        notes=payload.notes,
    )
    publish_realtime_update(
        scope="subagents",
        resource_id=sa.id,
        actor=user,
        summary="Subagent created",
        origin_tab_id=x_client_tab_id if isinstance(x_client_tab_id, str) else None,
        extra_scopes=("ledger", "clients", "comparison", "sessions"),
    )
    return {
        "id": sa.id,
        "name": sa.name,
        "whatsapp_number": sa.whatsapp_number or sa.phone,
        "phone": sa.phone,
        "email": sa.email,
        "agency_group": sa.agency_group,
        "commission_rate": q2(sa.commission_rate),
        "notes": sa.notes,
        "vehicles_count": 0,
        "companies_count": 0,
        "tenures_count": 0,
    }


@router.get("/companies")
def get_company_fleets_route(
    search: str | None = Query(None),
    subagent_filter: str | None = Query(None),
    only_commercial: bool = Query(False),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    _ = user
    return list_company_fleets(
        db,
        search=search,
        subagent_filter=subagent_filter,
        only_commercial=only_commercial,
    )


@router.post("/companies", status_code=status.HTTP_201_CREATED)
def create_company_account_route(
    payload: CreateCompanyAccountRequest,
    x_client_tab_id: str | None = Header(default=None, alias="X-Client-Tab-Id"),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    require_role(user, *_ALLOWED_ROLES)
    cust = create_company_account(
        db,
        name=payload.name,
        id_number=payload.id_number,
        phone=payload.phone,
        email=payload.email,
        address=payload.address,
        subagent_mode=payload.subagent_mode,
        subagent_id=payload.subagent_id,
    )
    publish_realtime_update(
        scope="subagents",
        resource_id=cust.id,
        actor=user,
        summary="Company created",
        origin_tab_id=x_client_tab_id if isinstance(x_client_tab_id, str) else None,
        extra_scopes=("clients", "ledger"),
    )
    return {
        "id": cust.id,
        "name": cust.canonical_name,
        "id_number": None if cust.id_number.startswith("PENDING-") else cust.id_number,
        "subagent_mode": cust.subagent_mode,
        "subagent_id": cust.subagent_id,
    }


class MergeCompaniesRequest(BaseModel):
    keeper_id: str = Field(..., min_length=1)
    duplicate_id: str = Field(..., min_length=1)
    dry_run: bool = False


@router.post("/companies/merge")
def merge_company_accounts_route(
    payload: MergeCompaniesRequest,
    request: Request,
    x_client_tab_id: str | None = Header(default=None, alias="X-Client-Tab-Id"),
    db: Session = Depends(get_db),
    settings: Settings = Depends(settings_dep),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Preview or execute a safe database merge of two duplicate company accounts."""
    ensure_trusted_origin(request, settings)
    require_role(user, Role.DEV, Role.ADMIN)

    keeper_id = payload.keeper_id.strip()
    dup_id = payload.duplicate_id.strip()
    if keeper_id == dup_id:
        raise AppError("Primary and duplicate company must be different accounts.", 422)

    keeper = db.get(CustomerAccount, keeper_id)
    duplicate = db.get(CustomerAccount, dup_id)
    if not keeper or not duplicate:
        raise AppError("Company account not found.", 404)

    from app.services.customer_account_service import merge_customer_accounts
    from app.services.identity_normalization_service import (
        are_distinct_companies,
        extract_dual_government_ids,
        normalize_display_name,
        normalize_match_key,
    )

    veh_cnt = int(db.scalar(select(func.count(TrackedVehicle.id)).where(TrackedVehicle.customer_id == duplicate.id)) or 0)
    ten_cnt = int(db.scalar(select(func.count(InsuranceTenure.id)).where(InsuranceTenure.customer_id == duplicate.id, InsuranceTenure.deleted_at.is_(None))) or 0)
    sess_cnt = int(db.scalar(select(func.count(SessionModel.id)).where(SessionModel.customer_id == duplicate.id, SessionModel.status != "trash")) or 0)
    find_cnt = int(
        db.scalar(
            select(func.count(AIVerificationFinding.id)).where(
                or_(
                    AIVerificationFinding.customer_id == duplicate.id,
                    AIVerificationFinding.candidate_customer_id == duplicate.id,
                )
            )
        )
        or 0
    )

    k_parsed = extract_dual_government_ids(keeper.id_number, new_brn=keeper.new_brn, old_brn=keeper.old_brn, customer_name=keeper.canonical_name)
    d_parsed = extract_dual_government_ids(duplicate.id_number, new_brn=duplicate.new_brn, old_brn=duplicate.old_brn, customer_name=duplicate.canonical_name)
    res_new = k_parsed["new_brn"] or d_parsed["new_brn"]
    res_old = k_parsed["old_brn"] or d_parsed["old_brn"]

    k_disp = normalize_display_name(keeper.canonical_name) or keeper.canonical_name
    d_disp = normalize_display_name(duplicate.canonical_name) or duplicate.canonical_name
    res_name = k_disp
    if d_disp and (("&" in d_disp and "&" not in k_disp) or (normalize_match_key(d_disp) == normalize_match_key(k_disp) and len(d_disp) > len(k_disp))):
        res_name = d_disp

    warning_distinct = are_distinct_companies(keeper.canonical_name, duplicate.canonical_name)

    preview_payload = {
        "dry_run": payload.dry_run,
        "keeper_id": keeper.id,
        "duplicate_id": duplicate.id,
        "keeper_name": keeper.canonical_name,
        "duplicate_name": duplicate.canonical_name,
        "vehicles_to_move": veh_cnt,
        "tenures_to_move": ten_cnt,
        "sessions_to_move": sess_cnt,
        "findings_to_move": find_cnt,
        "resulting_name": res_name,
        "resulting_new_brn": res_new,
        "resulting_old_brn": res_old,
        "warning_distinct_companies": warning_distinct,
    }
    if payload.dry_run:
        return preview_payload

    merged = merge_customer_accounts(db, keeper=keeper, duplicate=duplicate)
    record_audit_event(
        db,
        user.id,
        "customer_account.merge",
        "customer_account",
        merged.id,
        {
            "merged_duplicate_id": dup_id,
            "duplicate_name": duplicate.canonical_name,
            "moved_counts": {
                "vehicles": veh_cnt,
                "tenures": ten_cnt,
                "sessions": sess_cnt,
                "findings": find_cnt,
            },
            "resulting_new_brn": merged.new_brn,
            "resulting_old_brn": merged.old_brn,
        },
        request=request,
    )
    db.commit()
    publish_realtime_update(
        scope="subagents",
        resource_id=merged.id,
        actor=user,
        summary="Merged duplicate company account",
        origin_tab_id=x_client_tab_id if isinstance(x_client_tab_id, str) else None,
        extra_scopes=("clients", "ledger", "comparison", "sessions"),
    )
    return {
        **preview_payload,
        "merged": True,
        "resulting_id_number": merged.id_number,
        "resulting_name": merged.canonical_name,
        "resulting_new_brn": merged.new_brn,
        "resulting_old_brn": merged.old_brn,
    }


@router.patch("/companies/{customer_id}/subagent")
def assign_company_subagent_route(
    customer_id: str,
    payload: AssignCompanySubagentRequest,
    x_client_tab_id: str | None = Header(default=None, alias="X-Client-Tab-Id"),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    require_role(user, *_ALLOWED_ROLES)
    res = assign_company_subagent(
        db,
        customer_id,
        mode=payload.mode,
        subagent_id=payload.subagent_id,
    )
    publish_realtime_update(
        scope="subagents",
        resource_id=customer_id,
        actor=user,
        summary="Company subagent updated",
        origin_tab_id=x_client_tab_id if isinstance(x_client_tab_id, str) else None,
        extra_scopes=("ledger", "comparison", "sessions", "clients"),
    )
    return res


@router.patch("/companies/vehicles/{vehicle_id}/assign-company")
def assign_vehicle_to_company_route(
    vehicle_id: str,
    payload: AssignVehicleCompanyRequest,
    x_client_tab_id: str | None = Header(default=None, alias="X-Client-Tab-Id"),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    require_role(user, *_ALLOWED_ROLES)
    res = assign_vehicle_to_company(
        db,
        vehicle_id=vehicle_id,
        customer_id=payload.customer_id,
        inherit_company_subagent=payload.inherit_company_subagent,
    )
    publish_realtime_update(
        scope="subagents",
        resource_id=payload.customer_id,
        actor=user,
        summary="Vehicle assigned to company",
        origin_tab_id=x_client_tab_id if isinstance(x_client_tab_id, str) else None,
        extra_scopes=("ledger", "comparison", "sessions", "clients"),
    )
    return res


@router.get("/{subagent_id}")
def get_subagent_detail_route(
    subagent_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    _ = user
    detail = get_subagent_detail(db, subagent_id)
    if not detail:
        raise HTTPException(status_code=404, detail="Subagent not found")
    return detail


@router.patch("/{subagent_id}")
def update_subagent_route(
    subagent_id: str,
    payload: UpdateSubagentRequest,
    x_client_tab_id: str | None = Header(default=None, alias="X-Client-Tab-Id"),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    require_role(user, *_ALLOWED_ROLES)
    sa = update_subagent(
        db,
        subagent_id,
        name=payload.name,
        whatsapp_number=payload.whatsapp_number,
        phone=payload.phone,
        email=payload.email,
        agency_group=payload.agency_group,
        commission_rate=payload.commission_rate,
        notes=payload.notes,
    )
    if not sa:
        raise HTTPException(status_code=404, detail="Subagent not found")
    publish_realtime_update(
        scope="subagents",
        resource_id=sa.id,
        actor=user,
        summary="Subagent updated",
        origin_tab_id=x_client_tab_id if isinstance(x_client_tab_id, str) else None,
        extra_scopes=("ledger", "clients", "comparison", "sessions"),
    )
    return {
        "id": sa.id,
        "name": sa.name,
        "whatsapp_number": sa.whatsapp_number or sa.phone,
        "phone": sa.phone,
        "email": sa.email,
        "agency_group": sa.agency_group,
        "commission_rate": q2(sa.commission_rate),
        "notes": sa.notes,
    }


@router.delete("/{subagent_id}")
def delete_subagent_route(
    subagent_id: str,
    x_client_tab_id: str | None = Header(default=None, alias="X-Client-Tab-Id"),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    require_role(user, *_ALLOWED_ROLES)
    res = delete_subagent(db, subagent_id)
    if not res:
        raise HTTPException(status_code=404, detail="Subagent not found")
    publish_realtime_update(
        scope="subagents",
        resource_id=subagent_id,
        actor=user,
        summary="Subagent deleted",
        origin_tab_id=x_client_tab_id if isinstance(x_client_tab_id, str) else None,
        extra_scopes=("ledger", "clients", "comparison", "sessions"),
    )
    return res
