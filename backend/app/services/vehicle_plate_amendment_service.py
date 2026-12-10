"""Chassis-Anchored Vehicle Plate Lookup & Amendment Service.

Resolves physical vehicles primarily by chassis/VIN (`TrackedVehicle.chassis_no`),
validates manual and Malaysian special commemorative plates (e.g. MALAYSIA2026),
safely resolves plate collisions across physical chassis, records `VehiclePlateHistory`,
and propagates amended plates across tenures, drafts, activities, and client records.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.models.tables import (
    AIVerificationFinding,
    ClientRecord,
    InsuranceTenure,
    QuotationActivity,
    Session as SessionModel,
    TrackedVehicle,
    VehiclePlateHistory,
    new_id,
)
from app.services.insurance_tenure_service import record_vehicle_plate_history
from app.services.quotation_activity_service import log_quotation_activity
from app.services.vehicle_tracking_service import (
    _close_open_plate_history,
    _find_vehicle_by_chassis,
    _find_vehicles_by_plate,
    is_provisional_plate_value,
    is_valid_manual_plate,
    merge_tracked_vehicles,
    normalize_chassis_strict,
    normalize_plate,
)


def _set_field_value(fields: dict[str, Any], key: str, value: str) -> None:
    if key in fields and isinstance(fields[key], dict):
        fields[key] = {**fields[key], "value": value, "status": "ready", "message": ""}
    else:
        fields[key] = {"value": value, "status": "ready", "message": ""}


def _serialize_plate_history(rows: list[VehiclePlateHistory]) -> list[dict[str, Any]]:
    return [
        {
            "id": ph.id,
            "plate_no": ph.plate_no,
            "chassis_no": ph.chassis_no,
            "effective_from": ph.effective_from.isoformat() if ph.effective_from else None,
            "effective_to": ph.effective_to.isoformat() if ph.effective_to else None,
            "source_tenure_id": ph.source_tenure_id,
        }
        for ph in rows
    ]


def _resolve_lookup_vehicle(
    db: Session,
    *,
    chassis_no: str | None = None,
    query: str | None = None,
    tenure_id: str | None = None,
    tracked_vehicle_id: str | None = None,
) -> TrackedVehicle | None:
    norm_chassis = normalize_chassis_strict(chassis_no)
    if norm_chassis:
        tv = _find_vehicle_by_chassis(db, norm_chassis)
        if tv:
            return tv

    if tracked_vehicle_id and tracked_vehicle_id.strip():
        tv = db.get(TrackedVehicle, tracked_vehicle_id.strip())
        if tv:
            return tv

    if tenure_id and tenure_id.strip():
        tenure = db.get(InsuranceTenure, tenure_id.strip())
        if tenure and tenure.deleted_at is None:
            if tenure.tracked_vehicle_id:
                tv = db.get(TrackedVehicle, tenure.tracked_vehicle_id)
                if tv:
                    return tv
            t_chassis = normalize_chassis_strict(tenure.vehicle_no)
            if t_chassis:
                tv = _find_vehicle_by_chassis(db, t_chassis)
                if tv:
                    return tv
            t_plate = normalize_plate(tenure.vehicle_no)
            if t_plate and not is_provisional_plate_value(tenure.vehicle_no):
                matches = _find_vehicles_by_plate(db, t_plate)
                if matches:
                    return matches[0]

    q_clean = (query or "").strip()
    if not q_clean:
        return None

    q_chassis = normalize_chassis_strict(q_clean)
    if q_chassis:
        tv = _find_vehicle_by_chassis(db, q_chassis)
        if tv:
            return tv

    q_plate = normalize_plate(q_clean)
    if q_plate and not is_provisional_plate_value(q_clean):
        matches = _find_vehicles_by_plate(db, q_plate)
        if matches:
            return matches[0]
        ph_row = db.scalar(
            select(VehiclePlateHistory)
            .where(func.upper(VehiclePlateHistory.plate_no) == q_plate)
            .order_by(VehiclePlateHistory.effective_from.desc())
        )
        if ph_row:
            return db.get(TrackedVehicle, ph_row.tracked_vehicle_id)

    return None


def lookup_vehicle_by_chassis(
    db: Session,
    *,
    chassis_no: str | None = None,
    query: str | None = None,
    tenure_id: str | None = None,
    tracked_vehicle_id: str | None = None,
) -> dict[str, Any]:
    """Look up a physical vehicle and all linked tenures/plate history anchored by chassis number."""
    tv = _resolve_lookup_vehicle(
        db,
        chassis_no=chassis_no,
        query=query,
        tenure_id=tenure_id,
        tracked_vehicle_id=tracked_vehicle_id,
    )
    if not tv:
        return {"found": False, "vehicle": None, "plate_history": [], "tenures": []}

    plate_history = list(
        db.scalars(
            select(VehiclePlateHistory)
            .where(VehiclePlateHistory.tracked_vehicle_id == tv.id)
            .order_by(VehiclePlateHistory.effective_from.desc())
        ).all()
    )
    tenures = list(
        db.scalars(
            select(InsuranceTenure)
            .where(
                InsuranceTenure.tracked_vehicle_id == tv.id,
                InsuranceTenure.deleted_at.is_(None),
            )
            .order_by(InsuranceTenure.coverage_start_date.desc())
        ).all()
    )

    return {
        "found": True,
        "vehicle": {
            "id": tv.id,
            "vehicle_no": tv.vehicle_no,
            "chassis_no": tv.chassis_no,
            "engine_no": tv.engine_no,
            "car_brand": tv.car_brand,
            "car_model": tv.car_model,
            "engine_cc": tv.engine_cc,
            "manufacture_year": tv.manufacture_year,
            "is_provisional": bool(tv.is_provisional),
            "current_owner_name": tv.current_owner_name,
        },
        "plate_history": _serialize_plate_history(plate_history),
        "tenures": [
            {
                "id": t.id,
                "vehicle_no": t.vehicle_no,
                "customer_name": t.customer_name,
                "stage": t.stage,
                "status": t.status,
                "coverage_start_date": t.coverage_start_date.isoformat() if t.coverage_start_date else None,
                "coverage_end_date": t.coverage_end_date.isoformat() if t.coverage_end_date else None,
                "expiry_month": t.expiry_month,
                "is_covernote_issued": bool(t.covernote_session_id),
            }
            for t in tenures
        ],
    }


def _resolve_plate_collisions(
    db: Session,
    tv: TrackedVehicle,
    norm_plate: str,
) -> tuple[TrackedVehicle, list[dict[str, Any]], list[str]]:
    """Detach another physical chassis holding `norm_plate` or merge same/unanchored duplicates."""
    matches = [m for m in _find_vehicles_by_plate(db, norm_plate) if m.id != tv.id]
    detached_vehicles: list[dict[str, Any]] = []
    merged_vehicle_ids: list[str] = []
    tv_chassis = normalize_chassis_strict(tv.chassis_no)

    for other in matches:
        other_chassis = normalize_chassis_strict(other.chassis_no)
        if other_chassis and tv_chassis and other_chassis != tv_chassis:
            _close_open_plate_history(db, other.id)
            other.vehicle_no = None
            other.is_provisional = True
            open_other_tenures = list(
                db.scalars(
                    select(InsuranceTenure).where(
                        InsuranceTenure.tracked_vehicle_id == other.id,
                        InsuranceTenure.deleted_at.is_(None),
                        InsuranceTenure.covernote_session_id.is_(None),
                        or_(InsuranceTenure.stage.is_(None), InsuranceTenure.stage != "Close - Win"),
                    )
                ).all()
            )
            open_other_tids = [ot.id for ot in open_other_tenures]
            for ot in open_other_tenures:
                ot.vehicle_no = "N/A"
            if open_other_tids:
                other_sessions = list(
                    db.scalars(
                        select(SessionModel).where(
                            SessionModel.tenure_id.in_(open_other_tids),
                            SessionModel.is_test.is_(False),
                        )
                    ).all()
                )
                for os_row in other_sessions:
                    if os_row.draft and isinstance(os_row.draft.fields, dict):
                        f_oth = dict(os_row.draft.fields)
                        _set_field_value(f_oth, "vehicle_no", "N/A")
                        for alias in ("registration_no", "veh_reg_no"):
                            if alias in f_oth:
                                _set_field_value(f_oth, alias, "N/A")
                        os_row.draft.fields = f_oth
                        flag_modified(os_row.draft, "fields")
                        if isinstance(os_row.draft.scalar_decisions, dict) and "vehicle_no" in os_row.draft.scalar_decisions:
                            sd_oth = dict(os_row.draft.scalar_decisions)
                            sd_oth.pop("vehicle_no", None)
                            os_row.draft.scalar_decisions = sd_oth
                            flag_modified(os_row.draft, "scalar_decisions")
                        os_row.draft.revision = (os_row.draft.revision or 1) + 1
            db.flush()
            detached_vehicles.append(
                {
                    "vehicle_id": other.id,
                    "chassis_no": other_chassis,
                    "fallback_vehicle_no": "N/A",
                }
            )
        else:
            tv = merge_tracked_vehicles(db, tv, other)
            merged_vehicle_ids.append(other.id)

    return tv, detached_vehicles, merged_vehicle_ids


def _select_tenures_to_update(
    all_tenures: list[InsuranceTenure],
    *,
    mode: Literal["correction", "interchange"],
    anchor_tenure: InsuranceTenure | None,
) -> tuple[list[InsuranceTenure], int]:
    """Select tenures eligible for plate update based on amendment mode."""
    if mode == "correction":
        return list(all_tenures), 0

    anchor_start = anchor_tenure.coverage_start_date if anchor_tenure else None
    to_update: list[InsuranceTenure] = []
    preserved_count = 0
    for t in all_tenures:
        if anchor_tenure and t.id == anchor_tenure.id:
            to_update.append(t)
            continue
        is_closed_past = t.stage == "Close - Win" or bool(t.covernote_session_id)
        if not is_closed_past:
            to_update.append(t)
            continue
        if (
            anchor_start is not None
            and t.coverage_start_date is not None
            and t.coverage_start_date >= anchor_start
        ):
            to_update.append(t)
        else:
            preserved_count += 1
    return to_update, preserved_count


def _propagate_amended_plate_to_sessions(
    db: Session,
    *,
    tv: TrackedVehicle,
    norm_plate: str,
    tenures_to_update: list[InsuranceTenure],
    mode: Literal["correction", "interchange"],
    old_plate: str | None,
    notes: str | None,
    user_id: str | None,
) -> int:
    tenure_ids = [t.id for t in tenures_to_update]
    conditions: list[Any] = []
    if tenure_ids:
        conditions.append(SessionModel.tenure_id.in_(tenure_ids))
    if mode == "correction":
        conditions.append(SessionModel.tracked_vehicle_id == tv.id)

    if not conditions:
        return 0

    sessions = list(
        db.scalars(
            select(SessionModel).where(
                or_(*conditions),
                SessionModel.is_test.is_(False),
            )
        ).all()
    )
    updated_session_ids: list[str] = []
    latest_session: SessionModel | None = None
    norm_chassis = normalize_chassis_strict(tv.chassis_no)

    for s in sessions:
        if latest_session is None or (
            s.created_at and latest_session.created_at and s.created_at > latest_session.created_at
        ):
            latest_session = s
        if s.tracked_vehicle_id != tv.id:
            s.tracked_vehicle_id = tv.id
        if s.draft and isinstance(s.draft.fields, dict):
            f = dict(s.draft.fields)
            _set_field_value(f, "vehicle_no", norm_plate)
            for alias in ("registration_no", "veh_reg_no"):
                if alias in f:
                    _set_field_value(f, alias, norm_plate)
            if norm_chassis:
                _set_field_value(f, "chassis_no", norm_chassis)
                if "chassis_number" in f:
                    _set_field_value(f, "chassis_number", norm_chassis)
            s.draft.fields = f
            flag_modified(s.draft, "fields")
            if isinstance(s.draft.scalar_decisions, dict) and "vehicle_no" in s.draft.scalar_decisions:
                sd = dict(s.draft.scalar_decisions)
                sd.pop("vehicle_no", None)
                s.draft.scalar_decisions = sd
                flag_modified(s.draft, "scalar_decisions")
            if isinstance(s.draft.display_options, dict) and isinstance(
                s.draft.display_options.get("ledger_plate_mismatch"), dict
            ):
                opts = dict(s.draft.display_options)
                mm = dict(opts["ledger_plate_mismatch"])
                ext_p = normalize_plate(mm.get("extracted_plate") or "")
                mm_fields = list(mm.get("mismatched_fields") or [])
                non_plate_mm = [
                    m
                    for m in mm_fields
                    if isinstance(m, dict)
                    and str(m.get("field") or "").strip().lower() not in {"plate no", "vehicle_no", "plate"}
                ]
                if (norm_plate != "N/A" and ext_p and ext_p == normalize_plate(norm_plate)) or (
                    mode == "correction" and not non_plate_mm
                ):
                    opts.pop("ledger_plate_mismatch", None)
                else:
                    mm["ledger_plate"] = norm_plate
                    if norm_plate != "N/A" and ext_p and ext_p == normalize_plate(norm_plate):
                        mm["mismatched_fields"] = non_plate_mm
                    opts["ledger_plate_mismatch"] = mm
                s.draft.display_options = opts
                flag_modified(s.draft, "display_options")
            s.draft.revision = (s.draft.revision or 1) + 1
            updated_session_ids.append(s.id)

    finding_conditions: list[Any] = []
    if tenure_ids:
        finding_conditions.append(AIVerificationFinding.tenure_id.in_(tenure_ids))
    if updated_session_ids:
        finding_conditions.append(AIVerificationFinding.session_id.in_(updated_session_ids))
    if finding_conditions:
        now_res = datetime.now(timezone.utc)
        open_plate_findings = list(
            db.scalars(
                select(AIVerificationFinding).where(
                    AIVerificationFinding.status == "open",
                    AIVerificationFinding.conflict_type == "plate_mismatch",
                    or_(*finding_conditions),
                )
            ).all()
        )
        for pf in open_plate_findings:
            pf.status = "resolved"
            pf.resolution_action = "plate_amended"
            pf.resolved_at = now_res
            if user_id:
                pf.resolved_by_id = user_id

    if updated_session_ids:
        db.execute(
            update(QuotationActivity)
            .where(QuotationActivity.session_id.in_(updated_session_ids))
            .values(vehicle_no=norm_plate)
            .execution_options(synchronize_session=False)
        )
        db.execute(
            update(ClientRecord)
            .where(ClientRecord.session_id.in_(updated_session_ids))
            .values(vehicle_no=norm_plate)
            .execution_options(synchronize_session=False)
        )

    if latest_session is not None:
        summary = (
            f"Plate amended ({mode}) for chassis {tv.chassis_no or 'N/A'}: "
            f"{old_plate or 'N/A'} -> {norm_plate}"
        )
        if notes and notes.strip():
            summary = f"{summary} ({notes.strip()})"
        log_quotation_activity(
            db,
            session_id=latest_session.id,
            action_type="plate_amended",
            user_id=user_id,
            summary=summary,
            notes=notes.strip() if notes and notes.strip() else None,
        )

    return len(updated_session_ids)


def amend_vehicle_plate_by_chassis(
    db: Session,
    *,
    new_plate: str,
    chassis_no: str | None = None,
    tracked_vehicle_id: str | None = None,
    tenure_id: str | None = None,
    mode: Literal["correction", "interchange"] = "correction",
    notes: str | None = None,
    user_id: str | None = None,
) -> dict[str, Any]:
    """Amend a vehicle's plate number anchored strictly on its physical chassis_no."""
    if mode not in ("correction", "interchange"):
        raise ValueError("Invalid amendment mode. Use 'correction' or 'interchange'.")

    if chassis_no and chassis_no.strip() and normalize_chassis_strict(chassis_no) is None:
        raise ValueError("Invalid chassis number format (must be at least 8 alphanumeric characters).")

    raw_new_plate = (new_plate or "").strip()
    is_unplating = not raw_new_plate or is_provisional_plate_value(raw_new_plate)

    if not is_unplating:
        valid, err_msg = is_valid_manual_plate(raw_new_plate, chassis_no=chassis_no)
        if not valid:
            raise ValueError(err_msg or "Invalid vehicle plate number.")
        norm_plate = normalize_plate(raw_new_plate)
    else:
        norm_plate = None
    norm_chassis = normalize_chassis_strict(chassis_no)

    tv_by_chassis = _find_vehicle_by_chassis(db, norm_chassis) if norm_chassis else None
    anchor_tenure = db.get(InsuranceTenure, tenure_id.strip()) if (tenure_id and tenure_id.strip()) else None
    if anchor_tenure and anchor_tenure.deleted_at is not None:
        anchor_tenure = None

    tv_ctx: TrackedVehicle | None = None
    if tracked_vehicle_id and tracked_vehicle_id.strip():
        tv_ctx = db.get(TrackedVehicle, tracked_vehicle_id.strip())
    elif anchor_tenure is not None:
        if anchor_tenure.tracked_vehicle_id:
            tv_ctx = db.get(TrackedVehicle, anchor_tenure.tracked_vehicle_id)
        if tv_ctx is None and anchor_tenure.vehicle_no:
            t_chassis = normalize_chassis_strict(anchor_tenure.vehicle_no)
            if t_chassis:
                tv_ctx = _find_vehicle_by_chassis(db, t_chassis)
            elif not is_provisional_plate_value(anchor_tenure.vehicle_no):
                tv_ctx = (_find_vehicles_by_plate(db, normalize_plate(anchor_tenure.vehicle_no)) or [None])[0]

    if tv_ctx is not None:
        ctx_chassis = normalize_chassis_strict(tv_ctx.chassis_no)
        if ctx_chassis and norm_chassis and ctx_chassis != norm_chassis:
            raise ValueError(
                f"Chassis mismatch: this vehicle record has chassis {ctx_chassis}, not {norm_chassis}."
            )

    resolved_chassis = (
        norm_chassis
        or (normalize_chassis_strict(tv_by_chassis.chassis_no) if tv_by_chassis else None)
        or (normalize_chassis_strict(tv_ctx.chassis_no) if tv_ctx else None)
    )
    if not is_unplating:
        valid2, err_msg2 = is_valid_manual_plate(raw_new_plate, chassis_no=resolved_chassis)
        if not valid2:
            raise ValueError(err_msg2 or "Invalid vehicle plate number.")

    if tv_by_chassis is not None and tv_ctx is not None and tv_by_chassis.id != tv_ctx.id:
        tv = merge_tracked_vehicles(db, tv_by_chassis, tv_ctx)
    else:
        tv = tv_by_chassis or tv_ctx

    if tv is None and anchor_tenure is not None:
        tv = TrackedVehicle(
            id=new_id(),
            vehicle_no=None,
            is_provisional=True,
            chassis_no=norm_chassis,
            customer_id=anchor_tenure.customer_id,
        )
        db.add(tv)
        db.flush()

    if tv is None:
        raise ValueError("Vehicle not found for the provided chassis number.")

    if norm_chassis and not normalize_chassis_strict(tv.chassis_no):
        tv.chassis_no = norm_chassis

    if anchor_tenure is not None and anchor_tenure.tracked_vehicle_id != tv.id:
        anchor_tenure.tracked_vehicle = tv
        anchor_tenure.tracked_vehicle_id = tv.id

    old_plate = tv.vehicle_no
    now_utc = datetime.now(timezone.utc)
    if is_unplating:
        detached_vehicles = []
        merged_vehicle_ids = []
        if old_plate and not is_provisional_plate_value(old_plate):
            _close_open_plate_history(db, tv.id)
        tv.vehicle_no = None
        tv.is_provisional = True
        db.flush()
    else:
        assert norm_plate is not None
        tv, detached_vehicles, merged_vehicle_ids = _resolve_plate_collisions(db, tv, norm_plate)
        tv.vehicle_no = norm_plate
        tv.is_provisional = False
        db.flush()

        if (
            mode == "interchange"
            and old_plate
            and normalize_plate(old_plate) != norm_plate
            and normalize_plate(old_plate) != normalize_chassis_strict(tv.chassis_no)
            and not is_provisional_plate_value(old_plate)
        ):
            has_old_history = db.scalar(
                select(VehiclePlateHistory.id).where(
                    VehiclePlateHistory.tracked_vehicle_id == tv.id,
                    func.upper(VehiclePlateHistory.plate_no) == normalize_plate(old_plate),
                )
            )
            if not has_old_history:
                db.add(
                    VehiclePlateHistory(
                        id=new_id(),
                        tracked_vehicle_id=tv.id,
                        chassis_no=normalize_chassis_strict(tv.chassis_no),
                        plate_no=normalize_plate(old_plate),
                        effective_from=tv.created_at or now_utc,
                        effective_to=now_utc,
                        source_tenure_id=tenure_id,
                    )
                )
                db.flush()

        record_vehicle_plate_history(
            db,
            tracked_vehicle=tv,
            new_plate=norm_plate,
            source_tenure_id=tenure_id,
            effective_at=now_utc,
            allow_manual=True,
        )

    display_plate_val = norm_plate if norm_plate else "N/A"
    all_tenures = list(
        db.scalars(
            select(InsuranceTenure).where(
                InsuranceTenure.tracked_vehicle_id == tv.id,
                InsuranceTenure.deleted_at.is_(None),
            )
        ).all()
    )
    tenures_to_update, preserved_count = _select_tenures_to_update(
        all_tenures, mode=mode, anchor_tenure=anchor_tenure
    )
    for t in tenures_to_update:
        t.vehicle_no = display_plate_val

    updated_sessions_count = _propagate_amended_plate_to_sessions(
        db,
        tv=tv,
        norm_plate=display_plate_val,
        tenures_to_update=tenures_to_update,
        mode=mode,
        old_plate=old_plate,
        notes=notes,
        user_id=user_id,
    )
    db.flush()

    plate_history = list(
        db.scalars(
            select(VehiclePlateHistory)
            .where(VehiclePlateHistory.tracked_vehicle_id == tv.id)
            .order_by(VehiclePlateHistory.effective_from.desc())
        ).all()
    )

    warning = None
    if not normalize_chassis_strict(tv.chassis_no):
        warning = "Chassis number is not recorded on this vehicle yet; add chassis number to anchor future renewals."

    return {
        "success": True,
        "mode": mode,
        "old_plate": old_plate or "N/A",
        "new_plate": display_plate_val,
        "chassis_no": tv.chassis_no,
        "tracked_vehicle_id": tv.id,
        "updated_tenure_ids": [t.id for t in tenures_to_update],
        "updated_tenures_count": len(tenures_to_update),
        "updated_sessions_count": updated_sessions_count,
        "preserved_historical_tenures_count": preserved_count,
        "detached_vehicles": detached_vehicles,
        "merged_vehicle_ids": merged_vehicle_ids,
        "plate_history": _serialize_plate_history(plate_history),
        "warning": warning,
    }
