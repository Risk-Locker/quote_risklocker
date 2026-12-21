"""Insurance Tenure Service.

Manages the core lifecycle of motor insurance tenures:
- Identifies and groups quotations by customer, vehicle, and 1-year coverage window.
- Computes deterministic quotation content hashes for zero-change deduplication.
- Progresses insurer quotation versions (v1 -> v2) when modifications occur.
- Compiles the timeline ledger (sourced insurer quotes, generated RL quotes, sent tracking, hit/miss).
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from dateutil.relativedelta import relativedelta
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.domain.motor.money import ZERO, q2, to_decimal

from app.models.enums import AccountStatus
from app.models.tables import (
    CustomerAccount,
    InsuranceCompany,
    InsuranceTenure,
    QuotationActivity,
    QuotationDraft,
    Session as SessionModel,
    TenureComparisonEntry,
    TrackedVehicle,
    User,
    VehicleOwnership,
    VehiclePlateHistory,
    new_id,
)
from app.services.vehicle_tracking_service import (
    is_provisional_plate_value,
    is_unplated_or_provisional,
    is_valid_malaysian_plate,
    is_valid_manual_plate,
    normalize_chassis_strict,
    normalize_engine_strict,
    normalize_plate,
    parse_date_safe,
    resolve_or_create_vehicle_record,
)


def normalize_chassis(chassis: str | None) -> str:
    """Normalize a vehicle chassis/VIN number to uppercase alphanumeric characters."""
    if not chassis:
        return ""
    return re.sub(r"[^A-Z0-9]", "", str(chassis).upper())


def is_valid_chassis(chassis: str | None) -> bool:
    """Return True when normalized chassis number has at least 8 alphanumeric characters."""
    return len(normalize_chassis(chassis)) >= 8


def record_vehicle_plate_history(
    db: Session,
    *,
    tracked_vehicle: TrackedVehicle,
    new_plate: str,
    source_tenure_id: str | None = None,
    effective_at: datetime | None = None,
    allow_manual: bool = False,
) -> VehiclePlateHistory | None:
    """Close any open plate history row when the plate changes and append a dated VehiclePlateHistory entry."""
    valid_plate = is_valid_malaysian_plate(new_plate) or (
        allow_manual and is_valid_manual_plate(new_plate, chassis_no=tracked_vehicle.chassis_no)[0]
    )
    if not valid_plate:
        return None
    norm_new = normalize_plate(new_plate)
    if not norm_new:
        return None
    now = effective_at or datetime.now(timezone.utc)

    open_rows = list(
        db.scalars(
            select(VehiclePlateHistory)
            .where(
                VehiclePlateHistory.tracked_vehicle_id == tracked_vehicle.id,
                VehiclePlateHistory.effective_to.is_(None),
            )
            .order_by(VehiclePlateHistory.effective_from.desc())
        ).all()
    )
    if open_rows and normalize_plate(open_rows[0].plate_no) == norm_new:
        if source_tenure_id and not open_rows[0].source_tenure_id:
            open_rows[0].source_tenure_id = source_tenure_id
        return open_rows[0]

    for row in open_rows:
        row.effective_to = now

    entry = VehiclePlateHistory(
        id=new_id(),
        tracked_vehicle_id=tracked_vehicle.id,
        chassis_no=normalize_chassis(tracked_vehicle.chassis_no) or None,
        plate_no=norm_new,
        effective_from=now,
        effective_to=None,
        source_tenure_id=source_tenure_id,
    )
    db.add(entry)
    db.flush()
    return entry


def compute_quotation_content_hash(
    fields: dict[str, Any] | None,
    benefits: list[Any] | None = None,
    costing: dict[str, Any] | None = None,
) -> str:
    """Compute a deterministic SHA-256 hash of core quotation figures and perils.

    Two quotes with identical price, sum insured, company, dates, and benefits
    yield the exact same hash, allowing 100% zero-change deduplication.
    """
    if not fields:
        return ""

    def _val(key: str) -> str:
        f = fields.get(key)
        if isinstance(f, dict):
            return str(f.get("value") or "").strip()
        return str(f or "").strip()

    def _clean_num(val_str: str) -> str:
        cleaned = re.sub(r"[^\d.]", "", val_str)
        if cleaned:
            return f"{q2(cleaned):.2f}"
        return val_str.lower().strip()

    norm_company = _val("insurance_company").lower()
    norm_plate = normalize_plate(_val("vehicle_no") or _val("vehicle_number"))
    norm_chassis = normalize_chassis(_val("chassis_no") or _val("chassis_number"))
    if is_unplated_or_provisional(norm_plate):
        norm_plate = f"NA:{norm_chassis}" if norm_chassis else "NA"
    norm_premium = _clean_num(_val("premium") or _val("insurance_premium"))
    norm_total = _clean_num(_val("total_amount") or _val("total_payable") or _val("final_payable"))
    norm_sum_insured = _clean_num(_val("sum_insured") or _val("coverage_amount"))
    norm_start = _val("cover_start_date") or _val("issue_date")
    norm_end = _val("cover_end_date") or _val("valid_until")

    # Normalized benefit identifiers and costs
    norm_benefits: list[str] = []
    if benefits:
        for b in benefits:
            if isinstance(b, dict):
                code = str(b.get("concept_code") or b.get("benefit_code") or b.get("title") or "").strip().lower()
                cost = _clean_num(str(b.get("cost") or b.get("price") or "0"))
                if code:
                    norm_benefits.append(f"{code}:{cost}")
            elif isinstance(b, str):
                norm_benefits.append(b.strip().lower())
    norm_benefits.sort()

    payload = {
        "company": norm_company,
        "plate": norm_plate,
        "premium": norm_premium,
        "total": norm_total,
        "sum_insured": norm_sum_insured,
        "start": norm_start,
        "end": norm_end,
        "benefits": norm_benefits,
    }
    raw_str = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(raw_str.encode("utf-8")).hexdigest()


def _calculate_policy_end_date(start_dt: datetime) -> datetime:
    """Calculate exact policy anniversary end date (1 calendar year minus 1 day).

    Leap-safe:
    - 2024-02-29 -> 2025-02-28
    - 2025-01-01 -> 2025-12-31
    - 2026-06-15 -> 2027-06-14
    """
    if start_dt.month == 2 and start_dt.day == 29:
        return start_dt.replace(year=start_dt.year + 1, month=2, day=28)
    return start_dt + relativedelta(years=1) - timedelta(days=1)


def _calculate_policy_start_date(end_dt: datetime) -> datetime:
    """Calculate policy start date given end date (1 calendar year minus 1 day prior)."""
    return end_dt - relativedelta(years=1) + timedelta(days=1)


def normalize_tenure_dates(
    start_date: datetime | str | None,
    end_date: datetime | str | None,
) -> tuple[datetime, datetime, str]:
    """Resolve normalized coverage start date, end date (+1 year), and expiry month.

    Example:
        Start 08/09/2026 -> End 07/09/2027 -> Expiry Month: '2027-09'
    """
    now = datetime.now(timezone.utc)
    start_dt: datetime | None = None
    end_dt: datetime | None = None

    if isinstance(start_date, datetime):
        start_dt = start_date
    elif isinstance(start_date, str):
        start_dt = parse_date_safe(start_date)

    if isinstance(end_date, datetime):
        end_dt = end_date
    elif isinstance(end_date, str):
        end_dt = parse_date_safe(end_date)

    # Ensure timezone awareness
    if start_dt and start_dt.tzinfo is None:
        start_dt = start_dt.replace(tzinfo=timezone.utc)
    if end_dt and end_dt.tzinfo is None:
        end_dt = end_dt.replace(tzinfo=timezone.utc)

    if start_dt and not end_dt:
        end_dt = _calculate_policy_end_date(start_dt)
    elif end_dt and not start_dt:
        start_dt = _calculate_policy_start_date(end_dt)
    elif not start_dt and not end_dt:
        start_dt = now
        end_dt = _calculate_policy_end_date(now)

    assert start_dt is not None
    assert end_dt is not None

    # Expiry month is anchored on policy end date (e.g. '2027-09')
    expiry_month = end_dt.strftime("%Y-%m")
    return start_dt, end_dt, expiry_month


def resolve_or_create_tenure(
    db: Session,
    *,
    vehicle_no: str,
    customer_name: str,
    start_date: datetime | str | None,
    end_date: datetime | str | None,
    tracked_vehicle_id: str | None = None,
    ownership_id: str | None = None,
    customer_id: str | None = None,
    chassis_no: str | None = None,
    engine_no: str | None = None,
    created_by_id: str | None = None,
) -> InsuranceTenure:
    """Find existing InsuranceTenure matching the vehicle and coverage dates or create one."""
    from app.extraction.candidate_finder import is_blocked_vehicle_field_value

    clean_v = (vehicle_no or "").strip()
    clean_chassis = (
        normalize_chassis(chassis_no)
        if (chassis_no and not is_blocked_vehicle_field_value(chassis_no))
        else ""
    )
    clean_engine = (
        re.sub(r"[^A-Z0-9]", "", str(engine_no).upper())
        if (engine_no and not is_blocked_vehicle_field_value(engine_no))
        else ""
    )
    if len(clean_engine) < 3:
        clean_engine = ""
    norm_plate = normalize_plate(clean_v) if clean_v else ""

    has_valid_plate = is_valid_malaysian_plate(clean_v) and not is_blocked_vehicle_field_value(clean_v)
    has_valid_chassis = len(clean_chassis) >= 8
    is_placeholder_plate = (
        (not norm_plate)
        or is_blocked_vehicle_field_value(clean_v)
        or norm_plate in ("UNPLATED", "UNKNOWN", "NEW", "NONE", "NA", "PENDING", "NOTSTATED", "CUBICCAPACITY")
        or norm_plate.startswith("CHASSIS")
        or norm_plate.startswith("ENGINE")
        or norm_plate.startswith("UNPLATED")
        or (not has_valid_plate and has_valid_chassis)
    )

    if has_valid_plate:
        primary_veh_no = norm_plate
    elif not is_placeholder_plate and norm_plate and not has_valid_chassis and norm_plate != clean_engine:
        primary_veh_no = norm_plate
    else:
        primary_veh_no = "N/A"

    start_dt, end_dt, expiry_month = normalize_tenure_dates(start_date, end_date)

    # 1. Resolve vehicle via unified 3-fingerprint identity engine (chassis, engine, plate)
    veh: TrackedVehicle | None = None
    if tracked_vehicle_id:
        veh = db.get(TrackedVehicle, tracked_vehicle_id)
    if not veh:
        veh = resolve_or_create_vehicle_record(
            db,
            vehicle_no=clean_v,
            chassis_no=clean_chassis or None,
            engine_no=clean_engine or None,
            customer_id=customer_id,
            record_plate_history=False,
        )
    else:
        if has_valid_plate and normalize_plate(veh.vehicle_no) != norm_plate:
            veh = resolve_or_create_vehicle_record(
                db,
                vehicle_no=norm_plate,
                chassis_no=clean_chassis or veh.chassis_no,
                engine_no=clean_engine or veh.engine_no,
                customer_id=customer_id,
                record_plate_history=False,
            )
        else:
            norm_c = normalize_chassis_strict(clean_chassis)
            norm_e = normalize_engine_strict(clean_engine)
            if norm_c and not normalize_chassis_strict(veh.chassis_no):
                veh.chassis_no = norm_c
            if norm_e and not normalize_engine_strict(veh.engine_no):
                veh.engine_no = norm_e
            if customer_id and not veh.customer_id:
                veh.customer_id = customer_id

    pending_plate_assignment = bool(has_valid_plate and veh and normalize_plate(veh.vehicle_no) == norm_plate)
    if veh and is_valid_malaysian_plate(veh.vehicle_no):
        primary_veh_no = normalize_plate(veh.vehicle_no)
        norm_plate = primary_veh_no
        has_valid_plate = True
    elif veh and veh.vehicle_no is None and (not primary_veh_no or is_placeholder_plate):
        primary_veh_no = "N/A"

    vehicle_id = veh.id if veh else new_id()

    # 2. Chronological calendar timeline matching for this vehicle (never match across unplated 'N/A' rows by plate)
    vehicle_match_clauses = [InsuranceTenure.tracked_vehicle_id == vehicle_id]
    if veh and is_valid_malaysian_plate(veh.vehicle_no):
        vehicle_match_clauses.append(InsuranceTenure.vehicle_no == veh.vehicle_no)
    if has_valid_plate and primary_veh_no and not is_unplated_or_provisional(primary_veh_no):
        vehicle_match_clauses.append(InsuranceTenure.vehicle_no == primary_veh_no)

    def _utc_dt(dt_val: datetime) -> datetime:
        return dt_val if dt_val.tzinfo else dt_val.replace(tzinfo=timezone.utc)

    def _is_sealed(cand: InsuranceTenure) -> bool:
        return bool(
            cand.covernote_session_id is not None
            or cand.stage == "Close - Win"
            or cand.status in ("hit", "bound")
        )

    def _is_open(cand: InsuranceTenure) -> bool:
        return not _is_sealed(cand) and cand.status not in ("miss", "lapsed")

    all_tenures = list(
        db.scalars(
            select(InsuranceTenure)
            .where(
                or_(*vehicle_match_clauses),
                InsuranceTenure.deleted_at.is_(None),
                InsuranceTenure.is_discarded == False,
                InsuranceTenure.status.notin_(["miss", "lapsed"]),
            )
            .order_by(InsuranceTenure.coverage_start_date.asc(), InsuranceTenure.created_at.desc())
        ).all()
    )

    existing_tenure: InsuranceTenure | None = None
    if all_tenures:
        first_t = all_tenures[0]
        first_start = _utc_dt(first_t.coverage_start_date)

        # Case B: Before earliest existing ledger L_0 (e.g. 4 Jun / 10 Apr 2024 vs 12 Jun 2024 -> same L_0;
        # >= 330 days earlier such as Jun 2023 or Jan 2001 -> new historical ledger behind L_0).
        if start_dt < first_start:
            if (first_start - start_dt).days < 330:
                existing_tenure = first_t
        else:
            matched: InsuranceTenure | None = None
            for idx, t in enumerate(all_tenures):
                t_start = _utc_dt(t.coverage_start_date)
                t_end = _utc_dt(t.coverage_end_date) if t.coverage_end_date else _calculate_policy_end_date(t_start)
                next_t = all_tenures[idx + 1] if idx + 1 < len(all_tenures) else None
                next_start = _utc_dt(next_t.coverage_start_date) if next_t else None

                # Case A1: Early renewal quote inside final 90 days before an already-created open renewal ledger next_t
                if next_t is not None and next_start is not None:
                    if _is_open(next_t) and (next_start - timedelta(days=90)) <= start_dt <= next_start:
                        matched = next_t
                        break

                # Case A2: Active cycle inside ledger t (open: < +300d after t_start; sealed: within +30d & before expiry-30d)
                is_sealed_t = _is_sealed(t)
                active_end_cutoff = (
                    (t_start + timedelta(days=30))
                    if is_sealed_t
                    else (t_start + timedelta(days=299))
                )
                if t_start <= start_dt <= active_end_cutoff:
                    if next_start is None or start_dt < next_start:
                        if not (is_sealed_t and (start_dt > t_start + timedelta(days=30) or start_dt > t_end - timedelta(days=30))):
                            matched = t
                            break

                # Case C: Gap between L_i and L_{i+1} (e.g. 20 Oct 2025 after 12 Jun 2025 before 29 Oct 2025 -> L_{i+1};
                # >= 330 days clearance before L_{i+1} with policy fitting inside gap -> new missing middle-year ledger)
                if next_t is not None and next_start is not None and start_dt <= next_start:
                    gap_to_next = (next_start - start_dt).days
                    if gap_to_next >= 330 and end_dt <= next_start + timedelta(days=15):
                        matched = None
                        break
                    matched = next_t
                    break

            existing_tenure = matched

    if existing_tenure:
        if veh and not existing_tenure.tracked_vehicle_id:
            existing_tenure.tracked_vehicle_id = veh.id
        is_closed_tenure = (
            existing_tenure.stage == "Close - Win"
            or existing_tenure.status == "hit"
            or bool(getattr(existing_tenure, "covernote_session_id", None))
        )
        # Never overwrite closed/past historical tenures when assigning/changing plates
        if not is_closed_tenure:
            if has_valid_plate and normalize_plate(existing_tenure.vehicle_no) != norm_plate:
                existing_tenure.vehicle_no = norm_plate
                pending_plate_assignment = True
            elif not is_valid_malaysian_plate(existing_tenure.vehicle_no) and existing_tenure.vehicle_no != "N/A":
                existing_tenure.vehicle_no = "N/A"
        if pending_plate_assignment and veh is not None and has_valid_plate:
            record_vehicle_plate_history(
                db,
                tracked_vehicle=veh,
                new_plate=norm_plate,
                source_tenure_id=existing_tenure.id,
            )
        # If customer name is real and more informative (or replacing a placeholder), update it
        clean_cname = (customer_name or "").strip()
        is_placeholder_cname = clean_cname.lower() in ("", "valued client", "unknown customer", "unknown")
        existing_cname = (existing_tenure.customer_name or "").strip()
        existing_is_placeholder = existing_cname.lower() in ("", "valued client", "unknown customer", "unknown")
        if clean_cname and not is_placeholder_cname and (existing_is_placeholder or len(clean_cname) > len(existing_cname)):
            existing_tenure.customer_name = clean_cname
        if ownership_id and not existing_tenure.ownership_id:
            existing_tenure.ownership_id = ownership_id
        if customer_id:
            if not existing_tenure.customer_id:
                existing_tenure.customer_id = customer_id
            elif existing_tenure.customer_id != customer_id:
                curr_t_cust = db.get(CustomerAccount, existing_tenure.customer_id)
                new_t_cust = db.get(CustomerAccount, customer_id)
                curr_t_id = str(getattr(curr_t_cust, "id_number", None) or "").strip().upper()
                new_t_id = str(getattr(new_t_cust, "id_number", None) or "").strip().upper()
                if (
                    curr_t_cust is not None
                    and new_t_cust is not None
                    and curr_t_id.startswith(("PENDING-", "AUTO-", "TEMP-"))
                    and new_t_id
                    and not new_t_id.startswith(("PENDING-", "AUTO-", "TEMP-"))
                ):
                    existing_tenure.customer_id = new_t_cust.id
                    existing_tenure.customer_name = new_t_cust.canonical_name
        if existing_tenure.is_projected:
            existing_tenure.is_projected = False
            if existing_tenure.status in ("upcoming", "untracked"):
                existing_tenure.status = "draft"
        from app.services.subagent_service import inherit_subagent_for_new_tenure
        cust_obj = db.get(CustomerAccount, existing_tenure.customer_id) if existing_tenure.customer_id else None
        inherit_subagent_for_new_tenure(
            db,
            tenure=existing_tenure,
            vehicle=veh,
            customer=cust_obj,
        )
        return existing_tenure

    # Priority 3: Look for previous active non-discarded tenure ending before start_dt to chain them
    prev_tenure = db.scalar(
        select(InsuranceTenure)
        .where(
            or_(*vehicle_match_clauses),
            InsuranceTenure.deleted_at.is_(None),
            InsuranceTenure.is_discarded == False,
            InsuranceTenure.coverage_end_date < start_dt,
        )
        .order_by(InsuranceTenure.coverage_end_date.desc())
        .limit(1)
    )
    prev_id = prev_tenure.id if prev_tenure else None
    chain_id = prev_tenure.tenure_chain_id if prev_tenure else new_id()
    delay_days = 0
    if prev_tenure:
        prev_end = prev_tenure.coverage_end_date if prev_tenure.coverage_end_date.tzinfo else prev_tenure.coverage_end_date.replace(tzinfo=timezone.utc)
        expected_start = prev_end + timedelta(days=1)
        delay_days = max(0, (start_dt - expected_start).days)

    from app.services.admin_service import get_runner_fee_default

    # 3. Create new InsuranceTenure
    effective_tenure_plate = (
        (veh.vehicle_no if (veh and veh.vehicle_no and not is_unplated_or_provisional(veh.vehicle_no)) else None)
        or (primary_veh_no if (primary_veh_no and not is_unplated_or_provisional(primary_veh_no)) else "N/A")
    )
    tenure = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=vehicle_id,
        ownership_id=ownership_id,
        customer_id=customer_id,
        vehicle_no=effective_tenure_plate,
        customer_name=customer_name.strip() or "Valued Client",
        coverage_start_date=start_dt,
        coverage_end_date=end_dt,
        expiry_month=expiry_month,
        status="draft",
        previous_tenure_id=prev_id,
        tenure_chain_id=chain_id,
        delay_days=delay_days,
        runner_fee=get_runner_fee_default(db),
        reminder_window_start=start_dt - timedelta(days=90),
        created_by_id=created_by_id,
    )
    db.add(tenure)
    db.flush()

    from app.services.subagent_service import inherit_subagent_for_new_tenure
    cust_obj = db.get(CustomerAccount, customer_id) if customer_id else None
    inherit_subagent_for_new_tenure(
        db,
        tenure=tenure,
        vehicle=veh,
        customer=cust_obj,
        prev_tenure=prev_tenure,
    )

    if veh is not None and has_valid_plate:
        record_vehicle_plate_history(
            db,
            tracked_vehicle=veh,
            new_plate=norm_plate,
            source_tenure_id=tenure.id,
        )

    # RL-DISABLED superseding_overlap — disabled 2026-10-09; each calendar year ledger remains independent; quotes uploaded for upcoming years do not hide active tenures.
    # overlapping = list(
    #     db.scalars(
    #         select(InsuranceTenure)
    #         .where(
    #             InsuranceTenure.tracked_vehicle_id == vehicle_id,
    #             InsuranceTenure.id != tenure.id,
    #             InsuranceTenure.is_hidden == False,
    #             InsuranceTenure.coverage_start_date < end_dt,
    #             InsuranceTenure.coverage_end_date > start_dt,
    #         )
    #     ).all()
    # )
    # for old_t in overlapping:
    #     old_t.is_hidden = True
    #     old_t.superseded_by_tenure_id = tenure.id

    return tenure


def ensure_vehicle_tenure_chain(
    db: Session,
    tenure: InsuranceTenure,
    target_years: tuple[int, ...] | None = None,
) -> list[InsuranceTenure]:
    """Disabled: Policies are strictly created when uploaded by staff.
    No automatic past or future policies are created.
    """
    return []


def evaluate_tenure_ingestion(
    db: Session,
    *,
    tenure_id: str,
    company_name: str | None,
    company_id: str | None = None,
    content_hash: str | None,
    current_session_id: str | None = None,
) -> tuple[str, SessionModel | None, int]:
    """Evaluate whether an incoming quotation PDF is identical, a revised version, or a new insurer.

    Returns:
        (action, existing_session, version_number)
        action:
            "SKIP_IDENTICAL" -> Exact 100% duplicate detected. Do NOT create duplicate records.
            "CREATE_VERSION" -> Replaces active session with a higher version (v2, v3).
            "CREATE_FIRST"   -> First quote for this insurer in this tenure (v1).
    """
    if not tenure_id:
        return "CREATE_FIRST", None, 1

    clean_comp = (company_name or "").strip().lower()
    if not clean_comp and company_id:
        comp_record = db.get(InsuranceCompany, company_id)
        if comp_record and comp_record.name:
            clean_comp = comp_record.name.strip().lower()

    # Query all active or historical sessions under this tenure
    sessions = list(
        db.scalars(
            select(SessionModel)
            .where(
                SessionModel.tenure_id == tenure_id,
                SessionModel.status != "trash",
                or_(
                    SessionModel.document_type.is_(None),
                    SessionModel.document_type.notin_(["covernote", "unlinked_covernote"]),
                ),
            )
            .order_by(SessionModel.tenure_version.desc())
        ).all()
    )

    # Filter for sessions belonging to this same company (preferring canonical company_id, excluding covernotes & current session)
    from app.domain.quote_sync_engine import resolve_session_company_id

    matching_sessions = []
    for s in sessions:
        if current_session_id and s.id == current_session_id:
            continue
        s_cid = resolve_session_company_id(s)
        if company_id and s_cid and s_cid == company_id:
            matching_sessions.append(s)
        elif clean_comp and s.detected_company and s.detected_company.strip().lower() == clean_comp:
            matching_sessions.append(s)

    # Cross-brand deduplication for re-uploads of the exact same PDF whose insurer was previously misdetected
    if not matching_sessions and current_session_id:
        curr_sess = next((s for s in sessions if s.id == current_session_id), None)
        curr_sha = getattr(getattr(curr_sess, "uploaded_file", None), "storage_sha256", None) if curr_sess else None
        same_pdf_sessions = [
            s for s in sessions
            if s.id != current_session_id
            and (
                (curr_sha and getattr(getattr(s, "uploaded_file", None), "storage_sha256", None) == curr_sha)
                or (content_hash and s.content_hash == content_hash)
            )
        ]
        if same_pdf_sessions:
            for prev_same in same_pdf_sessions:
                prev_same.is_tenure_active = False
            matching_sessions = same_pdf_sessions

    if not matching_sessions:
        return "CREATE_FIRST", None, 1

    # Check for active session
    active_session = next((s for s in matching_sessions if s.is_tenure_active), matching_sessions[0])

    # Check zero-change deduplication
    if content_hash and active_session.content_hash == content_hash:
        return "SKIP_IDENTICAL", active_session, active_session.tenure_version

    # Found changes: calculate next version
    max_ver = max(s.tenure_version for s in matching_sessions)
    next_ver = max_ver + 1

    # Demote active session
    active_session.is_tenure_active = False
    return "CREATE_VERSION", active_session, next_ver


def get_tenure_timeline(db: Session, tenure_id: str) -> dict[str, Any] | None:
    """Compile the comprehensive lifecycle timeline for an Insurance Tenure."""
    tenure = db.get(InsuranceTenure, tenure_id)
    if not tenure or tenure.deleted_at is not None:
        return None

    # Load sessions under tenure
    sessions = list(
        db.scalars(
            select(SessionModel)
            .where(
                SessionModel.tenure_id == tenure_id,
                SessionModel.status != "trash",
            )
            .order_by(SessionModel.created_at.asc())
        ).all()
    )

    # Group sourced quotes by insurer
    company_groups: dict[str, list[dict[str, Any]]] = {}
    generated_quotes: list[dict[str, Any]] = []

    for s in sessions:
        comp_name = s.detected_company or "Unknown Insurer"
        draft = s.draft
        fields = draft.fields if draft else {}

        def _get_val(k: str) -> Any:
            f = fields.get(k)
            return f.get("value") if isinstance(f, dict) else f

        quote_info = {
            "session_id": s.id,
            "version": s.tenure_version,
            "is_active": s.is_tenure_active,
            "company": comp_name,
            "sum_insured": _get_val("sum_insured") or _get_val("coverage_amount"),
            "premium": _get_val("premium") or _get_val("insurance_premium"),
            "total_payable": _get_val("total_amount") or _get_val("total_payable"),
            "quotation_ref": s.quotation_ref,
            "quotation_status": s.quotation_status,
            "created_at": s.created_at.isoformat() if s.created_at else None,
            "updated_at": s.updated_at.isoformat() if s.updated_at else None,
        }

        company_groups.setdefault(comp_name, []).append(quote_info)

        # If an official Risklocker quotation reference was generated, add to generated list
        if s.quotation_ref and s.quotation_ref.startswith("RL"):
            generated_quotes.append({
                "session_id": s.id,
                "quotation_ref": s.quotation_ref,
                "company": comp_name,
                "total_payable": quote_info["total_payable"],
                "status": s.quotation_status,
                "created_at": quote_info["created_at"],
            })

    # Fetch activities for sessions in this tenure
    session_ids = [s.id for s in sessions]
    activities: list[dict[str, Any]] = []
    if session_ids:
        act_rows = list(
            db.scalars(
                select(QuotationActivity)
                .where(QuotationActivity.session_id.in_(session_ids))
                .order_by(QuotationActivity.created_at.asc())
            ).all()
        )
        for act in act_rows:
            activities.append({
                "id": act.id,
                "session_id": act.session_id,
                "action_type": act.action_type,
                "user_id": act.user_id,
                "sent_to_client": act.sent_to_client,
                "status": act.status,
                "summary": act.summary,
                "created_at": act.created_at.isoformat() if act.created_at else None,
            })

    # Previous policy year reference
    prev_tenure = db.scalar(
        select(InsuranceTenure)
        .where(
            InsuranceTenure.tracked_vehicle_id == tenure.tracked_vehicle_id,
            InsuranceTenure.id != tenure.id,
            InsuranceTenure.coverage_start_date < tenure.coverage_start_date,
        )
        .order_by(InsuranceTenure.coverage_start_date.desc())
        .limit(1)
    )

    prev_info = None
    if prev_tenure:
        prev_info = {
            "id": prev_tenure.id,
            "coverage_start_date": prev_tenure.coverage_start_date.isoformat(),
            "coverage_end_date": prev_tenure.coverage_end_date.isoformat(),
            "expiry_month": prev_tenure.expiry_month,
            "status": prev_tenure.status,
            "won_premium": q2(prev_tenure.won_premium) if prev_tenure.won_premium is not None else None,
            "winning_quotation_ref": prev_tenure.winning_quotation_ref,
        }

    from app.services.subagent_service import serialize_subagent_assignment

    cust_obj = db.get(CustomerAccount, tenure.customer_id) if tenure.customer_id else None
    veh_obj = db.get(TrackedVehicle, tenure.tracked_vehicle_id) if tenure.tracked_vehicle_id else None
    comp_veh_cnt = 0
    if cust_obj:
        comp_veh_cnt = int(
            db.scalar(
                select(func.count(TrackedVehicle.id)).where(TrackedVehicle.customer_id == cust_obj.id)
            )
            or 0
        )
    subagent_info = serialize_subagent_assignment(
        tenure,
        veh_obj,
        cust_obj,
        company_vehicles_count=comp_veh_cnt,
    )

    return {
        "id": tenure.id,
        "vehicle_no": tenure.vehicle_no,
        "customer_name": tenure.customer_name,
        "subagent": subagent_info,
        "subagent_id": subagent_info["subagent_id"],
        "subagent_mode": subagent_info["mode"],
        "subagent_name": subagent_info["subagent_name"],
        "subagent_whatsapp": subagent_info["whatsapp_number"],
        "coverage_start_date": tenure.coverage_start_date.isoformat(),
        "coverage_end_date": tenure.coverage_end_date.isoformat(),
        "expiry_month": tenure.expiry_month,
        "status": tenure.status,
        "stage": tenure.stage or "Quotations",
        "stage_updated_at": tenure.stage_updated_at.isoformat() if tenure.stage_updated_at else None,
        "stage_history": tenure.stage_history or {},
        "checked_at": tenure.checked_at.isoformat() if tenure.checked_at else None,
        "checked_by_id": tenure.checked_by_id,
        "checked_by_name": tenure.checked_by.name if tenure.checked_by else None,
        "checked_session_id": tenure.checked_session_id,
        "is_main": tenure.is_main,
        "is_projected": tenure.is_projected,
        "reminder_window_start": tenure.reminder_window_start.isoformat() if tenure.reminder_window_start else None,
        "lapsed_at": tenure.lapsed_at.isoformat() if tenure.lapsed_at else None,
        "delay_days": tenure.delay_days,
        "tenure_chain_id": tenure.tenure_chain_id,
        "previous_tenure_id": tenure.previous_tenure_id,
        "winning_company_id": tenure.winning_company_id,
        "winning_quotation_ref": tenure.winning_quotation_ref,
        "won_premium": q2(tenure.won_premium) if tenure.won_premium is not None else None,
        "miss_reason": tenure.miss_reason,
        "notes": tenure.notes,
        "sourced_quotes_by_company": company_groups,
        "generated_risklocker_quotations": generated_quotes,
        "previous_tenure": prev_info,
        "activities": activities,
    }


def auto_project_next_renewal(
    db: Session,
    completed_tenure_id: str,
    *,
    user_id: str | None = None,
) -> InsuranceTenure:
    """Disabled: Policies are strictly created when uploaded by staff.
    No automatic future renewal slots are projected.
    """
    tenure = db.get(InsuranceTenure, completed_tenure_id)
    if not tenure:
        raise ValueError(f"Tenure {completed_tenure_id} not found")
    return tenure


def shift_tenure_dates(
    db: Session,
    tenure_id: str,
    *,
    new_start_date: datetime | str,
    new_end_date: datetime | str | None = None,
    force_past: bool = False,
    user_id: str | None = None,
) -> InsuranceTenure:
    """Shift tenure dates when a customer renews late or adjusts policy periods."""
    tenure = db.get(InsuranceTenure, tenure_id)
    if not tenure:
        raise ValueError(f"Tenure {tenure_id} not found")

    now = datetime.now(timezone.utc)
    end_date_utc = tenure.coverage_end_date if tenure.coverage_end_date.tzinfo else tenure.coverage_end_date.replace(tzinfo=timezone.utc)
    # Locked rule: past completed policy dates are historical records and cannot be shifted
    if not force_past and tenure.status in ("hit", "won", "closed") and end_date_utc < now:
        raise ValueError("Past completed policy dates are locked as historical records and cannot be shifted.")

    start_dt, end_dt, expiry_month = normalize_tenure_dates(new_start_date, new_end_date)

    delay_days = 0
    if tenure.previous_tenure_id:
        prev = db.get(InsuranceTenure, tenure.previous_tenure_id)
        if prev:
            prev_end = prev.coverage_end_date if prev.coverage_end_date.tzinfo else prev.coverage_end_date.replace(tzinfo=timezone.utc)
            expected_start = prev_end + timedelta(days=1)
            delay = (start_dt - expected_start).days
            delay_days = max(0, delay)

    tenure.coverage_start_date = start_dt
    tenure.coverage_end_date = end_dt
    tenure.expiry_month = expiry_month
    tenure.reminder_window_start = start_dt - timedelta(days=90)
    tenure.delay_days = delay_days
    if tenure.is_projected and tenure.status == "upcoming":
        tenure.is_projected = False
        tenure.status = "draft"

    # Sync linked sessions and drafts
    active_sessions = list(db.scalars(select(SessionModel).where(SessionModel.tenure_id == tenure.id)).all())
    for sess in active_sessions:
        sess.coverage_start_date = start_dt
        sess.coverage_end_date = end_dt
        if sess.draft:
            f = dict(sess.draft.fields or {})
            f["cover_start_date"] = {"value": start_dt.strftime("%d/%m/%Y"), "status": "ready", "message": ""}
            f["cover_end_date"] = {"value": end_dt.strftime("%d/%m/%Y"), "status": "ready", "message": ""}
            sess.draft.fields = f


    if user_id and active_sessions:
        act = QuotationActivity(
            session_id=active_sessions[0].id,
            vehicle_no=tenure.vehicle_no,
            customer_name=tenure.customer_name,
            action_type="tenure_dates_shifted",
            user_id=user_id,
            summary=f"Coverage dates shifted: {start_dt.strftime('%d/%m/%Y')} -> {end_dt.strftime('%d/%m/%Y')} (Delay: {delay_days} days)",
        )
        db.add(act)

    sync_unsealed_child_renewal_dates(db, tenure)
    db.flush()
    return tenure


def mark_tenure_lapsed(
    db: Session,
    tenure_id: str,
    *,
    reason: str | None = None,
    user_id: str | None = None,
) -> InsuranceTenure:
    """Mark a tenure as lapsed when a customer chooses not to renew or is unreachable."""
    tenure = db.get(InsuranceTenure, tenure_id)
    if not tenure:
        raise ValueError(f"Tenure {tenure_id} not found")

    tenure.status = "lapsed"
    tenure.lapsed_at = datetime.now(timezone.utc)
    if reason:
        tenure.miss_reason = reason

    active_sess = db.scalar(
        select(SessionModel)
        .where(SessionModel.tenure_id == tenure.id)
        .limit(1)
    )
    if active_sess and user_id:
        act = QuotationActivity(
            session_id=active_sess.id,
            vehicle_no=tenure.vehicle_no,
            customer_name=tenure.customer_name,
            action_type="status_change",
            user_id=user_id,
            status="lapsed",
            miss_reason=reason,
            summary=f"Tenure marked LAPSED: {reason or 'Customer discontinued'}",
        )
        db.add(act)

    db.flush()
    return tenure


def record_stage_timestamp(
    tenure: InsuranceTenure,
    stage: str,
    *,
    now: datetime | None = None,
    update_stage_updated_at: bool = True,
) -> None:
    """Record an ISO timestamp for a stage update into tenure.stage_history."""
    ts = now or datetime.now(timezone.utc)
    history = dict(tenure.stage_history or {})
    history[stage] = ts.isoformat()
    tenure.stage_history = history
    flag_modified(tenure, "stage_history")
    if update_stage_updated_at:
        tenure.stage_updated_at = ts
    tenure.last_activity_at = ts


_CHECKED_LOCKED_STAGES = frozenset({"Issue Policy", "Close - Win", "Close - Lose"})
_PRE_CHECKED_STAGES = frozenset({"", "draft", "Prospecting", "Quotations"})


def mark_tenure_checked(
    db: Session,
    tenure: InsuranceTenure,
    *,
    user: User,
    session_id: str | None = None,
    advance_stage: bool = True,
    now: datetime | None = None,
) -> bool:
    """Stamp Checked metadata on a tenure and advance stage to 'Checked' if pre-Checked.

    Never regresses tenures already at 'Material to Client', 'Issue Policy', 'Close - Win',
    or 'Close - Lose', and never blocks further editing.
    """
    if tenure.covernote_session_id or tenure.stage in _CHECKED_LOCKED_STAGES:
        return False

    ts = now or datetime.now(timezone.utc)
    current_stage = tenure.stage or "Quotations"
    will_advance = advance_stage and current_stage in _PRE_CHECKED_STAGES

    tenure.checked_at = ts
    tenure.checked_by_id = user.id
    if session_id:
        tenure.checked_session_id = session_id

    record_stage_timestamp(
        tenure,
        "Checked",
        now=ts,
        update_stage_updated_at=will_advance,
    )
    if will_advance:
        tenure.stage = "Checked"

    db.flush()
    return True


def mark_tenure_sent_to_client(
    db: Session,
    tenure: InsuranceTenure,
    *,
    user: User,
    session_id: str | None = None,
    now: datetime | None = None,
) -> bool:
    """Auto-complete Checked (if not yet stamped) and advance timeline stage to 'Material to Client'."""
    if (
        tenure.deleted_at is not None
        or tenure.covernote_session_id
        or tenure.stage in _CHECKED_LOCKED_STAGES
        or tenure.stage in ("Follow Up", "Client Approved")
    ):
        return False

    ts = now or datetime.now(timezone.utc)
    history = dict(tenure.stage_history or {})
    if not tenure.checked_at or "Checked" not in history:
        if not tenure.checked_at:
            tenure.checked_at = ts
        if not tenure.checked_by_id:
            tenure.checked_by_id = user.id
        if session_id and not tenure.checked_session_id:
            tenure.checked_session_id = session_id
        record_stage_timestamp(tenure, "Checked", now=ts, update_stage_updated_at=False)

    should_update_stage_ts = tenure.stage != "Material to Client"
    tenure.stage = "Material to Client"
    record_stage_timestamp(
        tenure,
        "Material to Client",
        now=ts,
        update_stage_updated_at=should_update_stage_ts,
    )
    db.flush()
    return True


def _resolve_non_commercial_tenure_road_tax(
    db: Session,
    tenure: InsuranceTenure,
    tv: TrackedVehicle | None,
    *,
    fallback_draft_fields: dict[str, Any] | None = None,
) -> Decimal:
    """Resolve authoritative JPJ road tax for a non-commercial tenure when tenure.road_tax is unset/zero."""
    existing_rt = q2(tenure.road_tax)
    if existing_rt > ZERO:
        return existing_rt
    if tenure.include_road_tax is False:
        return ZERO

    eff_tv = tv or (db.get(TrackedVehicle, tenure.tracked_vehicle_id) if tenure.tracked_vehicle_id else None)
    df = fallback_draft_fields if isinstance(fallback_draft_fields, dict) else {}

    def _fval(key: str) -> str:
        raw = df.get(key)
        if isinstance(raw, dict):
            return str(raw.get("value") or "").strip()
        return str(raw or "").strip()

    vtype = (getattr(eff_tv, "vehicle_type", None) or _fval("vehicle_type") or "").strip() or None
    model = (getattr(eff_tv, "car_model", None) or _fval("car_model") or _fval("vehicle_model") or "").strip() or None
    cap_str = (getattr(eff_tv, "engine_cc", None) or _fval("engine_cc") or "").strip()
    owner_raw = (getattr(eff_tv, "ownership_type", None) or _fval("ownership_type") or _fval("client_type") or "").strip()

    from app.domain.motor.vehicle_capacity import VehicleCapacityParser
    from app.extraction.entity_classifier import is_commercial_heavy_vehicle
    from app.services.road_tax_engine import calculate_road_tax_unified

    if is_commercial_heavy_vehicle(vehicle_type=vtype, car_model=model, capacity_str=cap_str or None):
        return ZERO
    if not cap_str:
        return ZERO
    if VehicleCapacityParser.parse(cap_str, vehicle_type=vtype, allow_bare_number=False) is None:
        return ZERO

    owner_type = "Company" if owner_raw.lower() in {"company", "corporate", "business"} else "Individual"
    res = calculate_road_tax_unified(
        capacity=cap_str,
        vehicle_type=vtype or "Car",
        owner_type=owner_type,
        jurisdiction="West Malaysia",
        db=db,
    )
    return q2(res.get("road_tax"))


def create_next_year_renewal_tenure(
    db: Session,
    tenure: InsuranceTenure,
    user_id: str | None = None,
) -> InsuranceTenure | None:
    """Automatically create the next year's renewal tenure with an empty marketing comparison.

    Triggers upon next-year roll-forward or HIT (Close - Win).
    """
    # Check if an active next-year renewal already exists for this tenure
    existing = db.scalar(
        select(InsuranceTenure).where(
            InsuranceTenure.previous_tenure_id == tenure.id,
            InsuranceTenure.deleted_at.is_(None),
            InsuranceTenure.is_discarded == False,
        )
    )
    if existing:
        return existing

    # Eligibility Guard: Renewal tenure is created if and only if current policy is closed/issued (won, bound, miss, covernote, or policy number)
    is_eligible = (
        tenure.status in ("hit", "bound", "miss")
        or tenure.stage in ("Close - Win", "Close - Lose", "Issue Policy")
        or tenure.covernote_session_id is not None
        or bool(tenure.policy_number)
    )
    if not is_eligible:
        return existing

    # Calculate next year's 1-year coverage window
    if tenure.coverage_end_date:
        end_base = tenure.coverage_end_date if tenure.coverage_end_date.tzinfo else tenure.coverage_end_date.replace(tzinfo=timezone.utc)
        start_date = end_base + timedelta(days=1)
    elif tenure.coverage_start_date:
        start_base = tenure.coverage_start_date if tenure.coverage_start_date.tzinfo else tenure.coverage_start_date.replace(tzinfo=timezone.utc)
        start_date = _calculate_policy_end_date(start_base) + timedelta(days=1)
    else:
        start_date = datetime.now(timezone.utc)

    if start_date.tzinfo is None:
        start_date = start_date.replace(tzinfo=timezone.utc)

    end_date = _calculate_policy_end_date(start_date)
    if end_date.tzinfo is None:
        end_date = end_date.replace(tzinfo=timezone.utc)
    expiry_month = end_date.strftime("%Y-%m")

    # Check if vehicle already has an active tenure covering this start_date window
    veh_clauses = []
    if tenure.tracked_vehicle_id:
        veh_clauses.append(InsuranceTenure.tracked_vehicle_id == tenure.tracked_vehicle_id)
    if tenure.vehicle_no and not is_unplated_or_provisional(tenure.vehicle_no):
        veh_clauses.append(InsuranceTenure.vehicle_no == tenure.vehicle_no)
    vehicle_match = (
        db.scalar(
            select(InsuranceTenure).where(
                or_(*veh_clauses),
                InsuranceTenure.id != tenure.id,
                InsuranceTenure.coverage_start_date >= start_date - timedelta(days=60),
                InsuranceTenure.coverage_start_date <= start_date + timedelta(days=60),
                InsuranceTenure.deleted_at.is_(None),
                InsuranceTenure.is_discarded == False,
            )
        )
        if veh_clauses
        else None
    )
    if vehicle_match:
        if not vehicle_match.previous_tenure_id:
            vehicle_match.previous_tenure_id = tenure.id
            db.flush()
        return vehicle_match

    from app.extraction.entity_classifier import is_commercial_heavy_vehicle
    _tv = getattr(tenure, "tracked_vehicle", None) or (
        db.get(TrackedVehicle, tenure.tracked_vehicle_id) if tenure.tracked_vehicle_id else None
    )
    _is_comm_renew = is_commercial_heavy_vehicle(
        vehicle_type=getattr(_tv, "vehicle_type", None) if _tv else None,
        car_model=getattr(_tv, "car_model", None) if _tv else None,
        capacity_str=getattr(_tv, "engine_cc", None) if _tv else None,
    )
    from app.services.admin_service import get_runner_fee_default

    inherited_rt = ZERO if _is_comm_renew else _resolve_non_commercial_tenure_road_tax(db, tenure, _tv)

    now = datetime.now(timezone.utc)
    next_tenure = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=tenure.tracked_vehicle_id,
        ownership_id=tenure.ownership_id,
        vehicle_no=tenure.vehicle_no,
        customer_name=tenure.customer_name,
        customer_id=tenure.customer_id,
        coverage_start_date=start_date,
        coverage_end_date=end_date,
        expiry_month=expiry_month,
        status="draft",
        stage="Quotations",
        business_type="Renewal",
        previous_tenure_id=tenure.id,
        tenure_chain_id=tenure.tenure_chain_id,
        road_tax=inherited_rt,
        runner_fee=ZERO if _is_comm_renew else (q2(tenure.runner_fee) if (tenure.runner_fee is not None and to_decimal(tenure.runner_fee) > ZERO) else q2(get_runner_fee_default(db))),
        include_road_tax=False if _is_comm_renew else tenure.include_road_tax,
        include_runner_fee=False if _is_comm_renew else tenure.include_runner_fee,
        pic_id=tenure.pic_id,
        subagent_id=tenure.subagent_id,
        subagent_mode=getattr(tenure, "subagent_mode", "unassigned") or "unassigned",
        sub_agent_name=tenure.sub_agent_name,
        created_by_id=user_id or tenure.created_by_id,
        is_main=True,
        is_projected=False,
        is_discarded=False,
        is_hidden=False,
        stage_history={"Quotations": now.isoformat()},
        stage_updated_at=now,
        last_activity_at=now,
    )
    db.add(next_tenure)
    db.flush()
    from app.services.subagent_service import inherit_subagent_for_new_tenure
    inherit_subagent_for_new_tenure(
        db,
        tenure=next_tenure,
        vehicle=_tv,
        customer=db.get(CustomerAccount, next_tenure.customer_id) if next_tenure.customer_id else None,
        prev_tenure=tenure,
    )
    return next_tenure


def ensure_next_year_renewal_tenures(
    db: Session,
    target_year: int = 2027,
    user_id: str | None = None,
) -> list[InsuranceTenure]:
    """Ensure all active vehicles (including missed deals for win-back follow-up) have a next-year renewal tenure."""
    target_cutoff = datetime(target_year, 1, 1, 0, 0, 0, tzinfo=timezone.utc)
    target_end_cutoff = datetime(target_year, 12, 31, 23, 59, 59, tzinfo=timezone.utc)

    # 1. Gather all vehicles that ALREADY have an active tenure in target_year
    existing_rows = db.execute(
        select(InsuranceTenure.tracked_vehicle_id, InsuranceTenure.vehicle_no).where(
            InsuranceTenure.coverage_start_date.between(target_cutoff, target_end_cutoff),
            InsuranceTenure.deleted_at.is_(None),
            InsuranceTenure.is_discarded == False,
        )
    ).all()
    existing_in_target: set[str] = set()
    for tv_id, v_str in existing_rows:
        if tv_id:
            existing_in_target.add(f"TV:{tv_id}")
        norm_v = (v_str or "").strip().upper()
        if norm_v and not is_unplated_or_provisional(norm_v):
            existing_in_target.add(f"PL:{norm_v}")

    # 2. Query all active tenures before target_cutoff that have an actual policy issued (won, bound, covernote, or policy number)
    candidates = list(
        db.scalars(
            select(InsuranceTenure).where(
                InsuranceTenure.coverage_start_date < target_cutoff,
                InsuranceTenure.deleted_at.is_(None),
                InsuranceTenure.is_discarded == False,
                InsuranceTenure.is_projected == False,
                or_(
                    InsuranceTenure.status.in_(["hit", "bound", "miss"]),
                    InsuranceTenure.stage.in_(["Close - Win", "Close - Lose", "Issue Policy"]),
                    InsuranceTenure.covernote_session_id.isnot(None),
                    InsuranceTenure.policy_number.isnot(None),
                ),
            ).order_by(InsuranceTenure.coverage_start_date.desc())
        ).all()
    )

    # Group candidates by physical tracked_vehicle_id (or real plate) and take the latest active tenure
    latest_by_vehicle: dict[str, InsuranceTenure] = {}
    for t in candidates:
        v_no = (t.vehicle_no or "").strip().upper()
        if t.tracked_vehicle_id:
            key = f"TV:{t.tracked_vehicle_id}"
        elif v_no and not is_unplated_or_provisional(v_no):
            key = f"PL:{v_no}"
        else:
            chassis = (getattr(t.tracked_vehicle, "chassis_no", None) or "").strip().upper()
            if chassis:
                key = f"CH:{chassis}"
            else:
                continue
        if key not in latest_by_vehicle:
            latest_by_vehicle[key] = t

    created_tenures: list[InsuranceTenure] = []
    for key, prev_tenure in latest_by_vehicle.items():
        v_no_norm = (prev_tenure.vehicle_no or "").strip().upper()
        if key in existing_in_target or (v_no_norm and not is_unplated_or_provisional(v_no_norm) and f"PL:{v_no_norm}" in existing_in_target):
            continue
        new_t = create_next_year_renewal_tenure(db, prev_tenure, user_id=user_id)
        if new_t is not None:
            created_tenures.append(new_t)
            existing_in_target.add(key)
            if v_no_norm and not is_unplated_or_provisional(v_no_norm):
                existing_in_target.add(f"PL:{v_no_norm}")

    if created_tenures:
        db.flush()
        db.commit()

    return created_tenures



def remove_auto_created_next_year_tenure(db: Session, tenure: InsuranceTenure) -> bool:
    """Delete an auto-created next-year renewal tenure if reverted or dropped, provided it has no user quotes."""
    children = list(
        db.scalars(
            select(InsuranceTenure).where(
                InsuranceTenure.previous_tenure_id == tenure.id
            )
        ).all()
    )
    removed = False
    for child in children:
        # Only delete if child is empty (no sessions, no comparison entries) and still in draft/Quotations
        has_sessions = db.scalar(
            select(func.count(SessionModel.id)).where(SessionModel.tenure_id == child.id)
        ) or 0
        has_entries = db.scalar(
            select(func.count(TenureComparisonEntry.id)).where(TenureComparisonEntry.tenure_id == child.id)
        ) or 0
        if has_sessions == 0 and has_entries == 0 and child.status == "draft":
            db.delete(child)
            removed = True
    if removed:
        db.flush()
    return removed


def sync_unsealed_child_renewal_dates(
    db: Session,
    parent_tenure: InsuranceTenure,
) -> list[InsuranceTenure]:
    """Keep empty, unsealed auto-created child renewal tenure dates aligned with parent policy_end + 1 day."""
    if not parent_tenure.coverage_end_date:
        return []
    parent_end = (
        parent_tenure.coverage_end_date
        if parent_tenure.coverage_end_date.tzinfo
        else parent_tenure.coverage_end_date.replace(tzinfo=timezone.utc)
    )
    children = list(
        db.scalars(
            select(InsuranceTenure).where(
                InsuranceTenure.previous_tenure_id == parent_tenure.id,
                InsuranceTenure.deleted_at.is_(None),
                InsuranceTenure.is_discarded == False,
            )
        ).all()
    )
    updated: list[InsuranceTenure] = []
    for child in children:
        if child.covernote_session_id or child.status != "draft":
            continue
        has_sessions = db.scalar(
            select(func.count(SessionModel.id)).where(
                SessionModel.tenure_id == child.id,
                SessionModel.status != "trash",
            )
        ) or 0
        has_entries = db.scalar(
            select(func.count(TenureComparisonEntry.id)).where(
                TenureComparisonEntry.tenure_id == child.id,
            )
        ) or 0
        if has_sessions > 0 or has_entries > 0:
            continue
        new_start = parent_end + timedelta(days=1)
        new_end = _calculate_policy_end_date(new_start)
        if new_end.tzinfo is None:
            new_end = new_end.replace(tzinfo=timezone.utc)
        child.coverage_start_date = new_start
        child.coverage_end_date = new_end
        child.expiry_month = new_end.strftime("%Y-%m")
        child.reminder_window_start = new_start - timedelta(days=90)
        child.delay_days = 0
        updated.append(child)
    if updated:
        db.flush()
    return updated


def seal_tenure_with_covernote(
    db: Session,
    *,
    tenure: InsuranceTenure,
    session: SessionModel,
    user_id: str | None = None,
    parsed_start: datetime | None = None,
    parsed_end: datetime | None = None,
    policy_number: str | None = None,
    company_id: str | None = None,
    won_premium: float | None = None,
) -> InsuranceTenure | None:
    """Seal an open planning tenure with a verified Cover Note, trigger Auto-Hit, and create/sync the empty renewal child."""
    session.document_type = "covernote"
    session.status = "active"
    session.is_tenure_active = True
    session.tenure_version = 1

    if session.draft:
        opts = dict(session.draft.display_options or {})
        opts["document_type"] = "covernote"
        opts.pop("document_type_manual_override", None)
        session.draft.display_options = opts
        flag_modified(session.draft, "display_options")

    # Never expose bound Cover Note sessions as quotation comparison columns
    entries = list(
        db.scalars(
            select(TenureComparisonEntry).where(
                TenureComparisonEntry.tenure_id == tenure.id,
                TenureComparisonEntry.session_id == session.id,
            )
        ).all()
    )
    for entry in entries:
        db.delete(entry)

    # Replace any previously linked or stray Cover Note sessions safely on this tenure
    if tenure.covernote_session_id and tenure.covernote_session_id != session.id:
        old_cn_sess = db.get(SessionModel, tenure.covernote_session_id)
        if old_cn_sess:
            old_cn_sess.status = "trash"
            old_cn_sess.document_type = "unlinked_covernote"
            old_cn_sess.tenure_id = None

    other_cn_sessions = list(
        db.scalars(
            select(SessionModel).where(
                SessionModel.tenure_id == tenure.id,
                SessionModel.id != session.id,
                SessionModel.document_type == "covernote",
                SessionModel.status != "trash",
            )
        ).all()
    )
    for stray_cn in other_cn_sessions:
        stray_cn.document_type = "unlinked_covernote"
        stray_cn.is_tenure_active = False

    tenure.covernote_session_id = session.id

    # Policy number extraction / propagation
    eff_policy_no = (policy_number or "").strip() or (session.policy_number or "").strip()
    if not eff_policy_no and session.draft and isinstance(session.draft.fields, dict):
        eff_policy_no = str((session.draft.fields.get("policy_number") or {}).get("value") or "").strip()
        if not eff_policy_no:
            cand_qno = str((session.draft.fields.get("quotation_no") or {}).get("value") or "").strip()
            if cand_qno and any(ch in cand_qno for ch in ("/", "-", ".")):
                eff_policy_no = cand_qno
    if eff_policy_no:
        session.policy_number = eff_policy_no
        tenure.policy_number = eff_policy_no

    # Policy period fixes tenure dates permanently
    eff_start = parsed_start or session.coverage_start_date
    eff_end = parsed_end or session.coverage_end_date
    if eff_start:
        if eff_start.tzinfo is None:
            eff_start = eff_start.replace(tzinfo=timezone.utc)
        session.coverage_start_date = eff_start
        tenure.coverage_start_date = eff_start
        tenure.reminder_window_start = eff_start - timedelta(days=90)
        if not eff_end:
            eff_end = _calculate_policy_end_date(eff_start)
        if tenure.previous_tenure_id:
            prev_t = db.get(InsuranceTenure, tenure.previous_tenure_id)
            if prev_t and prev_t.coverage_end_date:
                prev_end = prev_t.coverage_end_date if prev_t.coverage_end_date.tzinfo else prev_t.coverage_end_date.replace(tzinfo=timezone.utc)
                tenure.delay_days = max(0, (eff_start - (prev_end + timedelta(days=1))).days)
    if eff_end:
        if eff_end.tzinfo is None:
            eff_end = eff_end.replace(tzinfo=timezone.utc)
        session.coverage_end_date = eff_end
        tenure.coverage_end_date = eff_end
        tenure.expiry_month = eff_end.strftime("%Y-%m")

    # Resolve winning underwriter
    from app.domain.quote_sync_engine import resolve_session_company_id

    eff_company_id = company_id or resolve_session_company_id(session)
    if eff_company_id:
        tenure.winning_company_id = eff_company_id
    elif session.detected_company:
        matching_comp = db.scalar(
            select(InsuranceCompany).where(
                InsuranceCompany.status == AccountStatus.ACTIVE.value,
                InsuranceCompany.name.ilike(f"%{session.detected_company.strip()}%"),
            )
        )
        if matching_comp:
            tenure.winning_company_id = matching_comp.id

    # Resolve winning premium using Decimal precision
    if won_premium is not None:
        tenure.won_premium = won_premium
    elif session.draft and isinstance(session.draft.fields, dict):
        from app.domain.benefit_pricing import parse_money_decimal

        tot_val = (session.draft.fields.get("total_amount") or {}).get("value") or (session.draft.fields.get("total_payable") or {}).get("value")
        dec_prem = parse_money_decimal(tot_val)
        if dec_prem > 0:
            tenure.won_premium = dec_prem

    # Auto-Hit upon Cover Note seal
    tenure.stage = "Close - Win"
    tenure.status = "hit"
    record_stage_timestamp(tenure, "Close - Win")
    tenure.last_activity_at = datetime.now(timezone.utc)

    from app.services.marketing_comparison.ncd_evaluator import sync_tenure_ncd_from_documents

    sync_tenure_ncd_from_documents(db, tenure, force_covernote=True)

    effective_uid = (
        user_id
        or getattr(session, "owner_id", None)
        or getattr(session, "created_by_id", None)
        or tenure.created_by_id
    )
    if q2(tenure.road_tax) <= ZERO and tenure.include_road_tax is not False:
        resolved_rt = _resolve_non_commercial_tenure_road_tax(
            db,
            tenure,
            getattr(tenure, "tracked_vehicle", None),
            fallback_draft_fields=(
                session.draft.fields if (session and session.draft and isinstance(session.draft.fields, dict)) else None
            ),
        )
        if resolved_rt > ZERO:
            tenure.road_tax = resolved_rt
    db.flush()

    next_tenure: InsuranceTenure | None = None
    if not tenure.is_discarded:
        next_tenure = create_next_year_renewal_tenure(db=db, tenure=tenure, user_id=effective_uid)
        sync_unsealed_child_renewal_dates(db=db, parent_tenure=tenure)
    return next_tenure


def unseal_tenure_covernote(
    db: Session,
    *,
    tenure: InsuranceTenure,
    session: SessionModel | None = None,
    revert_to_stage: str = "Quotations",
    unlink_all: bool = False,
) -> bool:
    """Detach Cover Note sealing from a tenure, revert stage/status, and clean empty child renewal."""
    unlinked_cn_session_ids: set[str] = set()
    affected_cn_company_ids: set[str] = set()
    from app.services.quote_task_service import (
        _build_company_lookup,
        _match_session_company_id,
        reconcile_tenure_after_quote_change,
    )

    _, _c_by_id, _c_by_norm = _build_company_lookup(db)

    if unlink_all:
        if tenure.covernote_session_id:
            cn_s = db.get(SessionModel, tenure.covernote_session_id)
            if cn_s:
                unlinked_cn_session_ids.add(cn_s.id)
                cn_cid = _match_session_company_id(cn_s, _c_by_id, _c_by_norm)
                if cn_cid:
                    affected_cn_company_ids.add(cn_cid)
                cn_s.document_type = "unlinked_covernote"
        other_cns = list(
            db.scalars(
                select(SessionModel).where(
                    SessionModel.tenure_id == tenure.id,
                    SessionModel.document_type == "covernote",
                )
            ).all()
        )
        for s in other_cns:
            unlinked_cn_session_ids.add(s.id)
            s_cid = _match_session_company_id(s, _c_by_id, _c_by_norm)
            if s_cid:
                affected_cn_company_ids.add(s_cid)
            s.document_type = "unlinked_covernote"
        tenure.covernote_session_id = None
        tenure.policy_number = None
        tenure.won_premium = None
    else:
        if session and tenure.covernote_session_id == session.id:
            if (getattr(session, "document_type", None) or "").lower() != "quotation":
                unlinked_cn_session_ids.add(session.id)
            s_cid = _match_session_company_id(session, _c_by_id, _c_by_norm)
            if s_cid:
                affected_cn_company_ids.add(s_cid)
            tenure.covernote_session_id = None
            tenure.policy_number = None
        elif session is None and tenure.covernote_session_id:
            cn_s = db.get(SessionModel, tenure.covernote_session_id)
            if cn_s:
                unlinked_cn_session_ids.add(cn_s.id)
                cn_cid = _match_session_company_id(cn_s, _c_by_id, _c_by_norm)
                if cn_cid:
                    affected_cn_company_ids.add(cn_cid)
                cn_s.document_type = "unlinked_covernote"
            tenure.covernote_session_id = None
            tenure.policy_number = None

    if session and session.draft:
        opts = dict(session.draft.display_options or {})
        opts["document_type"] = session.document_type
        if session.document_type == "quotation":
            opts["document_type_manual_override"] = "quotation"
        session.draft.display_options = opts
        flag_modified(session.draft, "display_options")

    if tenure.covernote_session_id is None:
        if tenure.stage in ("Issue Policy", "Close - Win"):
            tenure.stage = revert_to_stage
            tenure.stage_updated_at = datetime.now(timezone.utc)
        if tenure.status == "hit":
            tenure.status = "draft"
        if getattr(tenure, "ncd_source", None) == "covernote":
            from app.services.marketing_comparison.ncd_evaluator import sync_tenure_ncd_from_documents

            sync_tenure_ncd_from_documents(db, tenure, reset_manual=True)
        reconcile_tenure_after_quote_change(
            db,
            tenure,
            company_ids=affected_cn_company_ids,
            mark_skipped_company_ids=set(),
            removed_session_ids=unlinked_cn_session_ids,
        )

    removed = remove_auto_created_next_year_tenure(db=db, tenure=tenure)
    db.flush()
    return removed


def update_tenure_status(
    db: Session,
    tenure_id: str,
    *,
    status: str,
    user_id: str,
    winning_company_id: str | None = None,
    winning_quotation_ref: str | None = None,
    won_premium: float | None = None,
    miss_reason: str | None = None,
    notes: str | None = None,
) -> InsuranceTenure:
    """Update status, conversion outcome, or win/loss notes for a tenure."""
    tenure = db.get(InsuranceTenure, tenure_id)
    if not tenure:
        raise ValueError(f"Tenure {tenure_id} not found")

    old_status = tenure.status
    tenure.status = status
    if winning_company_id is not None:
        tenure.winning_company_id = winning_company_id
    if winning_quotation_ref is not None:
        tenure.winning_quotation_ref = winning_quotation_ref
    if won_premium is not None:
        tenure.won_premium = won_premium
    if miss_reason is not None:
        tenure.miss_reason = miss_reason
    if notes is not None:
        tenure.notes = notes

    if status == "hit":
        tenure.stage = "Close - Win"
        record_stage_timestamp(tenure, "Close - Win")
        if not tenure.is_discarded:
            create_next_year_renewal_tenure(db, tenure, user_id=user_id)
    elif status == "miss":
        tenure.stage = "Close - Lose"
        record_stage_timestamp(tenure, "Close - Lose")
        remove_auto_created_next_year_tenure(db, tenure)
    elif old_status == "hit" and status != "hit":
        remove_auto_created_next_year_tenure(db, tenure)

    # Log activity on active session if available
    active_sess = db.scalar(
        select(SessionModel)
        .where(SessionModel.tenure_id == tenure_id, SessionModel.is_tenure_active)
        .limit(1)
    )
    if active_sess:
        act = QuotationActivity(
            session_id=active_sess.id,
            vehicle_no=tenure.vehicle_no,
            customer_name=tenure.customer_name,
            action_type="status_change",
            user_id=user_id,
            status=status,
            won_premium=won_premium,
            miss_reason=miss_reason,
            notes=notes,
            summary=f"Tenure status updated to {status.upper()}" + (f": {notes}" if notes else ""),
        )
        db.add(act)

    db.flush()
    return tenure

