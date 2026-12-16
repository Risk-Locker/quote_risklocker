"""Vehicle tracking and ownership sequencing service for Risklocker."""

from __future__ import annotations

import contextlib
import re
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.tables import (
    InsuranceTenure,
    Session as SessionModel,
    TrackedVehicle,
    VehicleOwnership,
    VehiclePlateHistory,
    new_id,
)

PROVISIONAL_PLATE_TOKENS = frozenset({
    "UNPLATED", "UNKNOWN", "NEW", "NONE", "NA", "UNREGISTERED", "NOTSTATED", "PENDING",
    "TBA", "TBD", "MISSING",
})

_PLACEHOLDER_CUSTOMER_NAMES = frozenset({
    "", "valued client", "unknown customer", "unknown", "client", "customer", "insured",
    "na", "n/a", "none", "nil", "not stated", "non stated", "notstated", "nonstated",
    "not available", "not provided", "not specified", "none stated", "nil stated",
    "unspecified", "tba", "tbd", "pending", "-", "--", "---",
})


def _savepoint(db: Session):
    return db.begin_nested() if hasattr(db, "begin_nested") else contextlib.nullcontext()


def normalize_plate(plate: str | None) -> str:
    """Normalize vehicle registration plate to strict uppercase alphanumeric format."""
    if not plate:
        return ""
    return re.sub(r"[^A-Za-z0-9]", "", plate.strip().upper())


def normalize_chassis_strict(chassis: str | None) -> str | None:
    """Canonicalize chassis number to strict uppercase alphanumeric (>= 8 chars) or None."""
    if not chassis:
        return None
    from app.extraction.candidate_finder import is_blocked_vehicle_field_value

    cleaned = re.sub(r"\s+", " ", chassis.strip())
    if not cleaned or is_blocked_vehicle_field_value(cleaned):
        return None
    if " " in cleaned and not any(ch.isdigit() for ch in cleaned):
        return None
    norm = re.sub(r"[^A-Z0-9]", "", cleaned.upper())
    if len(norm) < 8 or norm in PROVISIONAL_PLATE_TOKENS:
        return None
    return norm


def normalize_engine_strict(engine: str | None) -> str | None:
    """Canonicalize engine number to strict uppercase alphanumeric (>= 5 chars) or None."""
    if not engine:
        return None
    from app.extraction.candidate_finder import is_blocked_vehicle_field_value

    cleaned = re.sub(r"\s+", " ", engine.strip())
    if not cleaned or is_blocked_vehicle_field_value(cleaned):
        return None
    if " " in cleaned and not any(ch.isdigit() for ch in cleaned):
        return None
    norm = re.sub(r"[^A-Z0-9]", "", cleaned.upper())
    if len(norm) < 5 or norm in PROVISIONAL_PLATE_TOKENS:
        return None
    return norm


def sanitize_manual_vehicle_identifier(raw: str | None, *, field_label: str) -> str | None:
    """Canonicalize manual Chassis/Engine input to strict PostgreSQL ^[A-Z0-9]+$ or None."""
    if raw is None:
        return None
    stripped = raw.strip()
    if not stripped:
        return None
    norm = re.sub(r"[^A-Z0-9]", "", stripped.upper())
    if not norm:
        raise ValueError(f"Invalid {field_label}: must contain letters or numbers.")
    return norm


def is_provisional_plate_value(plate: str | None) -> bool:
    """Return True when vehicle_no is empty, synthetic UNPLATED*, or a non-plate placeholder."""
    norm = normalize_plate(plate)
    return (
        not norm
        or norm.startswith(("UNPLATED", "NOPLATE", "CHASSIS", "ENGINE"))
        or norm in PROVISIONAL_PLATE_TOKENS
    )


def is_unplated_or_provisional(plate: str | None) -> bool:
    """Semantic alias for unplated / placeholder plate values ('N/A', 'TBA', empty, UNPLATED*)."""
    return is_provisional_plate_value(plate)


def _clean_real_customer_name(name: str | None) -> str:
    from app.extraction.candidate_finder import is_placeholder_customer_name

    cleaned = (name or "").strip()
    if cleaned.lower() in _PLACEHOLDER_CUSTOMER_NAMES or is_placeholder_customer_name(cleaned):
        return ""
    return cleaned


def parse_date_safe(date_str: str | None) -> datetime | None:
    """Safely parse common date formats (DD-MM-YYYY, YYYY-MM-DD, DD/MM/YYYY, YYYYMMDD)."""
    if not date_str:
        return None
    cleaned = date_str.strip()
    for fmt in ("%d-%m-%Y", "%Y-%m-%d", "%d/%m/%Y", "%d %b %Y", "%d %B %Y", "%Y/%m/%d", "%Y%m%d"):
        try:
            return datetime.strptime(cleaned, fmt)
        except ValueError:
            continue
    # Try finding 4-digit year and components via regex (DD/MM/YYYY)
    m = re.search(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})", cleaned)
    if m:
        try:
            d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
            return datetime(y, mo, d)
        except Exception:
            pass
    # Try finding YYYY-MM-DD or YYYYMMDD in text
    m_ymd = re.search(r"(\d{4})[-/.]?(\d{2})[-/.]?(\d{2})", cleaned)
    if m_ymd:
        try:
            y, mo, d = int(m_ymd.group(1)), int(m_ymd.group(2)), int(m_ymd.group(3))
            if 2000 <= y <= 2099 and 1 <= mo <= 12 and 1 <= d <= 31:
                return datetime(y, mo, d)
        except Exception:
            pass
    # Fallback: extract the first 4-digit year (e.g. 2025, 2026)
    m_year = re.search(r"\b(20\d{2})\b", cleaned)
    if m_year:
        try:
            y = int(m_year.group(1))
            return datetime(y, 1, 1)
        except Exception:
            pass
    return None


SPECIAL_MALAYSIAN_PLATE_PREFIXES: frozenset[str] = frozenset({
    "MALAYSIA", "PUTRAJAYA", "PATRIOT", "PERFECT", "CHANCELLOR", "RIMAU",
    "GOLD", "EMADANI", "MADANI", "MERDEKA", "SARAWAK", "NBOS", "VIP",
    "BAMBEE", "SUKOM", "WAWASAN", "PETRA", "LOTUS", "SATRIA", "TIARA",
    "PERDANA", "JAGUH", "KRISS", "PROTON", "PERODUA", "NAZA", "VISIT",
    "SEMANGAT", "KELANTAN", "PERLIS", "PERAK", "SELANGOR", "JOHOR",
    "PAHANG", "PENANG", "MELAKA", "SABAH", "KEDAH", "TERENGGANU",
    "G1M", "1M4U", "IM4U", "T1M", "K1M", "M1M", "U1M", "X1M",
    "NAAM", "UNIMAS", "UNISZA", "UNIMAP", "IIUM", "UIAM", "UITM",
    "USIM", "UTEM", "UTHM", "UPSI", "USM", "UTM", "UKM", "UPM",
    "UUM", "UMS", "UMP", "UMT", "UMK", "UPNM", "MMU", "SAS", "SMS",
    "EV", "FFF", "MMM", "AAA", "TIGER",
})

_NOISE_LONG_PLATE_PREFIXES: frozenset[str] = frozenset({
    "APRIL", "MARCH", "JUNE", "JULY", "AUGUST", "MONTH", "QUOTE",
    "BASIC", "GROSS", "MOTOR", "VALUE", "PRICE", "LIMIT", "EXCESS",
    "STAMP", "AGENT", "OWNER", "CLASS", "USAGE", "BRAND", "HONDA",
    "TOYOTA", "ALLIANZ", "ETIQA", "KURNIA", "AMGEN", "ZURICH",
    "TAKAFUL", "LIBERTY", "GENERALI", "CHUBB", "SOMPO",
})


def is_valid_malaysian_plate(plate: str | None) -> bool:
    """Validate whether plate follows standard or commemorative Malaysian registration format.
    Rejects OCR table headers, placeholder words, and currency leaks."""
    if not plate:
        return False
    norm = normalize_plate(plate)
    if not norm or norm in PROVISIONAL_PLATE_TOKENS or norm.startswith("UNPLATED"):
        return False
    bad_keywords = (
        "TRAILER", "VEHICLE", "MAKE", "UNREGISTERED",
        "UNKNOWN", "CHASSIS", "ENGINE", "POLICY", "PREMIUM",
        "TOTAL", "INSURER", "YEAR", "MODEL", "COVER", "AMOUNT",
    )
    if re.match(r"^RM\d", norm):
        return False
    for kw in bad_keywords:
        if kw in norm:
            return False
    has_letter = bool(re.search(r"[A-Z]", norm))
    has_digit = bool(re.search(r"\d", norm))
    if not (has_letter and has_digit):
        return False
    if len(norm) < 2 or len(norm) > 15:
        return False
    if re.match(r"^[A-Z]{1,3}\d{1,4}[A-Z]?$", norm):
        return True
    m = re.match(r"^([A-Z0-9]+?)(\d{1,4}[A-Z]?)$", norm)
    if m and m.group(1) in SPECIAL_MALAYSIAN_PLATE_PREFIXES:
        return True
    if len(norm) <= 10:
        m_short = re.match(r"^([A-Z]{4,6})(\d{1,4})$", norm)
        if m_short and m_short.group(1) not in _NOISE_LONG_PLATE_PREFIXES:
            return True
    return False


def is_valid_manual_plate(
    plate: str | None,
    *,
    chassis_no: str | None = None,
) -> tuple[bool, str | None]:
    """Validate an agent-entered manual/amended plate against DB CHECK & identity constraints."""
    norm = normalize_plate(plate)
    if not norm or len(norm) < 2 or len(norm) > 20:
        return False, "Vehicle plate must be between 2 and 20 alphanumeric characters."
    if not re.fullmatch(r"[A-Z0-9]+", norm):
        return False, "Vehicle plate may only contain letters and numbers."
    if norm in PROVISIONAL_PLATE_TOKENS or norm.startswith(("UNPLATED", "CHASSIS", "ENGINE")):
        return False, "Provisional or placeholder tokens cannot be saved as a vehicle plate."
    if norm.isdigit() and len(norm) >= 6:
        return False, "Numeric-only numbers of 6 or more digits are not valid registration plates."
    if not re.search(r"[A-Z]", norm):
        return False, "Vehicle plate must contain at least one letter."
    norm_chassis = normalize_chassis_strict(chassis_no)
    if norm_chassis and norm == norm_chassis:
        return False, "Vehicle plate cannot be the same as the chassis number."
    return True, None


def is_same_customer(name1: str | None, name2: str | None) -> bool:
    """Intelligent entity matching for Malaysian customer names.
    Strips honorifics, corporate legal suffixes, and punctuation."""
    if not name1 or not name2:
        return True

    def _clean_tokens(name: str) -> set[str]:
        n = re.sub(r"[\(\)\[\],.\-_/]", " ", name.upper())
        stop_words = {
            "MR", "MRS", "MS", "DR", "DATO", "DATUK", "SERI", "TAN", "SRI",
            "PUAN", "ENCIK", "CIK", "HAJI", "HAJAH",
            "SDN", "BHD", "ENTERPRISE", "TRADING", "CORP", "CORPORATION",
            "CO", "LTD", "LIMITED", "SERVICES", "HOLDINGS", "GROUP", "TRANSPORTATION",
        }
        return set(t for t in n.split() if t not in stop_words and len(t) > 1)

    t1 = _clean_tokens(name1)
    t2 = _clean_tokens(name2)
    if not t1 or not t2:
        a1 = re.sub(r"[^A-Za-z0-9]", "", name1.upper())
        a2 = re.sub(r"[^A-Za-z0-9]", "", name2.upper())
        return a1 == a2

    if t1 == t2:
        return True
    overlap = len(t1.intersection(t2))
    total = max(len(t1), len(t2))
    if total > 0 and (overlap / total) >= 0.75:
        return True
    return False


def _names_match(name1: str | None, name2: str | None) -> bool:
    """Backward compatibility alias for is_same_customer."""
    return is_same_customer(name1, name2)


def _find_vehicle_by_chassis(db: Session, norm_chassis: str | None) -> TrackedVehicle | None:
    if not norm_chassis:
        return None
    return db.scalar(
        select(TrackedVehicle).where(
            or_(
                TrackedVehicle.chassis_no == norm_chassis,
                func.upper(TrackedVehicle.chassis_no) == norm_chassis,
                func.replace(func.upper(TrackedVehicle.chassis_no), "-", "") == norm_chassis,
                func.replace(func.upper(TrackedVehicle.chassis_no), " ", "") == norm_chassis,
                TrackedVehicle.vehicle_no == norm_chassis,
            )
        )
    )


def _find_vehicle_by_engine(db: Session, norm_engine: str | None) -> TrackedVehicle | None:
    if not norm_engine:
        return None
    return db.scalar(
        select(TrackedVehicle).where(
            or_(
                TrackedVehicle.engine_no == norm_engine,
                func.upper(TrackedVehicle.engine_no) == norm_engine,
                func.replace(func.upper(TrackedVehicle.engine_no), "-", "") == norm_engine,
                func.replace(func.upper(TrackedVehicle.engine_no), " ", "") == norm_engine,
                TrackedVehicle.vehicle_no == norm_engine,
            )
        )
    )


def _find_vehicles_by_plate(db: Session, norm_plate: str) -> list[TrackedVehicle]:
    if not norm_plate:
        return []
    return list(
        db.scalars(
            select(TrackedVehicle).where(
                or_(
                    TrackedVehicle.vehicle_no == norm_plate,
                    func.replace(
                        func.replace(func.replace(func.upper(TrackedVehicle.vehicle_no), " ", ""), "/", ""),
                        "-",
                        "",
                    )
                    == norm_plate,
                )
            )
        ).all()
    )


def _find_vehicle_by_plate(db: Session, norm_plate: str) -> TrackedVehicle | None:
    matches = _find_vehicles_by_plate(db, norm_plate)
    return matches[0] if matches else None


def _close_open_plate_history(
    db: Session,
    vehicle_id: str,
    *,
    now: datetime | None = None,
) -> None:
    ts = now or datetime.now(timezone.utc)
    open_rows = list(
        db.scalars(
            select(VehiclePlateHistory).where(
                VehiclePlateHistory.tracked_vehicle_id == vehicle_id,
                VehiclePlateHistory.effective_to.is_(None),
            )
        ).all()
    )
    for row in open_rows:
        row.effective_to = ts


def _ensure_open_plate_history(
    db: Session,
    *,
    vehicle: TrackedVehicle,
    plate: str,
    source_tenure_id: str | None = None,
) -> None:
    if not (is_valid_malaysian_plate(plate) or is_valid_manual_plate(plate, chassis_no=vehicle.chassis_no)[0]):
        return
    norm_new = normalize_plate(plate)
    if not norm_new:
        return
    now = datetime.now(timezone.utc)
    open_rows = list(
        db.scalars(
            select(VehiclePlateHistory)
            .where(
                VehiclePlateHistory.tracked_vehicle_id == vehicle.id,
                VehiclePlateHistory.effective_to.is_(None),
            )
            .order_by(VehiclePlateHistory.effective_from.desc())
        ).all()
    )
    if open_rows and normalize_plate(open_rows[0].plate_no) == norm_new:
        if source_tenure_id and not open_rows[0].source_tenure_id:
            open_rows[0].source_tenure_id = source_tenure_id
        return
    for row in open_rows:
        row.effective_to = now
    db.add(
        VehiclePlateHistory(
            id=new_id(),
            tracked_vehicle_id=vehicle.id,
            chassis_no=normalize_chassis_strict(vehicle.chassis_no),
            plate_no=norm_new,
            effective_from=now,
            effective_to=None,
            source_tenure_id=source_tenure_id,
        )
    )
    db.flush()


def merge_tracked_vehicles(
    db: Session,
    survivor: TrackedVehicle,
    duplicate: TrackedVehicle,
) -> TrackedVehicle:
    """Safely merge `duplicate` TrackedVehicle into `survivor`, re-pointing all FKs before deleting duplicate."""
    if survivor.id == duplicate.id:
        return survivor

    dup_id = duplicate.id
    dup_vno = duplicate.vehicle_no
    dup_is_prov = bool(getattr(duplicate, "is_provisional", False))
    dup_chassis = normalize_chassis_strict(duplicate.chassis_no)
    dup_engine = normalize_engine_strict(duplicate.engine_no)
    dup_brand = duplicate.car_brand
    dup_model = duplicate.car_model
    dup_cc = duplicate.engine_cc
    dup_yom = duplicate.manufacture_year
    dup_vtype = duplicate.vehicle_type
    dup_customer_id = duplicate.customer_id
    dup_subagent_id = getattr(duplicate, "subagent_id", None)
    dup_subagent_mode = getattr(duplicate, "subagent_mode", None)

    if hasattr(db, "execute"):
        db.execute(
            update(SessionModel)
            .where(SessionModel.tracked_vehicle_id == dup_id)
            .values(tracked_vehicle_id=survivor.id)
            .execution_options(synchronize_session=False)
        )
        db.execute(
            update(InsuranceTenure)
            .where(InsuranceTenure.tracked_vehicle_id == dup_id)
            .values(tracked_vehicle_id=survivor.id)
            .execution_options(synchronize_session=False)
        )
        db.execute(
            update(VehiclePlateHistory)
            .where(VehiclePlateHistory.tracked_vehicle_id == dup_id)
            .values(tracked_vehicle_id=survivor.id)
            .execution_options(synchronize_session=False)
        )
        db.execute(
            update(VehicleOwnership)
            .where(VehicleOwnership.vehicle_id == dup_id)
            .values(vehicle_id=survivor.id)
            .execution_options(synchronize_session=False)
        )
        db.flush()
        db.execute(delete(TrackedVehicle).where(TrackedVehicle.id == dup_id))
        try:
            db.expunge(duplicate)
        except Exception:
            pass
        db.flush()
        try:
            db.expire(survivor)
        except Exception:
            pass
    else:
        db.flush()

    if dup_chassis and not normalize_chassis_strict(survivor.chassis_no):
        survivor.chassis_no = dup_chassis
    if dup_engine and not normalize_engine_strict(survivor.engine_no):
        survivor.engine_no = dup_engine
    if dup_brand and not survivor.car_brand:
        survivor.car_brand = dup_brand
    if dup_model and not survivor.car_model:
        survivor.car_model = dup_model
    if dup_cc and not survivor.engine_cc:
        survivor.engine_cc = dup_cc
    if dup_yom and not survivor.manufacture_year:
        survivor.manufacture_year = dup_yom
    if dup_vtype and not survivor.vehicle_type:
        survivor.vehicle_type = dup_vtype
    if dup_customer_id and not survivor.customer_id:
        survivor.customer_id = dup_customer_id
    if dup_subagent_id and not getattr(survivor, "subagent_id", None):
        survivor.subagent_id = dup_subagent_id
        if dup_subagent_mode:
            survivor.subagent_mode = dup_subagent_mode

    if (
        dup_vno
        and not dup_is_prov
        and is_valid_malaysian_plate(dup_vno)
        and (getattr(survivor, "is_provisional", False) or not is_valid_malaysian_plate(survivor.vehicle_no))
    ):
        survivor.vehicle_no = normalize_plate(dup_vno)
        survivor.is_provisional = False

    # Keep at most one active VehicleOwnership row on survivor
    active_owners = list(
        db.scalars(
            select(VehicleOwnership)
            .where(VehicleOwnership.vehicle_id == survivor.id, VehicleOwnership.is_current.is_(True))
            .order_by(VehicleOwnership.sequence_order.desc(), VehicleOwnership.created_at.desc())
        ).all()
    )
    for extra in active_owners[1:]:
        extra.is_current = False

    db.flush()
    return survivor


def resolve_or_create_vehicle_record(
    db: Session,
    *,
    vehicle_no: str | None = None,
    chassis_no: str | None = None,
    engine_no: str | None = None,
    brand: str | None = None,
    model: str | None = None,
    engine_cc: str | None = None,
    customer_id: str | None = None,
    record_plate_history: bool = True,
    source_tenure_id: str | None = None,
) -> TrackedVehicle:
    """Resolve or create a TrackedVehicle using the 3 unique fingerprints (chassis, engine, plate).

    - Any single matching fingerprint finds the existing vehicle without duplicating it.
    - Compatible split fragments (e.g. T/WC811 + TWC811) are safely merged before updating keys.
    - Genuine Malaysian plate interchanges (different physical chassis sharing a plate) detach the
      plate from the old chassis cleanly instead of merging two different cars.
    - Zero-fingerprint inputs create an alphanumeric provisional record (UNPLATED<HEX>).
    """
    from app.extraction.candidate_finder import is_blocked_vehicle_field_value

    if brand and is_blocked_vehicle_field_value(brand):
        brand = None
    if model and is_blocked_vehicle_field_value(model):
        model = None

    raw_plate_valid = bool(
        vehicle_no
        and not is_blocked_vehicle_field_value(vehicle_no)
        and (
            is_valid_malaysian_plate(vehicle_no)
            or (
                any(ch.isdigit() for ch in normalize_plate(vehicle_no))
                and is_valid_manual_plate(vehicle_no, chassis_no=chassis_no)[0]
            )
        )
    )
    norm_plate = normalize_plate(vehicle_no) if raw_plate_valid else ""
    norm_chassis = normalize_chassis_strict(chassis_no)
    norm_engine = normalize_engine_strict(engine_no)
    if norm_plate and (norm_plate == norm_chassis or norm_plate == norm_engine):
        norm_plate = ""

    # Query all 3 fingerprints independently
    veh_by_chassis = _find_vehicle_by_chassis(db, norm_chassis)
    veh_by_engine = _find_vehicle_by_engine(db, norm_engine)
    plate_matches = _find_vehicles_by_plate(db, norm_plate) if norm_plate else []
    veh_by_plate = plate_matches[0] if plate_matches else None

    # Fallback: if caller passed bare chassis/engine inside vehicle_no without separate chassis_no/engine_no
    if not veh_by_chassis and not veh_by_engine and not plate_matches and vehicle_no and not is_provisional_plate_value(vehicle_no):
        compact_v = normalize_plate(vehicle_no)
        if len(compact_v) >= 8:
            veh_by_chassis = _find_vehicle_by_chassis(db, compact_v)
        if not veh_by_chassis and len(compact_v) >= 5:
            veh_by_engine = _find_vehicle_by_engine(db, compact_v)

    # Case A: Zero fingerprints provided -> new provisional vehicle (vehicle_no=None; ledger shows N/A)
    if not norm_plate and not norm_chassis and not norm_engine and not veh_by_chassis and not veh_by_engine:
        veh = TrackedVehicle(
            id=new_id(),
            vehicle_no=None,
            is_provisional=True,
            car_brand=brand,
            car_model=model,
            engine_cc=engine_cc,
            chassis_no=None,
            engine_no=None,
            customer_id=customer_id,
        )
        db.add(veh)
        db.flush()
        return veh

    # Handle plate interchange conflicts (different physical chassis sharing a plate)
    target_chassis = norm_chassis or (normalize_chassis_strict(veh_by_chassis.chassis_no) if veh_by_chassis else None)
    compatible_plate_matches: list[TrackedVehicle] = []
    for p_cand in plate_matches:
        plate_row_chassis = normalize_chassis_strict(p_cand.chassis_no)
        if plate_row_chassis and target_chassis and plate_row_chassis != target_chassis:
            # Genuine plate transfer: detach the plate from the old physical chassis without writing chassis into vehicle_no
            if record_plate_history and is_valid_malaysian_plate(p_cand.vehicle_no):
                _close_open_plate_history(db, p_cand.id)
            p_cand.vehicle_no = None
            p_cand.is_provisional = True
            db.flush()
        else:
            compatible_plate_matches.append(p_cand)

    # Handle engine swap conflict (two different chassis rows sharing one engine_no)
    if (
        veh_by_chassis is not None
        and veh_by_engine is not None
        and veh_by_chassis.id != veh_by_engine.id
    ):
        c1 = normalize_chassis_strict(veh_by_chassis.chassis_no)
        c2 = normalize_chassis_strict(veh_by_engine.chassis_no)
        if c1 and c2 and c1 != c2:
            veh_by_engine.engine_no = None
            db.flush()
            veh_by_engine = None

    # Collect unique compatible matches in strict identity priority order
    candidates: list[TrackedVehicle] = []
    seen_ids: set[str] = set()
    for cand in (veh_by_chassis, veh_by_engine, *compatible_plate_matches):
        if cand is not None and cand.id not in seen_ids:
            candidates.append(cand)
            seen_ids.add(cand.id)

    veh: TrackedVehicle | None = None
    is_newly_created = False
    if not candidates:
        primary_vno: str | None = norm_plate if norm_plate else None
        is_prov = primary_vno is None or is_provisional_plate_value(primary_vno)
        veh = TrackedVehicle(
            id=new_id(),
            vehicle_no=primary_vno,
            is_provisional=is_prov,
            car_brand=brand,
            car_model=model,
            engine_cc=engine_cc,
            chassis_no=norm_chassis,
            engine_no=norm_engine,
            customer_id=customer_id,
        )
        try:
            with _savepoint(db):
                db.add(veh)
                db.flush()
            is_newly_created = True
        except IntegrityError:
            veh = (
                _find_vehicle_by_chassis(db, norm_chassis)
                or _find_vehicle_by_engine(db, norm_engine)
                or (_find_vehicle_by_plate(db, norm_plate) if norm_plate else None)
            )
            if veh is None:
                raise
    else:
        veh = candidates[0]
        for extra in candidates[1:]:
            veh = merge_tracked_vehicles(db, veh, extra)

    # Enrich surviving vehicle safely after any duplicate rows are deleted
    prev_plate_norm = (
        ""
        if is_newly_created
        else (normalize_plate(veh.vehicle_no) if is_valid_malaysian_plate(veh.vehicle_no) else "")
    )
    if norm_plate:
        if veh.vehicle_no != norm_plate or getattr(veh, "is_provisional", False):
            # Guard against another unmerged row holding norm_plate due to missing chassis
            conflicting = _find_vehicle_by_plate(db, norm_plate)
            if conflicting is not None and conflicting.id != veh.id:
                conf_chassis = normalize_chassis_strict(conflicting.chassis_no)
                veh_chassis = normalize_chassis_strict(veh.chassis_no) or norm_chassis
                if not conf_chassis or not veh_chassis or conf_chassis == veh_chassis:
                    veh = merge_tracked_vehicles(db, veh, conflicting)
                else:
                    _close_open_plate_history(db, conflicting.id)
                    conflicting.vehicle_no = None
                    conflicting.is_provisional = True
                    db.flush()
            veh.vehicle_no = norm_plate
            veh.is_provisional = False
    elif veh.vehicle_no is not None and (
        is_provisional_plate_value(veh.vehicle_no)
        or (norm_chassis and veh.vehicle_no == norm_chassis)
        or (norm_engine and veh.vehicle_no == norm_engine)
    ):
        veh.vehicle_no = None
        veh.is_provisional = True

    if norm_chassis and not normalize_chassis_strict(veh.chassis_no):
        veh.chassis_no = norm_chassis
    elif veh.chassis_no:
        cleaned_c = normalize_chassis_strict(veh.chassis_no)
        if cleaned_c and veh.chassis_no != cleaned_c:
            veh.chassis_no = cleaned_c

    if norm_engine and not normalize_engine_strict(veh.engine_no):
        veh.engine_no = norm_engine
    elif veh.engine_no:
        cleaned_e = normalize_engine_strict(veh.engine_no)
        if cleaned_e and veh.engine_no != cleaned_e:
            veh.engine_no = cleaned_e

    if brand and not veh.car_brand:
        veh.car_brand = brand
    if model and not veh.car_model:
        veh.car_model = model
    if engine_cc and not veh.engine_cc:
        veh.engine_cc = engine_cc
    if customer_id and not veh.customer_id:
        veh.customer_id = customer_id

    db.flush()

    if record_plate_history and norm_plate and (not prev_plate_norm or prev_plate_norm != norm_plate):
        _ensure_open_plate_history(
            db,
            vehicle=veh,
            plate=norm_plate,
            source_tenure_id=source_tenure_id,
        )

    return veh


def get_or_create_vehicle_tracking(
    db: Session,
    vehicle_no: str | None,
    customer_name: str | None,
    validity_date: str | None,
    session_id: str | None = None,
    brand: str | None = None,
    model: str | None = None,
    engine_cc: str | None = None,
    chassis_no: str | None = None,
    engine_no: str | None = None,
    customer_id: str | None = None,
) -> tuple[TrackedVehicle | None, dict[str, Any] | None]:
    """Retrieve or register a tracked vehicle, sequencing owner transfers based on validity date."""
    if session_id:
        sess = db.get(SessionModel, session_id)
        if sess and getattr(sess, "is_test", False):
            return None, None

    clean_customer = _clean_real_customer_name(customer_name)

    veh = resolve_or_create_vehicle_record(
        db,
        vehicle_no=vehicle_no,
        chassis_no=chassis_no,
        engine_no=engine_no,
        brand=brand,
        model=model,
        engine_cc=engine_cc,
        customer_id=customer_id,
        record_plate_history=True,
    )
    if not veh:
        return None, None

    if session_id:
        sess_obj = db.get(SessionModel, session_id)
        if sess_obj and sess_obj.tracked_vehicle_id != veh.id:
            sess_obj.tracked_vehicle_id = veh.id

    # Check active owner
    current_owner = db.scalar(
        select(VehicleOwnership)
        .where(VehicleOwnership.vehicle_id == veh.id, VehicleOwnership.is_current.is_(True))
        .order_by(VehicleOwnership.sequence_order.desc())
    )

    if not current_owner:
        if not clean_customer:
            return veh, None
        new_ownership = VehicleOwnership(
            id=new_id(),
            vehicle_id=veh.id,
            customer_name=clean_customer,
            valid_until=validity_date,
            is_current=True,
            sequence_order=1,
            source_session_id=session_id,
            customer_id=customer_id,
        )
        db.add(new_ownership)
        db.flush()
        return veh, None

    # If the incoming document lacked a real customer name, preserve the existing owner silently
    if not clean_customer or _names_match(current_owner.customer_name, clean_customer):
        new_dt = parse_date_safe(validity_date)
        curr_dt = parse_date_safe(current_owner.valid_until)
        if validity_date and (not current_owner.valid_until or (new_dt and curr_dt and new_dt > curr_dt)):
            current_owner.valid_until = validity_date
        if customer_id and not current_owner.customer_id:
            current_owner.customer_id = customer_id
        return veh, None

    # Owner name has changed: compare validity dates
    new_dt = parse_date_safe(validity_date)
    curr_dt = parse_date_safe(current_owner.valid_until)

    # If new quotation date is newer or no prior date, reassign active owner
    if (new_dt and curr_dt and new_dt >= curr_dt) or (new_dt and not curr_dt) or (not curr_dt and not new_dt):
        current_owner.is_current = False
        new_seq = (current_owner.sequence_order or 1) + 1
        new_owner = VehicleOwnership(
            id=new_id(),
            vehicle_id=veh.id,
            customer_name=clean_customer,
            valid_until=validity_date,
            is_current=True,
            sequence_order=new_seq,
            source_session_id=session_id,
        )
        db.add(new_owner)
        db.flush()

        alert = {
            "owner_changed": True,
            "previous_owner": current_owner.customer_name,
            "new_owner": clean_customer,
            "vehicle_no": veh.vehicle_no or "N/A",
            "sequence_order": new_seq,
            "message": f"Owner changed: Reassigning owner of vehicle {veh.vehicle_no or veh.chassis_no or 'N/A'} from {current_owner.customer_name} to {clean_customer}.",
        }
        return veh, alert

    # Older quotation uploaded retroactively: record as historical ownership
    historical_seq = max(1, (current_owner.sequence_order or 2) - 1)
    past_owner = VehicleOwnership(
        id=new_id(),
        vehicle_id=veh.id,
        customer_name=clean_customer,
        valid_until=validity_date,
        is_current=False,
        sequence_order=historical_seq,
        source_session_id=session_id,
    )
    db.add(past_owner)
    db.flush()
    return veh, None


def _sequence_label(seq: int) -> str:
    if seq == 1:
        return "1st Owner"
    elif seq == 2:
        return "2nd Owner"
    elif seq == 3:
        return "3rd Owner"
    return f"{seq}th Owner"


def get_vehicle_history(db: Session, vehicle_no: str) -> dict[str, Any]:
    """Retrieve full vehicle history with all past and current owners, plate history, and linked sessions."""
    raw_key = (vehicle_no or "").strip()
    norm_plate = normalize_plate(raw_key)
    norm_chassis = normalize_chassis_strict(raw_key)
    veh = db.get(TrackedVehicle, raw_key) if raw_key and len(raw_key) >= 16 and "-" in raw_key else None
    if not veh and norm_plate and not is_provisional_plate_value(raw_key):
        veh = db.scalar(select(TrackedVehicle).where(TrackedVehicle.vehicle_no == norm_plate))
    if not veh and norm_chassis:
        veh = _find_vehicle_by_chassis(db, norm_chassis)
    if not veh and norm_plate and not is_provisional_plate_value(raw_key):
        ph_row = db.scalar(
            select(VehiclePlateHistory)
            .where(VehiclePlateHistory.plate_no == norm_plate)
            .order_by(VehiclePlateHistory.effective_from.desc())
        )
        if ph_row:
            veh = db.get(TrackedVehicle, ph_row.tracked_vehicle_id)
    if not veh:
        return {"found": False, "vehicle": None, "ownerships": [], "plate_history": [], "sessions_count": 0}

    ownerships = list(
        db.scalars(
            select(VehicleOwnership)
            .where(VehicleOwnership.vehicle_id == veh.id)
            .order_by(VehicleOwnership.sequence_order.asc(), VehicleOwnership.created_at.asc())
        ).all()
    )

    plate_history = list(
        db.scalars(
            select(VehiclePlateHistory)
            .where(VehiclePlateHistory.tracked_vehicle_id == veh.id)
            .order_by(VehiclePlateHistory.effective_from.desc())
        ).all()
    )

    sessions = list(
        db.scalars(
            select(SessionModel)
            .where(SessionModel.tracked_vehicle_id == veh.id)
            .order_by(SessionModel.created_at.desc())
        ).all()
    )

    return {
        "found": True,
        "vehicle": {
            "id": veh.id,
            "vehicle_no": veh.vehicle_no,
            "chassis_no": veh.chassis_no,
            "car_brand": veh.car_brand,
            "car_model": veh.car_model,
            "engine_cc": veh.engine_cc,
            "current_owner_name": veh.current_owner_name,
            "created_at": veh.created_at.isoformat() if veh.created_at else None,
        },
        "plate_history": [
            {
                "id": ph.id,
                "plate_no": ph.plate_no,
                "chassis_no": ph.chassis_no,
                "effective_from": ph.effective_from.isoformat() if ph.effective_from else None,
                "effective_to": ph.effective_to.isoformat() if ph.effective_to else None,
                "source_tenure_id": ph.source_tenure_id,
            }
            for ph in plate_history
        ],
        "ownerships": [
            {
                "id": o.id,
                "customer_name": o.customer_name,
                "valid_until": o.valid_until,
                "coverage_start_date": o.coverage_start_date.isoformat() if o.coverage_start_date else None,
                "coverage_end_date": o.coverage_end_date.isoformat() if o.coverage_end_date else None,
                "renewal_alert_date": o.renewal_alert_date.isoformat() if o.renewal_alert_date else None,
                "policy_status": o.policy_status or "active",
                "is_current": o.is_current,
                "sequence_order": o.sequence_order,
                "sequence_label": _sequence_label(o.sequence_order),
                "source_session_id": o.source_session_id,
                "created_at": o.created_at.isoformat() if o.created_at else None,
            }
            for o in ownerships
        ],
        "sessions_count": len(sessions),
    }


def assign_or_get_deal_cycle(
    db: Session,
    session: SessionModel | str,
    vehicle_no: str | None,
    created_at: datetime | None = None,
) -> str:
    """Cluster 3-5 competitor quotations for the same vehicle renewal within a 60-day window into one deal cycle."""
    sess = db.get(SessionModel, session) if isinstance(session, str) else session
    if not sess:
        return ""

    if sess.deal_cycle_id:
        return sess.deal_cycle_id

    norm_plate = normalize_plate(vehicle_no)
    ref_time = created_at or sess.created_at or datetime.now(timezone.utc)
    from datetime import timedelta
    window_start = ref_time - timedelta(days=60)
    window_end = ref_time + timedelta(days=60)

    if not norm_plate or is_provisional_plate_value(vehicle_no):
        if sess.tracked_vehicle_id:
            v_query = (
                select(SessionModel.deal_cycle_id)
                .where(
                    SessionModel.tracked_vehicle_id == sess.tracked_vehicle_id,
                    SessionModel.id != sess.id,
                    SessionModel.deal_cycle_id.is_not(None),
                    SessionModel.status != "trash",
                )
            )
            if sess.created_at:
                v_query = v_query.where(
                    SessionModel.created_at >= window_start,
                    SessionModel.created_at <= window_end,
                )
            existing_by_tv = db.scalar(v_query.limit(1))
            if existing_by_tv:
                sess.deal_cycle_id = existing_by_tv
                return existing_by_tv
        cycle_id = f"DEAL-GEN-{new_id()[:8]}"
        sess.deal_cycle_id = cycle_id
        return cycle_id

    # Check for existing deal cycle in this window for same vehicle
    query = (
        select(SessionModel.deal_cycle_id)
        .join(TrackedVehicle, SessionModel.tracked_vehicle_id == TrackedVehicle.id)
        .where(
            TrackedVehicle.vehicle_no == norm_plate,
            SessionModel.id != sess.id,
            SessionModel.deal_cycle_id.is_not(None),
            SessionModel.status != "trash",
        )
    )
    if sess.created_at:
        query = query.where(
            SessionModel.created_at >= window_start,
            SessionModel.created_at <= window_end,
        )
    existing = db.scalar(query.limit(1))

    if existing:
        sess.deal_cycle_id = existing
        return existing

    clean_tag = norm_plate.replace(" ", "")
    year_tag = ref_time.strftime("%Y")
    new_cycle = f"DEAL-{clean_tag}-{year_tag}-{new_id()[:6]}"
    sess.deal_cycle_id = new_cycle
    return new_cycle


def get_upcoming_renewals(
    db: Session,
    days_ahead: int = 90,
) -> list[dict[str, Any]]:
    """Retrieve policies expiring within the next `days_ahead` days (default 90 days / 9-month follow-up window)."""
    now = datetime.now(timezone.utc)
    from datetime import timedelta
    cutoff = now + timedelta(days=days_ahead)
    past_buffer = now - timedelta(days=30)  # include recently expired within 30 days

    ownerships = list(
        db.scalars(
            select(VehicleOwnership)
            .join(TrackedVehicle, VehicleOwnership.vehicle_id == TrackedVehicle.id)
            .where(
                VehicleOwnership.is_current.is_(True),
                VehicleOwnership.coverage_end_date.is_not(None),
                VehicleOwnership.coverage_end_date >= past_buffer,
                VehicleOwnership.coverage_end_date <= cutoff,
            )
            .order_by(VehicleOwnership.coverage_end_date.asc())
        ).all()
    )

    results: list[dict[str, Any]] = []
    for o in ownerships:
        v = o.vehicle
        end_dt = o.coverage_end_date
        days_remaining = (end_dt.date() - now.date()).days if end_dt else 0

        # Find latest winning session for insurer info
        source_session = db.get(SessionModel, o.source_session_id) if o.source_session_id else None
        company = source_session.detected_company if source_session else "Insurer"

        results.append({
            "ownership_id": o.id,
            "vehicle_no": v.vehicle_no if v else "UNKNOWN",
            "car_brand": v.car_brand if v else None,
            "car_model": v.car_model if v else None,
            "customer_name": o.customer_name,
            "coverage_start_date": o.coverage_start_date.isoformat() if o.coverage_start_date else None,
            "coverage_end_date": end_dt.isoformat() if end_dt else None,
            "renewal_alert_date": o.renewal_alert_date.isoformat() if o.renewal_alert_date else None,
            "policy_status": o.policy_status or "active",
            "days_remaining": days_remaining,
            "is_expiring_soon": 0 <= days_remaining <= 90,
            "is_expired": days_remaining < 0,
            "insurer": company,
            "source_session_id": o.source_session_id,
        })

    return results


def check_vehicle_ownership_conflict(
    db: Session,
    session_id: str,
) -> dict[str, Any]:
    """Check if the vehicle in session has an ownership conflict with a prior customer from an earlier policy period."""
    session = db.get(SessionModel, session_id)
    if not session or not session.draft:
        return {"has_conflict": False, "reason": "Session or draft not found"}

    fields = session.draft.fields or {}

    # If already resolved by agent, return resolved status
    resolution = fields.get("_ownership_resolution")
    if resolution:
        return {
            "has_conflict": False,
            "resolved": True,
            "resolution": resolution,
        }

    # Extract vehicle plate
    v_val = fields.get("vehicle_no", {})
    raw_plate = v_val.get("value") if isinstance(v_val, dict) else v_val
    if not is_valid_malaysian_plate(raw_plate):
        return {"has_conflict": False, "reason": "No valid Malaysian plate"}

    norm_plate = normalize_plate(raw_plate)

    # Extract customer name from fields
    def _extract_val(key: str) -> str | None:
        item = fields.get(key)
        if isinstance(item, dict):
            return str(item.get("value") or "").strip() or None
        return str(item or "").strip() or None

    new_customer = _clean_real_customer_name(
        _extract_val("client_name") or _extract_val("insured_name") or _extract_val("customer_name")
    )
    if not new_customer:
        return {"has_conflict": False, "reason": "No customer name extracted"}

    # Extract policy validity start date (period inception, NOT upload date)
    policy_date_str = (
        _extract_val("period_of_insurance_from")
        or _extract_val("period_from")
        or _extract_val("effective_date")
        or _extract_val("inception_date")
        or _extract_val("validity_date")
    )

    # Find existing tracked vehicle
    veh = db.scalar(select(TrackedVehicle).where(TrackedVehicle.vehicle_no == norm_plate))
    if not veh:
        return {"has_conflict": False, "reason": "Vehicle has no prior recorded owner"}

    prev_owner_name = _clean_real_customer_name(veh.current_owner_name)
    if not prev_owner_name:
        return {"has_conflict": False, "reason": "Vehicle has no prior recorded owner"}
    if is_same_customer(prev_owner_name, new_customer):
        return {"has_conflict": False, "reason": "Same customer"}

    # Conflict confirmed: Different customer name for the same vehicle
    prev_own = veh.current_owner
    prev_session = db.get(SessionModel, prev_own.source_session_id) if prev_own and prev_own.source_session_id else None
    prev_policy_date = (
        prev_own.valid_until
        or prev_own.valid_from
        or (prev_session.created_at.strftime("%d %b %Y") if prev_session and prev_session.created_at else "Earlier Record")
    ) if prev_own else "Earlier Record"

    return {
        "has_conflict": True,
        "resolved": False,
        "vehicle_no": veh.vehicle_no,
        "car_brand": veh.car_brand,
        "car_model": veh.car_model,
        "engine_cc": veh.engine_cc,
        "previous_owner": prev_owner_name,
        "previous_policy_date": prev_policy_date,
        "previous_session_id": prev_session.id if prev_session else None,
        "previous_session_ref": prev_session.quotation_ref if prev_session else None,
        "new_customer": new_customer,
        "new_policy_date": policy_date_str or "Current Quotation",
        "new_session_id": session.id,
        "new_session_ref": session.quotation_ref or f"RL-{session.id[:8].upper()}",
    }


def resolve_vehicle_ownership(
    db: Session,
    session_id: str,
    resolution_type: str,
    user_id: str | None = None,
    notes: str | None = None,
) -> dict[str, Any]:
    """Execute the user's selected resolution for a vehicle ownership conflict."""
    from sqlalchemy.orm.attributes import flag_modified
    from app.services.quotation_activity_service import log_quotation_activity

    session = db.get(SessionModel, session_id)
    if not session or not session.draft:
        raise ValueError(f"Session {session_id} or draft not found")

    fields = dict(session.draft.fields or {})
    v_val = fields.get("vehicle_no", {})
    raw_plate = v_val.get("value") if isinstance(v_val, dict) else v_val
    norm_plate = normalize_plate(raw_plate)

    def _extract_val(key: str) -> str | None:
        item = fields.get(key)
        if isinstance(item, dict):
            return str(item.get("value") or "").strip() or None
        return str(item or "").strip() or None

    new_customer = _extract_val("client_name") or _extract_val("insured_name") or _extract_val("customer_name") or "Unknown Customer"
    policy_date = (
        _extract_val("period_of_insurance_from")
        or _extract_val("period_from")
        or _extract_val("effective_date")
        or _extract_val("validity_date")
    )

    veh = db.get(TrackedVehicle, session.tracked_vehicle_id) if session.tracked_vehicle_id else None
    if not veh:
        extracted_chassis = normalize_chassis_strict(_extract_val("chassis_no") or _extract_val("chassis_number"))
        if extracted_chassis:
            veh = _find_vehicle_by_chassis(db, extracted_chassis)
    if not veh and norm_plate and not is_provisional_plate_value(raw_plate):
        veh = db.scalar(select(TrackedVehicle).where(TrackedVehicle.vehicle_no == norm_plate))

    display_plate = (veh.vehicle_no if veh and veh.vehicle_no else None) or ("N/A" if is_provisional_plate_value(raw_plate) else norm_plate) or "N/A"

    resolution_data = {
        "type": resolution_type,
        "resolved_at": datetime.now(timezone.utc).isoformat(),
        "resolved_by_user_id": user_id,
        "notes": notes,
        "new_customer": new_customer,
        "vehicle_no": display_plate,
    }

    if resolution_type == "car_sold_new_owner":
        # Option 1: Car Sold / Ownership Transfer
        if veh:
            # Deactivate previous ownership records
            for o in veh.ownerships:
                o.is_current = False
            # Add new ownership record for the new customer
            new_own = VehicleOwnership(
                id=new_id(),
                vehicle_id=veh.id,
                customer_name=new_customer,
                valid_from=policy_date,
                is_current=True,
                sequence_order=len(veh.ownerships) + 1,
                source_session_id=session.id,
            )
            db.add(new_own)
            session.tracked_vehicle_id = veh.id

        log_quotation_activity(
            db=db,
            session_id=session.id,
            action_type="ownership_transfer_confirmed",
            user_id=user_id,
            summary=f"Ownership Transfer: Vehicle {display_plate} reassigned to new owner {new_customer}.",
            notes=notes,
        )

    elif resolution_type == "old_quote_mistake":
        # Option 2: Data Correction / Old Quote Was Mistake
        if veh:
            # Deactivate old mistaken ownerships
            for o in veh.ownerships:
                o.is_current = False
            # Add or update new ownership as the sole active owner
            new_own = VehicleOwnership(
                id=new_id(),
                vehicle_id=veh.id,
                customer_name=new_customer,
                valid_from=policy_date,
                is_current=True,
                sequence_order=1,
                source_session_id=session.id,
            )
            db.add(new_own)
            session.tracked_vehicle_id = veh.id

        log_quotation_activity(
            db=db,
            session_id=session.id,
            action_type="ownership_mistake_corrected",
            user_id=user_id,
            summary=f"Ownership Corrected: {new_customer} confirmed as sole owner of {norm_plate}; detached old record.",
            notes=notes,
        )

    elif resolution_type == "pending_verification":
        # Option 3: Keep on Pending / Unverified
        if veh:
            session.tracked_vehicle_id = veh.id

        log_quotation_activity(
            db=db,
            session_id=session.id,
            action_type="ownership_pending_verification",
            user_id=user_id,
            summary=f"Vehicle ownership for {norm_plate} kept pending verification under {new_customer}.",
            notes=notes,
        )

    else:
        raise ValueError(f"Invalid resolution_type: {resolution_type}")

    # Store resolution in draft fields so gate stays resolved
    fields["_ownership_resolution"] = resolution_data
    session.draft.fields = fields
    flag_modified(session.draft, "fields")
    db.commit()

    return {
        "success": True,
        "session_id": session.id,
        "resolution": resolution_data,
    }


