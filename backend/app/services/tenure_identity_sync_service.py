"""
Tenure Identity & Cross-Workspace Synchronization Service.

Single source of truth for synchronizing vehicle specifications, customer identity,
coverage periods, and shared fixed fees across:
  - TrackedVehicle
  - InsuranceTenure
  - CustomerAccount
  - Linked Sessions and QuotationDraft.fields
  - Linked TenureComparisonEntry rows
"""

from __future__ import annotations

import contextlib
import logging
import re
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any

from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload
from sqlalchemy.orm.attributes import flag_modified

from app.domain.betterment_engine import resolve_quote_inception_date
from app.domain.motor.money import ZERO, q2, to_decimal
from app.models.tables import (
    CustomerAccount,
    InsuranceCompany,
    InsuranceTenure,
    Session as SessionModel,
    TenureComparisonEntry,
    TrackedVehicle,
)
from app.services.customer_account_service import is_same_ssm_brn_pair, merge_customer_accounts
from app.services.identity_normalization_service import (
    normalize_canonical_name,
    normalize_display_name,
    normalize_government_id,
)
from app.services.vehicle_simplifier_service import CANONICAL_BRANDS
from app.services.vehicle_tracking_service import (
    is_provisional_plate_value,
    is_unplated_or_provisional,
    normalize_plate,
    sanitize_manual_vehicle_identifier,
)

logger = logging.getLogger(__name__)

UNIVERSAL_RUNNER_FEE = Decimal("20.00")
TWO_PLACES = Decimal("0.01")

_SHARED_LEDGER_DECISION_KEYS = (
    "customer_name",
    "insured_name",
    "policyholder_name",
    "client_name",
    "ic_or_brn",
    "customer_ic_no",
    "ic_no",
    "nric_no",
    "id_number",
    "vehicle_no",
    "registration_no",
    "veh_reg_no",
    "car_brand",
    "make",
    "car_model",
    "vehicle_model",
    "vehicle_type",
    "ownership_type",
    "client_type",
    "coverage_type",
    "vehicle_year",
    "manufacture_year",
    "engine_cc",
    "engine_no",
    "engine_number",
    "chassis_no",
    "chassis_number",
    "roadtax",
    "road_tax_amount",
    "service_fee",
    "runner_fee",
    "include_road_tax",
    "include_runner_fee",
    "motor_discount_pct",
    "quotation_discount",
    "ncd_percent",
)


def normalize_canonical_coverage_type(raw: Any) -> str | None:
    """Normalize Malaysian motor coverage type variants to canonical Comprehensive / TPFT / Third Party."""
    s = str(raw or "").strip()
    if not s:
        return None
    low = re.sub(r"\s+", " ", s).lower()
    if low in {"n/a", "na"}:
        return "N/A"
    if low == "tba":
        return "TBA"
    if "tpft" in low or "fire" in low or "theft" in low or "kebakaran" in low or "kecurian" in low:
        return "Third Party Fire & Theft"
    if "tpo" in low or "third party" in low or "pihak ketiga" in low or "第三方险" in low:
        return "Third Party"
    if "comp" in low or "comprehensive" in low or "komprehensif" in low or "综合" in low:
        return "Comprehensive"
    return s[:100]


def _default_runner_fee_decimal(db: Session) -> Decimal:
    """Resolve admin-configured default runner fee safely as a Decimal."""
    try:
        from app.services.admin_service import get_runner_fee_default

        val = _to_decimal(get_runner_fee_default(db))
        return val if val > ZERO else UNIVERSAL_RUNNER_FEE
    except Exception:
        return UNIVERSAL_RUNNER_FEE


def _to_decimal(val: Any) -> Decimal:
    """Safely convert any numeric or formatted money string into a 2-decimal Decimal."""
    if val is None:
        return Decimal("0.00")
    if isinstance(val, Decimal):
        return val.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    if isinstance(val, (int, float)):
        return Decimal(str(val)).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    cleaned = re.sub(r"[^\d.\-]", "", str(val).strip())
    if not cleaned or cleaned in {"-", ".", "-."}:
        return Decimal("0.00")
    try:
        return Decimal(cleaned).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError, TypeError):
        return Decimal("0.00")


def _parse_date(val: Any) -> datetime | None:
    if not val:
        return None
    if isinstance(val, datetime):
        return val if val.tzinfo else val.replace(tzinfo=timezone.utc)
    s = str(val).split("T")[0].strip()
    if not s:
        return None
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(s, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def _set_draft_field(fields: dict[str, Any], key: str, value: Any, status: str = "manual_override") -> None:
    if key in fields and isinstance(fields[key], dict):
        fields[key] = {**fields[key], "value": value, "status": status}
    else:
        fields[key] = value


def _update_existing_aliases(fields: dict[str, Any], aliases: tuple[str, ...], value: Any) -> None:
    """Update alias keys only when already present in fields (never bloat drafts with new mirror keys)."""
    for alias in aliases:
        if alias in fields:
            _set_draft_field(fields, alias, value)


def _apply_tenure_fees_and_ncd(
    db: Session,
    tenure: InsuranceTenure,
    *,
    road_tax: float | Decimal | None,
    runner_fee: float | Decimal | None,
    include_road_tax: bool | None,
    include_runner_fee: bool | None,
    windscreen_target: float | Decimal | None,
    ncd_percentage: float | Decimal | None,
    current_ncd: float | Decimal | None = None,
    reset_ncd_to_pdf: bool = False,
    quotation_discount: float | Decimal | None,
    motor_discount_pct: float | Decimal | None = None,
    coverage_type: str | None = None,
) -> bool:
    """Apply fixed fee toggles, Decimal fee amounts, coverage type, and isolated per-tenure NCD."""
    if include_road_tax is not None:
        tenure.include_road_tax = include_road_tax
    elif road_tax is not None and _to_decimal(road_tax) == Decimal("0.00"):
        tenure.include_road_tax = False

    if include_runner_fee is not None:
        tenure.include_runner_fee = include_runner_fee
    elif runner_fee is not None and _to_decimal(runner_fee) == Decimal("0.00"):
        tenure.include_runner_fee = False

    if road_tax is not None:
        rt_dec = max(ZERO, _to_decimal(road_tax))
        if rt_dec > ZERO or include_road_tax is not False or _to_decimal(tenure.road_tax) == ZERO:
            tenure.road_tax = rt_dec

    if runner_fee is not None:
        rf_dec = max(ZERO, _to_decimal(runner_fee))
        if rf_dec > ZERO:
            tenure.runner_fee = rf_dec
        elif include_runner_fee is True:
            tenure.runner_fee = ZERO
        elif _to_decimal(tenure.runner_fee) == ZERO:
            tenure.runner_fee = _default_runner_fee_decimal(db)
    elif tenure.runner_fee is None or (_to_decimal(tenure.runner_fee) == ZERO and tenure.include_runner_fee is not False and include_runner_fee is not False):
        tenure.runner_fee = _default_runner_fee_decimal(db)

    if quotation_discount is not None:
        tenure.quotation_discount = max(ZERO, _to_decimal(quotation_discount))
    if motor_discount_pct is not None:
        from app.domain.motor.discount_calculator import clamp_discount_pct

        tenure.motor_discount_pct = clamp_discount_pct(motor_discount_pct)

    ncd_explicitly_updated = False
    if reset_ncd_to_pdf:
        from app.services.marketing_comparison.ncd_evaluator import sync_tenure_ncd_from_documents

        sync_tenure_ncd_from_documents(db, tenure, reset_manual=True)
        ncd_explicitly_updated = True
    elif ncd_percentage is not None:
        ncd_dec_in = q2(_to_decimal(ncd_percentage))
        if ncd_dec_in < ZERO or ncd_dec_in > Decimal("100.00"):
            raise ValueError("NCD percentage must be between 0 and 100%.")
        tenure.ncd_percentage = ncd_dec_in
        tenure.ncd_source = "manual"
        ncd_explicitly_updated = True

    if windscreen_target is not None:
        tenure.windscreen_target = max(ZERO, _to_decimal(windscreen_target))
    if coverage_type is not None:
        norm_cov = normalize_canonical_coverage_type(coverage_type)
        if norm_cov:
            tenure.coverage_type = norm_cov[:100]

    # Strict per-tenure isolation: never mutate previous_tenure or store stale current_ncd shadow copies.
    if current_ncd is not None:
        logger.warning(
            "Ignoring deprecated current_ncd write on tenure %s to preserve per-tenure NCD isolation",
            tenure.id,
        )
    if (
        (ncd_explicitly_updated or current_ncd is not None)
        and isinstance(tenure.recommended_sum_insured_json, dict)
        and "current_ncd" in tenure.recommended_sum_insured_json
    ):
        cur_json = dict(tenure.recommended_sum_insured_json)
        cur_json.pop("current_ncd", None)
        tenure.recommended_sum_insured_json = cur_json
        flag_modified(tenure, "recommended_sum_insured_json")

    return ncd_explicitly_updated


def _sync_tenure_customer(
    db: Session,
    tenure: InsuranceTenure,
    customer_name: str | None,
    ic_or_brn: str | None,
) -> CustomerAccount | None:
    """Resolve or update CustomerAccount and link to InsuranceTenure."""
    clean_cust_name = customer_name.strip() if (customer_name and customer_name.strip()) else None
    clean_ic = ic_or_brn.strip() if (ic_or_brn and ic_or_brn.strip()) else None

    if clean_cust_name:
        tenure.customer_name = clean_cust_name
    if not clean_cust_name and not clean_ic:
        return tenure.customer

    cust = tenure.customer or (db.get(CustomerAccount, tenure.customer_id) if tenure.customer_id else None)
    if not cust:
        from app.services.marketing_comparison_service import resolve_or_create_customer
        cust, _ = resolve_or_create_customer(
            db,
            raw_name=clean_cust_name or tenure.customer_name,
            raw_id=clean_ic,
        )
    if not cust:
        return None

    tenure.customer_id = cust.id
    if clean_cust_name:
        disp_cust_name = (
            (normalize_display_name(clean_cust_name) or clean_cust_name)
            if clean_cust_name == clean_cust_name.upper()
            else clean_cust_name
        )
        cust.canonical_name = disp_cust_name
        tenure.customer_name = disp_cust_name
    if clean_ic:
        from app.services.identity_normalization_service import extract_dual_government_ids

        parsed = extract_dual_government_ids(clean_ic, customer_name=clean_cust_name or cust.canonical_name)
        target_id = parsed["primary_id"] or clean_ic
        norm_type = parsed["id_type"] if parsed["primary_id"] else None
        raw_alnum = re.sub(r"[^A-Za-z0-9]", "", clean_ic.upper())
        toks = list(dict.fromkeys(
            t for t in (
                target_id.upper(),
                (parsed["new_brn"] or "").upper(),
                (parsed["old_brn"] or "").upper(),
                raw_alnum,
            )
            if t
        ))
        existing_owner = db.scalar(
            select(CustomerAccount).where(
                or_(
                    func.upper(CustomerAccount.id_number).in_(toks),
                    func.upper(CustomerAccount.new_brn).in_(toks),
                    func.upper(CustomerAccount.old_brn).in_(toks),
                ),
                CustomerAccount.id != cust.id,
            )
        )
        if existing_owner is not None:
            same_entity = (
                (
                    clean_cust_name
                    and normalize_canonical_name(clean_cust_name) == normalize_canonical_name(existing_owner.canonical_name)
                )
                or (
                    normalize_canonical_name(cust.canonical_name)
                    == normalize_canonical_name(existing_owner.canonical_name)
                )
                or str(cust.id_number or "").strip().upper().startswith(("PENDING-", "AUTO-", "TEMP-"))
                or is_same_ssm_brn_pair(cust.id_number, target_id)
            )
            if same_entity:
                cust = merge_customer_accounts(db, keeper=existing_owner, duplicate=cust)
                if clean_cust_name:
                    cust.canonical_name = clean_cust_name
                if parsed["new_brn"] and not cust.new_brn:
                    cust.new_brn = parsed["new_brn"]
                if parsed["old_brn"] and not cust.old_brn:
                    cust.old_brn = parsed["old_brn"]
                tenure.customer_id = cust.id
            else:
                from app.services.identity_normalization_service import are_distinct_companies

                candidate_name = clean_cust_name or cust.canonical_name
                if candidate_name and are_distinct_companies(candidate_name, existing_owner.canonical_name):
                    logger.warning(
                        "Refused cross-company customer_id reassignment on tenure %s (%s vs %s / %s)",
                        tenure.id,
                        candidate_name,
                        existing_owner.canonical_name,
                        target_id,
                    )
                else:
                    tenure.customer_id = existing_owner.id
                    tenure.customer_name = clean_cust_name or existing_owner.canonical_name
                    cust = existing_owner
        else:
            cust.id_number = target_id
            if norm_type:
                cust.id_type = norm_type
            if parsed["new_brn"] and not cust.new_brn:
                cust.new_brn = parsed["new_brn"]
            if parsed["old_brn"] and not cust.old_brn:
                cust.old_brn = parsed["old_brn"]

    db.execute(
        update(InsuranceTenure)
        .where(InsuranceTenure.customer_id == cust.id)
        .values(customer_name=cust.canonical_name)
    )
    return cust


def _infer_brand_from_model(car_model: str) -> str | None:
    model_upper = car_model.strip().upper()
    for key, canonical_brand in CANONICAL_BRANDS.items():
        if model_upper == key or model_upper.startswith(key + " "):
            return canonical_brand
    return None


def _sync_tenure_vehicle(
    db: Session,
    tenure: InsuranceTenure,
    *,
    vehicle_no: str | None,
    car_brand: str | None,
    car_model: str | None,
    engine_cc: str | None,
    manufacture_year: int | None,
    chassis_no: str | None,
    engine_no: str | None,
    powertrain: str | None,
    vehicle_type: str | None = None,
    ownership_type: str | None = None,
) -> TrackedVehicle | None:
    """Resolve or update TrackedVehicle specifications for this tenure (chassis-first + plate history)."""
    from app.services.insurance_tenure_service import (
        is_valid_chassis,
        normalize_chassis,
        record_vehicle_plate_history,
    )
    from app.services.vehicle_tracking_service import (
        _close_open_plate_history,
        _find_vehicles_by_plate,
        is_provisional_plate_value,
        is_valid_malaysian_plate,
        is_valid_manual_plate,
        merge_tracked_vehicles,
    )

    clean_chassis = normalize_chassis(chassis_no)
    clean_engine = re.sub(r"[^A-Z0-9]", "", (engine_no or "").upper().strip())
    raw_vno = vehicle_no.strip() if vehicle_no is not None else None
    norm_plate = normalize_plate(raw_vno) if raw_vno else None
    is_explicit_unplate = bool(
        vehicle_no is not None
        and (
            not raw_vno
            or is_provisional_plate_value(raw_vno)
        )
    )
    has_valid_plate = bool(
        norm_plate
        and not is_explicit_unplate
        and (
            is_valid_malaysian_plate(norm_plate)
            or is_valid_manual_plate(norm_plate, chassis_no=clean_chassis)[0]
        )
    )
    if has_valid_plate and norm_plate:
        tenure.vehicle_no = norm_plate
    elif is_explicit_unplate:
        tenure.vehicle_no = "N/A"
    elif is_provisional_plate_value(tenure.vehicle_no):
        tenure.vehicle_no = "N/A"

    tv = tenure.tracked_vehicle or (
        db.get(TrackedVehicle, tenure.tracked_vehicle_id) if tenure.tracked_vehicle_id else None
    )

    # Prefer matching by normalized chassis_no first
    if clean_chassis and (not tv or normalize_chassis(tv.chassis_no) != clean_chassis):
        chassis_tv = db.scalar(
            select(TrackedVehicle).where(
                or_(
                    TrackedVehicle.chassis_no == clean_chassis,
                    func.replace(func.upper(TrackedVehicle.chassis_no), "-", "") == clean_chassis,
                    TrackedVehicle.vehicle_no == clean_chassis,
                )
            )
        )
        if chassis_tv:
            tv = chassis_tv

    target_plate = norm_plate if has_valid_plate else (
        normalize_plate(tenure.vehicle_no)
        if tenure.vehicle_no and not is_provisional_plate_value(tenure.vehicle_no)
        else ""
    )
    if target_plate and not is_explicit_unplate and not tv:
        existing_tv = db.scalar(select(TrackedVehicle).where(TrackedVehicle.vehicle_no == target_plate))
        if existing_tv:
            ex_chassis = normalize_chassis(existing_tv.chassis_no)
            if not clean_chassis or not ex_chassis or ex_chassis == clean_chassis:
                tv = existing_tv
    if not tv:
        norm_init_chassis = sanitize_manual_vehicle_identifier(chassis_no, field_label="chassis number")
        tv = TrackedVehicle(
            vehicle_no=target_plate if (has_valid_plate and target_plate) else None,
            is_provisional=not (has_valid_plate and target_plate),
            chassis_no=norm_init_chassis,
        )
        db.add(tv)
        db.flush()

    if not tv:
        return None

    tenure.tracked_vehicle = tv
    tenure.tracked_vehicle_id = tv.id

    # Apply vehicle category & ownership BEFORE parsing engine_cc so unit defaults follow the new category
    if (vehicle_type is not None and vehicle_type.strip()) or (
        ownership_type is not None and ownership_type.strip()
    ):
        from app.extraction.entity_classifier import (
            combine_vehicle_category_and_ownership,
            normalize_ownership_type,
            split_vehicle_type_and_ownership,
        )

        canonical_vtypes = {
            "Car",
            "CompanyCar",
            "NonSaloonCar",
            "EVSaloonCar",
            "EVNonSaloonCar",
            "Motorcycle",
            "CompanyMotorcycle",
            "EVMotorcycle",
            "Lorry",
            "EVCommercial",
            "Others",
        }
        raw_vt_clean = vehicle_type.strip() if (vehicle_type and vehicle_type.strip()) else ""
        raw_own_in = normalize_ownership_type(ownership_type)
        if raw_vt_clean and raw_vt_clean not in canonical_vtypes and raw_own_in is None:
            # Preserve descriptive labels when passed directly without explicit ownership change
            tv.vehicle_type = raw_vt_clean
            if hasattr(tv, "ownership_type") and not getattr(tv, "ownership_type", None):
                tv.ownership_type = "Company" if "company" in raw_vt_clean.lower() else "Private"
        else:
            raw_vt_in = raw_vt_clean or tv.vehicle_type
            base_cat, implied_own = split_vehicle_type_and_ownership(raw_vt_in, raw_own_in)
            eff_vt, eff_own = combine_vehicle_category_and_ownership(
                base_cat,
                raw_own_in or implied_own,
            )
            tv.vehicle_type = eff_vt
            if hasattr(tv, "ownership_type"):
                tv.ownership_type = eff_own
    if hasattr(tv, "powertrain") and powertrain is not None:
        pt_clean = powertrain.strip().upper()
        setattr(tv, "powertrain", pt_clean or None)

    if car_brand is not None:
        tv.car_brand = car_brand.strip() or None
    if manufacture_year and manufacture_year > 1900:
        tv.manufacture_year = manufacture_year
    if engine_cc is not None:
        raw_cc_in = engine_cc.strip()
        if raw_cc_in == "":
            tv.engine_cc = None
        else:
            from app.domain.motor.vehicle_capacity import VehicleCapacityParser

            parsed_cap = VehicleCapacityParser.parse(
                raw_cc_in,
                vehicle_type=tv.vehicle_type,
                allow_bare_number=True,
            )
            if parsed_cap is not None:
                tv.engine_cc = parsed_cap.format_canonical()
    if car_model is not None:
        clean_mod = car_model.strip()
        tv.car_model = clean_mod or None
        if clean_mod and car_brand is None:
            tv.car_brand = _infer_brand_from_model(clean_mod) or tv.car_brand
    if engine_no is not None:
        if engine_no.strip() == "":
            tv.engine_no = None
        else:
            norm_e = sanitize_manual_vehicle_identifier(engine_no, field_label="engine number")
            if norm_e:
                if len(norm_e) >= 5:
                    e_clash = db.scalar(
                        select(TrackedVehicle).where(TrackedVehicle.engine_no == norm_e, TrackedVehicle.id != tv.id)
                    )
                    if e_clash:
                        raise ValueError("Engine number is already assigned to another vehicle.")
                tv.engine_no = norm_e
    if chassis_no is not None:
        if chassis_no.strip() == "":
            tv.chassis_no = None
        else:
            norm_c = sanitize_manual_vehicle_identifier(chassis_no, field_label="chassis number")
            if norm_c:
                if len(norm_c) >= 8:
                    c_clash = db.scalar(
                        select(TrackedVehicle).where(TrackedVehicle.chassis_no == norm_c, TrackedVehicle.id != tv.id)
                    )
                    if c_clash:
                        raise ValueError("Chassis number is already assigned to another vehicle.")
                tv.chassis_no = norm_c

    if has_valid_plate and norm_plate:
        if normalize_plate(tv.vehicle_no) != norm_plate or getattr(tv, "is_provisional", False):
            tv_chassis_norm = normalize_chassis(tv.chassis_no)
            for other in _find_vehicles_by_plate(db, norm_plate):
                if other.id == tv.id:
                    continue
                other_chassis = normalize_chassis(other.chassis_no)
                if other_chassis and tv_chassis_norm and other_chassis != tv_chassis_norm:
                    _close_open_plate_history(db, other.id)
                    other.vehicle_no = None
                    other.is_provisional = True
                    db.flush()
                else:
                    tv = merge_tracked_vehicles(db, tv, other)
            tv.vehicle_no = norm_plate
            tv.is_provisional = False
        record_vehicle_plate_history(
            db,
            tracked_vehicle=tv,
            new_plate=norm_plate,
            source_tenure_id=tenure.id,
            allow_manual=True,
        )
    elif is_explicit_unplate or (
        tv.vehicle_no is not None
        and (
            is_provisional_plate_value(tv.vehicle_no)
            or (clean_chassis and normalize_plate(tv.vehicle_no) == clean_chassis)
            or (clean_engine and len(clean_engine) >= 5 and normalize_plate(tv.vehicle_no) == clean_engine)
        )
    ):
        if tv.vehicle_no and not is_provisional_plate_value(tv.vehicle_no):
            _close_open_plate_history(db, tv.id)
        tv.vehicle_no = None
        tv.is_provisional = True
        if is_explicit_unplate or not is_valid_malaysian_plate(tenure.vehicle_no):
            tenure.vehicle_no = "N/A"

    return tv


def _update_single_draft_fields(
    fields: dict[str, Any],
    *,
    tenure: InsuranceTenure,
    cust: CustomerAccount | None,
    tv: TrackedVehicle | None,
    vehicle_type: str | None,
    powertrain: str | None,
    dt_start: datetime | None,
    dt_end: datetime | None,
    eff_rt: Decimal,
    eff_rf: Decimal,
    clear_engine_cc: bool = False,
    clear_engine_no: bool = False,
    clear_chassis_no: bool = False,
    respect_manual_decisions: dict[str, Any] | None = None,
    ncd_explicitly_updated: bool = False,
    reset_ncd_to_pdf: bool = False,
    session_obj: Any = None,
) -> dict[str, Any]:
    """Return updated draft fields dictionary with canonical identity and fee totals."""
    f = dict(fields)
    decisions = respect_manual_decisions or {}

    def _is_manual(key: str) -> bool:
        d = decisions.get(key)
        return isinstance(d, dict) and d.get("decision") in ("clear", "edit")

    canonical_name = cust.canonical_name if cust else tenure.customer_name
    if canonical_name and not _is_manual("customer_name"):
        _set_draft_field(f, "customer_name", canonical_name)
        _update_existing_aliases(f, ("insured_name", "policyholder_name", "client_name"), canonical_name)
    if cust and cust.id_number and not str(cust.id_number).strip().upper().startswith(("PENDING-", "AUTO-", "TEMP-")) and not _is_manual("ic_or_brn"):
        _set_draft_field(f, "ic_or_brn", cust.id_number)
        _update_existing_aliases(f, ("customer_ic_no", "ic_no", "nric_no", "id_number"), cust.id_number)
    if tenure.vehicle_no and not _is_manual("vehicle_no"):
        _set_draft_field(f, "vehicle_no", tenure.vehicle_no)
        _update_existing_aliases(f, ("registration_no", "veh_reg_no"), tenure.vehicle_no)

    if tv:
        if tv.car_brand and not _is_manual("car_brand"):
            _set_draft_field(f, "car_brand", tv.car_brand)
            _update_existing_aliases(f, ("make",), tv.car_brand)
        if tv.car_model and not _is_manual("car_model"):
            _set_draft_field(f, "car_model", tv.car_model)
            _update_existing_aliases(f, ("vehicle_model",), tv.car_model)
        if clear_engine_cc:
            f["engine_cc"] = {
                "value": "",
                "source": "manual_clear",
                "status": "ready",
                "warnings": [],
                "message": "",
            }
        elif tv.engine_cc:
            _set_draft_field(f, "engine_cc", tv.engine_cc)
            if isinstance(f.get("engine_cc"), dict):
                f["engine_cc"]["source"] = "manual"
        if tv.manufacture_year:
            _set_draft_field(f, "vehicle_year", str(tv.manufacture_year))
            _update_existing_aliases(f, ("manufacture_year",), str(tv.manufacture_year))
        if clear_chassis_no:
            _set_draft_field(f, "chassis_no", "")
            _update_existing_aliases(f, ("chassis_number",), "")
        elif tv.chassis_no:
            _set_draft_field(f, "chassis_no", tv.chassis_no)
            _update_existing_aliases(f, ("chassis_number",), tv.chassis_no)
        if clear_engine_no:
            _set_draft_field(f, "engine_no", "")
            _update_existing_aliases(f, ("engine_number",), "")
        elif tv.engine_no:
            _set_draft_field(f, "engine_no", tv.engine_no)
            _update_existing_aliases(f, ("engine_number",), tv.engine_no)
        pt_val = getattr(tv, "powertrain", None) or (powertrain.strip().upper() if powertrain and powertrain.strip() else None)
        if pt_val:
            _set_draft_field(f, "powertrain", pt_val)
    elif powertrain and powertrain.strip():
        _set_draft_field(f, "powertrain", powertrain.strip().upper())

    eff_vtype = (
        tv.vehicle_type if tv and tv.vehicle_type else None
    ) or (vehicle_type.strip() if vehicle_type and vehicle_type.strip() else None)
    if eff_vtype:
        _set_draft_field(f, "vehicle_type", eff_vtype)
    eff_own = str(getattr(tv, "ownership_type", None) or "").strip() if tv else ""
    if eff_own:
        _set_draft_field(
            f,
            "ownership_type",
            "Company" if eff_own.lower() == "company" else "Private",
        )
        _set_draft_field(
            f,
            "client_type",
            "Company" if eff_own.lower() == "company" else "Individual",
        )
    eff_cov_type = getattr(tenure, "coverage_type", None)
    if eff_cov_type and str(eff_cov_type).strip():
        _set_draft_field(f, "coverage_type", str(eff_cov_type).strip())
    if dt_start:
        _set_draft_field(f, "cover_start_date", dt_start.strftime("%Y-%m-%d"))
        _set_draft_field(f, "coverage_start_date", dt_start.isoformat())
    if dt_end:
        _set_draft_field(f, "cover_end_date", dt_end.strftime("%Y-%m-%d"))
        _set_draft_field(f, "coverage_end_date", dt_end.isoformat())
    if dt_start and dt_end:
        _set_draft_field(f, "cover_period", f"{dt_start.strftime('%d/%m/%Y')} - {dt_end.strftime('%d/%m/%Y')}")
    if reset_ncd_to_pdf:
        from app.services.marketing_comparison.ncd_evaluator import _extract_pdf_ncd_from_session

        restored_ncd = _extract_pdf_ncd_from_session(session_obj, ignore_manual_override=True) if session_obj is not None else None
        if restored_ncd is not None:
            ncd_dec = q2(restored_ncd)
            ncd_str = f"{ncd_dec.normalize():f}" if ncd_dec != ZERO else "0"
            cur_ncd_obj = f.get("ncd_percent")
            if isinstance(cur_ncd_obj, dict):
                f["ncd_percent"] = {
                    **cur_ncd_obj,
                    "value": ncd_str,
                    "detected_value": ncd_str,
                    "status": "ready",
                }
            else:
                f["ncd_percent"] = {"value": ncd_str, "detected_value": ncd_str, "status": "ready"}
    elif ncd_explicitly_updated and tenure.ncd_percentage is not None:
        ncd_dec = q2(tenure.ncd_percentage)
        ncd_str = f"{ncd_dec.normalize():f}" if ncd_dec != ZERO else "0"
        _set_draft_field(f, "ncd_percent", ncd_str)

    inc_rt_bool = tenure.include_road_tax is not False
    inc_rf_bool = tenure.include_runner_fee is not False
    stored_rt = max(ZERO, _to_decimal(tenure.road_tax))
    stored_rf = max(ZERO, _to_decimal(tenure.runner_fee))

    _set_draft_field(f, "include_road_tax", "true" if inc_rt_bool else "false", status="ready")
    _set_draft_field(f, "include_runner_fee", "true" if inc_rf_bool else "false", status="ready")
    _set_draft_field(f, "roadtax", f"{stored_rt:.2f}")
    _update_existing_aliases(f, ("road_tax_amount",), f"{stored_rt:.2f}")
    _set_draft_field(f, "service_fee", f"{stored_rf:.2f}")
    _update_existing_aliases(f, ("runner_fee",), f"{stored_rf:.2f}")

    from app.domain.motor.discount_calculator import calculate_motor_discount

    raw_prem = f.get("premium") or f.get("premium_due") or f.get("basic_premium_vehicle")
    val_prem = raw_prem.get("value") if isinstance(raw_prem, dict) else raw_prem
    prem_dec = _to_decimal(val_prem)
    pct_val = getattr(tenure, "motor_discount_pct", Decimal("0.00")) or Decimal("0.00")
    flat_val = getattr(tenure, "quotation_discount", Decimal("0.00")) or Decimal("0.00")
    disc_bd = calculate_motor_discount(prem_dec, pct_val, flat_val)
    _set_draft_field(f, "motor_discount_pct", f"{disc_bd.motor_discount_pct:.2f}", status="ready")
    if not isinstance(f.get("motor_discount_pct"), dict):
        f["motor_discount_pct"] = {"value": f"{disc_bd.motor_discount_pct:.2f}", "status": "ready"}
    _set_draft_field(f, "motor_discount_amount", f"{disc_bd.pct_discount_amount:.2f}", status="ready")
    if not isinstance(f.get("motor_discount_amount"), dict):
        f["motor_discount_amount"] = {"value": f"{disc_bd.pct_discount_amount:.2f}", "status": "ready"}
    _set_draft_field(f, "quotation_discount", f"{disc_bd.flat_discount_amount:.2f}", status="ready")
    if not isinstance(f.get("quotation_discount"), dict):
        f["quotation_discount"] = {"value": f"{disc_bd.flat_discount_amount:.2f}", "status": "ready"}
    _set_draft_field(f, "effective_discount", f"{disc_bd.effective_discount:.2f}", status="ready")
    if not isinstance(f.get("effective_discount"), dict):
        f["effective_discount"] = {"value": f"{disc_bd.effective_discount:.2f}", "status": "ready"}
    _set_draft_field(f, "net_motor_premium", f"{disc_bd.net_motor_premium:.2f}", status="ready")
    if not isinstance(f.get("net_motor_premium"), dict):
        f["net_motor_premium"] = {"value": f"{disc_bd.net_motor_premium:.2f}", "status": "ready"}
    tot_dec = disc_bd.net_total_payable(eff_rt, eff_rf)
    _set_draft_field(f, "total_amount", f"{tot_dec:.2f}")
    return f


def apply_canonical_ledger_identity_to_fields(
    fields: dict[str, Any],
    *,
    tenure: InsuranceTenure | None,
    tv: TrackedVehicle | None,
    cust: CustomerAccount | None,
    sync_plate: bool = True,
    overwrite_existing: bool = True,
    respect_manual_decisions: dict[str, Any] | None = None,
    sync_shared_terms: bool = False,
) -> dict[str, Any]:
    """
    Overlay constant customer & vehicle identity (and optionally shared tenure commercial terms)
    from the Comparison Table Left Ledger onto a QuotationDraft.fields dict without touching
    per-quotation variable terms (sum_insured, premium, perils, add-ons).
    """
    from app.extraction.candidate_finder import is_blocked_vehicle_field_value, is_placeholder_customer_name
    from app.services.vehicle_tracking_service import (
        is_provisional_plate_value,
        normalize_chassis_strict,
        normalize_engine_strict,
        normalize_plate as _norm_plate_cmp,
    )

    f = dict(fields or {})
    decisions = respect_manual_decisions or {}

    def _has_manual_decision(key: str, *, clear_only: bool = False) -> bool:
        d = decisions.get(key)
        if not isinstance(d, dict):
            return False
        dec = d.get("decision")
        if clear_only:
            return dec == "clear"
        return dec in ("clear", "edit")

    def _current_str(key: str) -> str:
        cur = f.get(key)
        return str(cur.get("value") or "").strip() if isinstance(cur, dict) else str(cur or "").strip()

    def _set_identity_value(
        key: str,
        val: str,
        *,
        aliases: tuple[str, ...] = (),
        is_cust: bool = False,
        clear_only_decision: bool = False,
        force: bool = False,
    ) -> None:
        if _has_manual_decision(key, clear_only=clear_only_decision):
            return
        if overwrite_existing or force:
            cur = f.get(key)
            if isinstance(cur, dict):
                f[key] = {**cur, "value": val, "status": "ready", "message": ""}
            elif key in f:
                f[key] = val
            else:
                f[key] = {"value": val, "status": "ready", "message": ""}
            _update_existing_aliases(f, aliases, val)
            return

        cur_s = _current_str(key)
        is_bad = is_placeholder_customer_name(cur_s) if is_cust else is_blocked_vehicle_field_value(cur_s)
        if not cur_s or is_bad:
            f[key] = {"value": val, "status": "ready", "message": ""}
        for alias in aliases:
            if alias in f:
                alias_s = _current_str(alias)
                alias_bad = is_placeholder_customer_name(alias_s) if is_cust else is_blocked_vehicle_field_value(alias_s)
                if not alias_s or alias_bad:
                    _set_draft_field(f, alias, val, status="ready")

    cust_name = (
        (getattr(cust, "canonical_name", None) if cust else None)
        or (getattr(tenure, "customer_name", None) if tenure else None)
        or ""
    ).strip()
    if cust_name and not is_placeholder_customer_name(cust_name):
        _set_identity_value(
            "customer_name",
            cust_name,
            aliases=("insured_name", "policyholder_name", "client_name"),
            is_cust=True,
            clear_only_decision=True,
        )

    cust_ic = str(getattr(cust, "id_number", None) or "").strip() if cust else ""
    if (
        cust_ic
        and not cust_ic.upper().startswith(("AUTO-", "TEMP-", "PENDING-"))
        and not is_blocked_vehicle_field_value(cust_ic)
    ):
        _set_identity_value(
            "ic_or_brn",
            cust_ic,
            aliases=("customer_ic_no", "ic_no", "nric_no", "id_number"),
            clear_only_decision=True,
        )

    if sync_plate:
        raw_t_plate = str(getattr(tenure, "vehicle_no", None) or "").strip() if tenure else ""
        raw_tv_plate = str(getattr(tv, "vehicle_no", None) or "").strip() if tv else ""
        is_tv_unplated = bool(tv and (tv.vehicle_no is None or is_provisional_plate_value(raw_tv_plate)))
        canonical_chassis = normalize_chassis_strict(getattr(tv, "chassis_no", None)) if tv else None
        canonical_engine = normalize_engine_strict(getattr(tv, "engine_no", None)) if tv else None

        plate = raw_tv_plate if (raw_tv_plate and not is_provisional_plate_value(raw_tv_plate)) else raw_t_plate
        if is_tv_unplated or (plate and is_provisional_plate_value(plate)):
            plate = "N/A"

        cur_plate = _current_str("vehicle_no")
        cur_plate_norm = _norm_plate_cmp(cur_plate)
        cur_is_chassis_or_engine = bool(
            cur_plate_norm
            and (
                (canonical_chassis and cur_plate_norm == canonical_chassis)
                or (canonical_engine and cur_plate_norm == canonical_engine)
            )
        )
        if not _has_manual_decision("vehicle_no"):
            if cur_is_chassis_or_engine:
                _set_identity_value(
                    "vehicle_no",
                    plate or "N/A",
                    aliases=("registration_no", "veh_reg_no"),
                )
            elif plate and plate != "N/A" and not is_blocked_vehicle_field_value(plate):
                same_norm_plate = bool(
                    cur_plate
                    and not is_blocked_vehicle_field_value(cur_plate)
                    and not is_provisional_plate_value(cur_plate)
                    and cur_plate_norm == _norm_plate_cmp(plate)
                )
                if not same_norm_plate:
                    _set_identity_value(
                        "vehicle_no",
                        plate,
                        aliases=("registration_no", "veh_reg_no"),
                    )
            elif plate == "N/A" and (not cur_plate or is_provisional_plate_value(cur_plate) or is_blocked_vehicle_field_value(cur_plate)):
                _set_identity_value(
                    "vehicle_no",
                    "N/A",
                    aliases=("registration_no", "veh_reg_no"),
                )

    if tv:
        brand = str(getattr(tv, "car_brand", None) or "").strip()
        if brand and not is_blocked_vehicle_field_value(brand):
            _set_identity_value("car_brand", brand, aliases=("make",), clear_only_decision=True)

        model = str(getattr(tv, "car_model", None) or "").strip()
        if model and not is_blocked_vehicle_field_value(model):
            _set_identity_value("car_model", model, aliases=("vehicle_model",), clear_only_decision=True)

        vtype = str(getattr(tv, "vehicle_type", None) or "").strip()
        if vtype and not is_blocked_vehicle_field_value(vtype):
            _set_identity_value("vehicle_type", vtype, clear_only_decision=True)

        own_type = str(getattr(tv, "ownership_type", None) or "").strip()
        if own_type:
            _set_identity_value(
                "ownership_type",
                "Company" if own_type.lower() == "company" else "Private",
                clear_only_decision=True,
            )
            _set_identity_value(
                "client_type",
                "Company" if own_type.lower() == "company" else "Individual",
                clear_only_decision=True,
            )

        yom = getattr(tv, "manufacture_year", None)
        if yom and int(yom) > 1900:
            _set_identity_value("vehicle_year", str(yom), aliases=("manufacture_year",), clear_only_decision=True)

        eng_cc = str(getattr(tv, "engine_cc", None) or "").strip()
        if eng_cc and not is_blocked_vehicle_field_value(eng_cc):
            from app.domain.motor.vehicle_capacity import VehicleCapacityParser

            eff_vt = str(getattr(tv, "vehicle_type", None) or _current_str("vehicle_type") or "").strip()
            tv_cc_ok = VehicleCapacityParser.is_plausible_for_vehicle(eng_cc, vehicle_type=eff_vt)
            cur_cc = _current_str("engine_cc")
            cur_cc_ok = bool(cur_cc) and VehicleCapacityParser.is_plausible_for_vehicle(cur_cc, vehicle_type=eff_vt)
            if tv_cc_ok or not cur_cc_ok:
                _set_identity_value("engine_cc", eng_cc, clear_only_decision=True)

        strict_eng = normalize_engine_strict(getattr(tv, "engine_no", None))
        if strict_eng:
            _set_identity_value("engine_no", strict_eng, aliases=("engine_number",), clear_only_decision=True)

        strict_chs = normalize_chassis_strict(getattr(tv, "chassis_no", None))
        if strict_chs:
            _set_identity_value("chassis_no", strict_chs, aliases=("chassis_number",), clear_only_decision=True)

        pt = str(getattr(tv, "powertrain", None) or "").strip().upper()
        if pt and not is_blocked_vehicle_field_value(pt):
            _set_identity_value("powertrain", pt, clear_only_decision=True)

    if sync_shared_terms and tenure is not None:
        cov_type = str(getattr(tenure, "coverage_type", None) or "").strip()
        if cov_type:
            _set_identity_value("coverage_type", cov_type, clear_only_decision=True)

        inc_rt = getattr(tenure, "include_road_tax", True)
        inc_rf = getattr(tenure, "include_runner_fee", True)
        _set_identity_value("include_road_tax", "true" if inc_rt is not False else "false")
        _set_identity_value("include_runner_fee", "true" if inc_rf is not False else "false")

        t_rt = _to_decimal(getattr(tenure, "road_tax", None))
        if t_rt > ZERO or inc_rt is False:
            _set_identity_value("roadtax", f"{t_rt:.2f}", aliases=("road_tax_amount",))

        t_rf = _to_decimal(getattr(tenure, "runner_fee", None))
        if t_rf > ZERO or inc_rf is False:
            _set_identity_value("service_fee", f"{t_rf:.2f}", aliases=("runner_fee",))

        t_pct = getattr(tenure, "motor_discount_pct", None)
        if t_pct is not None:
            _set_identity_value("motor_discount_pct", f"{_to_decimal(t_pct):.2f}")

        t_flat = getattr(tenure, "quotation_discount", None)
        if t_flat is not None:
            _set_identity_value("quotation_discount", f"{_to_decimal(t_flat):.2f}")

        t_ncd = getattr(tenure, "ncd_percentage", None)
        if t_ncd is not None and getattr(tenure, "ncd_source", None) == "manual":
            ncd_dec = q2(t_ncd)
            ncd_str = f"{ncd_dec.normalize():f}" if ncd_dec != ZERO else "0"
            _set_identity_value("ncd_percent", ncd_str)

    return f


def _sync_customer_identity_draft_fields(
    fields: dict[str, Any],
    cust: CustomerAccount | None,
) -> dict[str, Any]:
    """Update only policyholder/customer identity keys on a linked sibling draft."""
    if not cust:
        return fields
    f = dict(fields)
    if cust.canonical_name:
        _set_draft_field(f, "customer_name", cust.canonical_name)
        for alias in ("insured_name", "policyholder_name", "client_name"):
            if alias in f:
                _set_draft_field(f, alias, cust.canonical_name)
    if cust.id_number:
        _set_draft_field(f, "ic_or_brn", cust.id_number)
        for alias in ("customer_ic_no", "ic_no", "nric_no", "id_number"):
            if alias in f:
                _set_draft_field(f, alias, cust.id_number)
    return f


def _sync_vehicle_spec_draft_fields(
    fields: dict[str, Any],
    tv: TrackedVehicle | None,
    *,
    vehicle_type: str | None,
    powertrain: str | None,
    sync_plate: bool = True,
    clear_engine_cc: bool = False,
    clear_chassis_no: bool = False,
    clear_engine_no: bool = False,
) -> dict[str, Any]:
    """Update only physical vehicle specifications on a draft (never dates/fees)."""
    f = dict(fields)
    if tv:
        if sync_plate:
            target_plate_display = (
                tv.vehicle_no
                if (tv.vehicle_no and not is_provisional_plate_value(tv.vehicle_no))
                else "N/A"
            )
            _set_draft_field(f, "vehicle_no", target_plate_display)
            _update_existing_aliases(f, ("registration_no", "veh_reg_no"), target_plate_display)
        if tv.car_brand:
            _set_draft_field(f, "car_brand", tv.car_brand)
            _update_existing_aliases(f, ("make",), tv.car_brand)
        if tv.car_model:
            _set_draft_field(f, "car_model", tv.car_model)
            _update_existing_aliases(f, ("vehicle_model",), tv.car_model)
        if clear_engine_cc:
            f["engine_cc"] = {
                "value": "",
                "source": "manual_clear",
                "status": "ready",
                "warnings": [],
                "message": "",
            }
        elif tv.engine_cc:
            _set_draft_field(f, "engine_cc", tv.engine_cc)
            if isinstance(f.get("engine_cc"), dict):
                f["engine_cc"]["source"] = "manual"
        if clear_chassis_no:
            _set_draft_field(f, "chassis_no", "")
            _update_existing_aliases(f, ("chassis_number",), "")
        elif tv.chassis_no:
            _set_draft_field(f, "chassis_no", tv.chassis_no)
            _update_existing_aliases(f, ("chassis_number",), tv.chassis_no)
        if clear_engine_no:
            _set_draft_field(f, "engine_no", "")
            _update_existing_aliases(f, ("engine_number",), "")
        elif tv.engine_no:
            _set_draft_field(f, "engine_no", tv.engine_no)
            _update_existing_aliases(f, ("engine_number",), tv.engine_no)
        if tv.manufacture_year:
            _set_draft_field(f, "vehicle_year", str(tv.manufacture_year))
            _update_existing_aliases(f, ("manufacture_year",), str(tv.manufacture_year))
    eff_vtype = (
        tv.vehicle_type if tv and tv.vehicle_type else None
    ) or (vehicle_type.strip() if vehicle_type and vehicle_type.strip() else None)
    if eff_vtype:
        _set_draft_field(f, "vehicle_type", eff_vtype)
    eff_own = str(getattr(tv, "ownership_type", None) or "").strip() if tv else ""
    if eff_own:
        _set_draft_field(
            f,
            "ownership_type",
            "Company" if eff_own.lower() == "company" else "Private",
        )
        _set_draft_field(
            f,
            "client_type",
            "Company" if eff_own.lower() == "company" else "Individual",
        )
    eff_pt = (powertrain.strip().upper() if powertrain and powertrain.strip() else None) or (
        str(getattr(tv, "powertrain", None) or "").strip().upper() if tv else None
    )
    if eff_pt:
        _set_draft_field(f, "powertrain", eff_pt)
    return f


def _propagate_to_session_drafts(
    db: Session,
    tenure: InsuranceTenure,
    cust: CustomerAccount | None,
    tv: TrackedVehicle | None,
    *,
    vehicle_type: str | None,
    powertrain: str | None,
    dt_start: datetime | None,
    dt_end: datetime | None,
    eff_rt: Decimal,
    eff_rf: Decimal,
    clear_engine_cc: bool = False,
    clear_engine_no: bool = False,
    clear_chassis_no: bool = False,
    source_draft_id: str | None = None,
    ncd_explicitly_updated: bool = False,
    reset_ncd_to_pdf: bool = False,
) -> None:
    """Propagate canonical changes with strict vehicle/tenure vs customer-only isolation."""
    session_conditions = [SessionModel.tenure_id == tenure.id]
    if tv is not None:
        session_conditions.append(SessionModel.tracked_vehicle_id == tv.id)
    if cust is not None:
        session_conditions.append(SessionModel.customer_id == cust.id)

    linked_sessions = list(
        db.scalars(
            select(SessionModel).where(
                or_(*session_conditions),
                or_(SessionModel.tenure_id == tenure.id, SessionModel.is_test.is_(False)),
            )
        ).all()
    )
    for s in linked_sessions:
        if getattr(s, "is_test", False) and s.tenure_id != tenure.id:
            continue

        same_tenure = s.tenure_id == tenure.id
        same_vehicle = tv is not None and s.tracked_vehicle_id == tv.id

        if same_tenure:
            if cust and s.customer_id != cust.id:
                s.customer_id = cust.id
            if tv and s.tracked_vehicle_id != tv.id:
                s.tracked_vehicle_id = tv.id
            if dt_start:
                s.coverage_start_date = dt_start
            if dt_end:
                s.coverage_end_date = dt_end
            if s.draft and isinstance(s.draft.fields, dict):
                prev_fields = dict(s.draft.fields)
                prev_disp_opts = dict(s.draft.display_options or {}) if isinstance(s.draft.display_options, dict) else {}
                updated = _update_single_draft_fields(
                    s.draft.fields,
                    tenure=tenure,
                    cust=cust,
                    tv=tv,
                    vehicle_type=vehicle_type,
                    powertrain=powertrain,
                    dt_start=dt_start,
                    dt_end=dt_end,
                    eff_rt=eff_rt,
                    eff_rf=eff_rf,
                    clear_engine_cc=clear_engine_cc,
                    clear_engine_no=clear_engine_no,
                    clear_chassis_no=clear_chassis_no,
                    respect_manual_decisions=(s.draft.scalar_decisions or {}) if (source_draft_id is not None and s.draft.id == source_draft_id) else None,
                    ncd_explicitly_updated=ncd_explicitly_updated,
                    reset_ncd_to_pdf=reset_ncd_to_pdf,
                    session_obj=s,
                )
                s.draft.fields = updated
                flag_modified(s.draft, "fields")

                next_disp_opts = {
                    **prev_disp_opts,
                    "include_road_tax": tenure.include_road_tax is not False,
                    "include_runner_fee": tenure.include_runner_fee is not False,
                }
                disp_changed = next_disp_opts != prev_disp_opts
                if disp_changed:
                    s.draft.display_options = next_disp_opts
                    flag_modified(s.draft, "display_options")

                is_other_draft = source_draft_id is None or s.draft.id != source_draft_id
                if is_other_draft and (updated != prev_fields or disp_changed):
                    if isinstance(s.draft.scalar_decisions, dict):
                        next_decisions = dict(s.draft.scalar_decisions)
                        dec_changed = False
                        for lk in _SHARED_LEDGER_DECISION_KEYS:
                            if lk in next_decisions and updated.get(lk) != prev_fields.get(lk):
                                next_decisions.pop(lk, None)
                                dec_changed = True
                        if dec_changed:
                            s.draft.scalar_decisions = next_decisions
                            flag_modified(s.draft, "scalar_decisions")
                    s.draft.revision = (s.draft.revision or 1) + 1
            continue

        if not s.draft or not isinstance(s.draft.fields, dict):
            continue

        if same_vehicle:
            sib_tenure = db.get(InsuranceTenure, s.tenure_id) if s.tenure_id else None
            is_historical_or_closed = False
            if sib_tenure is not None:
                is_historical_or_closed = (
                    sib_tenure.stage == "Close - Win"
                    or bool(getattr(sib_tenure, "covernote_session_id", None))
                    or (
                        sib_tenure.coverage_start_date is not None
                        and tenure.coverage_start_date is not None
                        and sib_tenure.coverage_start_date.year < tenure.coverage_start_date.year
                    )
                )
            prev_fields = dict(s.draft.fields)
            updated = _sync_customer_identity_draft_fields(s.draft.fields, cust)
            updated = _sync_vehicle_spec_draft_fields(
                updated,
                tv,
                vehicle_type=vehicle_type,
                powertrain=powertrain,
                sync_plate=not is_historical_or_closed,
                clear_engine_cc=clear_engine_cc,
                clear_chassis_no=clear_chassis_no,
                clear_engine_no=clear_engine_no,
            )
            s.draft.fields = updated
            flag_modified(s.draft, "fields")
            if s.draft.id != source_draft_id and updated != prev_fields:
                s.draft.revision = (s.draft.revision or 1) + 1
        elif cust is not None and s.customer_id == cust.id:
            # Different vehicle/tenure owned by the same customer: sync ONLY customer identity
            prev_fields = dict(s.draft.fields)
            updated = _sync_customer_identity_draft_fields(s.draft.fields, cust)
            s.draft.fields = updated
            flag_modified(s.draft, "fields")
            if s.draft.id != source_draft_id and updated != prev_fields:
                s.draft.revision = (s.draft.revision or 1) + 1


def _propagate_to_comparison_entries(
    db: Session,
    tenure: InsuranceTenure,
    eff_rt: Decimal,
    eff_rf: Decimal,
    clear_engine_cc: bool = False,
    *,
    tv: TrackedVehicle | None = None,
    recalc_vehicle_benefits: bool = False,
) -> None:
    """Propagate effective fees, discounts, and vehicle-dependent WOB/Towing rules to comparison entries."""
    from app.domain.motor.discount_calculator import calculate_motor_discount

    pct_val = getattr(tenure, "motor_discount_pct", Decimal("0.00")) or Decimal("0.00")
    flat_val = getattr(tenure, "quotation_discount", Decimal("0.00")) or Decimal("0.00")

    all_entries = list(
        db.scalars(
            select(TenureComparisonEntry)
            .options(joinedload(TenureComparisonEntry.session).joinedload(SessionModel.draft))
            .where(TenureComparisonEntry.tenure_id == tenure.id)
        ).all()
    )
    for ce in all_entries:
        prem_dec = _to_decimal(ce.motor_premium)
        ce.road_tax = eff_rt
        ce.runner_fee = eff_rf
        ce.include_road_tax = tenure.include_road_tax is not False
        ce.include_runner_fee = tenure.include_runner_fee is not False
        ce_flat = ce.discount if ce.discount is not None else flat_val
        ce.total_payable = calculate_motor_discount(prem_dec, pct_val, ce_flat).net_total_payable(eff_rt, eff_rf)
        ce.version = (ce.version or 1) + 1

    if recalc_vehicle_benefits and all_entries:
        from app.domain.motor.towing_matrix import resolve_towing_entitlement
        from app.extraction.entity_classifier import is_motorcycle_or_lorry, is_passenger_car_category
        from app.services.marketing_comparison.ncd_evaluator import (
            check_has_betterment_peril,
            evaluate_betterment_rules,
            rank_comparison_entries,
        )
        from app.services.marketing_comparison.towing_evaluator import (
            resolve_insurer_towing_limit,
        )

        eff_tv = tv or tenure.tracked_vehicle
        eff_vt = getattr(eff_tv, "vehicle_type", None) if eff_tv else None
        eff_model = getattr(eff_tv, "car_model", None) if eff_tv else None
        eff_cap = getattr(eff_tv, "engine_cc", None) if eff_tv else None
        is_moto_or_lorry = is_motorcycle_or_lorry(
            vehicle_type=eff_vt,
            car_model=eff_model,
            capacity_str=eff_cap,
        )
        is_comp_private = is_passenger_car_category(
            vehicle_type=eff_vt,
            car_model=eff_model,
            capacity_str=eff_cap,
        )
        cov_year = tenure.coverage_start_date.year if tenure.coverage_start_date else datetime.now(timezone.utc).year
        yom = getattr(eff_tv, "manufacture_year", None) if eff_tv else None
        veh_yom_int = int(yom) if (yom and int(yom) > 1900) else None
        cov_type = tenure.coverage_type or "Comprehensive"

        for ce in all_entries:
            overrides = set(getattr(ce, "manual_overrides", None) or [])
            draft_fields = (
                ce.session.draft.fields
                if (getattr(ce, "session", None) and getattr(ce.session, "draft", None) and isinstance(ce.session.draft.fields, dict))
                else {}
            )
            inc_perils = []
            raw_ip = draft_fields.get("included_perils")
            if isinstance(raw_ip, dict):
                raw_ip = raw_ip.get("value")
            if isinstance(raw_ip, list):
                inc_perils = [str(p) for p in raw_ip]

            if "towing_limit" not in overrides and "towing_km" not in overrides:
                if is_moto_or_lorry:
                    ce.towing_limit = "Not Included"
                    ce.towing_km = "Not Included"
                else:
                    tow_resolved = resolve_insurer_towing_limit(
                        company_name=ce.company_name,
                        combined_text=f"{cov_type} {' '.join(inc_perils)}",
                        vehicle_type=eff_vt,
                        is_towing_excluded=False,
                    )
                    if not tow_resolved:
                        tow_ent = resolve_towing_entitlement(
                            ce.company_name,
                            product_name=cov_type,
                            package_or_rider=" ".join(inc_perils),
                            vehicle_type=eff_vt,
                        )
                        tow_resolved = getattr(tow_ent, "formatted", str(tow_ent)) if tow_ent else None
                    if tow_resolved:
                        ce.towing_limit = tow_resolved
                        ce.towing_km = tow_resolved

            if "waiver_betterment" not in overrides:
                raw_w = draft_fields.get("waiver_of_betterment")
                raw_w_val = raw_w.get("value") if isinstance(raw_w, dict) else raw_w
                eff_start_id = resolve_quote_inception_date(
                    session=getattr(ce, "session", None),
                    draft_fields=draft_fields,
                    tenure=tenure,
                )
                entry_cov_year = eff_start_id.year if eff_start_id else cov_year
                reg_raw_id = draft_fields.get("registration_date") or draft_fields.get("reg_date")
                reg_val_id = reg_raw_id.get("value") if isinstance(reg_raw_id, dict) else reg_raw_id
                cov_raw_id = draft_fields.get("coverage_type")
                entry_cov_type = (
                    cov_raw_id.get("value")
                    if isinstance(cov_raw_id, dict)
                    else (cov_raw_id or getattr(getattr(ce, "session", None), "coverage_type", None))
                ) or cov_type
                comp_obj_id = db.get(InsuranceCompany, ce.company_id) if getattr(ce, "company_id", None) else None
                ce_ea = dict(getattr(ce, "extra_addons", None) or {})
                bet_text_parts = list(inc_perils)
                if str(ce_ea.get("betterment") or "").strip().lower() in ("yes", "included", "true"):
                    bet_text_parts.append("Waiver of betterment")
                has_peril = check_has_betterment_peril(
                    f=draft_fields,
                    combined_text=" ".join(bet_text_parts),
                    raw_w=raw_w_val,
                )
                waived, _, bet_disp = evaluate_betterment_rules(
                    yom=veh_yom_int,
                    quote_year=entry_cov_year,
                    company_name=ce.company_name,
                    has_betterment_peril=has_peril,
                    is_comprehensive_private=is_comp_private,
                    registration_date=reg_val_id,
                    coverage_start_date=eff_start_id,
                    coverage_type=entry_cov_type,
                    company_obj=comp_obj_id,
                )
                ce.waiver_betterment = bool(waived)
                ce.betterment_rate = None
                ce.betterment_display = bet_disp

        rank_comparison_entries(all_entries, is_towing_excluded=is_moto_or_lorry)

    if getattr(tenure, "covernote_session_id", None):
        cn_sess = db.get(SessionModel, tenure.covernote_session_id)
        if cn_sess and cn_sess.draft and isinstance(cn_sess.draft.fields, dict):
            raw_prem = cn_sess.draft.fields.get("premium") or cn_sess.draft.fields.get("premium_due")
            val_prem = raw_prem.get("value") if isinstance(raw_prem, dict) else raw_prem
            if val_prem is not None and str(val_prem).strip():
                cn_prem_dec = _to_decimal(val_prem)
                if cn_prem_dec > Decimal("0.00"):
                    cn_bd = calculate_motor_discount(cn_prem_dec, pct_val, flat_val)
                    tenure.won_premium = cn_bd.net_total_payable(eff_rt, eff_rf)
    elif getattr(tenure, "winning_company_id", None) or any(getattr(ce, "is_recommended", False) for ce in all_entries):
        rec_ce = next((ce for ce in all_entries if getattr(ce, "is_recommended", False)), None)
        if rec_ce is not None:
            ce_flat = rec_ce.discount if rec_ce.discount is not None else flat_val
            ce_bd = calculate_motor_discount(rec_ce.motor_premium, pct_val, ce_flat)
            tenure.won_premium = ce_bd.net_total_payable(eff_rt, eff_rf)


def sync_tenure_identity_transaction(
    db: Session,
    tenure_id: str,
    *,
    customer_name: str | None = None,
    ic_or_brn: str | None = None,
    vehicle_no: str | None = None,
    car_brand: str | None = None,
    car_model: str | None = None,
    engine_cc: str | None = None,
    manufacture_year: int | None = None,
    vehicle_type: str | None = None,
    ownership_type: str | None = None,
    powertrain: str | None = None,
    chassis_no: str | None = None,
    engine_no: str | None = None,
    coverage_start_date: str | datetime | None = None,
    coverage_end_date: str | datetime | None = None,
    road_tax: float | Decimal | None = None,
    runner_fee: float | Decimal | None = None,
    include_road_tax: bool | None = None,
    include_runner_fee: bool | None = None,
    windscreen_target: float | Decimal | None = None,
    ncd_percentage: float | Decimal | None = None,
    current_ncd: float | Decimal | None = None,
    reset_ncd_to_pdf: bool = False,
    quotation_discount: float | Decimal | None = None,
    motor_discount_pct: float | Decimal | None = None,
    coverage_type: str | None = None,
    source_draft_id: str | None = None,
    plate_change_mode: str = "correction",
    user_id: str | None = None,
) -> InsuranceTenure:
    """Synchronize tenure identity, vehicle specs, customer record, and fees across all linked entities atomically."""
    tenure = db.scalars(
        select(InsuranceTenure)
        .options(
            joinedload(InsuranceTenure.tracked_vehicle),
            joinedload(InsuranceTenure.customer),
            joinedload(InsuranceTenure.previous_tenure),
        )
        .where(InsuranceTenure.id == tenure_id)
    ).first()
    if not tenure:
        raise ValueError(f"Tenure {tenure_id} not found")

    prev_tv = tenure.tracked_vehicle
    prev_vt = getattr(prev_tv, "vehicle_type", None) if prev_tv else None
    prev_own = getattr(prev_tv, "ownership_type", None) if prev_tv else None
    prev_yom = getattr(prev_tv, "manufacture_year", None) if prev_tv else None
    prev_cov = getattr(tenure, "coverage_type", None)

    ncd_explicitly_updated = _apply_tenure_fees_and_ncd(
        db,
        tenure,
        road_tax=road_tax,
        runner_fee=runner_fee,
        include_road_tax=include_road_tax,
        include_runner_fee=include_runner_fee,
        windscreen_target=windscreen_target,
        ncd_percentage=ncd_percentage,
        current_ncd=current_ncd,
        reset_ncd_to_pdf=reset_ncd_to_pdf,
        quotation_discount=quotation_discount,
        motor_discount_pct=motor_discount_pct,
        coverage_type=coverage_type,
    )
    # Validate and execute plate changes strictly via the unified plate amendment engine
    plate_sync_handled = False
    if vehicle_no is not None:
        from app.services.vehicle_plate_amendment_service import amend_vehicle_plate_by_chassis
        from app.services.vehicle_tracking_service import is_valid_manual_plate, normalize_plate

        stripped_vno = vehicle_no.strip()
        if stripped_vno and stripped_vno not in {"-", "—"} and not normalize_plate(stripped_vno):
            raise ValueError("Invalid vehicle plate number.")
        target_vno = "N/A" if (not stripped_vno or is_unplated_or_provisional(stripped_vno)) else normalize_plate(stripped_vno)
        anchor_chassis_for_val = (
            chassis_no.strip()
            if (chassis_no and chassis_no.strip())
            else (prev_tv.chassis_no if prev_tv else None)
        )
        if target_vno != "N/A":
            ok_plate, plate_err = is_valid_manual_plate(target_vno, chassis_no=anchor_chassis_for_val)
            if not ok_plate:
                raise ValueError(plate_err or "Invalid vehicle plate number.")

        cur_t_vno = "N/A" if is_unplated_or_provisional(tenure.vehicle_no) else normalize_plate(tenure.vehicle_no)
        cur_tv_vno = (
            "N/A"
            if (not prev_tv or prev_tv.vehicle_no is None or prev_tv.is_provisional)
            else normalize_plate(prev_tv.vehicle_no)
        )
        if target_vno != cur_t_vno or target_vno != cur_tv_vno:
            amend_vehicle_plate_by_chassis(
                db,
                new_plate=target_vno,
                chassis_no=anchor_chassis_for_val,
                tracked_vehicle_id=tenure.tracked_vehicle_id,
                tenure_id=tenure.id,
                mode=("interchange" if plate_change_mode == "interchange" else "correction"),
                user_id=user_id,
            )
            plate_sync_handled = True

    # Always persist explicit display values on tenure first (non-blocking)
    if customer_name is not None and customer_name.strip():
        tenure.customer_name = customer_name.strip()

    sync_warnings: list[str] = []
    cust = tenure.customer or (db.get(CustomerAccount, tenure.customer_id) if tenure.customer_id else None)
    try:
        sp_cust = db.begin_nested() if hasattr(db, "begin_nested") else contextlib.nullcontext()
        with sp_cust:
            cust = _sync_tenure_customer(db, tenure, customer_name, ic_or_brn)
            db.flush()
    except (IntegrityError, ValueError) as exc:
        logger.warning("Non-blocking customer registry sync skip for tenure %s: %s", tenure_id, exc)
        sync_warnings.append("Customer master registry did not update due to custom text or duplicate ID.")

    tv = tenure.tracked_vehicle or (db.get(TrackedVehicle, tenure.tracked_vehicle_id) if tenure.tracked_vehicle_id else None)
    try:
        sp_veh = db.begin_nested() if hasattr(db, "begin_nested") else contextlib.nullcontext()
        with sp_veh:
            tv = _sync_tenure_vehicle(
                db,
                tenure,
                vehicle_no=None if plate_sync_handled else vehicle_no,
                car_brand=car_brand,
                car_model=car_model,
                engine_cc=engine_cc,
                manufacture_year=manufacture_year,
                chassis_no=chassis_no,
                engine_no=engine_no,
                powertrain=powertrain,
                vehicle_type=vehicle_type,
                ownership_type=ownership_type,
            )
            db.flush()
    except (IntegrityError, ValueError) as exc:
        logger.warning("Non-blocking vehicle registry sync skip for tenure %s: %s", tenure_id, exc)
        sync_warnings.append("Vehicle master registry did not update due to custom text or duplicate identifier.")

    if sync_warnings:
        rec_json = dict(getattr(tenure, "recommended_sum_insured_json", None) or {})
        rec_json["_sync_warnings"] = sync_warnings
        tenure.recommended_sum_insured_json = rec_json
        flag_modified(tenure, "recommended_sum_insured_json")
    elif isinstance(getattr(tenure, "recommended_sum_insured_json", None), dict) and "_sync_warnings" in tenure.recommended_sum_insured_json:
        rec_json = dict(tenure.recommended_sum_insured_json)
        rec_json.pop("_sync_warnings", None)
        tenure.recommended_sum_insured_json = rec_json
        flag_modified(tenure, "recommended_sum_insured_json")

    dt_start = _parse_date(coverage_start_date)
    dt_end = _parse_date(coverage_end_date)
    if dt_start:
        tenure.coverage_start_date = dt_start
    if dt_end:
        tenure.coverage_end_date = dt_end
        tenure.expiry_month = dt_end.strftime("%Y-%m")

    eff_rt = _to_decimal(tenure.road_tax) if (tenure.include_road_tax is not False) else Decimal("0.00")
    eff_rf = _to_decimal(tenure.runner_fee) if (tenure.include_runner_fee is not False) else Decimal("0.00")
    clear_engine_cc = engine_cc is not None and engine_cc.strip() == ""
    clear_engine_no = engine_no is not None and engine_no.strip() == ""
    clear_chassis_no = chassis_no is not None and chassis_no.strip() == ""

    _propagate_to_session_drafts(
        db,
        tenure,
        cust,
        tv,
        vehicle_type=vehicle_type,
        powertrain=powertrain,
        dt_start=dt_start,
        dt_end=dt_end,
        eff_rt=eff_rt,
        eff_rf=eff_rf,
        clear_engine_cc=clear_engine_cc,
        clear_engine_no=clear_engine_no,
        clear_chassis_no=clear_chassis_no,
        source_draft_id=source_draft_id,
        ncd_explicitly_updated=ncd_explicitly_updated,
        reset_ncd_to_pdf=reset_ncd_to_pdf,
    )
    recalc_vehicle_benefits = bool(
        (vehicle_type is not None and bool(vehicle_type.strip()))
        or (ownership_type is not None and bool(ownership_type.strip()))
        or manufacture_year is not None
        or (coverage_type is not None and bool(coverage_type.strip()))
        or (tv and getattr(tv, "vehicle_type", None) != prev_vt)
        or (tv and getattr(tv, "ownership_type", None) != prev_own)
        or (tv and getattr(tv, "manufacture_year", None) != prev_yom)
        or getattr(tenure, "coverage_type", None) != prev_cov
    )
    _propagate_to_comparison_entries(
        db,
        tenure,
        eff_rt,
        eff_rf,
        tv=tv,
        recalc_vehicle_benefits=recalc_vehicle_benefits,
    )
    return tenure
