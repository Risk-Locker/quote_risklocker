"""Tenures & Timeline API router."""

from __future__ import annotations

import calendar
from collections import defaultdict
from decimal import Decimal
import logging
from datetime import datetime, timezone, timedelta
from typing import Any, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.orm import Session, joinedload, load_only, selectinload
from sqlalchemy.orm.attributes import flag_modified

from app.api.deps import current_user, require_motor_portal_user, settings_dep
from app.auth.rbac import require_role
from app.core.audit import build_field_diff, record_audit_event
from app.core.config import Settings
from app.db.session import get_db
from app.domain.motor.money import ZERO, q2, to_decimal
from app.models.enums import Role
from app.services.realtime_hub import build_tenure_sync_targets, publish_realtime_update, realtime_hub
from app.models.tables import (
    CustomerAccount,
    InsuranceCompany,
    InsuranceTenure,
    QuotationActivity,
    QuotationDraft,
    Session as SessionModel,
    Subagent,
    TenureComparisonEntry,
    TenureQuoteTask,
    TrackedVehicle,
    User,
)
from app.services.policy_analysis_service import (
    compute_policy_analysis_batch,
    policy_analysis_sort_key,
    strip_internal_policy_analysis_fields,
)
from app.services.customer_account_service import resolve_or_create_customer
from app.services.insurance_tenure_service import (
    _calculate_policy_end_date,
    auto_project_next_renewal,
    ensure_next_year_renewal_tenures,
    get_tenure_timeline,
    mark_tenure_lapsed,
    resolve_or_create_tenure,
    shift_tenure_dates,
    update_tenure_status,
)
from app.services.ledger_query_service import (
    LedgerFilterSpec,
    apply_ledger_filters,
    compute_months_summary,
    compute_stage_summary,
    compute_yoy_stats,
    format_decimal_amount,
    format_sum_insured_display,
    load_authoritative_comparison_entries,
    load_authoritative_comparison_map,
    normalize_anchor,
    normalize_plate_filter,
    normalize_policy_status,
    parse_year_month,
    resolve_insurer_sum_insured,
)
from app.api.routers.common import DecimalNumberAPIRoute
from app.services.quotation_reference_service import generate_quotation_reference
from app.services.recommended_sum_insured_service import (
    UNSET as RECOMMENDED_SI_UNSET,
    serialize_manual_recommended_si,
    update_manual_recommended_si,
)
from app.services.trash_service import soft_delete_tenure

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/tenures", tags=["tenures"], route_class=DecimalNumberAPIRoute, dependencies=[Depends(require_motor_portal_user)])


class CreateTenureRequest(BaseModel):
    vehicle_no: str | None = Field(None, description="Vehicle registration plate")
    customer_name: str = Field(..., description="Customer / policyholder name")
    stage: str | None = Field(None, description="Initial pipeline stage")
    coverage_start_date: str | None = Field(None, description="Start date (YYYY-MM-DD)")
    coverage_end_date: str | None = Field(None, description="End date (YYYY-MM-DD)")
    chassis_no: str | None = Field(None, description="Chassis / VIN for new or unregistered vehicles")
    engine_no: str | None = Field(None, description="Engine number")
    engine_cc: str | None = Field(None, description="Engine capacity")
    car_brand: str | None = Field(None, description="Car brand / make (e.g. Honda, Toyota, Proton)")
    car_model: str | None = Field(None, description="Car model")
    vehicle_type: str | None = Field(None, description="Vehicle category")
    ownership_type: str | None = Field(None, description="Vehicle ownership (Private or Company)")
    manufacture_year: int | None = Field(None, description="Year of make (YOM)")
    ic_no: str | None = Field(None, description="Customer IC or Passport")
    phone: str | None = Field(None, description="Customer phone")
    email: str | None = Field(None, description="Customer email")
    pic_id: str | None = Field(None, description="Person in charge ID")
    subagent_id: str | None = Field(None, description="Assigned subagent ID")
    subagent_mode: str | None = Field(None, description="unassigned | subagent | individual")
    sub_agent_name: str | None = Field(None, description="Subagent name")
    windscreen_target: float | None = Field(None, description="Initial windscreen target")
    notes: str | None = Field(None, description="Notes")
    road_tax: float = 0.0
    runner_fee: float = 0.0
    include_road_tax: bool = True
    include_runner_fee: bool = True


class TenureStatusUpdateRequest(BaseModel):
    status: str = Field(..., description="Tenure status: draft, comparing, sent, hit, miss, closed")
    winning_company_id: str | None = None
    winning_quotation_ref: str | None = None
    won_premium: float | None = None
    miss_reason: str | None = None
    notes: str | None = None


class TenureGenerateQuoteRequest(BaseModel):
    session_id: str = Field(..., description="Session ID of the sourced insurer quote to generate an RL quote for")


class ShiftTenureDatesRequest(BaseModel):
    start_date: str = Field(..., description="New coverage start date (YYYY-MM-DD or DD/MM/YYYY)")
    end_date: str | None = Field(None, description="Optional new coverage end date (YYYY-MM-DD or DD/MM/YYYY)")
    force_past: bool = Field(False, description="Override locked check for historical records")


class LapseTenureRequest(BaseModel):
    reason: str | None = Field(None, description="Reason for lapse e.g. Customer sold vehicle, Competitor, Unreachable")


import re
from pydantic import field_validator

def _parse_flexible_decimal(v: Any) -> Decimal | None:
    if v is None or v == "":
        return None
    if isinstance(v, Decimal):
        return q2(v)
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return q2(v)
    s = str(v).lower()
    if any(k in s for k in ("included", "free", "yes", "na", "n/a", "nil", "none")):
        return ZERO
    s = re.sub(r'[^\d\.\-]', '', str(v))
    if not s or s in {"-", ".", "-."}:
        return ZERO
    return q2(s)

class UpdateTenureLedgerRequest(BaseModel):
    stage: str | None = None
    business_type: str | None = None
    comment: str | None = None
    notes: str | None = None
    client_preference_notes: str | None = None
    sub_agent_name: str | None = None
    pic_id: str | None = None
    subagent_id: str | None = None
    subagent_mode: str | None = None
    key_in_ucd: bool | None = None
    date_of_key_in: str | None = None
    print_roadtax: str | None = None
    roadtax_receipt: str | None = None
    client_payment_received: bool | None = None
    agency_payment_done: bool | None = None
    loss_reason_category: str | None = None
    winning_company_id: str | None = None
    winning_quotation_ref: str | None = None
    won_premium: Decimal | None = None
    customer_name: str | None = None
    customer_ic_no: str | None = None
    vehicle_no: str | None = None
    chassis_no: str | None = None
    engine_no: str | None = None
    car_brand: str | None = None
    car_model: str | None = None
    engine_cc: str | None = None
    vehicle_type: str | None = None
    ownership_type: str | None = None
    coverage_type: str | None = None
    manufacture_year: int | None = None
    powertrain: str | None = None
    road_tax: Decimal | None = None
    runner_fee: Decimal | None = None
    include_road_tax: bool | None = None
    include_runner_fee: bool | None = None
    windscreen_target: Decimal | None = None
    motor_discount_pct: Decimal | None = None
    quotation_discount: Decimal | None = None
    ncd_percentage: Decimal | None = None
    plate_change_mode: Literal["correction", "interchange"] = "correction"
    is_main: bool | None = None
    is_discarded: bool | None = None

    @field_validator(
        "won_premium",
        "road_tax",
        "runner_fee",
        "windscreen_target",
        "motor_discount_pct",
        "quotation_discount",
        "ncd_percentage",
        mode="before",
    )
    def parse_floats(cls, v):
        return _parse_flexible_decimal(v)
    status: str | None = None
    external_policy_start_date: str | None = None
    external_policy_end_date: str | None = None
    coverage_start_date: str | None = None
    coverage_end_date: str | None = None
    winning_company_name: str | None = None
    miss_reason: str | None = None
    external_insurer: str | None = None
    create_next_year_deal: bool | None = None
    clear_checked: bool | None = None


class BulkConfirmHitRequest(BaseModel):
    tenure_ids: list[str] = Field(default_factory=list, description="List of tenure IDs to confirm as hit/won")


class AssignTenureSubagentRequest(BaseModel):
    mode: str = Field(..., description="unassigned | subagent | individual")
    subagent_id: str | None = None
    scope: str = Field("auto", description="auto | company | vehicle | tenure")


class AmendVehiclePlateRequest(BaseModel):
    new_plate: str = Field(..., min_length=2, description="New or corrected vehicle registration plate")
    chassis_no: str | None = Field(None, description="Physical vehicle chassis / VIN anchor")
    tracked_vehicle_id: str | None = Field(None, description="Optional TrackedVehicle UUID")
    tenure_id: str | None = Field(None, description="Optional anchor InsuranceTenure UUID")
    mode: str = Field("correction", description="correction | interchange")
    notes: str | None = Field(None, description="Optional audit note for plate amendment")


class ManualRecommendedSumInsuredPatchRequest(BaseModel):
    single_amount: str | float | int | None = None
    by_insurer: dict[str, str | float | int | None] | None = None
    company_id: str | None = None
    amount: str | float | int | None = None


@router.post("")
def create_tenure(
    payload: CreateTenureRequest,
    x_client_tab_id: str | None = Header(default=None, alias="X-Client-Tab-Id"),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Create a new insurance tenure directly from staff comparison ledger input."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    # Resolve or create customer if IC or name given
    cust_id = None
    if payload.ic_no or payload.customer_name:
        cust, _ = resolve_or_create_customer(
            db,
            raw_name=payload.customer_name,
            raw_id=payload.ic_no,
            phone=payload.phone,
            email=payload.email,
        )
        if cust:
            cust_id = cust.id

    from app.services.vehicle_tracking_service import is_unplated_or_provisional

    raw_veh = (payload.vehicle_no or "").strip()
    effective_veh = "N/A" if (not raw_veh or is_unplated_or_provisional(raw_veh)) else raw_veh

    tenure = resolve_or_create_tenure(
        db,
        vehicle_no=effective_veh,
        customer_name=payload.customer_name,
        start_date=payload.coverage_start_date,
        end_date=payload.coverage_end_date,
        customer_id=cust_id,
        chassis_no=payload.chassis_no,
        engine_no=payload.engine_no,
        created_by_id=user.id,
    )
    if not tenure.created_by_id:
        tenure.created_by_id = user.id
    if payload.stage:
        tenure.stage = payload.stage.strip()
    if payload.road_tax > 0.0:
        tenure.road_tax = payload.road_tax
    if payload.runner_fee > 0.0:
        tenure.runner_fee = payload.runner_fee
    if payload.windscreen_target is not None:
        tenure.windscreen_target = payload.windscreen_target
    if payload.pic_id:
        tenure.pic_id = payload.pic_id
    if payload.subagent_mode or payload.subagent_id or payload.sub_agent_name:
        from app.services.subagent_service import assign_tenure_subagent, normalize_subagent_mode
        req_mode = normalize_subagent_mode(
            payload.subagent_mode or ("subagent" if payload.subagent_id else "unassigned")
        )
        if req_mode in ("subagent", "individual"):
            db.flush()
            assign_tenure_subagent(
                db,
                tenure.id,
                mode=req_mode,
                subagent_id=payload.subagent_id,
                scope="auto",
            )
        elif payload.sub_agent_name:
            tenure.sub_agent_name = payload.sub_agent_name
    if payload.notes:
        tenure.notes = payload.notes

    if tenure.tracked_vehicle:
        from app.services.vehicle_tracking_service import sanitize_manual_vehicle_identifier

        if payload.vehicle_type or payload.ownership_type:
            from app.extraction.entity_classifier import (
                combine_vehicle_category_and_ownership,
                normalize_ownership_type,
                split_vehicle_type_and_ownership,
            )

            raw_vt_in = payload.vehicle_type or tenure.tracked_vehicle.vehicle_type
            raw_own_in = normalize_ownership_type(payload.ownership_type)
            base_cat, implied_own = split_vehicle_type_and_ownership(raw_vt_in, raw_own_in)
            eff_vt, eff_own = combine_vehicle_category_and_ownership(
                base_cat,
                raw_own_in or implied_own,
            )
            tenure.tracked_vehicle.vehicle_type = eff_vt
            if hasattr(tenure.tracked_vehicle, "ownership_type"):
                tenure.tracked_vehicle.ownership_type = eff_own
        if payload.car_brand:
            tenure.tracked_vehicle.car_brand = payload.car_brand.strip()
        if payload.car_model:
            tenure.tracked_vehicle.car_model = payload.car_model.strip()
        if payload.manufacture_year:
            tenure.tracked_vehicle.manufacture_year = payload.manufacture_year
        if payload.engine_cc:
            tenure.tracked_vehicle.engine_cc = payload.engine_cc.strip()
        if payload.chassis_no:
            try:
                norm_c = sanitize_manual_vehicle_identifier(payload.chassis_no, field_label="chassis number")
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            if norm_c:
                if len(norm_c) >= 8:
                    c_clash = db.scalar(
                        select(TrackedVehicle).where(
                            TrackedVehicle.chassis_no == norm_c,
                            TrackedVehicle.id != tenure.tracked_vehicle.id,
                        )
                    )
                    if c_clash:
                        raise HTTPException(status_code=409, detail="Chassis number is already assigned to another vehicle.")
                tenure.tracked_vehicle.chassis_no = norm_c
        if payload.engine_no:
            try:
                norm_e = sanitize_manual_vehicle_identifier(payload.engine_no, field_label="engine number")
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            if norm_e:
                if len(norm_e) >= 5:
                    e_clash = db.scalar(
                        select(TrackedVehicle).where(
                            TrackedVehicle.engine_no == norm_e,
                            TrackedVehicle.id != tenure.tracked_vehicle.id,
                        )
                    )
                    if e_clash:
                        raise HTTPException(status_code=409, detail="Engine number is already assigned to another vehicle.")
                tenure.tracked_vehicle.engine_no = norm_e

    from app.services.subagent_service import serialize_subagent_assignment
    from app.services.workspace_value_verifier import safe_run_verification, verify_tenure_ledger_values

    verification_res = safe_run_verification(db, verify_tenure_ledger_values, tenure=tenure)
    db.commit()
    db.refresh(tenure)
    publish_realtime_update(
        scope="ledger",
        resource_id=tenure.id,
        actor=user,
        summary="Tenure created",
        origin_tab_id=x_client_tab_id if isinstance(x_client_tab_id, str) else None,
    )
    return {
        "id": tenure.id,
        "tenure": {
            "id": tenure.id,
            "vehicle_no": tenure.vehicle_no,
            "customer_name": tenure.customer_name,
        },
        "vehicle_no": tenure.vehicle_no,
        "customer_name": tenure.customer_name,
        "chassis_no": tenure.tracked_vehicle.chassis_no if tenure.tracked_vehicle else None,
        "expiry_month": tenure.expiry_month,
        "coverage_start_date": tenure.coverage_start_date.isoformat(),
        "coverage_end_date": tenure.coverage_end_date.isoformat(),
        "subagent": serialize_subagent_assignment(tenure, tenure.tracked_vehicle, tenure.customer),
        "verification": verification_res,
    }


@router.post("/{tenure_id}/prune-superseded")
def prune_tenure_superseded_quotations(
    tenure_id: str,
    dry_run: bool = Query(default=False),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Maintenance endpoint to prune superseded quotation files for a tenure."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    tenure = db.get(InsuranceTenure, tenure_id)
    if not tenure or tenure.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Tenure not found")
    from app.services.storage_janitor_service import prune_superseded_quotations
    return prune_superseded_quotations(db=db, tenure_id=tenure_id, dry_run=dry_run)



@router.get("/calendar-sessions")
def list_calendar_sessions(
    year: int | None = Query(None, description="Filter by quotation year e.g. 2026"),
    month: int | None = Query(None, ge=1, le=12, description="Filter by quotation month 1-12"),
    vehicle_no: str | None = Query(None, description="Filter by vehicle registration plate"),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Retrieve all uploaded quotation sessions plotted by quotation date for the calendar view."""
    stmt = (
        select(SessionModel)
        .options(
            selectinload(SessionModel.draft),
            selectinload(SessionModel.tenure),
        )
        .outerjoin(SessionModel.tenure)
        .where(
            SessionModel.status != "trash",
            or_(SessionModel.tenure_id.is_(None), InsuranceTenure.deleted_at.is_(None)),
        )
    )

    if vehicle_no and vehicle_no.strip():
        veh = vehicle_no.strip().upper()
        stmt = stmt.where(InsuranceTenure.vehicle_no == veh)

    sessions = list(db.scalars(stmt).all())

    events = []
    for s in sessions:
        draft = s.draft
        f = draft.fields if draft else {}

        def _val(k: str) -> Any:
            item = f.get(k)
            return item.get("value") if isinstance(item, dict) else item

        raw_q_date = _val("quotation_date") or _val("quotation_issue_date") or _val("issue_date")
        q_date_str = None
        if raw_q_date:
            try:
                s_raw = str(raw_q_date).strip()
                if "-" in s_raw:
                    q_date_str = s_raw[:10]
                elif "/" in s_raw:
                    parts = s_raw.split("/")
                    if len(parts) == 3:
                        q_date_str = f"{parts[2]}-{parts[1].zfill(2)}-{parts[0].zfill(2)}"
            except Exception:
                pass

        if not q_date_str and s.created_at:
            q_date_str = s.created_at.strftime("%Y-%m-%d")

        if not q_date_str:
            continue

        if year:
            try:
                ev_year = int(q_date_str.split("-")[0])
                if ev_year != year:
                    continue
            except Exception:
                continue

        if month:
            try:
                ev_month = int(q_date_str.split("-")[1])
                if ev_month != month:
                    continue
            except Exception:
                continue

        tot = _val("total_amount") or _val("total_payable")
        sum_ins = _val("sum_insured") or _val("coverage_amount")
        t_veh = s.tenure.vehicle_no if s.tenure else _val("vehicle_no") or "Unknown"
        t_cust = s.tenure.customer_name if s.tenure else _val("customer_name") or "Unknown"

        events.append({
            "session_id": s.id,
            "tenure_id": s.tenure_id,
            "vehicle_no": t_veh,
            "customer_name": t_cust,
            "quotation_date": q_date_str,
            "detected_company": s.detected_company or "Unknown",
            "total_payable": tot,
            "sum_insured": sum_ins,
            "tenure_version": s.tenure_version,
            "status": s.status,
            "is_tenure_active": s.is_tenure_active,
            "created_at": s.created_at.isoformat() if s.created_at else None,
        })

    events.sort(key=lambda x: (x["quotation_date"], x["vehicle_no"]))
    return {"sessions": events, "total": len(events)}


@router.get("/stage-summary")
def get_tenure_stage_summary(
    year: int | None = Query(None, description="Year to filter e.g. 2026"),
    month: str | None = Query(None, description="Month 1-12 or YYYY-MM"),
    anchor: str = Query("all", description="Anchor lens: all, expiring, or starting"),
    category: str | None = Query(None, description="active, lost, or all"),
    status: str | None = Query(None),
    policy_status: str = Query("all", description="all, issued, or pending"),
    plate_filter: str = Query("all", description="all, plated, or unplated"),
    subagent_filter: str | None = Query(default=None),
    search: str | None = Query(None),
    show_hidden: bool = False,
    show_discarded: bool = False,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Retrieve live counts for the stage KPI summary cards matching active filter."""
    _ = user
    parsed_year, parsed_month = parse_year_month(year, month)
    raw_sf = subagent_filter if isinstance(subagent_filter, str) else None
    spec = LedgerFilterSpec(
        year=parsed_year,
        month=parsed_month,
        anchor=normalize_anchor(anchor),
        category=category,
        status=status,
        policy_status=normalize_policy_status(policy_status),
        plate_filter=normalize_plate_filter(plate_filter),
        subagent_filter=raw_sf,
        search=search,
        show_hidden=show_hidden,
        show_discarded=show_discarded,
    )
    return compute_stage_summary(db, spec)


@router.get("/months")
def list_tenure_months(
    anchor: str = Query("all", description="Anchor lens: all, expiring, or starting"),
    category: str | None = Query(None, description="active, lost, or all"),
    stage: str | None = Query(None),
    status: str | None = Query(None),
    policy_status: str = Query("all", description="all, issued, or pending"),
    plate_filter: str = Query("all", description="all, plated, or unplated"),
    subagent_filter: str | None = Query(default=None),
    search: str | None = Query(None),
    show_hidden: bool = False,
    show_discarded: bool = False,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Retrieve list of available months with start, end, and anchor-matched total statistics."""
    _ = user
    raw_sf = subagent_filter if isinstance(subagent_filter, str) else None
    spec = LedgerFilterSpec(
        anchor=normalize_anchor(anchor),
        category=category,
        stage=stage,
        status=status,
        policy_status=normalize_policy_status(policy_status),
        plate_filter=normalize_plate_filter(plate_filter),
        subagent_filter=raw_sf,
        search=search,
        show_hidden=show_hidden,
        show_discarded=show_discarded,
    )
    return compute_months_summary(db, spec)


@router.get("/vehicles/lookup-by-chassis")
def lookup_vehicle_by_chassis_route(
    chassis_no: str | None = Query(None),
    query: str | None = Query(None),
    tenure_id: str | None = Query(None),
    tracked_vehicle_id: str | None = Query(None),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Look up a physical vehicle, its plate history, and linked tenures anchored by chassis number."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    from app.services.vehicle_plate_amendment_service import lookup_vehicle_by_chassis

    return lookup_vehicle_by_chassis(
        db,
        chassis_no=chassis_no,
        query=query,
        tenure_id=tenure_id,
        tracked_vehicle_id=tracked_vehicle_id,
    )


@router.post("/vehicles/amend-plate")
def amend_vehicle_plate_route(
    payload: AmendVehiclePlateRequest,
    x_client_tab_id: str | None = Header(default=None, alias="X-Client-Tab-Id"),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
    request: Request = None,  # type: ignore[assignment]
) -> dict[str, Any]:
    """Amend a vehicle's car plate number anchored strictly on its chassis number."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    if payload.tenure_id:
        allowed, lock_info = realtime_hub.assert_can_edit("comparison", payload.tenure_id, user.id)
        if not allowed:
            owner_name = (lock_info or {}).get("lock_owner_name") or "another user"
            raise HTTPException(
                status_code=423,
                detail={
                    "code": "COMPARISON_LOCKED",
                    "message": f"Comparison workspace is currently locked for editing by {owner_name}. Request control before saving.",
                    **(lock_info or {}),
                },
            )

    from app.services.vehicle_plate_amendment_service import amend_vehicle_plate_by_chassis

    mode_val = "interchange" if payload.mode == "interchange" else "correction"
    if payload.mode not in ("correction", "interchange"):
        raise HTTPException(status_code=422, detail="Invalid mode. Use 'correction' or 'interchange'.")

    try:
        res = amend_vehicle_plate_by_chassis(
            db,
            new_plate=payload.new_plate,
            chassis_no=payload.chassis_no,
            tracked_vehicle_id=payload.tracked_vehicle_id,
            tenure_id=payload.tenure_id,
            mode=mode_val,
            notes=payload.notes,
            user_id=user.id,
        )
    except ValueError as e:
        msg = str(e)
        status_code = 404 if "not found" in msg.lower() else 422
        raise HTTPException(status_code=status_code, detail=msg)

    record_audit_event(
        db,
        user.id,
        "tenure.amend_plate",
        "insurance_tenure",
        payload.tenure_id,
        {"new_plate": res.get("new_plate"), "old_plate": res.get("old_plate"), "mode": mode_val, "chassis_no": payload.chassis_no},
        request=request,
    )
    db.commit()
    origin_tab = x_client_tab_id if isinstance(x_client_tab_id, str) else None
    targets = [("comparison", tid) for tid in (res.get("updated_tenure_ids") or [])]
    publish_realtime_update(
        scope="ledger",
        resource_id=payload.tenure_id or "all",
        actor=user,
        summary=f"Plate amended to {res['new_plate']}",
        extra_scopes=("comparison", "workspace", "sessions"),
        targets=targets,
        origin_tab_id=origin_tab,
    )
    return res


@router.get("")
def list_tenures(
    month: str | None = None,
    year: int | None = None,
    anchor: str = Query("all", description="Anchor lens: all, expiring, or starting"),
    search: str | None = None,
    status: str | None = None,
    stage: str | None = None,
    category: str | None = None,
    policy_status: str = Query("all", description="all, issued, or pending"),
    plate_filter: str = Query("all", description="all, plated, or unplated"),
    sub_agent: str | None = None,
    subagent_filter: str | None = Query(default=None, description="all, unassigned, individual, corporate, or subagent UUID"),
    pending_staff_id: str | None = Query(default=None, description="Filter to tenures with pending quote tasks assigned to this staff ID (or 'me')"),
    quote_task_status: str | None = Query(default=None, description="Filter by To Quote status: all, pending, uploaded, checked, policy_issued, empty"),
    quote_task_company_id: str | None = Query(default=None, description="Filter by To Quote insurer UUID"),
    quote_task_staff_id: str | None = Query(default=None, description="Filter by To Quote assigned staff UUID (or 'me')"),
    tenure_ids: str | None = Query(default=None, description="Comma-separated tenure UUIDs to isolate"),
    show_hidden: bool = False,
    show_discarded: bool = False,
    sort_by: str | None = Query(
        "last_activity",
        description=(
            "Sort by last_activity, vehicle_no, customer_name, car_model, manufacture_year, created_by, "
            "subagent, subagent_status, coverage_end_date, coverage_start_date, coverage_period, policy_status, "
            "stage_order, stage_mtc_first, stage_follow_up_first, stage_approved_first, stage_policy_first, stage_checked_first, stage_quotations_first, "
            "to_quote_pending_first, to_quote_uploaded_first, to_quote_checked_first, to_quote_policy_first, to_quote_progress, "
            "days_in_stage, stage, analysis_excess, analysis_premium, analysis_ncd, "
            "sum_insured, quote_amount, insurer_name, quote_count, created_at"
        ),
    ),
    sort_dir: str | None = Query("desc", description="Sort direction asc or desc"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=500),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    _ = user
    norm_anchor = normalize_anchor(anchor)
    parsed_year, parsed_month = parse_year_month(year, month)
    target_year = parsed_year
    raw_tids = tenure_ids if isinstance(tenure_ids, str) else None
    parsed_tenure_ids = tuple(t.strip() for t in (raw_tids or "").split(",") if t.strip()) or None
    raw_sf = subagent_filter if isinstance(subagent_filter, str) else None
    raw_pending_staff = pending_staff_id if isinstance(pending_staff_id, str) else None
    target_pending_staff_id = (
        user.id if (raw_pending_staff and raw_pending_staff.strip().lower() == "me")
        else (raw_pending_staff.strip() if (raw_pending_staff and raw_pending_staff.strip().lower() not in ("all", "none")) else None)
    )
    raw_qt_status = quote_task_status if isinstance(quote_task_status, str) else None
    norm_qt_status = (
        raw_qt_status.strip().lower()
        if (raw_qt_status and raw_qt_status.strip().lower() in ("pending", "uploaded", "checked", "policy_issued", "empty"))
        else None
    )
    raw_qt_company = quote_task_company_id if isinstance(quote_task_company_id, str) else None
    norm_qt_company_id = (
        raw_qt_company.strip()
        if (raw_qt_company and raw_qt_company.strip().lower() not in ("", "all", "none"))
        else None
    )
    raw_qt_staff = quote_task_staff_id if isinstance(quote_task_staff_id, str) else None
    target_qt_staff_id = (
        user.id if (raw_qt_staff and raw_qt_staff.strip().lower() == "me")
        else (raw_qt_staff.strip() if (raw_qt_staff and raw_qt_staff.strip().lower() not in ("", "all", "none")) else None)
    )
    norm_plate_filter = normalize_plate_filter(plate_filter)

    spec = LedgerFilterSpec(
        year=parsed_year,
        month=parsed_month,
        anchor=norm_anchor,
        category=category,
        stage=stage,
        status=status,
        policy_status=normalize_policy_status(policy_status),
        plate_filter=norm_plate_filter,
        sub_agent=sub_agent,
        subagent_filter=raw_sf,
        search=search,
        tenure_ids=parsed_tenure_ids,
        show_hidden=show_hidden,
        show_discarded=show_discarded,
    )
    query = apply_ledger_filters(select(InsuranceTenure), spec, include_period=True)

    # Dynamic sorting
    actual_sort_by = (
        sort_by if isinstance(sort_by, str)
        else getattr(sort_by, "default", "last_activity")
    ) or "last_activity"
    actual_sort_dir = (
        sort_dir if isinstance(sort_dir, str)
        else getattr(sort_dir, "default", "desc")
    ) or "desc"

    from app.services.ledger_query_service import is_issued_policy_expr

    is_desc = str(actual_sort_dir).lower() == "desc"
    s_by = str(actual_sort_by).lower()
    is_analysis_sort = s_by in ("analysis_excess", "analysis_premium", "analysis_ncd")
    is_quote_task_sort = s_by in (
        "to_quote_pending_first",
        "to_quote_uploaded_first",
        "to_quote_checked_first",
        "to_quote_policy_first",
        "to_quote_progress",
    )

    eff_rank_expr = case(
        (
            and_(
                TenureComparisonEntry.manual_rank.is_not(None),
                TenureComparisonEntry.manual_rank > 0,
            ),
            TenureComparisonEntry.manual_rank,
        ),
        (
            and_(
                TenureComparisonEntry.rank.is_not(None),
                TenureComparisonEntry.rank > 0,
            ),
            TenureComparisonEntry.rank,
        ),
        else_=999,
    )

    if s_by == "vehicle_no":
        norm_plate = func.lower(func.trim(InsuranceTenure.vehicle_no))
        plate_blank_last = case(
            (
                or_(
                    InsuranceTenure.vehicle_no.is_(None),
                    func.trim(InsuranceTenure.vehicle_no) == "",
                    norm_plate == "n/a",
                ),
                1,
            ),
            else_=0,
        ).asc()
        query = query.order_by(
            plate_blank_last,
            norm_plate.desc() if is_desc else norm_plate.asc(),
            InsuranceTenure.coverage_end_date.asc(),
        )
    elif s_by == "customer_name":
        blank_last = case(
            (or_(InsuranceTenure.customer_name.is_(None), func.trim(InsuranceTenure.customer_name) == ""), 1),
            else_=0,
        ).asc()
        norm_cust = func.lower(func.trim(InsuranceTenure.customer_name))
        query = query.order_by(
            blank_last,
            norm_cust.desc() if is_desc else norm_cust.asc(),
            InsuranceTenure.vehicle_no.asc(),
        )
    elif s_by == "car_model":
        brand_subq = (
            select(func.lower(func.trim(TrackedVehicle.car_brand)))
            .where(TrackedVehicle.id == InsuranceTenure.tracked_vehicle_id)
            .scalar_subquery()
        )
        model_subq = (
            select(func.lower(func.trim(TrackedVehicle.car_model)))
            .where(TrackedVehicle.id == InsuranceTenure.tracked_vehicle_id)
            .scalar_subquery()
        )
        combined_empty = and_(
            or_(brand_subq.is_(None), brand_subq == ""),
            or_(model_subq.is_(None), model_subq == ""),
        )
        blank_last = case((combined_empty, 1), else_=0).asc()
        query = query.order_by(
            blank_last,
            func.coalesce(brand_subq, "").desc() if is_desc else func.coalesce(brand_subq, "").asc(),
            func.coalesce(model_subq, "").desc() if is_desc else func.coalesce(model_subq, "").asc(),
            InsuranceTenure.vehicle_no.asc(),
        )
    elif s_by == "manufacture_year":
        yom_subq = (
            select(TrackedVehicle.manufacture_year)
            .where(TrackedVehicle.id == InsuranceTenure.tracked_vehicle_id)
            .scalar_subquery()
        )
        query = query.order_by(
            yom_subq.desc().nullslast() if is_desc else yom_subq.asc().nullslast(),
            InsuranceTenure.vehicle_no.asc(),
        )
    elif s_by == "created_by":
        creator_subq = (
            select(
                func.lower(
                    func.trim(
                        func.coalesce(
                            func.nullif(func.trim(User.name), ""),
                            User.email,
                        )
                    )
                )
            )
            .where(User.id == InsuranceTenure.created_by_id)
            .scalar_subquery()
        )
        blank_last = case((or_(creator_subq.is_(None), creator_subq == ""), 1), else_=0).asc()
        query = query.order_by(
            blank_last,
            creator_subq.desc() if is_desc else creator_subq.asc(),
            InsuranceTenure.customer_name.asc(),
        )
    elif s_by == "stage":
        sort_col = InsuranceTenure.stage
        query = query.order_by(sort_col.desc().nullslast() if is_desc else sort_col.asc().nullsfirst(), InsuranceTenure.vehicle_no.asc())
    elif s_by == "stage_order":
        stage_rank = case(
            (InsuranceTenure.stage == "Quotations", 1),
            (InsuranceTenure.stage == "Checked", 2),
            (InsuranceTenure.stage == "Material to Client", 3),
            (InsuranceTenure.stage == "Follow Up", 4),
            (InsuranceTenure.stage == "Client Approved", 5),
            (InsuranceTenure.stage == "Close - Win", 6),
            (InsuranceTenure.stage == "Issue Policy", 7),
            (InsuranceTenure.stage == "Close - Lose", 8),
            (InsuranceTenure.stage == "Others", 9),
            else_=99,
        )
        query = query.order_by(
            stage_rank.desc() if is_desc else stage_rank.asc(),
            InsuranceTenure.stage_updated_at.asc().nullslast(),
            InsuranceTenure.vehicle_no.asc(),
        )
    elif s_by == "stage_mtc_first":
        stage_rank = case(
            (InsuranceTenure.stage == "Material to Client", 0),
            (InsuranceTenure.stage == "Follow Up", 1),
            (InsuranceTenure.stage == "Client Approved", 2),
            (InsuranceTenure.stage == "Checked", 3),
            (InsuranceTenure.stage == "Quotations", 4),
            (InsuranceTenure.stage == "Issue Policy", 5),
            (InsuranceTenure.stage == "Close - Win", 6),
            (InsuranceTenure.stage == "Close - Lose", 7),
            (InsuranceTenure.stage == "Others", 8),
            else_=9,
        )
        query = query.order_by(
            stage_rank.desc() if is_desc else stage_rank.asc(),
            InsuranceTenure.stage_updated_at.asc().nullslast(),
            InsuranceTenure.vehicle_no.asc(),
        )
    elif s_by == "stage_follow_up_first":
        stage_rank = case(
            (InsuranceTenure.stage == "Follow Up", 0),
            (InsuranceTenure.stage == "Client Approved", 1),
            (InsuranceTenure.stage == "Material to Client", 2),
            (InsuranceTenure.stage == "Checked", 3),
            (InsuranceTenure.stage == "Quotations", 4),
            (InsuranceTenure.stage == "Issue Policy", 5),
            (InsuranceTenure.stage == "Close - Win", 6),
            (InsuranceTenure.stage == "Close - Lose", 7),
            (InsuranceTenure.stage == "Others", 8),
            else_=9,
        )
        query = query.order_by(
            stage_rank.desc() if is_desc else stage_rank.asc(),
            InsuranceTenure.stage_updated_at.asc().nullslast(),
            InsuranceTenure.vehicle_no.asc(),
        )
    elif s_by == "stage_approved_first":
        stage_rank = case(
            (InsuranceTenure.stage == "Client Approved", 0),
            (InsuranceTenure.stage == "Follow Up", 1),
            (InsuranceTenure.stage == "Material to Client", 2),
            (InsuranceTenure.stage == "Issue Policy", 3),
            (InsuranceTenure.stage == "Checked", 4),
            (InsuranceTenure.stage == "Quotations", 5),
            (InsuranceTenure.stage == "Close - Win", 6),
            (InsuranceTenure.stage == "Close - Lose", 7),
            (InsuranceTenure.stage == "Others", 8),
            else_=9,
        )
        query = query.order_by(
            stage_rank.desc() if is_desc else stage_rank.asc(),
            InsuranceTenure.stage_updated_at.asc().nullslast(),
            InsuranceTenure.vehicle_no.asc(),
        )
    elif s_by == "stage_policy_first":
        stage_rank = case(
            (or_(InsuranceTenure.stage == "Close - Win", InsuranceTenure.status == "hit", is_issued_policy_expr()), 0),
            (InsuranceTenure.stage == "Issue Policy", 1),
            (InsuranceTenure.stage == "Client Approved", 2),
            (InsuranceTenure.stage == "Follow Up", 3),
            (InsuranceTenure.stage == "Material to Client", 4),
            (InsuranceTenure.stage == "Checked", 5),
            (InsuranceTenure.stage == "Quotations", 6),
            (InsuranceTenure.stage == "Close - Lose", 7),
            (InsuranceTenure.stage == "Others", 8),
            else_=9,
        )
        query = query.order_by(
            stage_rank.desc() if is_desc else stage_rank.asc(),
            InsuranceTenure.stage_updated_at.asc().nullslast(),
            InsuranceTenure.vehicle_no.asc(),
        )
    elif s_by == "stage_checked_first":
        stage_rank = case(
            (InsuranceTenure.stage == "Checked", 0),
            (InsuranceTenure.stage == "Quotations", 1),
            (InsuranceTenure.stage == "Material to Client", 2),
            (InsuranceTenure.stage == "Follow Up", 3),
            (InsuranceTenure.stage == "Client Approved", 4),
            (InsuranceTenure.stage == "Issue Policy", 5),
            (InsuranceTenure.stage == "Close - Win", 6),
            (InsuranceTenure.stage == "Close - Lose", 7),
            (InsuranceTenure.stage == "Others", 8),
            else_=9,
        )
        query = query.order_by(
            stage_rank.desc() if is_desc else stage_rank.asc(),
            InsuranceTenure.stage_updated_at.asc().nullslast(),
            InsuranceTenure.vehicle_no.asc(),
        )
    elif s_by == "stage_quotations_first":
        stage_rank = case(
            (or_(InsuranceTenure.stage == "Quotations", InsuranceTenure.stage.is_(None)), 0),
            (InsuranceTenure.stage == "Checked", 1),
            (InsuranceTenure.stage == "Material to Client", 2),
            (InsuranceTenure.stage == "Follow Up", 3),
            (InsuranceTenure.stage == "Client Approved", 4),
            (InsuranceTenure.stage == "Issue Policy", 5),
            (InsuranceTenure.stage == "Close - Win", 6),
            (InsuranceTenure.stage == "Close - Lose", 7),
            (InsuranceTenure.stage == "Others", 8),
            else_=9,
        )
        query = query.order_by(
            stage_rank.desc() if is_desc else stage_rank.asc(),
            InsuranceTenure.stage_updated_at.asc().nullslast(),
            InsuranceTenure.vehicle_no.asc(),
        )
    elif s_by == "days_in_stage":
        # More days in stage = older stage_updated_at
        query = query.order_by(
            InsuranceTenure.stage_updated_at.asc().nullslast()
            if is_desc
            else InsuranceTenure.stage_updated_at.desc().nullslast(),
            InsuranceTenure.vehicle_no.asc(),
        )
    elif s_by in ("coverage_end_date", "coverage_start_date", "coverage_period"):
        sort_col = (
            InsuranceTenure.coverage_end_date
            if s_by == "coverage_end_date"
            else InsuranceTenure.coverage_start_date
        )
        query = query.order_by(
            sort_col.desc().nullslast() if is_desc else sort_col.asc().nullslast(),
            InsuranceTenure.vehicle_no.asc(),
        )
    elif s_by == "policy_status":
        issued_rank = case(
            (is_issued_policy_expr(), 1 if is_desc else 0),
            else_=(0 if is_desc else 1),
        ).asc()
        query = query.order_by(
            issued_rank,
            InsuranceTenure.coverage_end_date.asc().nullslast(),
            InsuranceTenure.vehicle_no.asc(),
        )
    elif s_by == "created_at":
        sort_col = InsuranceTenure.created_at
        query = query.order_by(sort_col.desc().nullslast() if is_desc else sort_col.asc().nullsfirst(), InsuranceTenure.vehicle_no.asc())
    elif s_by in ("subagent", "pic"):
        sub_name_expr = func.lower(
            func.trim(
                func.coalesce(
                    select(Subagent.name).where(Subagent.id == InsuranceTenure.subagent_id).scalar_subquery(),
                    InsuranceTenure.sub_agent_name,
                    "",
                )
            )
        )
        mode_rank = case(
            (or_(InsuranceTenure.subagent_id.is_not(None), func.nullif(func.trim(InsuranceTenure.sub_agent_name), "").is_not(None)), 0),
            (InsuranceTenure.subagent_mode == "corporate", 1),
            (InsuranceTenure.subagent_mode == "individual", 2),
            else_=3,
        ).asc()
        query = query.order_by(
            mode_rank,
            sub_name_expr.desc() if is_desc else sub_name_expr.asc(),
            InsuranceTenure.customer_name.asc(),
            InsuranceTenure.vehicle_no.asc(),
        )
    elif s_by == "subagent_status":
        has_assigned = or_(
            InsuranceTenure.subagent_id.is_not(None),
            func.nullif(func.trim(InsuranceTenure.sub_agent_name), "").is_not(None),
        )
        status_rank = case(
            (has_assigned, 3 if is_desc else 0),
            (InsuranceTenure.subagent_mode == "corporate", 2 if is_desc else 1),
            (InsuranceTenure.subagent_mode == "individual", 1 if is_desc else 2),
            else_=(0 if is_desc else 3),
        ).asc()
        query = query.order_by(
            status_rank,
            InsuranceTenure.customer_name.asc(),
            InsuranceTenure.vehicle_no.asc(),
        )
    elif s_by == "quote_amount":
        rank1_amt_subq = (
            select(TenureComparisonEntry.total_payable)
            .where(
                TenureComparisonEntry.tenure_id == InsuranceTenure.id,
                TenureComparisonEntry.is_hidden.is_(False),
            )
            .order_by(
                eff_rank_expr.asc(),
                TenureComparisonEntry.is_recommended.desc(),
                TenureComparisonEntry.total_payable.asc(),
            )
            .limit(1)
            .scalar_subquery()
        )
        eff_amt = func.coalesce(rank1_amt_subq, InsuranceTenure.won_premium)
        query = query.order_by(
            eff_amt.desc().nullslast() if is_desc else eff_amt.asc().nullslast(),
            InsuranceTenure.vehicle_no.asc(),
        )
    elif s_by == "sum_insured":
        rank1_si_subq = (
            select(TenureComparisonEntry.sum_insured)
            .where(
                TenureComparisonEntry.tenure_id == InsuranceTenure.id,
                TenureComparisonEntry.is_hidden.is_(False),
                TenureComparisonEntry.sum_insured > 0,
            )
            .order_by(
                eff_rank_expr.asc(),
                TenureComparisonEntry.is_recommended.desc(),
                TenureComparisonEntry.sum_insured.desc(),
            )
            .limit(1)
            .scalar_subquery()
        )
        query = query.order_by(
            rank1_si_subq.desc().nullslast() if is_desc else rank1_si_subq.asc().nullslast(),
            InsuranceTenure.vehicle_no.asc(),
        )
    elif s_by == "insurer_name":
        win_comp_subq = (
            select(InsuranceCompany.name)
            .where(InsuranceCompany.id == InsuranceTenure.winning_company_id)
            .scalar_subquery()
        )
        rank1_comp_subq = (
            select(TenureComparisonEntry.company_name)
            .where(
                TenureComparisonEntry.tenure_id == InsuranceTenure.id,
                TenureComparisonEntry.is_hidden.is_(False),
            )
            .order_by(
                eff_rank_expr.asc(),
                TenureComparisonEntry.is_recommended.desc(),
                TenureComparisonEntry.total_payable.asc(),
            )
            .limit(1)
            .scalar_subquery()
        )
        sess_comp_subq = (
            select(SessionModel.detected_company)
            .where(
                SessionModel.tenure_id == InsuranceTenure.id,
                SessionModel.status != "trash",
                SessionModel.document_type != "covernote",
            )
            .order_by(SessionModel.created_at.desc())
            .limit(1)
            .scalar_subquery()
        )
        eff_insurer = func.lower(func.trim(func.coalesce(win_comp_subq, rank1_comp_subq, sess_comp_subq, "")))
        blank_last = case((eff_insurer == "", 1), else_=0).asc()
        query = query.order_by(
            blank_last,
            eff_insurer.desc() if is_desc else eff_insurer.asc(),
            InsuranceTenure.vehicle_no.asc(),
        )
    elif s_by == "quote_count":
        quote_cnt_subq = (
            select(func.count(SessionModel.id))
            .where(
                SessionModel.tenure_id == InsuranceTenure.id,
                SessionModel.status != "trash",
                SessionModel.document_type != "covernote",
            )
            .scalar_subquery()
        )
        query = query.order_by(
            quote_cnt_subq.desc() if is_desc else quote_cnt_subq.asc(),
            InsuranceTenure.last_activity_at.desc().nullslast(),
        )
    else:
        if is_desc:
            query = query.order_by(InsuranceTenure.last_activity_at.desc().nullslast(), InsuranceTenure.coverage_end_date.asc())
        else:
            query = query.order_by(InsuranceTenure.last_activity_at.asc().nullsfirst(), InsuranceTenure.coverage_end_date.asc())

    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0

    tab_base_spec = LedgerFilterSpec(
        year=parsed_year,
        month=parsed_month,
        anchor=norm_anchor,
        category="active",
        stage=stage,
        status=status,
        policy_status="all",
        plate_filter=norm_plate_filter,
        sub_agent=sub_agent,
        subagent_filter=raw_sf,
        search=search,
        tenure_ids=parsed_tenure_ids,
        show_hidden=show_hidden,
        show_discarded=show_discarded,
    )
    tab_base_query = apply_ledger_filters(select(InsuranceTenure.id), tab_base_spec, include_period=True)
    active_total = db.scalar(select(func.count()).select_from(tab_base_query.subquery())) or 0
    issued_count = db.scalar(
        select(func.count()).select_from(tab_base_query.where(is_issued_policy_expr()).subquery())
    ) or 0
    pending_count = max(0, active_total - issued_count)

    p = page if isinstance(page, int) else 1
    ps = page_size if isinstance(page_size, int) else 50
    offset = (p - 1) * ps
    load_options = (
        selectinload(InsuranceTenure.pic),
        selectinload(InsuranceTenure.subagent),
        selectinload(InsuranceTenure.winning_company),
        selectinload(InsuranceTenure.customer).selectinload(CustomerAccount.subagent),
        selectinload(InsuranceTenure.tracked_vehicle).selectinload(TrackedVehicle.subagent),
        selectinload(InsuranceTenure.tracked_vehicle).selectinload(TrackedVehicle.plate_history),
        selectinload(InsuranceTenure.created_by),
        selectinload(InsuranceTenure.checked_by),
        selectinload(InsuranceTenure.last_edited_by),
    )

    from app.services.quote_task_service import resolve_quote_tasks_for_tenures_batch

    def _hydrate_tenures_ordered(target_ids: list[str]) -> list[InsuranceTenure]:
        if not target_ids:
            return []
        rows_by_id = {
            row.id: row
            for row in db.scalars(
                select(InsuranceTenure)
                .options(*load_options)
                .where(InsuranceTenure.id.in_(target_ids))
            ).all()
        }
        return [rows_by_id[tid] for tid in target_ids if tid in rows_by_id]

    def _matches_quote_task_filters(qt_payload: dict[str, Any] | None) -> bool:
        tasks = [tk for tk in ((qt_payload or {}).get("tasks") or []) if tk.get("status") != "skipped"]
        if target_pending_staff_id:
            if not any(
                tk.get("status") == "pending" and tk.get("assigned_user_id") == target_pending_staff_id
                for tk in tasks
            ):
                return False
        if norm_qt_status == "empty":
            if norm_qt_company_id:
                return not any(tk.get("company_id") == norm_qt_company_id for tk in tasks)
            return len(tasks) == 0
        if norm_qt_status or norm_qt_company_id or target_qt_staff_id:
            if not any(
                (not norm_qt_status or tk.get("status") == norm_qt_status)
                and (not norm_qt_company_id or tk.get("company_id") == norm_qt_company_id)
                and (not target_qt_staff_id or tk.get("assigned_user_id") == target_qt_staff_id)
                for tk in tasks
            ):
                return False
        return True

    def _quote_task_sort_key(qt_payload: dict[str, Any] | None) -> tuple[Any, ...]:
        qt = qt_payload or {}
        tasks = [tk for tk in (qt.get("tasks") or []) if tk.get("status") != "skipped"]
        scoped_tasks = (
            [tk for tk in tasks if tk.get("company_id") == norm_qt_company_id]
            if norm_qt_company_id
            else tasks
        )
        pending_c = sum(1 for tk in scoped_tasks if tk.get("status") == "pending")
        uploaded_c = sum(1 for tk in scoped_tasks if tk.get("status") == "uploaded")
        checked_c = sum(1 for tk in scoped_tasks if tk.get("status") == "checked")
        policy_c = sum(1 for tk in scoped_tasks if tk.get("status") == "policy_issued")
        has_any = len(scoped_tasks) > 0

        if s_by == "to_quote_progress":
            if is_desc:
                if policy_c > 0:
                    tier, tie = 0, -policy_c
                elif checked_c > 0:
                    tier, tie = 1, -checked_c
                elif uploaded_c > 0:
                    tier, tie = 2, -uploaded_c
                elif pending_c > 0:
                    tier, tie = 3, -pending_c
                elif has_any:
                    tier, tie = 4, 0
                else:
                    tier, tie = 5, 0
            else:
                if pending_c > 0:
                    tier, tie = 0, -pending_c
                elif uploaded_c > 0:
                    tier, tie = 1, -uploaded_c
                elif checked_c > 0:
                    tier, tie = 2, -checked_c
                elif policy_c > 0:
                    tier, tie = 3, -policy_c
                elif has_any:
                    tier, tie = 4, 0
                else:
                    tier, tie = 5, 0
            return (tier, tie)

        if s_by == "to_quote_pending_first":
            if is_desc:
                # Pending on Bottom: non-pending insurer tasks first, empty middle, pending last
                if pending_c > 0:
                    return (2, pending_c)
                if has_any:
                    done_rank = 0 if policy_c > 0 else (1 if checked_c > 0 else 2)
                    return (0, done_rank)
                return (1, 0)
            # Pending on Top: pending first, non-pending insurer tasks second, empty last
            if pending_c > 0:
                return (0, -pending_c)
            if has_any:
                done_rank = 0 if uploaded_c > 0 else (1 if checked_c > 0 else 2)
                return (1, done_rank)
            return (2, 0)

        cnt_map = {
            "to_quote_uploaded_first": uploaded_c,
            "to_quote_checked_first": checked_c,
            "to_quote_policy_first": policy_c,
        }
        cnt = cnt_map.get(s_by, 0)
        if is_desc:
            return (0 if cnt == 0 else 1, cnt)
        return (0 if cnt > 0 else 1, -cnt)

    needs_quote_task_eval = bool(
        target_pending_staff_id
        or norm_qt_status
        or norm_qt_company_id
        or target_qt_staff_id
        or is_quote_task_sort
    )

    pre_quote_tasks_map: dict[str, dict[str, Any]] | None = None
    if needs_quote_task_eval:
        pending_cand_query = query.options(
            load_only(
                InsuranceTenure.id,
                InsuranceTenure.previous_tenure_id,
                InsuranceTenure.tenure_chain_id,
                InsuranceTenure.tracked_vehicle_id,
                InsuranceTenure.customer_id,
                InsuranceTenure.customer_name,
                InsuranceTenure.vehicle_no,
                InsuranceTenure.covernote_session_id,
                InsuranceTenure.policy_number,
                InsuranceTenure.coverage_start_date,
                InsuranceTenure.coverage_end_date,
                InsuranceTenure.created_at,
                InsuranceTenure.stage,
                InsuranceTenure.status,
                InsuranceTenure.business_type,
                InsuranceTenure.checked_at,
                InsuranceTenure.checked_by_id,
                InsuranceTenure.checked_session_id,
                InsuranceTenure.winning_company_id,
                InsuranceTenure.ncd_percentage,
                InsuranceTenure.ncd_source,
            ),
            selectinload(InsuranceTenure.tracked_vehicle).load_only(
                TrackedVehicle.id,
                TrackedVehicle.vehicle_type,
                TrackedVehicle.car_model,
            ),
        )
        all_candidates = list(db.scalars(pending_cand_query).all())
        cand_ids = [t.id for t in all_candidates]
        cand_sessions_by_tenure: dict[str, list[SessionModel]] = defaultdict(list)
        if cand_ids:
            cand_sess_rows = list(
                db.scalars(
                    select(SessionModel)
                    .options(
                        load_only(
                            SessionModel.id,
                            SessionModel.tenure_id,
                            SessionModel.status,
                            SessionModel.document_type,
                            SessionModel.is_tenure_active,
                            SessionModel.detected_company,
                            SessionModel.created_at,
                            SessionModel.owner_id,
                            SessionModel.uploaded_file_id,
                            SessionModel.checked_at,
                            SessionModel.checked_by_id,
                        ),
                        selectinload(SessionModel.draft).load_only(
                            QuotationDraft.id,
                            QuotationDraft.uploaded_file_id,
                            QuotationDraft.fields,
                        ),
                        selectinload(SessionModel.owner),
                        selectinload(SessionModel.checked_by),
                    )
                    .where(
                        SessionModel.tenure_id.in_(cand_ids),
                        SessionModel.status != "trash",
                    )
                ).all()
            )
            for s in cand_sess_rows:
                if s.tenure_id:
                    cand_sessions_by_tenure[s.tenure_id].append(s)
        cand_qtasks = resolve_quote_tasks_for_tenures_batch(db, all_candidates, cand_sessions_by_tenure)
        all_matching = [
            t for t in all_candidates
            if _matches_quote_task_filters(cand_qtasks.get(t.id))
        ]
        total = len(all_matching)
        pre_quote_tasks_map = {t.id: cand_qtasks[t.id] for t in all_matching if t.id in cand_qtasks}
        if is_analysis_sort:
            all_analysis_map = compute_policy_analysis_batch(db, all_matching)
            metric_key = s_by.replace("analysis_", "")
            all_matching.sort(
                key=lambda row: (
                    policy_analysis_sort_key(
                        all_analysis_map.get(row.id),
                        metric_key,  # type: ignore[arg-type]
                        desc=is_desc,
                    ),
                    (row.customer_name or "").lower(),
                    (row.vehicle_no or "").lower(),
                    row.id,
                )
            )
            page_slice = all_matching[offset : offset + ps]
            tenures = _hydrate_tenures_ordered([t.id for t in page_slice])
            analysis_map = {t.id: all_analysis_map.get(t.id) for t in tenures}
        elif is_quote_task_sort:
            all_matching.sort(
                key=lambda row: (
                    _quote_task_sort_key(cand_qtasks.get(row.id)),
                    (row.customer_name or "").lower(),
                    (row.vehicle_no or "").lower(),
                    row.id,
                )
            )
            page_slice = all_matching[offset : offset + ps]
            tenures = _hydrate_tenures_ordered([t.id for t in page_slice])
            analysis_map = compute_policy_analysis_batch(db, tenures)
        else:
            page_slice = all_matching[offset : offset + ps]
            tenures = _hydrate_tenures_ordered([t.id for t in page_slice])
            analysis_map = compute_policy_analysis_batch(db, tenures)
    elif is_analysis_sort:
        analysis_cand_query = query.options(
            load_only(
                InsuranceTenure.id,
                InsuranceTenure.previous_tenure_id,
                InsuranceTenure.tenure_chain_id,
                InsuranceTenure.tracked_vehicle_id,
                InsuranceTenure.covernote_session_id,
                InsuranceTenure.coverage_start_date,
                InsuranceTenure.coverage_end_date,
                InsuranceTenure.created_at,
                InsuranceTenure.ncd_percentage,
                InsuranceTenure.ncd_source,
                InsuranceTenure.customer_name,
                InsuranceTenure.vehicle_no,
            )
        )
        all_matching = list(db.scalars(analysis_cand_query).all())
        all_analysis_map = compute_policy_analysis_batch(db, all_matching)
        metric_key = s_by.replace("analysis_", "")
        all_matching.sort(
            key=lambda row: (
                policy_analysis_sort_key(
                    all_analysis_map.get(row.id),
                    metric_key,  # type: ignore[arg-type]
                    desc=is_desc,
                ),
                (row.customer_name or "").lower(),
                (row.vehicle_no or "").lower(),
                row.id,
            )
        )
        page_slice = all_matching[offset : offset + ps]
        tenures = _hydrate_tenures_ordered([t.id for t in page_slice])
        analysis_map = {t.id: all_analysis_map.get(t.id) for t in tenures}
    else:
        paged_query = query.options(*load_options).offset(offset).limit(ps)
        tenures = list(db.scalars(paged_query).all())
        analysis_map = compute_policy_analysis_batch(db, tenures)

    from app.services.subagent_service import serialize_subagent_assignment

    cust_ids_page = list({t.customer_id for t in tenures if t.customer_id})
    company_veh_counts: dict[str, int] = {}
    if cust_ids_page:
        company_veh_counts = {
            cid: int(cnt or 0)
            for cid, cnt in db.execute(
                select(TrackedVehicle.customer_id, func.count(TrackedVehicle.id))
                .where(TrackedVehicle.customer_id.in_(cust_ids_page))
                .group_by(TrackedVehicle.customer_id)
            ).all()
            if cid
        }

    tenure_ids = [t.id for t in tenures]
    cn_session_ids = [t.covernote_session_id for t in tenures if t.covernote_session_id]
    prev_ids = list({t.previous_tenure_id for t in tenures if t.previous_tenure_id})
    all_comp_tenure_ids = list({*tenure_ids, *prev_ids})
    comp_by_session, comp_by_company, comp_by_name, comp_by_tenure = load_authoritative_comparison_entries(
        db, all_comp_tenure_ids
    )
    prev_tenures_by_id: dict[str, InsuranceTenure] = {}
    if prev_ids:
        prev_tenures = list(
            db.scalars(
                select(InsuranceTenure)
                .options(selectinload(InsuranceTenure.winning_company))
                .where(InsuranceTenure.id.in_(prev_ids))
            ).all()
        )
        prev_tenures_by_id = {pt.id: pt for pt in prev_tenures}
    prev_cn_session_ids = [pt.covernote_session_id for pt in prev_tenures_by_id.values() if pt.covernote_session_id]
    all_cn_ids = list({*cn_session_ids, *prev_cn_session_ids})

    sessions_by_tenure: dict[str, list[SessionModel]] = defaultdict(list)
    prev_cn_by_parent_id: dict[str, SessionModel] = {}
    if tenure_ids or prev_ids:
        conds = []
        if tenure_ids:
            conds.append(SessionModel.tenure_id.in_(tenure_ids))
        if prev_ids:
            conds.append(
                and_(
                    SessionModel.tenure_id.in_(prev_ids),
                    SessionModel.document_type == "covernote",
                )
            )
        if all_cn_ids:
            conds.append(SessionModel.id.in_(all_cn_ids))
        where_cond = or_(*conds) if len(conds) > 1 else conds[0]
        all_sessions = list(
            db.scalars(
                select(SessionModel)
                .options(
                    selectinload(SessionModel.draft).load_only(
                        QuotationDraft.id,
                        QuotationDraft.company_id,
                        QuotationDraft.uploaded_file_id,
                        QuotationDraft.fields,
                        QuotationDraft.scalar_decisions,
                    ),
                    selectinload(SessionModel.uploaded_file),
                    selectinload(SessionModel.owner),
                    selectinload(SessionModel.last_edited_by),
                    selectinload(SessionModel.checked_by),
                )
                .where(
                    where_cond,
                    SessionModel.status != "trash",
                )
            ).all()
        )
        sessions_by_id = {s.id: s for s in all_sessions}
        for s in all_sessions:
            if s.tenure_id and s.tenure_id in set(tenure_ids):
                if s.is_tenure_active or getattr(s, "document_type", "quotation") == "covernote" or any(t.covernote_session_id == s.id for t in tenures):
                    sessions_by_tenure[s.tenure_id].append(s)
            for t in tenures:
                if t.covernote_session_id == s.id and s not in sessions_by_tenure[t.id]:
                    sessions_by_tenure[t.id].append(s)
        for pt_id, pt in prev_tenures_by_id.items():
            if pt.covernote_session_id and pt.covernote_session_id in sessions_by_id:
                prev_cn_by_parent_id[pt_id] = sessions_by_id[pt.covernote_session_id]
            else:
                for s in all_sessions:
                    if s.tenure_id == pt_id and getattr(s, "document_type", "quotation") == "covernote":
                        prev_cn_by_parent_id[pt_id] = s
                        break

    from app.services.activity_change_log_service import (
        count_tenure_change_logs_batch,
        latest_session_change_map_batch,
    )
    from app.services.company_names import display_staff_name, get_insurer_compact_name

    page_session_ids = list({
        s.id
        for t_id in tenure_ids
        for s in sessions_by_tenure.get(t_id, [])
        if getattr(s, "id", None)
    })
    change_log_counts = count_tenure_change_logs_batch(db, tenure_ids)
    latest_sess_changes = latest_session_change_map_batch(db, page_session_ids)
    quote_tasks_map = (
        {tid: pre_quote_tasks_map[tid] for tid in tenure_ids if tid in pre_quote_tasks_map}
        if pre_quote_tasks_map is not None
        else resolve_quote_tasks_for_tenures_batch(db, tenures, sessions_by_tenure)
    )

    def _build_covernote_info(target_t: InsuranceTenure, target_cn_sess: SessionModel | None) -> dict[str, Any] | None:
        has_pol = bool(target_t.policy_number and target_t.policy_number.strip())
        win_ce = (
            comp_by_company.get((target_t.id, target_t.winning_company_id))
            if target_t.winning_company_id
            else None
        )
        if win_ce is None:
            t_entries = comp_by_tenure.get(target_t.id, [])
            win_ce = next((ce for ce in t_entries if ce.is_recommended), None)
        if target_cn_sess:
            f_cn = target_cn_sess.draft.fields if target_cn_sess.draft and isinstance(target_cn_sess.draft.fields, dict) else {}
            cn_sd = getattr(target_cn_sess.draft, "scalar_decisions", None) if target_cn_sess.draft else None

            def _cn_val(k: str) -> Any:
                item = f_cn.get(k)
                return item.get("value") if isinstance(item, dict) else item

            s_date = target_cn_sess.coverage_start_date or target_t.coverage_start_date
            e_date = target_cn_sess.coverage_end_date or target_t.coverage_end_date
            s_fmt = s_date.strftime("%d/%m/%Y") if s_date else ""
            e_fmt = e_date.strftime("%d/%m/%Y") if e_date else ""
            cov_period_str = f"{s_fmt} - {e_fmt}" if s_fmt and e_fmt else (s_fmt or "—")

            ws_val = _cn_val("windscreen_sum_insured") or _cn_val("windscreen")
            tow_val = _cn_val("towing_km") or _cn_val("towing") or _cn_val("towing_limit") or "Unlimited"
            cov_type = str(_cn_val("coverage_type") or target_t.coverage_type or "Comprehensive").title()
            cn_comp_name = target_cn_sess.detected_company or (target_t.winning_company.name if target_t.winning_company else "Underwriter")
            cn_edit = latest_sess_changes.get(target_cn_sess.id) or {}
            cn_edit_name = cn_edit.get("actor_name") or display_staff_name(getattr(target_cn_sess, "last_edited_by", None))
            cn_edit_at = cn_edit.get("edited_at") or (
                target_cn_sess.last_edited_at.isoformat() if getattr(target_cn_sess, "last_edited_at", None) else None
            )
            cn_si, cn_si_display, cn_val_type, cn_is_tpo = resolve_insurer_sum_insured(
                win_ce,
                f_cn,
                cn_sd,
                target_t.coverage_type,
                prefer_draft=True,
            )

            return {
                "session_id": target_cn_sess.id,
                "company": cn_comp_name,
                "short_name": get_insurer_compact_name(cn_comp_name),
                "policy_number": target_cn_sess.policy_number or target_t.policy_number,
                "total_payable": _cn_val("total_amount") or _cn_val("total_payable") or (q2(target_t.won_premium) if target_t.won_premium is not None else None),
                "sum_insured": cn_si,
                "sum_insured_display": cn_si_display,
                "valuation_type": cn_val_type,
                "is_tpo": cn_is_tpo,
                "coverage_start_date": s_date.isoformat() if s_date else None,
                "coverage_end_date": e_date.isoformat() if e_date else None,
                "coverage_period_formatted": cov_period_str,
                "perils": f"{cov_type} Policy",
                "windscreen": ws_val,
                "towing": tow_val,
                "uploaded_file_id": target_cn_sess.uploaded_file_id,
                "file_name": target_cn_sess.uploaded_file.original_filename if target_cn_sess.uploaded_file else f"{target_cn_sess.detected_company or 'Policy'}.pdf",
                "uploaded_by_name": display_staff_name(getattr(target_cn_sess, "owner", None)),
                "uploaded_at": target_cn_sess.created_at.isoformat() if target_cn_sess.created_at else None,
                "last_edited_by_name": cn_edit_name,
                "last_edited_at": cn_edit_at,
            }
        if has_pol or target_t.stage == "Close - Win" or target_t.status == "hit":
            s_date = target_t.coverage_start_date
            e_date = target_t.coverage_end_date
            s_fmt = s_date.strftime("%d/%m/%Y") if s_date else ""
            e_fmt = e_date.strftime("%d/%m/%Y") if e_date else ""
            cov_period_str = f"{s_fmt} - {e_fmt}" if s_fmt and e_fmt else (s_fmt or "—")
            win_comp_name = target_t.winning_company.name if target_t.winning_company else "Underwriter"
            cn_si, cn_si_display, cn_val_type, cn_is_tpo = resolve_insurer_sum_insured(
                win_ce,
                None,
                None,
                target_t.coverage_type,
                prefer_draft=False,
            )
            return {
                "session_id": None,
                "company": win_comp_name,
                "short_name": get_insurer_compact_name(win_comp_name),
                "policy_number": target_t.policy_number,
                "total_payable": q2(target_t.won_premium) if target_t.won_premium is not None else None,
                "sum_insured": cn_si,
                "sum_insured_display": cn_si_display,
                "valuation_type": cn_val_type,
                "is_tpo": cn_is_tpo,
                "coverage_start_date": s_date.isoformat() if s_date else None,
                "coverage_end_date": e_date.isoformat() if e_date else None,
                "coverage_period_formatted": cov_period_str,
                "perils": "Comprehensive Policy",
                "windscreen": None,
                "towing": "Unlimited",
                "uploaded_file_id": None,
                "file_name": None,
                "uploaded_by_name": None,
                "uploaded_at": None,
                "last_edited_by_name": None,
                "last_edited_at": None,
            }
        return None

    now = datetime.now(timezone.utc)
    items = []
    for t in tenures:
        sessions = sessions_by_tenure.get(t.id, [])

        is_upcoming_renewal = False
        if target_year and t.coverage_start_date and t.coverage_start_date.year < target_year:
            is_upcoming_renewal = True

        sourced = []
        gen_quotes = []
        matched_comp_ids: set[str] = set()
        seen_quote_company_norms: set[str] = set()
        for s in sessions:
            if getattr(s, "document_type", "quotation") == "covernote" or s.id == t.covernote_session_id:
                continue

            draft = s.draft
            f = draft.fields if draft else {}
            sd = getattr(draft, "scalar_decisions", None) if draft else None

            def _val(k: str) -> Any:
                item = f.get(k)
                return item.get("value") if isinstance(item, dict) else item

            s_comp_id = getattr(s, "company_id", None) or (getattr(draft, "company_id", None) if draft else None)
            comp_entry = comp_by_session.get((t.id, s.id))
            if comp_entry is None and s_comp_id:
                comp_entry = comp_by_company.get((t.id, s_comp_id))
            if comp_entry is None and s.detected_company:
                comp_entry = comp_by_name.get((t.id, s.detected_company.strip().lower()))
            if comp_entry is not None:
                matched_comp_ids.add(comp_entry.id)

            raw_tot = comp_entry.total_payable if comp_entry is not None else (_val("total_amount") or _val("total_payable"))
            tot = format_decimal_amount(raw_tot)
            sum_ins, sum_ins_display, val_type, is_tpo = resolve_insurer_sum_insured(
                comp_entry,
                f,
                sd,
                t.coverage_type,
                prefer_draft=False,
            )
            comp = (comp_entry.company_name if comp_entry and comp_entry.company_name else None) or s.detected_company or "Unknown"
            if comp and comp != "Unknown":
                seen_quote_company_norms.add(comp.strip().lower())

            is_win = bool(
                (comp_entry is not None and comp_entry.is_recommended)
                or (t.winning_quotation_ref and s.quotation_ref == t.winning_quotation_ref)
                or (t.winning_company_id and s_comp_id == t.winning_company_id)
            )
            s_fn = s.uploaded_file.original_filename if s.uploaded_file else f"{comp}.pdf"
            s_start = s.coverage_start_date.isoformat() if s.coverage_start_date else None
            s_end = s.coverage_end_date.isoformat() if s.coverage_end_date else None
            s_period = (
                f"{s.coverage_start_date.strftime('%d/%m/%Y')} - {s.coverage_end_date.strftime('%d/%m/%Y')}"
                if (s.coverage_start_date and s.coverage_end_date)
                else None
            )

            try:
                sort_payable = Decimal(str(tot).replace(",", "").strip()) if tot is not None else Decimal("999999999")
            except Exception:
                sort_payable = Decimal("999999999")
            sort_rank = (
                (comp_entry.manual_rank or comp_entry.rank or 999)
                if comp_entry is not None
                else 999
            )

            s_edit = latest_sess_changes.get(s.id) or {}
            s_edit_name = s_edit.get("actor_name") or display_staff_name(getattr(s, "last_edited_by", None))
            s_edit_at = s_edit.get("edited_at") or (
                s.last_edited_at.isoformat() if getattr(s, "last_edited_at", None) else None
            )

            sourced.append({
                "session_id": s.id,
                "company": comp,
                "short_name": get_insurer_compact_name(comp),
                "version": s.tenure_version,
                "total_payable": tot,
                "sum_insured": sum_ins,
                "sum_insured_display": sum_ins_display,
                "valuation_type": val_type,
                "is_tpo": is_tpo,
                "uploaded_file_id": s.uploaded_file_id,
                "file_name": s_fn,
                "coverage_start_date": s_start,
                "coverage_end_date": s_end,
                "coverage_period_formatted": s_period,
                "document_type": getattr(s, "document_type", "quotation"),
                "policy_number": getattr(s, "policy_number", None),
                "is_winner": is_win,
                "uploaded_by_name": display_staff_name(getattr(s, "owner", None)),
                "uploaded_at": s.created_at.isoformat() if s.created_at else None,
                "last_edited_by_name": s_edit_name,
                "last_edited_at": s_edit_at,
                "_company_id": s_comp_id or (comp_entry.company_id if comp_entry is not None else None),
                "_sort_rank": sort_rank,
                "_sort_payable": sort_payable,
            })

            if s.quotation_ref and s.quotation_ref.startswith("RL"):
                gen_quotes.append({
                    "session_id": s.id,
                    "quotation_ref": s.quotation_ref,
                    "company": comp,
                    "status": s.quotation_status,
                })

        # Append any unmatched non-hidden manual/fast-quote comparison entries (e.g. session_id=None)
        unmatched_comp_rows: list[dict[str, Any]] = []
        for ce in comp_by_tenure.get(t.id, []):
            if ce.id in matched_comp_ids:
                continue
            if ce.session_id and ce.session_id == t.covernote_session_id:
                continue
            ce_name_norm = (ce.company_name or "").strip().lower()
            if ce_name_norm and ce_name_norm in seen_quote_company_norms:
                continue
            if ce_name_norm:
                seen_quote_company_norms.add(ce_name_norm)
            ce_si, ce_si_display, ce_val_type, ce_is_tpo = resolve_insurer_sum_insured(
                ce,
                None,
                None,
                t.coverage_type,
                prefer_draft=False,
            )
            ce_is_win = bool(
                ce.is_recommended or (t.winning_company_id and ce.company_id == t.winning_company_id)
            )
            ce_rank = ce.manual_rank or ce.rank or 999
            ce_payable = to_decimal(ce.total_payable, Decimal("999999999"))
            ce_comp_name = ce.company_name or "Unknown"
            unmatched_comp_rows.append({
                "key": f"c:{ce.id}",
                "session_id": ce.session_id,
                "company_id": ce.company_id,
                "company": ce_comp_name,
                "short_name": get_insurer_compact_name(ce_comp_name),
                "sum_insured": ce_si,
                "sum_insured_display": ce_si_display,
                "valuation_type": ce_val_type,
                "is_tpo": ce_is_tpo,
                "is_winner": ce_is_win,
                "is_policy": False,
                "source": "comparison",
                "rank": None if ce_rank >= 999 else ce_rank,
                "_sort_rank": ce_rank,
                "_sort_payable": ce_payable,
            })

        sourced.sort(key=lambda q: (not q["is_winner"], q["_sort_rank"], q["_sort_payable"]))
        quote_sum_insured_items: list[dict[str, Any]] = []
        for q in sourced:
            q_rank = q.pop("_sort_rank", 999)
            q_payable = q.pop("_sort_payable", Decimal("999999999"))
            q_comp_id = q.pop("_company_id", None)
            quote_sum_insured_items.append({
                "key": f"q:{q['session_id']}",
                "session_id": q["session_id"],
                "company_id": q_comp_id,
                "company": q["company"],
                "short_name": q["short_name"] or q["company"],
                "sum_insured": q["sum_insured"],
                "sum_insured_display": q["sum_insured_display"],
                "valuation_type": q["valuation_type"],
                "is_tpo": q["is_tpo"],
                "is_winner": q["is_winner"],
                "is_policy": False,
                "source": "quotation",
                "rank": None if q_rank >= 999 else q_rank,
                "_sort_rank": q_rank,
                "_sort_payable": q_payable,
            })
        if unmatched_comp_rows:
            quote_sum_insured_items.extend(unmatched_comp_rows)
            quote_sum_insured_items.sort(
                key=lambda item: (not item["is_winner"], item["_sort_rank"], item["_sort_payable"])
            )
        for item in quote_sum_insured_items:
            item.pop("_sort_rank", None)
            item.pop("_sort_payable", None)

        stage_up = t.stage_updated_at if t.stage_updated_at.tzinfo else t.stage_updated_at.replace(tzinfo=timezone.utc)
        days_in_stage = max(0, (now - stage_up).days) if t.stage_updated_at else 0

        cn_sess = next((s for s in sessions if s.id == t.covernote_session_id), None)
        if not cn_sess:
            cn_sess = next((s for s in sessions if getattr(s, "document_type", "quotation") == "covernote"), None)

        covernote_info = _build_covernote_info(t, cn_sess)
        prev_covernote_info = None
        if t.previous_tenure_id and t.previous_tenure_id in prev_tenures_by_id:
            pt = prev_tenures_by_id[t.previous_tenure_id]
            prev_covernote_info = _build_covernote_info(pt, prev_cn_by_parent_id.get(pt.id))

        insurer_sum_insured = list(quote_sum_insured_items)
        if covernote_info is not None:
            insurer_sum_insured.append({
                "key": f"p:{covernote_info['session_id'] or t.id}",
                "session_id": covernote_info["session_id"],
                "company_id": t.winning_company_id,
                "company": covernote_info["company"],
                "short_name": covernote_info["short_name"] or covernote_info["company"],
                "sum_insured": covernote_info["sum_insured"],
                "sum_insured_display": covernote_info["sum_insured_display"],
                "valuation_type": covernote_info["valuation_type"],
                "is_tpo": covernote_info["is_tpo"],
                "is_winner": True,
                "is_policy": True,
                "source": "covernote",
                "rank": None,
            })

        win_quote = next((sq for sq in sourced if sq.get("is_winner")), None)
        has_selected_winner = bool(t.winning_company_id or t.won_premium is not None or win_quote)
        winning_file_id = (cn_sess.uploaded_file_id if cn_sess else None) or (win_quote.get("uploaded_file_id") if win_quote else None)
        winning_file_name = (cn_sess.uploaded_file.original_filename if cn_sess and cn_sess.uploaded_file else None) or (win_quote.get("file_name") if win_quote else None)

        latest_act = t.last_activity_at or t.updated_at or t.created_at
        for s in sessions:
            s_act = s.updated_at or s.created_at
            if s_act:
                s_act_tz = s_act if s_act.tzinfo else s_act.replace(tzinfo=timezone.utc)
                l_act_tz = latest_act if (latest_act and latest_act.tzinfo) else (latest_act.replace(tzinfo=timezone.utc) if latest_act else None)
                if not l_act_tz or s_act_tz > l_act_tz:
                    latest_act = s_act_tz

        upcoming_renewal_start = None
        upcoming_renewal_end = None
        if is_upcoming_renewal and t.coverage_end_date:
            renew_start = t.coverage_end_date + timedelta(days=1)
            renew_end = _calculate_policy_end_date(renew_start)
            upcoming_renewal_start = renew_start.isoformat()
            upcoming_renewal_end = renew_end.isoformat()

        out_stage = t.stage or "Quotations"
        out_status = t.status
        out_covernote_policy = covernote_info
        out_is_covernote_issued = bool(covernote_info)
        out_winning_file_id = winning_file_id
        out_winning_file_name = winning_file_name
        out_won_premium = q2(t.won_premium) if t.won_premium is not None else None
        out_cov_start = t.coverage_start_date.isoformat()
        out_cov_end = t.coverage_end_date.isoformat()
        out_exp_month = t.expiry_month

        sub_info = serialize_subagent_assignment(
            t,
            t.tracked_vehicle,
            t.customer,
            company_vehicles_count=company_veh_counts.get(t.customer_id or "", 0),
        )

        from app.services.vehicle_tracking_service import is_unplated_or_provisional, normalize_plate

        tv_chassis_norm = normalize_plate(t.tracked_vehicle.chassis_no) if (t.tracked_vehicle and t.tracked_vehicle.chassis_no) else ""
        tv_engine_norm = normalize_plate(t.tracked_vehicle.engine_no) if (t.tracked_vehicle and t.tracked_vehicle.engine_no) else ""
        t_vno_norm = normalize_plate(t.vehicle_no)
        is_unplated_row = bool(
            is_unplated_or_provisional(t.vehicle_no)
            or (tv_chassis_norm and t_vno_norm == tv_chassis_norm)
            or (tv_engine_norm and t_vno_norm == tv_engine_norm)
        )
        checked_company_name = None
        if t.checked_session_id:
            for s_item in sessions:
                if s_item.id == t.checked_session_id:
                    s_comp_id = getattr(s_item, "company_id", None) or (
                        getattr(s_item.draft, "company_id", None) if s_item.draft else None
                    )
                    comp_entry = comp_by_session.get((t.id, s_item.id)) or (
                        comp_by_company.get((t.id, s_comp_id)) if s_comp_id else None
                    )
                    checked_company_name = (
                        (comp_entry.company_name if comp_entry and comp_entry.company_name else None)
                        or s_item.detected_company
                    )
                    break

        upload_log = [
            {
                "session_id": s.id,
                "company": s.detected_company or "Quote",
                "short_name": get_insurer_compact_name(s.detected_company),
                "document_type": getattr(s, "document_type", "quotation"),
                "uploaded_by_name": display_staff_name(getattr(s, "owner", None)),
                "uploaded_at": s.created_at.isoformat() if s.created_at else None,
            }
            for s in sorted(
                sessions,
                key=lambda row: (row.created_at.isoformat() if row.created_at else ""),
            )
            if getattr(s, "is_tenure_active", True) is not False or getattr(s, "document_type", "quotation") == "covernote" or s.id == t.covernote_session_id
        ]

        items.append({
            "id": t.id,
            "tracked_vehicle_id": t.tracked_vehicle_id,
            "vehicle_no": "N/A" if is_unplated_row else t.vehicle_no,
            "is_plate_undetected": is_unplated_row,
            "is_provisional": bool(t.tracked_vehicle.is_provisional) if t.tracked_vehicle else is_unplated_row,
            "customer_name": t.customer_name,
            "chassis_no": t.tracked_vehicle.chassis_no if t.tracked_vehicle else None,
            "plate_history": [
                ph.plate_no
                for ph in (t.tracked_vehicle.plate_history or [])
            ] if t.tracked_vehicle else [],
            "engine_no": t.tracked_vehicle.engine_no if t.tracked_vehicle else None,
            "car_brand": t.tracked_vehicle.car_brand if t.tracked_vehicle else None,
            "car_model": t.tracked_vehicle.car_model if t.tracked_vehicle else None,
            "engine_cc": t.tracked_vehicle.engine_cc if t.tracked_vehicle else None,
            "vehicle_type": t.tracked_vehicle.vehicle_type if t.tracked_vehicle else None,
            "ownership_type": getattr(t.tracked_vehicle, "ownership_type", None) if t.tracked_vehicle else None,
            "coverage_type": t.coverage_type,
            "coverage_start_date": out_cov_start,
            "coverage_end_date": out_cov_end,
            "expiry_month": out_exp_month,
            "previous_coverage_start_date": t.coverage_start_date.isoformat(),
            "previous_coverage_end_date": t.coverage_end_date.isoformat(),
            "is_upcoming_renewal": is_upcoming_renewal,
            "upcoming_renewal_start": upcoming_renewal_start,
            "upcoming_renewal_end": upcoming_renewal_end,
            "has_selected_winner": has_selected_winner,
            "previous_tenure_id": t.previous_tenure_id,
            "status": out_status,
            "stage": out_stage,
            "business_type": t.business_type or "Renewal",
            "pic_id": t.pic_id,
            "subagent_id": sub_info["subagent_id"],
            "subagent_mode": sub_info["mode"],
            "subagent_name": sub_info["subagent_name"] or "",
            "subagent_whatsapp": sub_info["whatsapp_number"],
            "subagent_scope": sub_info["scope"],
            "is_business_account": sub_info["is_business_account"],
            "company_vehicles_count": sub_info["company_vehicles_count"],
            "subagent": sub_info,
            "sub_agent_name": sub_info["subagent_name"] or "",
            "pic_agency": t.pic.agency_group if t.pic else "",
            "key_in_ucd": t.key_in_ucd,
            "date_of_key_in": t.date_of_key_in.isoformat() if t.date_of_key_in else None,
            "print_roadtax": t.print_roadtax or "No",
            "roadtax_receipt": t.roadtax_receipt or "None",
            "client_payment_received": t.client_payment_received,
            "agency_payment_done": t.agency_payment_done,
            "comment": t.comment or "",
            "notes": t.notes or "",
            "client_preference_notes": t.client_preference_notes or "",
            "days_in_stage": days_in_stage,
            "winning_company_id": t.winning_company_id,
            "winning_company_name": t.winning_company.name if t.winning_company else "",
            "winning_quotation_ref": t.winning_quotation_ref,
            "winning_file_id": out_winning_file_id,
            "winning_file_name": out_winning_file_name,
            "covernote_session_id": t.covernote_session_id,
            "policy_number": t.policy_number or (cn_sess.policy_number if cn_sess else None),
            "covernote_policy": out_covernote_policy,
            "previous_covernote_policy": prev_covernote_info or (covernote_info if is_upcoming_renewal else None),
            "is_covernote_issued": out_is_covernote_issued,
            "won_premium": out_won_premium,
            "miss_reason": t.miss_reason,
            "loss_reason_category": t.loss_reason_category,
            "road_tax": q2(t.road_tax),
            "runner_fee": q2(t.runner_fee),
            "include_road_tax": t.include_road_tax if t.include_road_tax is not None else True,
            "include_runner_fee": t.include_runner_fee if t.include_runner_fee is not None else True,
            "windscreen_target": q2(t.windscreen_target) if getattr(t, "windscreen_target", None) is not None else None,
            "motor_discount_pct": q2(t.motor_discount_pct) if getattr(t, "motor_discount_pct", None) is not None else Decimal("0.00"),
            "quotation_discount": q2(t.quotation_discount) if getattr(t, "quotation_discount", None) is not None else Decimal("0.00"),
            "ncd_percentage": q2(t.ncd_percentage) if getattr(t, "ncd_percentage", None) is not None else None,
            "ncd_source": getattr(t, "ncd_source", None),
            "sourced_quotes": sourced,
            "insurer_sum_insured": insurer_sum_insured,
            "manual_recommended_sum_insured": serialize_manual_recommended_si(
                t,
                vehicle_type=(t.tracked_vehicle.vehicle_type if t.tracked_vehicle else None),
            ),
            "generated_quotations": gen_quotes,
            "is_projected": t.is_projected,
            "is_hidden": t.is_hidden,
            "is_main": t.is_main,
            "superseded_by_tenure_id": t.superseded_by_tenure_id,
            "tenure_type": t.tenure_type,
            "manufacture_year": getattr(t.tracked_vehicle, "manufacture_year", None) if t.tracked_vehicle else None,
            "tenure_chain_id": t.tenure_chain_id,
            "customer_id": t.customer_id,
            "customer_ic_no": t.customer.id_number if t.customer else None,
            "is_discarded": t.is_discarded,
            "stage_history": t.stage_history or {},
            "stage_updated_at": (t.stage_updated_at or t.updated_at or t.created_at).isoformat() if (t.stage_updated_at or t.updated_at or t.created_at) else None,
            "checked_at": t.checked_at.isoformat() if t.checked_at else None,
            "checked_by_id": t.checked_by_id,
            "checked_by_name": t.checked_by.name if t.checked_by else None,
            "checked_session_id": t.checked_session_id,
            "checked_company_name": checked_company_name,
            "external_policy_start_date": t.external_policy_start_date.isoformat() if t.external_policy_start_date else None,
            "external_policy_end_date": t.external_policy_end_date.isoformat() if t.external_policy_end_date else None,
            "last_activity_at": latest_act.isoformat() if latest_act else None,
            "created_at": t.created_at.isoformat(),
            "created_by_id": t.created_by_id,
            "created_by_email": t.created_by.email if t.created_by else None,
            "created_by_name": display_staff_name(t.created_by),
            "last_edited_by_id": getattr(t, "last_edited_by_id", None),
            "last_edited_by_name": display_staff_name(getattr(t, "last_edited_by", None)),
            "last_edited_at": t.last_edited_at.isoformat() if getattr(t, "last_edited_at", None) else None,
            "change_log_count": change_log_counts.get(t.id, 0),
            "quote_tasks": quote_tasks_map.get(t.id),
            "upload_log": upload_log,
            "policy_analysis": strip_internal_policy_analysis_fields(analysis_map.get(t.id)),
        })

    return {
        "items": items,
        "total": total,
        "active_total": active_total,
        "issued_count": issued_count,
        "pending_count": pending_count,
        "page": page,
        "page_size": page_size,
    }


@router.patch("/{tenure_id}/ledger-fields")
def update_tenure_ledger_fields(
    tenure_id: str,
    payload: UpdateTenureLedgerRequest,
    x_client_tab_id: str | None = Header(default=None, alias="X-Client-Tab-Id"),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
    request: Request = None,  # type: ignore[assignment]
) -> dict[str, Any]:
    """Inline update operational fields on a tenure directly from the Motor Renewal Ledger."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    tenure = db.get(InsuranceTenure, tenure_id)
    if not tenure or tenure.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Tenure not found")

    now = datetime.now(timezone.utc)
    old_stage = tenure.stage
    old_status = tenure.status
    before_snapshot = {
        "vehicle_no": tenure.vehicle_no,
        "customer_name": tenure.customer_name,
        "stage": tenure.stage,
        "status": tenure.status,
        "business_type": tenure.business_type,
        "won_premium": str(tenure.won_premium) if tenure.won_premium is not None else None,
        "road_tax": str(tenure.road_tax) if tenure.road_tax is not None else None,
        "runner_fee": str(tenure.runner_fee) if tenure.runner_fee is not None else None,
        "include_road_tax": tenure.include_road_tax is not False,
        "include_runner_fee": tenure.include_runner_fee is not False,
        "ncd_percentage": str(tenure.ncd_percentage) if getattr(tenure, "ncd_percentage", None) is not None else None,
        "windscreen_target": str(tenure.windscreen_target) if getattr(tenure, "windscreen_target", None) is not None else None,
        "motor_discount_pct": str(tenure.motor_discount_pct) if getattr(tenure, "motor_discount_pct", None) is not None else None,
        "quotation_discount": str(tenure.quotation_discount) if getattr(tenure, "quotation_discount", None) is not None else None,
        "coverage_start_date": tenure.coverage_start_date.isoformat()[:10] if tenure.coverage_start_date else None,
        "coverage_end_date": tenure.coverage_end_date.isoformat()[:10] if tenure.coverage_end_date else None,
        "coverage_type": getattr(tenure, "coverage_type", None),
        "winning_company_id": tenure.winning_company_id,
        "winning_quotation_ref": tenure.winning_quotation_ref,
        "subagent_mode": getattr(tenure, "subagent_mode", None),
        "sub_agent_name": tenure.sub_agent_name,
        "client_payment_received": tenure.client_payment_received,
        "agency_payment_done": tenure.agency_payment_done,
        "key_in_ucd": tenure.key_in_ucd,
        "print_roadtax": tenure.print_roadtax,
        "comment": tenure.comment,
        "notes": tenure.notes,
        "is_discarded": tenure.is_discarded,
        "is_main": tenure.is_main,
    }

    currently_hit = tenure.stage == "Close - Win" or tenure.status == "hit"
    reverting_hit = payload.status is not None and payload.status != "hit"
    confirming_policy = (
        payload.stage == "Issue Policy"
        and (payload.status is None or payload.status == "hit")
        and not currently_hit
    )

    if payload.stage is not None and (payload.stage != tenure.stage or reverting_hit or confirming_policy):
        # Allow free backward/forward stepping across pre-policy stages once Hit is reverted
        # (even when Cover Note PDF remains attached for rechecking). Only block skipping
        # straight from active Close - Win / hit without reverting Hit status.
        if (
            currently_hit
            and not reverting_hit
            and payload.stage in ("Quotations", "Checked", "Material to Client", "Follow Up", "Client Approved")
        ):
            raise HTTPException(
                status_code=400,
                detail="Revert Hit status first before moving back to an earlier stage.",
            )
        from app.services.insurance_tenure_service import record_stage_timestamp

        if payload.stage == "Issue Policy" and (payload.status is None or payload.status == "hit"):
            record_stage_timestamp(tenure, "Issue Policy", now=now)
            tenure.stage = "Close - Win"
            tenure.status = "hit"
            record_stage_timestamp(tenure, "Close - Win", now=now)
        else:
            tenure.stage = payload.stage
            if payload.stage == "Close - Win":
                tenure.status = "hit"
            elif payload.stage == "Close - Lose":
                tenure.status = "miss"
            elif payload.stage == "Checked":
                tenure.checked_at = now
                tenure.checked_by_id = user.id
                if tenure.status == "miss" and payload.status is None:
                    tenure.status = "draft"
            elif payload.stage in ("Quotations", "Material to Client", "Follow Up", "Client Approved", "Issue Policy"):
                if tenure.status == "miss" and payload.status is None:
                    tenure.status = "draft"
            record_stage_timestamp(tenure, payload.stage, now=now)

    if payload.clear_checked is True and tenure.status != "hit" and tenure.stage != "Close - Win":
        tenure.checked_at = None
        tenure.checked_by_id = None
        tenure.checked_session_id = None
        for q_task in db.scalars(
            select(TenureQuoteTask).where(
                TenureQuoteTask.tenure_id == tenure.id,
                TenureQuoteTask.status == "checked",
            )
        ).all():
            q_task.status = "uploaded"
            q_task.checked_at = None
            q_task.checked_by_id = None
        for q_sess in db.scalars(
            select(SessionModel).where(
                SessionModel.tenure_id == tenure.id,
                SessionModel.status != "trash",
                SessionModel.document_type != "covernote",
            )
        ).all():
            q_sess.checked_at = None
            q_sess.checked_by_id = None

    if payload.status is not None and payload.status != tenure.status:
        tenure.status = payload.status
        if payload.status == "hit" and tenure.stage != "Close - Win":
            from app.services.insurance_tenure_service import record_stage_timestamp
            record_stage_timestamp(tenure, "Issue Policy", now=now)
            tenure.stage = "Close - Win"
            record_stage_timestamp(tenure, "Close - Win", now=now)
        elif payload.status != "hit" and tenure.stage == "Close - Win":
            tenure.stage = payload.stage if payload.stage else "Issue Policy"

    if payload.business_type is not None:
        tenure.business_type = payload.business_type
    if payload.comment is not None:
        tenure.comment = payload.comment
    if payload.notes is not None:
        tenure.notes = payload.notes
    if payload.client_preference_notes is not None:
        tenure.client_preference_notes = payload.client_preference_notes
    if payload.sub_agent_name is not None:
        tenure.sub_agent_name = payload.sub_agent_name
    if payload.pic_id is not None:
        tenure.pic_id = payload.pic_id
    if payload.subagent_mode is not None or payload.subagent_id is not None:
        from app.services.subagent_service import normalize_subagent_mode
        s_mode = normalize_subagent_mode(
            payload.subagent_mode if payload.subagent_mode is not None else ("subagent" if payload.subagent_id else "unassigned")
        )
        tenure.subagent_mode = s_mode
        if s_mode == "subagent" and payload.subagent_id:
            sa_obj = db.get(Subagent, payload.subagent_id)
            if not sa_obj or sa_obj.deleted_at is not None:
                raise HTTPException(status_code=404, detail="Subagent not found")
            tenure.subagent_id = sa_obj.id
            tenure.sub_agent_name = sa_obj.name
        else:
            tenure.subagent_id = None
            tenure.sub_agent_name = None
    if payload.key_in_ucd is not None:
        tenure.key_in_ucd = payload.key_in_ucd
    if payload.date_of_key_in is not None:
        try:
            tenure.date_of_key_in = (
                datetime.strptime(payload.date_of_key_in, "%Y-%m-%d").date()
                if payload.date_of_key_in
                else None
            )
        except Exception:
            pass
    if payload.print_roadtax is not None:
        tenure.print_roadtax = payload.print_roadtax
    if payload.roadtax_receipt is not None:
        tenure.roadtax_receipt = payload.roadtax_receipt
    if payload.client_payment_received is not None:
        tenure.client_payment_received = payload.client_payment_received
    if payload.agency_payment_done is not None:
        tenure.agency_payment_done = payload.agency_payment_done
    if payload.loss_reason_category is not None:
        tenure.loss_reason_category = payload.loss_reason_category
    if payload.winning_company_id is not None:
        tenure.winning_company_id = payload.winning_company_id
    elif payload.winning_company_name is not None and payload.winning_company_name.strip():
        from app.models.tables import InsuranceCompany
        comp = db.scalar(
            select(InsuranceCompany).where(
                or_(
                    InsuranceCompany.name.ilike(payload.winning_company_name.strip()),
                    InsuranceCompany.slug.ilike(payload.winning_company_name.strip()),
                )
            )
        )
        if comp:
            tenure.winning_company_id = comp.id

    dates_changed = False
    if payload.coverage_start_date is not None and payload.coverage_start_date.strip():
        try:
            s_dt = datetime.strptime(payload.coverage_start_date.strip()[:10], "%Y-%m-%d").replace(tzinfo=timezone.utc)
            tenure.coverage_start_date = s_dt
            dates_changed = True
            if not (payload.coverage_end_date and payload.coverage_end_date.strip()) and tenure.coverage_end_date:
                tenure.expiry_month = f"{tenure.coverage_end_date.year}-{tenure.coverage_end_date.month:02d}"
        except Exception:
            pass
    if payload.coverage_end_date is not None and payload.coverage_end_date.strip():
        try:
            e_dt = datetime.strptime(payload.coverage_end_date.strip()[:10], "%Y-%m-%d").replace(tzinfo=timezone.utc)
            tenure.coverage_end_date = e_dt
            tenure.expiry_month = f"{e_dt.year}-{e_dt.month:02d}"
            dates_changed = True
        except Exception:
            pass
    if payload.winning_quotation_ref is not None:
        tenure.winning_quotation_ref = payload.winning_quotation_ref
    if payload.won_premium is not None:
        tenure.won_premium = payload.won_premium
    if payload.road_tax is not None:
        tenure.road_tax = payload.road_tax
    if payload.runner_fee is not None:
        tenure.runner_fee = payload.runner_fee
    if payload.include_road_tax is not None:
        tenure.include_road_tax = payload.include_road_tax
    if payload.include_runner_fee is not None:
        tenure.include_runner_fee = payload.include_runner_fee
    if payload.windscreen_target is not None:
        tenure.windscreen_target = max(ZERO, q2(payload.windscreen_target))
    if payload.motor_discount_pct is not None:
        tenure.motor_discount_pct = min(Decimal("100.00"), max(ZERO, q2(payload.motor_discount_pct)))
    if payload.quotation_discount is not None:
        tenure.quotation_discount = max(ZERO, q2(payload.quotation_discount))
    if payload.ncd_percentage is not None:
        ncd_val = q2(payload.ncd_percentage)
        if ncd_val < ZERO or ncd_val > Decimal("100.00"):
            raise HTTPException(status_code=422, detail="NCD percentage must be between 0 and 100.")
        tenure.ncd_percentage = ncd_val
        tenure.ncd_source = "manual"
    if payload.coverage_type is not None and payload.coverage_type.strip():
        tenure.coverage_type = payload.coverage_type.strip()
    if payload.manufacture_year is not None:
        if payload.manufacture_year < 1950 or payload.manufacture_year > 2050:
            raise HTTPException(status_code=422, detail="Year of Make must be between 1950 and 2050.")

    if tenure.tracked_vehicle:
        from app.services.vehicle_tracking_service import sanitize_manual_vehicle_identifier

        if payload.chassis_no is not None:
            try:
                norm_c = sanitize_manual_vehicle_identifier(payload.chassis_no, field_label="chassis number")
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            if norm_c and len(norm_c) >= 8:
                c_clash = db.scalar(
                    select(TrackedVehicle).where(
                        TrackedVehicle.chassis_no == norm_c,
                        TrackedVehicle.id != tenure.tracked_vehicle.id,
                    )
                )
                if c_clash:
                    raise HTTPException(status_code=409, detail="Chassis number is already assigned to another vehicle.")
            tenure.tracked_vehicle.chassis_no = norm_c
        if payload.engine_no is not None:
            try:
                norm_e = sanitize_manual_vehicle_identifier(payload.engine_no, field_label="engine number")
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            if norm_e and len(norm_e) >= 5:
                e_clash = db.scalar(
                    select(TrackedVehicle).where(
                        TrackedVehicle.engine_no == norm_e,
                        TrackedVehicle.id != tenure.tracked_vehicle.id,
                    )
                )
                if e_clash:
                    raise HTTPException(status_code=409, detail="Engine number is already assigned to another vehicle.")
            tenure.tracked_vehicle.engine_no = norm_e
        if (payload.vehicle_type is not None and payload.vehicle_type.strip()) or (
            payload.ownership_type is not None and payload.ownership_type.strip()
        ):
            from app.extraction.entity_classifier import (
                combine_vehicle_category_and_ownership,
                normalize_ownership_type,
                split_vehicle_type_and_ownership,
            )

            raw_vt_in = (
                payload.vehicle_type.strip()
                if (payload.vehicle_type and payload.vehicle_type.strip())
                else tenure.tracked_vehicle.vehicle_type
            )
            raw_own_in = normalize_ownership_type(payload.ownership_type)
            base_cat, implied_own = split_vehicle_type_and_ownership(raw_vt_in, raw_own_in)
            eff_vt, eff_own = combine_vehicle_category_and_ownership(
                base_cat,
                raw_own_in or implied_own,
            )
            tenure.tracked_vehicle.vehicle_type = eff_vt
            if hasattr(tenure.tracked_vehicle, "ownership_type"):
                tenure.tracked_vehicle.ownership_type = eff_own
        if payload.manufacture_year is not None:
            tenure.tracked_vehicle.manufacture_year = payload.manufacture_year
        if payload.car_brand is not None:
            tenure.tracked_vehicle.car_brand = payload.car_brand.strip() or None
        if payload.car_model is not None:
            tenure.tracked_vehicle.car_model = payload.car_model.strip() or None
        if payload.engine_cc is not None:
            raw_cc_patch = payload.engine_cc.strip()
            if raw_cc_patch == "":
                tenure.tracked_vehicle.engine_cc = None
            else:
                from app.domain.motor.vehicle_capacity import VehicleCapacityParser

                parsed_cc = VehicleCapacityParser.parse(
                    raw_cc_patch,
                    vehicle_type=tenure.tracked_vehicle.vehicle_type,
                    allow_bare_number=True,
                )
                if parsed_cc is None:
                    raise HTTPException(
                        status_code=422,
                        detail="Invalid engine capacity. Enter a valid number with CC, kW, W, KG, or TON, or leave blank.",
                    )
                tenure.tracked_vehicle.engine_cc = parsed_cc.format_canonical()

    if payload.vehicle_no is not None:
        from app.services.vehicle_plate_amendment_service import amend_vehicle_plate_by_chassis
        from app.services.vehicle_tracking_service import is_unplated_or_provisional, normalize_plate

        raw_in_v = payload.vehicle_no.strip()
        target_vno = "N/A" if (not raw_in_v or is_unplated_or_provisional(raw_in_v)) else normalize_plate(raw_in_v)
        cur_v = "N/A" if is_unplated_or_provisional(tenure.vehicle_no) else normalize_plate(tenure.vehicle_no)
        cur_tv_v = (
            "N/A"
            if (not tenure.tracked_vehicle or tenure.tracked_vehicle.vehicle_no is None or tenure.tracked_vehicle.is_provisional)
            else normalize_plate(tenure.tracked_vehicle.vehicle_no)
        )
        if target_vno != cur_v or target_vno != cur_tv_v:
            anchor_chassis = (
                payload.chassis_no.strip()
                if (payload.chassis_no and payload.chassis_no.strip())
                else (tenure.tracked_vehicle.chassis_no if tenure.tracked_vehicle else None)
            )
            try:
                amend_vehicle_plate_by_chassis(
                    db,
                    new_plate=target_vno,
                    chassis_no=anchor_chassis,
                    tracked_vehicle_id=tenure.tracked_vehicle_id,
                    tenure_id=tenure.id,
                    mode=payload.plate_change_mode,
                    user_id=user.id,
                )
            except ValueError as e:
                raise HTTPException(status_code=422, detail=str(e))

    # Customer Name / IC updates with full propagation across all tenures and drafts
    # Guard against silently overwriting master CustomerAccount/sibling tenures when renaming to a distinct company
    clean_name = payload.customer_name.strip() if (payload.customer_name and payload.customer_name.strip()) else None
    clean_ic = payload.customer_ic_no.strip() if (payload.customer_ic_no and payload.customer_ic_no.strip()) else None
    is_distinct_company_rename = False
    if clean_name or clean_ic:
        cust = tenure.customer or (db.get(CustomerAccount, tenure.customer_id) if tenure.customer_id else None)
        prev_cust_name = (cust.canonical_name if cust else tenure.customer_name) or ""
        if clean_name and prev_cust_name:
            from app.services.identity_normalization_service import are_distinct_companies

            is_distinct_company_rename = are_distinct_companies(clean_name, prev_cust_name)

        if clean_name:
            tenure.customer_name = clean_name

        if not cust and (clean_name or clean_ic):
            cust, _ = resolve_or_create_customer(
                db,
                raw_name=clean_name or tenure.customer_name,
                raw_id=clean_ic,
            )
        if cust and not is_distinct_company_rename:
            tenure.customer_id = cust.id
            if clean_name:
                cust.canonical_name = clean_name
            if clean_ic:
                from app.services.identity_normalization_service import normalize_government_id
                norm_id, norm_type = normalize_government_id(clean_ic, customer_name=clean_name or cust.canonical_name)
                cust.id_number = norm_id or clean_ic
                if norm_type:
                    cust.id_type = norm_type

            # Propagate customer_name to all tenures for this customer
            from sqlalchemy import update
            db.execute(
                update(InsuranceTenure)
                .where(InsuranceTenure.customer_id == cust.id)
                .values(customer_name=cust.canonical_name)
            )

    # Even when distinct-company rename protects sibling CustomerAccount tenures,
    # ensure THIS tenure's own linked session drafts reflect the updated policyholder name.
    if is_distinct_company_rename and clean_name:
        own_sessions = list(
            db.scalars(
                select(SessionModel)
                .options(joinedload(SessionModel.draft))
                .where(SessionModel.tenure_id == tenure.id)
            ).all()
        )
        for own_s in own_sessions:
            if own_s.draft and isinstance(own_s.draft.fields, dict):
                df_copy = dict(own_s.draft.fields)
                for k_name in ("customer_name", "insured_name", "policyholder_name", "client_name"):
                    if k_name == "customer_name" or k_name in df_copy:
                        cur_v = df_copy.get(k_name)
                        if isinstance(cur_v, dict):
                            df_copy[k_name] = {**cur_v, "value": clean_name, "status": "ready"}
                        else:
                            df_copy[k_name] = {"value": clean_name, "status": "ready", "message": ""}
                own_s.draft.fields = df_copy
                flag_modified(own_s.draft, "fields")

    sync_cust_name = None if is_distinct_company_rename else clean_name
    has_shared_sync_fields = any(
        val is not None
        for val in (
            sync_cust_name,
            clean_ic,
            payload.vehicle_no,
            payload.chassis_no,
            payload.engine_no,
            payload.car_brand,
            payload.car_model,
            payload.engine_cc,
            payload.vehicle_type,
            payload.ownership_type,
            payload.manufacture_year,
            payload.powertrain,
            payload.coverage_type,
            payload.road_tax,
            payload.runner_fee,
            payload.include_road_tax,
            payload.include_runner_fee,
            payload.windscreen_target,
            payload.motor_discount_pct,
            payload.quotation_discount,
            payload.ncd_percentage,
            payload.coverage_start_date if (payload.coverage_start_date and payload.coverage_start_date.strip()) else None,
            payload.coverage_end_date if (payload.coverage_end_date and payload.coverage_end_date.strip()) else None,
        )
    )
    if has_shared_sync_fields:
        from app.services.tenure_identity_sync_service import sync_tenure_identity_transaction

        db.flush()
        sync_tenure_identity_transaction(
            db,
            tenure.id,
            customer_name=sync_cust_name,
            ic_or_brn=clean_ic,
            vehicle_no=None,
            car_brand=payload.car_brand,
            car_model=payload.car_model,
            engine_cc=payload.engine_cc,
            manufacture_year=payload.manufacture_year,
            vehicle_type=payload.vehicle_type,
            ownership_type=payload.ownership_type,
            powertrain=payload.powertrain,
            coverage_type=payload.coverage_type,
            chassis_no=payload.chassis_no,
            engine_no=payload.engine_no,
            coverage_start_date=(payload.coverage_start_date if (payload.coverage_start_date and payload.coverage_start_date.strip()) else None),
            coverage_end_date=(payload.coverage_end_date if (payload.coverage_end_date and payload.coverage_end_date.strip()) else None),
            road_tax=payload.road_tax,
            runner_fee=payload.runner_fee,
            include_road_tax=payload.include_road_tax,
            include_runner_fee=payload.include_runner_fee,
            windscreen_target=payload.windscreen_target,
            motor_discount_pct=payload.motor_discount_pct,
            quotation_discount=payload.quotation_discount,
            ncd_percentage=payload.ncd_percentage,
        )

    if payload.is_discarded is not None:
        tenure.is_discarded = payload.is_discarded
    if payload.miss_reason is not None:
        tenure.miss_reason = payload.miss_reason.strip() or None
    if payload.external_insurer is not None and payload.external_insurer.strip():
        ext_txt = f"External insurer: {payload.external_insurer.strip()}"
        if not tenure.miss_reason:
            tenure.miss_reason = ext_txt
        elif ext_txt not in tenure.miss_reason:
            tenure.miss_reason = f"{tenure.miss_reason} ({ext_txt})"
    if payload.external_policy_start_date is not None:
        try:
            tenure.external_policy_start_date = (
                datetime.strptime(payload.external_policy_start_date, "%Y-%m-%d").replace(tzinfo=timezone.utc)
                if payload.external_policy_start_date
                else None
            )
        except Exception:
            pass
    if payload.external_policy_end_date is not None:
        try:
            tenure.external_policy_end_date = (
                datetime.strptime(payload.external_policy_end_date, "%Y-%m-%d").replace(tzinfo=timezone.utc)
                if payload.external_policy_end_date
                else None
            )
        except Exception:
            pass

    if payload.is_main is not None:
        tenure.is_main = payload.is_main
        if payload.is_main:
            from app.services.vehicle_tracking_service import is_unplated_or_provisional

            cohort_year = tenure.coverage_start_date.year if tenure.coverage_start_date else None
            sib_clauses = []
            if tenure.tracked_vehicle_id:
                sib_clauses.append(InsuranceTenure.tracked_vehicle_id == tenure.tracked_vehicle_id)
            if tenure.vehicle_no and not is_unplated_or_provisional(tenure.vehicle_no):
                sib_clauses.append(InsuranceTenure.vehicle_no == tenure.vehicle_no)
            other_tenures = (
                db.scalars(
                    select(InsuranceTenure).where(
                        or_(*sib_clauses),
                        InsuranceTenure.id != tenure.id,
                    )
                ).all()
                if sib_clauses
                else []
            )
            for ot in other_tenures:
                ot_year = ot.coverage_start_date.year if ot.coverage_start_date else None
                if ot_year == cohort_year:
                    ot.is_main = False

    # Auto renewal lifecycle:
    from app.services.insurance_tenure_service import (
        create_next_year_renewal_tenure,
        remove_auto_created_next_year_tenure,
        sync_unsealed_child_renewal_dates,
    )
    is_hit = (tenure.stage == "Close - Win" or tenure.status == "hit") and not tenure.is_discarded
    is_miss = (tenure.stage == "Close - Lose" or tenure.status == "miss") and not tenure.is_discarded
    was_hit = (old_stage == "Close - Win" or old_status == "hit")

    if payload.is_discarded or tenure.is_discarded:
        remove_auto_created_next_year_tenure(db, tenure)
    elif is_hit:
        create_next_year_renewal_tenure(db, tenure, user_id=user.id)
    elif is_miss:
        if payload.create_next_year_deal is not False:
            create_next_year_renewal_tenure(db, tenure, user_id=user.id)
        else:
            remove_auto_created_next_year_tenure(db, tenure)
    elif was_hit and not is_hit:
        remove_auto_created_next_year_tenure(db, tenure)

    if dates_changed:
        sync_unsealed_child_renewal_dates(db, tenure)

    tenure.last_activity_at = now
    after_snapshot = {
        "vehicle_no": tenure.vehicle_no,
        "customer_name": tenure.customer_name,
        "stage": tenure.stage,
        "status": tenure.status,
        "business_type": tenure.business_type,
        "won_premium": str(tenure.won_premium) if tenure.won_premium is not None else None,
        "road_tax": str(tenure.road_tax) if tenure.road_tax is not None else None,
        "runner_fee": str(tenure.runner_fee) if tenure.runner_fee is not None else None,
        "include_road_tax": tenure.include_road_tax is not False,
        "include_runner_fee": tenure.include_runner_fee is not False,
        "ncd_percentage": str(tenure.ncd_percentage) if getattr(tenure, "ncd_percentage", None) is not None else None,
        "windscreen_target": str(tenure.windscreen_target) if getattr(tenure, "windscreen_target", None) is not None else None,
        "motor_discount_pct": str(tenure.motor_discount_pct) if getattr(tenure, "motor_discount_pct", None) is not None else None,
        "quotation_discount": str(tenure.quotation_discount) if getattr(tenure, "quotation_discount", None) is not None else None,
        "coverage_start_date": tenure.coverage_start_date.isoformat()[:10] if tenure.coverage_start_date else None,
        "coverage_end_date": tenure.coverage_end_date.isoformat()[:10] if tenure.coverage_end_date else None,
        "coverage_type": getattr(tenure, "coverage_type", None),
        "winning_company_id": tenure.winning_company_id,
        "winning_quotation_ref": tenure.winning_quotation_ref,
        "subagent_mode": getattr(tenure, "subagent_mode", None),
        "sub_agent_name": tenure.sub_agent_name,
        "client_payment_received": tenure.client_payment_received,
        "agency_payment_done": tenure.agency_payment_done,
        "key_in_ucd": tenure.key_in_ucd,
        "print_roadtax": tenure.print_roadtax,
        "comment": tenure.comment,
        "notes": tenure.notes,
        "is_discarded": tenure.is_discarded,
        "is_main": tenure.is_main,
    }
    diff = build_field_diff(before_snapshot, after_snapshot)
    from app.services.activity_change_log_service import SERIOUS_FIELD_LABELS, record_serious_changes
    serious_ledger_diffs = [
        (k, before_snapshot[k], after_snapshot[k])
        for k in SERIOUS_FIELD_LABELS.keys()
        if k in before_snapshot and before_snapshot[k] != after_snapshot[k]
    ]
    if serious_ledger_diffs:
        record_serious_changes(
            db,
            tenure=tenure,
            actor_id=user.id,
            target_type="tenure",
            changes=serious_ledger_diffs,
            now=now,
        )
    if diff or dates_changed:
        record_audit_event(
            db,
            user.id,
            "tenure.ledger_update",
            "insurance_tenure",
            tenure.id,
            {"vehicle_no": tenure.vehicle_no, "changes": diff, "dates_changed": dates_changed},
            request=request,
        )
    from app.services.workspace_value_verifier import safe_run_verification, verify_tenure_ledger_values

    verification_res = safe_run_verification(db, verify_tenure_ledger_values, tenure=tenure)
    db.commit()
    publish_realtime_update(
        scope="ledger",
        resource_id=tenure.id,
        actor=user,
        summary="Ledger fields updated",
        extra_scopes=("comparison", "workspace", "sessions"),
        targets=build_tenure_sync_targets(db, tenure.id),
        origin_tab_id=x_client_tab_id if isinstance(x_client_tab_id, str) else None,
    )
    return {"success": True, "id": tenure.id, "stage": tenure.stage, "is_main": tenure.is_main, "verification": verification_res}


@router.post("/bulk-confirm-hit")
def bulk_confirm_hit(
    payload: BulkConfirmHitRequest,
    x_client_tab_id: str | None = Header(default=None, alias="X-Client-Tab-Id"),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
    request: Request = None,  # type: ignore[assignment]
) -> dict[str, Any]:
    """Bulk confirm multiple tenures as won (Hit / Issued Policy) and roll forward next year renewals."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    from app.services.insurance_tenure_service import (
        create_next_year_renewal_tenure,
        record_stage_timestamp,
    )
    now = datetime.now(timezone.utc)
    updated_ids: list[str] = []
    for tid in payload.tenure_ids:
        t = db.get(InsuranceTenure, tid)
        if t and not t.is_discarded and t.deleted_at is None:
            t.stage = "Close - Win"
            t.status = "hit"
            record_stage_timestamp(t, "Close - Win")
            t.last_activity_at = now
            create_next_year_renewal_tenure(db, t, user_id=user.id)
            updated_ids.append(t.id)

    record_audit_event(
        db,
        user.id,
        "tenure.bulk_confirm_hit",
        "insurance_tenure",
        None,
        {"updated_ids": updated_ids, "count": len(updated_ids)},
        request=request,
    )
    db.commit()
    publish_realtime_update(
        scope="ledger",
        resource_id="all",
        actor=user,
        summary="Bulk confirmed hit",
        origin_tab_id=x_client_tab_id if isinstance(x_client_tab_id, str) else None,
    )
    return {"success": True, "updated_count": len(updated_ids), "updated_ids": updated_ids}


@router.post("/{tenure_id}/set-main")
def set_tenure_as_main(
    tenure_id: str,
    x_client_tab_id: str | None = Header(default=None, alias="X-Client-Tab-Id"),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Mark this tenure as the approved/main policy for this vehicle and cohort."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    tenure = db.get(InsuranceTenure, tenure_id)
    if not tenure or tenure.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Tenure not found")

    tenure.is_main = True
    cohort_year = tenure.coverage_start_date.year if tenure.coverage_start_date else None

    # Unset other tenures for the same vehicle in the same cohort year (never match across unplated 'N/A' rows)
    from app.services.vehicle_tracking_service import is_unplated_or_provisional

    sib_clauses = []
    if tenure.tracked_vehicle_id:
        sib_clauses.append(InsuranceTenure.tracked_vehicle_id == tenure.tracked_vehicle_id)
    if tenure.vehicle_no and not is_unplated_or_provisional(tenure.vehicle_no):
        sib_clauses.append(InsuranceTenure.vehicle_no == tenure.vehicle_no)
    other_tenures = (
        db.scalars(
            select(InsuranceTenure).where(
                or_(*sib_clauses),
                InsuranceTenure.id != tenure.id,
            )
        ).all()
        if sib_clauses
        else []
    )
    for ot in other_tenures:
        ot_year = ot.coverage_start_date.year if ot.coverage_start_date else None
        if ot_year == cohort_year:
            ot.is_main = False

    db.commit()
    db.refresh(tenure)
    publish_realtime_update(
        scope="ledger",
        resource_id=tenure.id,
        actor=user,
        summary="Main policy updated",
        origin_tab_id=x_client_tab_id if isinstance(x_client_tab_id, str) else None,
    )
    return {"status": "success", "tenure_id": tenure.id, "is_main": tenure.is_main}


@router.get("/stats/yoy")
def get_tenure_yoy_stats(
    anchor: str = Query("all", description="Anchor lens: all, expiring, or starting"),
    category: str | None = Query(None, description="active, lost, or all"),
    stage: str | None = Query(None),
    status: str | None = Query(None),
    policy_status: str = Query("all", description="all, issued, or pending"),
    plate_filter: str = Query("all", description="all, plated, or unplated"),
    subagent_filter: str | None = Query(default=None),
    search: str | None = Query(None),
    show_hidden: bool = False,
    show_discarded: bool = False,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Retrieve year-over-year tenure statistics matching the shared ledger filter predicate."""
    _ = user
    raw_sf = subagent_filter if isinstance(subagent_filter, str) else None
    spec = LedgerFilterSpec(
        anchor=normalize_anchor(anchor),
        category=category,
        stage=stage,
        status=status,
        policy_status=policy_status if policy_status in ("all", "issued", "pending") else "all",
        plate_filter=normalize_plate_filter(plate_filter),
        subagent_filter=raw_sf,
        search=search,
        show_hidden=show_hidden,
        show_discarded=show_discarded,
    )
    return compute_yoy_stats(db, spec)


@router.post("/sync-next-year-renewals")
def sync_next_year_renewals(
    target_year: int = Query(default=2027, ge=2024, le=2035),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Admin endpoint to ensure next-year renewals are synced for all active vehicles."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    created = ensure_next_year_renewal_tenures(db, target_year=target_year, user_id=user.id)
    return {
        "status": "success",
        "target_year": target_year,
        "created_count": len(created),
        "created_ids": [t.id for t in created],
    }


class BulkDeleteTenuresRequest(BaseModel):
    tenure_ids: list[str] = Field(..., min_length=1, description="List of tenure IDs to delete")


@router.delete("/bulk")
def bulk_delete_tenures(
    payload: BulkDeleteTenuresRequest,
    x_client_tab_id: str | None = Header(default=None, alias="X-Client-Tab-Id"),
    db: Session = Depends(get_db),
    settings: Settings = Depends(settings_dep),
    user: User = Depends(current_user),
    request: Request = None,  # type: ignore[assignment]
) -> dict[str, Any]:
    """Soft-delete multiple vehicle renewal policy tenures into 30-day Trash in bulk."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    deleted_ids: list[str] = []
    for tid in payload.tenure_ids:
        tenure = db.get(InsuranceTenure, tid)
        if not tenure or tenure.deleted_at is not None:
            continue
        soft_delete_tenure(db, settings, user, tenure, commit=False)
        deleted_ids.append(tid)

    record_audit_event(
        db,
        user.id,
        "tenure.bulk_delete",
        "insurance_tenure",
        None,
        {"deleted_ids": deleted_ids, "count": len(deleted_ids)},
        request=request,
    )
    db.commit()
    publish_realtime_update(
        scope="ledger",
        resource_id="all",
        actor=user,
        summary="Tenures moved to Trash",
        extra_scopes=("comparison",),
        origin_tab_id=x_client_tab_id if isinstance(x_client_tab_id, str) else None,
    )
    return {"success": True, "deleted_count": len(deleted_ids), "deleted_ids": deleted_ids}


@router.delete("/{tenure_id}")
def delete_tenure_endpoint(
    tenure_id: str,
    x_client_tab_id: str | None = Header(default=None, alias="X-Client-Tab-Id"),
    db: Session = Depends(get_db),
    settings: Settings = Depends(settings_dep),
    user: User = Depends(current_user),
    request: Request = None,  # type: ignore[assignment]
) -> dict[str, Any]:
    """Soft-delete a vehicle renewal policy tenure into 30-day Trash."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    tenure = db.get(InsuranceTenure, tenure_id)
    if not tenure or tenure.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Tenure not found")

    record_audit_event(
        db,
        user.id,
        "tenure.delete",
        "insurance_tenure",
        tenure.id,
        {"vehicle_no": tenure.vehicle_no, "customer_name": tenure.customer_name},
        request=request,
    )
    soft_delete_tenure(db, settings, user, tenure, commit=True)
    publish_realtime_update(
        scope="ledger",
        resource_id=tenure_id,
        actor=user,
        summary="Tenure moved to Trash",
        extra_scopes=("comparison",),
        origin_tab_id=x_client_tab_id if isinstance(x_client_tab_id, str) else None,
    )
    return {"success": True, "deleted_tenure_id": tenure_id}


@router.get("/yoy-stats")
def get_tenure_yoy_stats_alias(
    anchor: str = Query("all", description="Anchor lens: all, expiring, or starting"),
    category: str | None = Query(None, description="active, lost, or all"),
    stage: str | None = Query(None),
    status: str | None = Query(None),
    policy_status: str = Query("all", description="all, issued, or pending"),
    plate_filter: str = Query("all", description="all, plated, or unplated"),
    subagent_filter: str | None = Query(default=None),
    search: str | None = Query(None),
    show_hidden: bool = False,
    show_discarded: bool = False,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Alias for /stats/yoy to satisfy ledger statistics queries."""
    return get_tenure_yoy_stats(
        anchor=anchor,
        category=category,
        stage=stage,
        status=status,
        policy_status=policy_status,
        plate_filter=plate_filter,
        subagent_filter=subagent_filter,
        search=search,
        show_hidden=show_hidden,
        show_discarded=show_discarded,
        db=db,
        user=user,
    )


@router.patch("/{tenure_id}/subagent")
def assign_tenure_subagent_route(
    tenure_id: str,
    payload: AssignTenureSubagentRequest,
    x_client_tab_id: str | None = Header(default=None, alias="X-Client-Tab-Id"),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Assign a Subagent, Individual, or Unassigned state on a tenure (with vehicle/company/term scope)."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    from app.services.subagent_service import assign_tenure_subagent

    res = assign_tenure_subagent(
        db,
        tenure_id,
        mode=payload.mode,
        subagent_id=payload.subagent_id,
        scope=payload.scope,
    )
    publish_realtime_update(
        scope="ledger",
        resource_id=tenure_id,
        actor=user,
        summary="Subagent assignment updated",
        origin_tab_id=x_client_tab_id if isinstance(x_client_tab_id, str) else None,
        extra_scopes=("comparison", "sessions", "clients", "subagents"),
    )
    return res


@router.get("/pics")
def get_tenure_pics_alias(
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Retrieve subagents directory for tenure filtering."""
    from app.services.subagent_service import list_subagents
    items = list_subagents(db)
    return {"pics": items, "subagents": items}


@router.get("/subagents")
def get_tenure_subagents_alias(
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Retrieve active subagents directory for ledger filtering & assignment."""
    from app.services.subagent_service import list_subagents
    return {"subagents": list_subagents(db)}


@router.get("/quote-assignment-directory")
def get_quote_assignment_directory_route(
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Return lightweight read-only insurer & staff directory for /ledger To Quote selectors."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    from app.services.quote_task_service import get_quote_assignment_directory

    return get_quote_assignment_directory(db)


@router.get("/{tenure_id}")
def get_tenure(
    tenure_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Retrieve full lifecycle timeline, sourced quotes, and outcome for a tenure."""
    timeline = get_tenure_timeline(db, tenure_id)
    if not timeline:
        raise HTTPException(status_code=404, detail="Tenure not found")
    return timeline


@router.post("/{tenure_id}/generate-quote")
def generate_tenure_quote(
    tenure_id: str,
    payload: TenureGenerateQuoteRequest,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Generate or assign an official Risklocker quotation reference for an insurer under this tenure."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    tenure = db.get(InsuranceTenure, tenure_id)
    if not tenure or tenure.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Tenure not found")

    sess = db.get(SessionModel, payload.session_id)
    if not sess or sess.tenure_id != tenure_id:
        raise HTTPException(status_code=400, detail="Invalid session for this tenure")

    if not sess.quotation_ref or not sess.quotation_ref.startswith("RL"):
        qref = generate_quotation_reference(db)
        sess.quotation_ref = qref
        sess.quotation_status = "ready"
        if sess.draft:
            from sqlalchemy.orm.attributes import flag_modified as _flag_modified

            fields = dict(sess.draft.fields or {})
            fields["quotation_reference"] = {"value": qref, "status": "ready", "message": ""}
            sess.draft.fields = fields
            _flag_modified(sess.draft, "fields")
        db.commit()

    return {
        "tenure_id": tenure_id,
        "session_id": sess.id,
        "quotation_ref": sess.quotation_ref,
        "company": sess.detected_company,
        "status": sess.quotation_status,
    }


@router.post("/{tenure_id}/status")
def update_tenure_outcome(
    tenure_id: str,
    payload: TenureStatusUpdateRequest,
    x_client_tab_id: str | None = Header(default=None, alias="X-Client-Tab-Id"),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
    request: Request = None,  # type: ignore[assignment]
) -> dict[str, Any]:
    """Update status, winning quote, won premium, or hit/miss notes for this tenure."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    try:
        updated = update_tenure_status(
            db,
            tenure_id,
            status=payload.status,
            user_id=user.id,
            winning_company_id=payload.winning_company_id,
            winning_quotation_ref=payload.winning_quotation_ref,
            won_premium=payload.won_premium,
            miss_reason=payload.miss_reason,
            notes=payload.notes,
        )
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))

    record_audit_event(
        db,
        user.id,
        "tenure.status_update",
        "insurance_tenure",
        tenure_id,
        {"status": payload.status, "won_premium": str(payload.won_premium) if payload.won_premium is not None else None, "winning_company_id": payload.winning_company_id, "miss_reason": payload.miss_reason},
        request=request,
    )
    db.commit()
    publish_realtime_update(
        scope="ledger",
        resource_id=tenure_id,
        actor=user,
        summary="Tenure outcome updated",
        extra_scopes=("comparison",),
        origin_tab_id=x_client_tab_id if isinstance(x_client_tab_id, str) else None,
    )
    return {
        "success": True,
        "tenure": get_tenure_timeline(db, tenure_id),
    }


@router.post("/{tenure_id}/project-renewal")
def project_tenure_renewal(
    tenure_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Auto-projecting renewal slots is disabled. Policies strictly follow uploaded quotes."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    return {
        "success": True,
        "message": "Auto-projection disabled. Policies are created when uploaded by staff.",
        "projected_tenure": get_tenure_timeline(db, tenure_id),
    }


@router.post("/{tenure_id}/shift-dates")
def shift_tenure_coverage_dates(
    tenure_id: str,
    payload: ShiftTenureDatesRequest,
    x_client_tab_id: str | None = Header(default=None, alias="X-Client-Tab-Id"),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
    request: Request = None,  # type: ignore[assignment]
) -> dict[str, Any]:
    """Shift tenure coverage dates (+1yr -1d sync) for late renewals or customer adjustments."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    try:
        updated = shift_tenure_dates(
            db,
            tenure_id,
            new_start_date=payload.start_date,
            new_end_date=payload.end_date,
            force_past=payload.force_past,
            user_id=user.id,
        )
        record_audit_event(
            db,
            user.id,
            "tenure.shift_dates",
            "insurance_tenure",
            updated.id,
            {"start_date": str(payload.start_date), "end_date": str(payload.end_date)},
            request=request,
        )
        db.commit()
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    publish_realtime_update(
        scope="ledger",
        resource_id=updated.id,
        actor=user,
        summary="Coverage dates shifted",
        extra_scopes=("comparison",),
        origin_tab_id=x_client_tab_id if isinstance(x_client_tab_id, str) else None,
    )
    return {
        "success": True,
        "tenure": get_tenure_timeline(db, updated.id),
    }


@router.post("/{tenure_id}/lapse")
def lapse_tenure(
    tenure_id: str,
    payload: LapseTenureRequest,
    x_client_tab_id: str | None = Header(default=None, alias="X-Client-Tab-Id"),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
    request: Request = None,  # type: ignore[assignment]
) -> dict[str, Any]:
    """Mark tenure as lapsed (unrenewed/customer discontinued) while preserving historical record."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    try:
        lapsed = mark_tenure_lapsed(
            db,
            tenure_id,
            reason=payload.reason,
            user_id=user.id,
        )
        record_audit_event(
            db,
            user.id,
            "tenure.lapse",
            "insurance_tenure",
            lapsed.id,
            {"reason": payload.reason},
            request=request,
        )
        db.commit()
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))

    publish_realtime_update(
        scope="ledger",
        resource_id=lapsed.id,
        actor=user,
        summary="Tenure marked lapsed",
        extra_scopes=("comparison",),
        origin_tab_id=x_client_tab_id if isinstance(x_client_tab_id, str) else None,
    )
    return {
        "success": True,
        "tenure": get_tenure_timeline(db, lapsed.id),
    }


class TenureQuoteTaskUpsertRequest(BaseModel):
    company_id: str = Field(..., min_length=1)
    assigned_user_id: str | None = None
    status: Literal["pending", "uploaded", "skipped"] | None = None


class TenureQuoteTaskPatchRequest(BaseModel):
    assigned_user_id: str | None = None
    update_assigned_user: bool = False
    status: Literal["pending", "uploaded", "skipped"] | None = None


@router.get("/{tenure_id}/change-log")
def get_tenure_change_log_route(
    tenure_id: str,
    limit: int = Query(default=80, ge=1, le=200),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Read-only serious field change log for a tenure across ledger, comparison, and workspaces."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    tenure = db.get(InsuranceTenure, tenure_id)
    if not tenure or tenure.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Tenure not found")
    from app.services.activity_change_log_service import list_tenure_change_logs

    return {
        "tenure_id": tenure_id,
        "items": list_tenure_change_logs(db, tenure_id, limit=limit),
    }


@router.patch("/{tenure_id}/recommended-sum-insured")
def patch_manual_recommended_sum_insured_route(
    tenure_id: str,
    payload: ManualRecommendedSumInsuredPatchRequest,
    x_client_tab_id: str | None = Header(default=None, alias="X-Client-Tab-Id"),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Save manual advisory Recommended Sum Insured (commercial single or non-commercial per insurer)."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    tenure = db.scalar(
        select(InsuranceTenure)
        .options(joinedload(InsuranceTenure.tracked_vehicle))
        .where(InsuranceTenure.id == tenure_id)
    )
    if not tenure or tenure.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Tenure not found")

    if (
        "single_amount" not in payload.model_fields_set
        and payload.by_insurer is None
        and payload.company_id is None
    ):
        raise HTTPException(
            status_code=422,
            detail="Provide single_amount, by_insurer, or company_id with amount.",
        )

    vehicle_type = tenure.tracked_vehicle.vehicle_type if tenure.tracked_vehicle else None
    result = update_manual_recommended_si(
        db,
        tenure,
        single_amount=payload.single_amount if "single_amount" in payload.model_fields_set else RECOMMENDED_SI_UNSET,
        by_insurer=payload.by_insurer,
        company_id=payload.company_id,
        amount=payload.amount if "amount" in payload.model_fields_set else RECOMMENDED_SI_UNSET,
        vehicle_type=vehicle_type,
        user=user,
    )
    publish_realtime_update(
        scope="ledger",
        resource_id=tenure_id,
        actor=user,
        summary="Recommended Sum Insured updated",
        extra_scopes=("comparison",),
        targets=build_tenure_sync_targets(db, tenure_id),
        origin_tab_id=x_client_tab_id if isinstance(x_client_tab_id, str) else None,
    )
    return {
        "tenure_id": tenure_id,
        "manual_recommended_sum_insured": result,
    }


@router.post("/{tenure_id}/quote-tasks")
def upsert_tenure_quote_task_route(
    tenure_id: str,
    payload: TenureQuoteTaskUpsertRequest,
    x_client_tab_id: str | None = Header(default=None, alias="X-Client-Tab-Id"),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Add or update a custom/template quote task for a tenure."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    tenure = db.get(InsuranceTenure, tenure_id)
    if not tenure or tenure.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Tenure not found")
    from app.services.quote_task_service import upsert_tenure_quote_task

    kwargs: dict[str, Any] = {"status": payload.status, "source": "custom", "user": user}
    if "assigned_user_id" in payload.model_fields_set:
        kwargs["assigned_user_id"] = payload.assigned_user_id
    res = upsert_tenure_quote_task(db, tenure, payload.company_id, **kwargs)
    publish_realtime_update(
        scope="ledger",
        resource_id=tenure_id,
        actor=user,
        summary="Quote task updated",
        extra_scopes=("comparison",),
        targets=build_tenure_sync_targets(db, tenure_id),
        origin_tab_id=x_client_tab_id if isinstance(x_client_tab_id, str) else None,
    )
    return {"tenure_id": tenure_id, "quote_tasks": res}


@router.patch("/{tenure_id}/quote-tasks/{company_id}")
def patch_tenure_quote_task_route(
    tenure_id: str,
    company_id: str,
    payload: TenureQuoteTaskPatchRequest,
    x_client_tab_id: str | None = Header(default=None, alias="X-Client-Tab-Id"),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Reassign staff or toggle status on a tenure quote task."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    tenure = db.get(InsuranceTenure, tenure_id)
    if not tenure or tenure.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Tenure not found")
    from app.services.quote_task_service import upsert_tenure_quote_task

    kwargs: dict[str, Any] = {"status": payload.status, "source": "custom", "user": user}
    if payload.update_assigned_user or "assigned_user_id" in payload.model_fields_set:
        kwargs["assigned_user_id"] = payload.assigned_user_id
    res = upsert_tenure_quote_task(db, tenure, company_id, **kwargs)
    publish_realtime_update(
        scope="ledger",
        resource_id=tenure_id,
        actor=user,
        summary="Quote task updated",
        extra_scopes=("comparison",),
        targets=build_tenure_sync_targets(db, tenure_id),
        origin_tab_id=x_client_tab_id if isinstance(x_client_tab_id, str) else None,
    )
    return {"tenure_id": tenure_id, "quote_tasks": res}


@router.delete("/{tenure_id}/quote-tasks/{company_id}")
def delete_tenure_quote_task_route(
    tenure_id: str,
    company_id: str,
    x_client_tab_id: str | None = Header(default=None, alias="X-Client-Tab-Id"),
    db: Session = Depends(get_db),
    settings: Settings = Depends(settings_dep),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Skip a template/suggested slot or remove an uploaded insurer quote across all synced screens."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    tenure = db.get(InsuranceTenure, tenure_id)
    if not tenure or tenure.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Tenure not found")
    from app.core.errors import AppError
    from app.services.quote_task_service import delete_tenure_quote_task

    try:
        res = delete_tenure_quote_task(
            db,
            tenure,
            company_id,
            user=user,
            settings=settings,
            source_screen="ledger_to_quote",
        )
    except AppError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    publish_realtime_update(
        scope="ledger",
        resource_id=tenure_id,
        actor=user,
        summary="Quote task removed",
        extra_scopes=("comparison", "sessions", "workspace"),
        targets=build_tenure_sync_targets(db, tenure_id),
        origin_tab_id=x_client_tab_id if isinstance(x_client_tab_id, str) else None,
    )
    return {"tenure_id": tenure_id, "quote_tasks": res}

