"""Subagent directory, 3-state assignment hierarchy, and Corporate Fleet / Commercial Vehicle service."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import re
from typing import Any

from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session, selectinload

from app.core.errors import AppError
from app.extraction.entity_classifier import is_commercial_heavy_vehicle
from app.models.tables import (
    CustomerAccount,
    InsuranceTenure,
    Subagent,
    TrackedVehicle,
    new_id,
)
from app.services.identity_normalization_service import (
    is_corporate_entity,
    normalize_canonical_name,
    normalize_government_id,
)

VALID_SUBAGENT_MODES = {"unassigned", "subagent", "individual", "corporate"}
CLOSED_TENURE_STAGES = ("Close - Win", "Close - Lose")


def normalize_subagent_mode(mode: str | None) -> str:
    cleaned = (mode or "unassigned").strip().lower()
    if cleaned in ("direct", "individual_direct"):
        cleaned = "individual"
    elif cleaned in ("corporate_direct", "company_direct", "company"):
        cleaned = "corporate"
    if cleaned not in VALID_SUBAGENT_MODES:
        raise AppError(
            f"Invalid subagent mode '{mode}'. Expected unassigned, subagent, individual, or corporate.",
            422,
        )
    return cleaned


def is_business_customer(
    customer: CustomerAccount | None,
    customer_name: str | None = None,
) -> bool:
    """Return True when the customer account or name represents a corporate/business entity."""
    if customer is not None:
        if customer.entity_type == "corporate" or bool(customer.is_fleet):
            return True
        if customer.id_type in ("brn_new", "brn_old", "llp"):
            return True
        if is_corporate_entity(customer.canonical_name, customer.id_type):
            return True
    if customer_name and is_corporate_entity(customer_name, None):
        return True
    return False


def is_commercial_tracked_vehicle(vehicle: TrackedVehicle | None) -> bool:
    """Return True when a TrackedVehicle is classified as a commercial / company / lorry vehicle."""
    if vehicle is None:
        return False
    explicit_own = (getattr(vehicle, "ownership_type", None) or "").strip().lower()
    if explicit_own == "private":
        return False
    if explicit_own == "company":
        return True
    vtype = (getattr(vehicle, "vehicle_type", None) or "").strip()
    if vtype in {"Lorry", "Truck", "Commercial", "CompanyCar", "CompanyMotorcycle", "EVCommercial"}:
        return True
    return is_commercial_heavy_vehicle(
        vehicle_type=vtype or None,
        car_model=vehicle.car_model,
        capacity_str=vehicle.engine_cc,
    )


def _subagent_name_for(
    subagent_id: str | None,
    subagent_obj: Subagent | None,
    fallback_name: str | None = None,
    subagent_map: dict[str, Subagent] | None = None,
) -> tuple[str | None, str | None]:
    if subagent_obj is not None and getattr(subagent_obj, "deleted_at", None) is None:
        return subagent_obj.name, subagent_obj.whatsapp_number or subagent_obj.phone
    if subagent_id and subagent_map and subagent_id in subagent_map:
        sa = subagent_map[subagent_id]
        if getattr(sa, "deleted_at", None) is None:
            return sa.name, sa.whatsapp_number or sa.phone
    clean_fallback = (fallback_name or "").strip() or None
    return clean_fallback, None


def resolve_effective_mode(
    raw_mode: str | None,
    subagent_id: str | None,
    fallback_name: str | None = None,
) -> str:
    mode = (raw_mode or "unassigned").strip().lower()
    if mode in ("direct", "individual_direct"):
        mode = "individual"
    elif mode in ("corporate_direct", "company_direct"):
        mode = "corporate"
    if mode in ("individual", "corporate"):
        return mode
    if subagent_id or ((fallback_name or "").strip() and mode == "subagent"):
        return "subagent"
    if (fallback_name or "").strip():
        return "subagent"
    return "unassigned"


def serialize_subagent_assignment(
    tenure: InsuranceTenure | None,
    vehicle: TrackedVehicle | None = None,
    customer: CustomerAccount | None = None,
    *,
    company_vehicles_count: int = 0,
    subagent_map: dict[str, Subagent] | None = None,
) -> dict[str, Any]:
    """Build canonical subagent assignment payload for Ledger, Comparison, Workspace & Sessions."""
    is_biz = is_business_customer(customer, tenure.customer_name if tenure else None)

    t_sub_id = tenure.subagent_id if tenure else None
    t_sub_obj = getattr(tenure, "subagent", None) if tenure else None
    t_fallback_name = tenure.sub_agent_name if tenure else None
    t_mode = resolve_effective_mode(
        getattr(tenure, "subagent_mode", None) if tenure else None,
        t_sub_id,
        t_fallback_name,
    )

    if t_mode == "subagent":
        sub_name, sub_wa = _subagent_name_for(t_sub_id, t_sub_obj, t_fallback_name, subagent_map)
        if not sub_name and not t_sub_id:
            t_mode = "unassigned"
    elif t_mode in ("individual", "corporate"):
        sub_name, sub_wa = None, None
        t_sub_id = None
    else:
        sub_name, sub_wa = None, None
        t_sub_id = None

    comp_sub_id = customer.subagent_id if customer else None
    comp_sub_obj = getattr(customer, "subagent", None) if customer else None
    comp_mode = resolve_effective_mode(
        getattr(customer, "subagent_mode", None) if customer else None,
        comp_sub_id,
        None,
    )
    comp_sub_name, comp_sub_wa = (
        _subagent_name_for(comp_sub_id, comp_sub_obj, None, subagent_map)
        if comp_mode == "subagent"
        else (None, None)
    )

    if t_mode == "unassigned":
        scope = "unassigned"
    elif is_biz and comp_mode != "unassigned" and t_mode == comp_mode and t_sub_id == comp_sub_id:
        scope = "company"
    elif is_biz:
        scope = "tenure"
    elif vehicle is not None and getattr(vehicle, "subagent_mode", "unassigned") == t_mode and getattr(vehicle, "subagent_id", None) == t_sub_id:
        scope = "vehicle"
    else:
        scope = "tenure"

    return {
        "mode": t_mode,
        "subagent_id": t_sub_id,
        "subagent_name": sub_name,
        "whatsapp_number": sub_wa,
        "scope": scope,
        "is_business_account": is_biz,
        "company_id": customer.id if (customer and is_biz) else None,
        "company_name": customer.canonical_name if (customer and is_biz) else None,
        "company_vehicles_count": company_vehicles_count if is_biz else 0,
        "company_subagent_mode": comp_mode if is_biz else "unassigned",
        "company_subagent_id": comp_sub_id if is_biz else None,
        "company_subagent_name": comp_sub_name if is_biz else None,
        "company_subagent_whatsapp": comp_sub_wa if is_biz else None,
    }


def _to_commission_decimal(val: float | Decimal | int | str | None) -> Decimal:
    if val is None or val == "":
        return Decimal("0.00")
    try:
        dec = Decimal(str(val))
    except Exception:
        return Decimal("0.00")
    if dec < Decimal("0.00"):
        return Decimal("0.00")
    if dec > Decimal("100.00"):
        return Decimal("100.00")
    return dec.quantize(Decimal("0.01"))


def _serialize_subagent_row(
    sa: Subagent,
    *,
    vehicles_count: int = 0,
    companies_count: int = 0,
    tenures_count: int = 0,
) -> dict[str, Any]:
    return {
        "id": sa.id,
        "name": sa.name,
        "whatsapp_number": sa.whatsapp_number or sa.phone,
        "phone": sa.phone,
        "email": sa.email,
        "agency_group": sa.agency_group,
        "commission_rate": float(sa.commission_rate or 0.0),
        "notes": sa.notes,
        "is_active": bool(sa.is_active),
        "vehicles_count": vehicles_count,
        "companies_count": companies_count,
        "tenures_count": tenures_count,
        "created_at": sa.created_at.isoformat() if sa.created_at else None,
        "updated_at": sa.updated_at.isoformat() if sa.updated_at else None,
    }


def list_subagents(db: Session, search: str | None = None) -> list[dict[str, Any]]:
    """List all active subagents with aggregated vehicle, company, and tenure counts (zero N+1)."""
    stmt = (
        select(Subagent)
        .where(Subagent.deleted_at.is_(None), Subagent.is_active.is_(True))
        .order_by(func.lower(Subagent.name).asc())
    )
    if search and search.strip():
        term = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Subagent.name.ilike(term),
                Subagent.whatsapp_number.ilike(term),
                Subagent.phone.ilike(term),
                Subagent.email.ilike(term),
                Subagent.agency_group.ilike(term),
            )
        )
    subagents = list(db.scalars(stmt).all())
    if not subagents:
        return []

    sa_ids = [s.id for s in subagents]
    veh_counts = dict(
        db.execute(
            select(TrackedVehicle.subagent_id, func.count(TrackedVehicle.id))
            .where(TrackedVehicle.subagent_id.in_(sa_ids))
            .group_by(TrackedVehicle.subagent_id)
        ).all()
    )
    comp_counts = dict(
        db.execute(
            select(CustomerAccount.subagent_id, func.count(CustomerAccount.id))
            .where(CustomerAccount.subagent_id.in_(sa_ids))
            .group_by(CustomerAccount.subagent_id)
        ).all()
    )
    ten_counts = dict(
        db.execute(
            select(InsuranceTenure.subagent_id, func.count(InsuranceTenure.id))
            .where(
                InsuranceTenure.subagent_id.in_(sa_ids),
                InsuranceTenure.deleted_at.is_(None),
                InsuranceTenure.is_discarded.is_(False),
            )
            .group_by(InsuranceTenure.subagent_id)
        ).all()
    )

    return [
        _serialize_subagent_row(
            sa,
            vehicles_count=int(veh_counts.get(sa.id, 0) or 0),
            companies_count=int(comp_counts.get(sa.id, 0) or 0),
            tenures_count=int(ten_counts.get(sa.id, 0) or 0),
        )
        for sa in subagents
    ]


def get_subagent_detail(db: Session, subagent_id: str) -> dict[str, Any] | None:
    sa = db.scalar(select(Subagent).where(Subagent.id == subagent_id, Subagent.deleted_at.is_(None)))
    if not sa:
        return None

    companies = list(
        db.scalars(
            select(CustomerAccount)
            .where(CustomerAccount.subagent_id == sa.id)
            .order_by(CustomerAccount.canonical_name.asc())
        ).all()
    )
    vehicles = list(
        db.scalars(
            select(TrackedVehicle)
            .options(selectinload(TrackedVehicle.customer))
            .where(TrackedVehicle.subagent_id == sa.id)
            .order_by(TrackedVehicle.vehicle_no.asc())
        ).all()
    )
    tenures = list(
        db.scalars(
            select(InsuranceTenure)
            .where(
                InsuranceTenure.subagent_id == sa.id,
                InsuranceTenure.deleted_at.is_(None),
                InsuranceTenure.is_discarded.is_(False),
            )
            .order_by(InsuranceTenure.coverage_end_date.desc())
        ).all()
    )

    comp_veh_counts: dict[str, int] = {}
    if companies:
        cids = [c.id for c in companies]
        comp_veh_counts = {
            cid: int(cnt or 0)
            for cid, cnt in db.execute(
                select(TrackedVehicle.customer_id, func.count(TrackedVehicle.id))
                .where(TrackedVehicle.customer_id.in_(cids))
                .group_by(TrackedVehicle.customer_id)
            ).all()
            if cid
        }

    base = _serialize_subagent_row(
        sa,
        vehicles_count=len(vehicles),
        companies_count=len(companies),
        tenures_count=len(tenures),
    )
    base["companies"] = [
        {
            "id": c.id,
            "name": c.canonical_name,
            "id_number": c.id_number,
            "vehicles_count": comp_veh_counts.get(c.id, 0),
        }
        for c in companies
    ]
    base["vehicles"] = [
        {
            "id": v.id,
            "vehicle_no": v.vehicle_no or v.chassis_no or "Unregistered",
            "car_brand": v.car_brand,
            "car_model": v.car_model,
            "customer_name": v.customer.canonical_name if v.customer else None,
            "is_commercial": is_commercial_tracked_vehicle(v),
        }
        for v in vehicles
    ]
    base["tenures"] = [
        {
            "id": t.id,
            "vehicle_no": t.vehicle_no,
            "customer_name": t.customer_name,
            "expiry_month": t.expiry_month,
            "coverage_end_date": t.coverage_end_date.isoformat() if t.coverage_end_date else None,
            "stage": t.stage,
            "status": t.status,
        }
        for t in tenures
    ]
    return base


def create_subagent(
    db: Session,
    *,
    name: str,
    whatsapp_number: str | None = None,
    phone: str | None = None,
    email: str | None = None,
    agency_group: str | None = None,
    commission_rate: float | Decimal = 0.0,
    notes: str | None = None,
) -> Subagent:
    clean_name = (name or "").strip()
    if not clean_name:
        raise AppError("Subagent name is required.", 422)

    dup = db.scalar(
        select(Subagent).where(
            Subagent.deleted_at.is_(None),
            func.lower(func.trim(Subagent.name)) == clean_name.lower(),
        )
    )
    if dup:
        raise AppError(f"Subagent '{dup.name}' already exists.", 409)

    clean_wa = (whatsapp_number or "").strip() or (phone or "").strip() or None
    sa = Subagent(
        id=new_id(),
        name=clean_name,
        whatsapp_number=clean_wa,
        phone=(phone or "").strip() or None,
        email=(email or "").strip().lower() or None,
        agency_group=(agency_group or "").strip() or None,
        commission_rate=float(_to_commission_decimal(commission_rate)),
        notes=(notes or "").strip() or None,
        is_active=True,
    )
    db.add(sa)
    db.commit()
    db.refresh(sa)
    return sa


def update_subagent(
    db: Session,
    subagent_id: str,
    *,
    name: str | None = None,
    whatsapp_number: str | None = None,
    phone: str | None = None,
    email: str | None = None,
    agency_group: str | None = None,
    commission_rate: float | Decimal | None = None,
    notes: str | None = None,
) -> Subagent | None:
    sa = db.scalar(select(Subagent).where(Subagent.id == subagent_id, Subagent.deleted_at.is_(None)))
    if not sa:
        return None

    renamed = False
    if name is not None:
        clean_name = name.strip()
        if not clean_name:
            raise AppError("Subagent name cannot be empty.", 422)
        dup = db.scalar(
            select(Subagent).where(
                Subagent.id != sa.id,
                Subagent.deleted_at.is_(None),
                func.lower(func.trim(Subagent.name)) == clean_name.lower(),
            )
        )
        if dup:
            raise AppError(f"Another subagent named '{dup.name}' already exists.", 409)
        if clean_name != sa.name:
            sa.name = clean_name
            renamed = True

    if whatsapp_number is not None:
        sa.whatsapp_number = whatsapp_number.strip() or None
    if phone is not None:
        sa.phone = phone.strip() or None
    if email is not None:
        sa.email = email.strip().lower() or None
    if agency_group is not None:
        sa.agency_group = agency_group.strip() or None
    if commission_rate is not None:
        sa.commission_rate = float(_to_commission_decimal(commission_rate))
    if notes is not None:
        sa.notes = notes.strip() or None

    if renamed:
        db.execute(
            update(InsuranceTenure)
            .where(InsuranceTenure.subagent_id == sa.id)
            .values(sub_agent_name=sa.name)
        )

    db.commit()
    db.refresh(sa)
    return sa


def delete_subagent(db: Session, subagent_id: str) -> dict[str, Any] | None:
    sa = db.scalar(select(Subagent).where(Subagent.id == subagent_id, Subagent.deleted_at.is_(None)))
    if not sa:
        return None

    now = datetime.now(timezone.utc)
    sa.deleted_at = now
    sa.is_active = False

    # Reset CustomerAccount and TrackedVehicle defaults back to unassigned
    db.execute(
        update(CustomerAccount)
        .where(CustomerAccount.subagent_id == sa.id)
        .values(subagent_id=None, subagent_mode="unassigned")
    )
    db.execute(
        update(TrackedVehicle)
        .where(TrackedVehicle.subagent_id == sa.id)
        .values(subagent_id=None, subagent_mode="unassigned")
    )

    # Reset open/non-closed tenures to unassigned; preserve historical closed tenures' sub_agent_name snapshot
    open_tenures = list(
        db.scalars(
            select(InsuranceTenure).where(
                InsuranceTenure.subagent_id == sa.id,
                InsuranceTenure.deleted_at.is_(None),
            )
        ).all()
    )
    unlinked_open = 0
    for t in open_tenures:
        is_closed = (t.stage in CLOSED_TENURE_STAGES) or (t.status in ("hit", "miss")) or bool(t.covernote_session_id)
        t.subagent_id = None
        if not is_closed:
            t.subagent_mode = "unassigned"
            t.sub_agent_name = None
            unlinked_open += 1

    db.commit()
    return {"ok": True, "unlinked_open_tenures": unlinked_open}


def _resolve_active_subagent(db: Session, mode: str, subagent_id: str | None) -> Subagent | None:
    if mode != "subagent":
        return None
    if not subagent_id:
        raise AppError("subagent_id is required when mode is 'subagent'.", 422)
    sa = db.scalar(select(Subagent).where(Subagent.id == subagent_id, Subagent.deleted_at.is_(None)))
    if not sa:
        raise AppError("Subagent not found.", 404)
    return sa


def _apply_assignment_to_tenure(
    tenure: InsuranceTenure,
    mode: str,
    sa: Subagent | None,
) -> None:
    tenure.subagent_mode = mode
    if mode == "subagent" and sa is not None:
        tenure.subagent_id = sa.id
        tenure.sub_agent_name = sa.name
    elif mode == "individual":
        tenure.subagent_id = None
        tenure.sub_agent_name = None
    else:
        tenure.subagent_id = None
        tenure.sub_agent_name = None


def _ensure_business_customer_linked(
    db: Session,
    tenure: InsuranceTenure,
    vehicle: TrackedVehicle | None,
) -> CustomerAccount | None:
    cust = tenure.customer or (db.get(CustomerAccount, tenure.customer_id) if tenure.customer_id else None)
    if cust is not None:
        return cust
    if not is_corporate_entity(tenure.customer_name, None):
        return None
    from app.services.customer_account_service import resolve_or_create_customer

    cust, _ = resolve_or_create_customer(db, raw_name=tenure.customer_name, raw_id=None)
    if cust:
        tenure.customer_id = cust.id
        if vehicle and not vehicle.customer_id:
            vehicle.customer_id = cust.id
    return cust


def assign_tenure_subagent(
    db: Session,
    tenure_id: str,
    *,
    mode: str,
    subagent_id: str | None = None,
    scope: str = "auto",
) -> dict[str, Any]:
    """Assign subagent (or individual / unassigned) on a tenure, vehicle, or whole company."""
    norm_mode = normalize_subagent_mode(mode)
    sa = _resolve_active_subagent(db, norm_mode, subagent_id)

    tenure = db.scalar(
        select(InsuranceTenure)
        .options(
            selectinload(InsuranceTenure.tracked_vehicle),
            selectinload(InsuranceTenure.customer).selectinload(CustomerAccount.subagent),
            selectinload(InsuranceTenure.subagent),
        )
        .where(InsuranceTenure.id == tenure_id, InsuranceTenure.deleted_at.is_(None))
    )
    if not tenure:
        raise AppError("Tenure not found.", 404)

    veh = tenure.tracked_vehicle or (
        db.get(TrackedVehicle, tenure.tracked_vehicle_id) if tenure.tracked_vehicle_id else None
    )
    cust = _ensure_business_customer_linked(db, tenure, veh)
    is_biz = is_business_customer(cust, tenure.customer_name)

    req_scope = (scope or "auto").strip().lower()
    if req_scope not in {"auto", "company", "vehicle", "tenure"}:
        raise AppError(f"Invalid assignment scope '{scope}'.", 422)

    if req_scope == "auto":
        if is_biz and cust is not None:
            effective_scope = "company"
        else:
            effective_scope = "vehicle"
    else:
        effective_scope = req_scope

    updated_tenures = 0
    updated_vehicles = 0

    if effective_scope == "company" and cust is not None:
        cust.subagent_mode = norm_mode
        cust.subagent_id = sa.id if sa else None

        company_vehicles = list(
            db.scalars(select(TrackedVehicle).where(TrackedVehicle.customer_id == cust.id)).all()
        )
        veh_ids = [v.id for v in company_vehicles]
        for v in company_vehicles:
            v.subagent_mode = norm_mode
            v.subagent_id = sa.id if sa else None
            updated_vehicles += 1

        tenure_filter = (
            or_(
                InsuranceTenure.customer_id == cust.id,
                InsuranceTenure.tracked_vehicle_id.in_(veh_ids),
                InsuranceTenure.id == tenure.id,
            )
            if veh_ids
            else or_(InsuranceTenure.customer_id == cust.id, InsuranceTenure.id == tenure.id)
        )
        company_tenures = list(
            db.scalars(
                select(InsuranceTenure).where(
                    tenure_filter,
                    InsuranceTenure.deleted_at.is_(None),
                    InsuranceTenure.is_discarded.is_(False),
                )
            ).all()
        )
        for ct in company_tenures:
            is_open = (
                ct.stage not in CLOSED_TENURE_STAGES
                and ct.status not in ("hit", "miss")
                and ct.covernote_session_id is None
            )
            if ct.id == tenure.id or is_open or ct.subagent_mode == "unassigned":
                _apply_assignment_to_tenure(ct, norm_mode, sa)
                updated_tenures += 1
    elif effective_scope == "tenure":
        _apply_assignment_to_tenure(tenure, norm_mode, sa)
        updated_tenures = 1
    else:
        _apply_assignment_to_tenure(tenure, norm_mode, sa)
        updated_tenures = 1
        if cust is not None and not is_biz:
            cust.subagent_mode = norm_mode
            cust.subagent_id = sa.id if sa else None
        if veh is not None:
            veh.subagent_mode = norm_mode
            veh.subagent_id = sa.id if sa else None
            updated_vehicles = 1
            sibling_open = list(
                db.scalars(
                    select(InsuranceTenure).where(
                        InsuranceTenure.tracked_vehicle_id == veh.id,
                        InsuranceTenure.id != tenure.id,
                        InsuranceTenure.deleted_at.is_(None),
                        InsuranceTenure.is_discarded.is_(False),
                        InsuranceTenure.subagent_mode == "unassigned",
                        InsuranceTenure.covernote_session_id.is_(None),
                    )
                ).all()
            )
            for st in sibling_open:
                _apply_assignment_to_tenure(st, norm_mode, sa)
                updated_tenures += 1

    tenure.last_activity_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(tenure)
    if cust is not None:
        db.refresh(cust)
    if veh is not None:
        db.refresh(veh)

    comp_count = 0
    if cust is not None and is_biz:
        comp_count = int(
            db.scalar(
                select(func.count(TrackedVehicle.id)).where(TrackedVehicle.customer_id == cust.id)
            )
            or 0
        )

    sub_map = {sa.id: sa} if sa else None
    serialized = serialize_subagent_assignment(
        tenure,
        veh,
        cust,
        company_vehicles_count=comp_count,
        subagent_map=sub_map,
    )
    return {
        "ok": True,
        "tenure_id": tenure.id,
        "updated_tenures_count": updated_tenures,
        "updated_vehicles_count": updated_vehicles,
        "subagent": serialized,
    }


def assign_company_subagent(
    db: Session,
    customer_id: str,
    *,
    mode: str,
    subagent_id: str | None = None,
) -> dict[str, Any]:
    """Assign a subagent (or individual / unassigned) across all cars of a corporate CustomerAccount."""
    norm_mode = normalize_subagent_mode(mode)
    sa = _resolve_active_subagent(db, norm_mode, subagent_id)

    cust = db.get(CustomerAccount, customer_id)
    if not cust:
        raise AppError("Company account not found.", 404)

    cust.subagent_mode = norm_mode
    cust.subagent_id = sa.id if sa else None

    vehicles = list(
        db.scalars(select(TrackedVehicle).where(TrackedVehicle.customer_id == cust.id)).all()
    )
    veh_ids = [v.id for v in vehicles]
    for v in vehicles:
        v.subagent_mode = norm_mode
        v.subagent_id = sa.id if sa else None

    tenure_filter = (
        or_(InsuranceTenure.customer_id == cust.id, InsuranceTenure.tracked_vehicle_id.in_(veh_ids))
        if veh_ids
        else (InsuranceTenure.customer_id == cust.id)
    )
    tenures = list(
        db.scalars(
            select(InsuranceTenure).where(
                tenure_filter,
                InsuranceTenure.deleted_at.is_(None),
                InsuranceTenure.is_discarded.is_(False),
            )
        ).all()
    )
    updated_tenures = 0
    for t in tenures:
        is_open = (
            t.stage not in CLOSED_TENURE_STAGES
            and t.status not in ("hit", "miss")
            and t.covernote_session_id is None
        )
        if is_open or t.subagent_mode == "unassigned":
            _apply_assignment_to_tenure(t, norm_mode, sa)
            updated_tenures += 1

    db.commit()
    return {
        "ok": True,
        "customer_id": cust.id,
        "mode": norm_mode,
        "subagent_id": sa.id if sa else None,
        "subagent_name": sa.name if sa else None,
        "whatsapp_number": (sa.whatsapp_number or sa.phone) if sa else None,
        "updated_vehicles_count": len(vehicles),
        "updated_tenures_count": updated_tenures,
    }


def inherit_subagent_for_new_tenure(
    db: Session,
    *,
    tenure: InsuranceTenure,
    vehicle: TrackedVehicle | None = None,
    customer: CustomerAccount | None = None,
    prev_tenure: InsuranceTenure | None = None,
) -> None:
    """Apply deterministic Subagent inheritance when creating or attaching an unassigned tenure.

    Priority:
      1. Vehicle default (`TrackedVehicle.subagent_mode` != 'unassigned')
      2. Corporate/Business company default (`CustomerAccount.subagent_mode` != 'unassigned')
      3. Previous tenure (`prev_tenure.subagent_mode` != 'unassigned')
    """
    current_mode = resolve_effective_mode(
        getattr(tenure, "subagent_mode", None),
        getattr(tenure, "subagent_id", None),
        getattr(tenure, "sub_agent_name", None),
    )
    if current_mode != "unassigned":
        return

    chosen_mode = "unassigned"
    chosen_subagent_id: str | None = None
    chosen_name: str | None = None

    if vehicle is not None:
        v_mode = resolve_effective_mode(vehicle.subagent_mode, vehicle.subagent_id, None)
        if v_mode != "unassigned":
            chosen_mode = v_mode
            chosen_subagent_id = vehicle.subagent_id

    if chosen_mode == "unassigned" and customer is not None and is_business_customer(customer, tenure.customer_name):
        c_mode = resolve_effective_mode(customer.subagent_mode, customer.subagent_id, None)
        if c_mode != "unassigned":
            chosen_mode = c_mode
            chosen_subagent_id = customer.subagent_id
            if vehicle is not None and resolve_effective_mode(vehicle.subagent_mode, vehicle.subagent_id, None) == "unassigned":
                vehicle.subagent_mode = c_mode
                vehicle.subagent_id = customer.subagent_id if c_mode == "subagent" else None

    if chosen_mode == "unassigned" and prev_tenure is not None:
        p_mode = resolve_effective_mode(
            prev_tenure.subagent_mode,
            prev_tenure.subagent_id,
            prev_tenure.sub_agent_name,
        )
        if p_mode != "unassigned":
            chosen_mode = p_mode
            chosen_subagent_id = prev_tenure.subagent_id
            chosen_name = prev_tenure.sub_agent_name

    if chosen_mode == "unassigned":
        return

    sa = db.get(Subagent, chosen_subagent_id) if chosen_subagent_id else None
    if sa and getattr(sa, "deleted_at", None) is not None:
        return
    if chosen_mode == "subagent" and sa is not None:
        tenure.subagent_mode = "subagent"
        tenure.subagent_id = sa.id
        tenure.sub_agent_name = sa.name
    elif chosen_mode == "subagent" and chosen_name:
        tenure.subagent_mode = "subagent"
        tenure.subagent_id = None
        tenure.sub_agent_name = chosen_name
    elif chosen_mode in ("individual", "corporate"):
        tenure.subagent_mode = chosen_mode
        tenure.subagent_id = None
        tenure.sub_agent_name = None


def create_company_account(
    db: Session,
    *,
    name: str,
    id_number: str | None = None,
    phone: str | None = None,
    email: str | None = None,
    address: str | None = None,
    subagent_mode: str = "unassigned",
    subagent_id: str | None = None,
) -> CustomerAccount:
    """Create a corporate CustomerAccount (and optionally assign its company subagent)."""
    from app.services.customer_account_service import (
        find_customer_by_government_ids,
        find_customers_by_match_key,
    )
    from app.services.identity_normalization_service import (
        extract_dual_government_ids,
        normalize_display_name,
    )

    clean_name = normalize_display_name(name) or (name or "").strip().upper()
    if not clean_name:
        raise AppError("Company name is required.", 422)

    norm_mode = normalize_subagent_mode(subagent_mode)
    sa = _resolve_active_subagent(db, norm_mode, subagent_id)

    parsed = extract_dual_government_ids(id_number, customer_name=clean_name)
    norm_id = parsed["primary_id"]
    id_type = parsed["id_type"] if norm_id else "brn_new"
    eff_new_brn = parsed["new_brn"]
    eff_old_brn = parsed["old_brn"]

    if norm_id or eff_new_brn or eff_old_brn:
        existing = find_customer_by_government_ids(
            db,
            primary_id=norm_id or None,
            new_brn=eff_new_brn,
            old_brn=eff_old_brn,
        )
        if existing:
            raise AppError(f"Company with registration '{eff_new_brn or eff_old_brn or norm_id}' already exists ({existing.canonical_name}).", 409)
    name_dups = find_customers_by_match_key(db, clean_name)
    if name_dups:
        existing_nm = name_dups[0]
        raise AppError(f"Company '{existing_nm.canonical_name}' already exists.", 409)

    cust = CustomerAccount(
        id=new_id(),
        entity_type="corporate",
        id_type=id_type,
        id_number=norm_id or f"PENDING-{new_id()[:8].upper()}",
        new_brn=eff_new_brn,
        old_brn=eff_old_brn,
        canonical_name=clean_name,
        name_aliases=[name.strip()] if name and name.strip() else [],
        phone=(phone or "").strip() or None,
        email=(email or "").strip().lower() or None,
        address=(address or "").strip() or None,
        is_fleet=True,
        subagent_mode=norm_mode,
        subagent_id=sa.id if sa else None,
    )
    db.add(cust)
    db.commit()
    db.refresh(cust)
    return cust


def assign_vehicle_to_company(
    db: Session,
    *,
    vehicle_id: str,
    customer_id: str,
    inherit_company_subagent: bool = True,
) -> dict[str, Any]:
    """Assign a TrackedVehicle (e.g. a commercial vehicle) under a corporate CustomerAccount."""
    veh = db.get(TrackedVehicle, vehicle_id)
    if not veh:
        raise AppError("Vehicle not found.", 404)
    cust = db.get(CustomerAccount, customer_id)
    if not cust:
        raise AppError("Target company account not found.", 404)

    if cust.entity_type != "corporate":
        cust.entity_type = "corporate"
    cust.is_fleet = True
    veh.customer_id = cust.id

    comp_mode = resolve_effective_mode(cust.subagent_mode, cust.subagent_id, None)
    if inherit_company_subagent and comp_mode != "unassigned":
        veh.subagent_mode = comp_mode
        veh.subagent_id = cust.subagent_id

    sa = db.get(Subagent, cust.subagent_id) if (comp_mode == "subagent" and cust.subagent_id) else None

    tenures = list(
        db.scalars(
            select(InsuranceTenure).where(
                InsuranceTenure.tracked_vehicle_id == veh.id,
                InsuranceTenure.deleted_at.is_(None),
                InsuranceTenure.is_discarded.is_(False),
            )
        ).all()
    )
    updated_open_tenures = 0
    for t in tenures:
        t.customer_id = cust.id
        is_open = (
            t.stage not in CLOSED_TENURE_STAGES
            and t.status not in ("hit", "miss")
            and t.covernote_session_id is None
        )
        if is_open:
            t.customer_name = cust.canonical_name
            if inherit_company_subagent and comp_mode != "unassigned" and t.subagent_mode == "unassigned":
                _apply_assignment_to_tenure(t, comp_mode, sa)
                updated_open_tenures += 1

    db.commit()
    return {
        "ok": True,
        "vehicle_id": veh.id,
        "customer_id": cust.id,
        "company_name": cust.canonical_name,
        "updated_open_tenures": updated_open_tenures,
    }


def list_company_fleets(
    db: Session,
    *,
    search: str | None = None,
    subagent_filter: str | None = None,
    only_commercial: bool = False,
) -> dict[str, Any]:
    """Return corporate companies with their vehicles + any unlinked commercial vehicles."""
    subagents_by_id = {
        s.id: s
        for s in db.scalars(select(Subagent).where(Subagent.deleted_at.is_(None))).all()
    }

    all_customers = list(
        db.scalars(
            select(CustomerAccount).order_by(func.lower(CustomerAccount.canonical_name).asc())
        ).all()
    )
    all_vehicles = list(
        db.scalars(
            select(TrackedVehicle).order_by(func.upper(TrackedVehicle.vehicle_no).asc())
        ).all()
    )

    veh_ids = [v.id for v in all_vehicles]
    latest_tenure_by_veh: dict[str, InsuranceTenure] = {}
    if veh_ids:
        tenures = list(
            db.scalars(
                select(InsuranceTenure)
                .where(
                    InsuranceTenure.tracked_vehicle_id.in_(veh_ids),
                    InsuranceTenure.deleted_at.is_(None),
                    InsuranceTenure.is_discarded.is_(False),
                )
                .order_by(InsuranceTenure.coverage_end_date.desc(), InsuranceTenure.updated_at.desc())
            ).all()
        )
        for t in tenures:
            if t.tracked_vehicle_id not in latest_tenure_by_veh:
                latest_tenure_by_veh[t.tracked_vehicle_id] = t

    vehicles_by_cust: dict[str, list[TrackedVehicle]] = {}
    for v in all_vehicles:
        if v.customer_id:
            vehicles_by_cust.setdefault(v.customer_id, []).append(v)

    corporate_ids: set[str] = set()
    for c in all_customers:
        if is_business_customer(c, c.canonical_name):
            corporate_ids.add(c.id)

    # Also treat accounts that have >=1 commercial vehicle AND are corporate-ish, while surfacing individual-owned commercial cars as unlinked_commercial_vehicles
    unlinked_commercial: list[dict[str, Any]] = []
    cust_by_id = {c.id: c for c in all_customers}

    for v in all_vehicles:
        is_comm = is_commercial_tracked_vehicle(v)
        if not is_comm:
            continue
        owner_cust = cust_by_id.get(v.customer_id) if v.customer_id else None
        if owner_cust is None or owner_cust.id not in corporate_ids:
            lt = latest_tenure_by_veh.get(v.id)
            t_mode = resolve_effective_mode(
                lt.subagent_mode if lt else v.subagent_mode,
                lt.subagent_id if lt else v.subagent_id,
                lt.sub_agent_name if lt else None,
            )
            t_sub_id = lt.subagent_id if lt else v.subagent_id
            t_sub_name, _ = _subagent_name_for(t_sub_id, None, lt.sub_agent_name if lt else None, subagents_by_id)
            unlinked_commercial.append(
                {
                    "id": v.id,
                    "vehicle_no": v.vehicle_no or v.chassis_no or "Unregistered",
                    "car_brand": v.car_brand,
                    "car_model": v.car_model,
                    "vehicle_type": v.vehicle_type,
                    "engine_cc": v.engine_cc,
                    "manufacture_year": v.manufacture_year,
                    "current_customer_id": v.customer_id,
                    "current_customer_name": owner_cust.canonical_name if owner_cust else (lt.customer_name if lt else None),
                    "latest_tenure_id": lt.id if lt else None,
                    "latest_expiry_month": lt.expiry_month if lt else None,
                    "subagent_mode": t_mode,
                    "subagent_id": t_sub_id if t_mode == "subagent" else None,
                    "subagent_name": t_sub_name if t_mode == "subagent" else None,
                }
            )

    q = (search or "").strip().lower()
    sf = (subagent_filter or "").strip()

    companies_out: list[dict[str, Any]] = []
    for c in all_customers:
        if c.id not in corporate_ids:
            continue
        c_vehicles = vehicles_by_cust.get(c.id, [])
        comm_count = sum(1 for v in c_vehicles if is_commercial_tracked_vehicle(v))
        if only_commercial and comm_count == 0:
            continue

        comp_mode = resolve_effective_mode(c.subagent_mode, c.subagent_id, None)
        comp_sub_id = c.subagent_id if comp_mode == "subagent" else None
        comp_sub_name, comp_sub_wa = (
            _subagent_name_for(comp_sub_id, None, None, subagents_by_id)
            if comp_mode == "subagent"
            else (None, None)
        )

        if sf and sf != "all":
            if sf == "unassigned" and comp_mode != "unassigned":
                continue
            elif sf == "individual" and comp_mode != "individual":
                continue
            elif sf == "corporate" and comp_mode != "corporate":
                continue
            elif sf not in ("unassigned", "individual", "corporate") and comp_sub_id != sf:
                continue

        veh_items: list[dict[str, Any]] = []
        for v in c_vehicles:
            lt = latest_tenure_by_veh.get(v.id)
            is_comm = is_commercial_tracked_vehicle(v)
            if only_commercial and not is_comm:
                continue
            lt_mode = resolve_effective_mode(
                lt.subagent_mode if lt else v.subagent_mode,
                lt.subagent_id if lt else v.subagent_id,
                lt.sub_agent_name if lt else None,
            )
            lt_sub_id = (lt.subagent_id if lt else v.subagent_id) if lt_mode == "subagent" else None
            lt_sub_name, lt_sub_wa = (
                _subagent_name_for(lt_sub_id, None, lt.sub_agent_name if lt else None, subagents_by_id)
                if lt_mode == "subagent"
                else (None, None)
            )
            has_term_override = (
                comp_mode != "unassigned"
                and lt_mode != "unassigned"
                and (lt_mode != comp_mode or lt_sub_id != comp_sub_id)
            )
            veh_items.append(
                {
                    "id": v.id,
                    "vehicle_no": v.vehicle_no or v.chassis_no or "Unregistered",
                    "car_brand": v.car_brand,
                    "car_model": v.car_model,
                    "vehicle_type": v.vehicle_type,
                    "engine_cc": v.engine_cc,
                    "manufacture_year": v.manufacture_year,
                    "is_commercial": is_comm,
                    "latest_tenure_id": lt.id if lt else None,
                    "latest_expiry_month": lt.expiry_month if lt else None,
                    "latest_stage": lt.stage if lt else None,
                    "subagent_mode": lt_mode,
                    "subagent_id": lt_sub_id,
                    "subagent_name": lt_sub_name,
                    "subagent_whatsapp": lt_sub_wa,
                    "has_term_override": has_term_override,
                }
            )

        if q:
            haystack = " ".join(
                filter(
                    None,
                    [
                        c.canonical_name,
                        c.id_number,
                        comp_sub_name,
                        *(v["vehicle_no"] for v in veh_items),
                        *(v.get("car_model") or "" for v in veh_items),
                    ],
                )
            ).lower()
            if q not in haystack:
                continue

        companies_out.append(
            {
                "id": c.id,
                "name": c.canonical_name,
                "id_number": None if c.id_number.startswith("PENDING-") else c.id_number,
                "phone": c.phone,
                "email": c.email,
                "subagent_mode": comp_mode,
                "subagent_id": comp_sub_id,
                "subagent_name": comp_sub_name,
                "subagent_whatsapp": comp_sub_wa,
                "vehicles_count": len(c_vehicles),
                "commercial_vehicles_count": comm_count,
                "vehicles": veh_items,
            }
        )

    return {
        "companies": companies_out,
        "unlinked_commercial_vehicles": [
            u
            for u in unlinked_commercial
            if not q
            or q in " ".join(filter(None, [u["vehicle_no"], u.get("car_model"), u.get("current_customer_name")])).lower()
        ],
        "summary": {
            "total_companies": len(companies_out),
            "unassigned_companies": sum(1 for c in companies_out if c["subagent_mode"] == "unassigned"),
            "total_company_vehicles": sum(c["vehicles_count"] for c in companies_out),
            "total_commercial_vehicles": sum(c["commercial_vehicles_count"] for c in companies_out),
            "unlinked_commercial_count": len(unlinked_commercial),
        },
    }
