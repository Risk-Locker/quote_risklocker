"""Normalization and validation for draft fields."""

from __future__ import annotations

import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation


DATE_FORMATS = (
    "%Y-%m-%d",
    "%d/%m/%Y",
    "%d-%m-%Y",
    "%d.%m.%Y",
    "%Y/%m/%d",
    "%d %b %Y",
    "%d-%b-%Y",
    "%d %B %Y",
    "%d-%B-%Y",
)


def normalize_money(value: str | None) -> str | None:
    if not value:
        return None
    cleaned = re.sub(r"(?i)\bRM\b", "", value).replace(",", "").strip()
    cleaned = re.sub(r"[^0-9.\-]", "", cleaned)
    try:
        amount = Decimal(cleaned)
    except (InvalidOperation, ValueError):
        return None
    if amount < 0:
        return None
    return f"{amount:.2f}"


def normalize_date(value: str | None) -> str | None:
    if not value:
        return None
    from app.domain.motor.quotation_validity import parse_source_date

    parsed = parse_source_date(value)
    if parsed is not None:
        return parsed.isoformat()
    cleaned = value.strip()
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(cleaned, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def validate_vehicle_number(value: str | None) -> tuple[bool, str | None]:
    if not value:
        return False, "Vehicle number is required."
    from app.services.vehicle_tracking_service import is_valid_malaysian_plate, is_valid_manual_plate, normalize_plate

    cleaned = normalize_plate(value)
    if re.fullmatch(r"[A-Z]{1,3}[0-9]{1,4}[A-Z]?", cleaned) or is_valid_malaysian_plate(cleaned):
        return True, None
    ok_manual, _ = is_valid_manual_plate(cleaned)
    if ok_manual and any(ch.isdigit() for ch in cleaned):
        return True, None
    return False, "Please check this value."


def validate_money(value: str | None) -> tuple[bool, str | None]:
    normalized = normalize_money(value)
    if normalized is None:
        return False, "Please check this value."
    return Decimal(normalized) >= 0, None


def validate_date(value: str | None) -> tuple[bool, str | None]:
    if normalize_date(value) is None:
        return False, "Please check this value."
    return True, None


def validate_date_range(start: str | None, end: str | None) -> tuple[bool, str | None]:
    start_norm = normalize_date(start)
    end_norm = normalize_date(end)
    if not start_norm or not end_norm:
        return False, "Please check this value."
    if date.fromisoformat(end_norm) <= date.fromisoformat(start_norm):
        return False, "Please check this value."
    return True, None


def validate_ncd(value: str | None) -> tuple[bool, str | None]:
    if value in (None, ""):
        return True, None
    match = re.search(r"\d+(?:\.\d+)?", value)
    if not match:
        return False, "Please check this value."
    number = Decimal(match.group(0))
    if not (Decimal("0") <= number <= Decimal("55")):
        return False, "Please check this value."
    return True, None


def validate_engine_cc(value: str | None) -> tuple[bool, str | None]:
    if value in (None, ""):
        return True, None
    from app.domain.motor.vehicle_capacity import VehicleCapacityParser

    s = str(value).strip()
    if not s:
        return True, None
    if VehicleCapacityParser.parse(s, allow_bare_number=False) is not None:
        return True, None
    lower = s.lower()
    if re.search(r"\b(?:kg|kilograms?|ton(?:s|nes?)?|mt|tan)\b", lower):
        return False, "Please check commercial weight value."
    if re.search(r"(?<![a-z])(?:k?w|kilowatt|watt(?:s)?)(?![a-z])", lower):
        return False, "Please check EV power (kW/W)."
    match = re.search(r"\d+(?:\.\d+)?", s.replace(",", ""))
    if match:
        try:
            if float(match.group(0)) > 16_000.0:
                return False, "Implausible engine capacity (likely serial/ID number)."
        except ValueError:
            pass
    return False, "Please check this value."


def normalize_valuation_type(value: str | None) -> str:
    """Normalize valuation type considering English, Malay, N/A, and TBA terms."""
    if not value:
        return "Market Value"
    s = value.strip().lower()
    if s in {"tba", "to be advised"}:
        return "TBA"
    if s in {"n/a", "na", "[n/a]"}:
        return "N/A"
    if "not applicable" in s or s in {"not_applicable", "none", "tidak berkenaan"}:
        return "Not Applicable"
    if "agreed" in s or "dipersetujui" in s:
        return "Agreed Value"
    if "market" in s or "pasaran" in s:
        return "Market Value"
    return "Market Value"


def normalize_valuation_code(value: str | None = None, agreed_flag: bool | None = None) -> tuple[str, bool]:
    """Return canonical DB `(valuation_type, agreed_value)` tuple supporting Not Applicable."""
    if value is not None and str(value).strip() != "":
        s = str(value).strip().lower()
        if "not applicable" in s or s in {"not_applicable", "n/a", "na", "tidak berkenaan", "[n/a]"}:
            return "not_applicable", False
        if "agreed" in s or "dipersetujui" in s or s in {"yes", "true", "1", "[a]"}:
            return "agreed_value", True
        return "market_value", False
    if agreed_flag:
        return "agreed_value", True
    return "market_value", False

