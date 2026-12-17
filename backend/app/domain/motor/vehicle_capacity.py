"""Canonical OOP domain value object and parser for Malaysian motor vehicle capacities.

Supports strictly three physical families across five units:
- ICE (Car / NonSaloonCar / Motorcycle): ``CC``
- EV (Electric Vehicles): ``kW``, ``W``
- Commercial Heavy (Lorry / Truck): ``KG``, ``TON``

Preserves the exact unit printed on the source PDF/user input while providing
exact Decimal conversion helpers for JPJ road tax calculation and rejecting
adjacent non-capacity text (e.g. 'Tempat Duduk Termasuk Pemandu', seat counts,
plate numbers, chassis/serial IDs, and unanchored bare numbers).
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from enum import Enum
import re


class CapacityFamily(str, Enum):
    ICE = "ice"
    EV = "ev"
    COMMERCIAL_WEIGHT = "commercial_weight"


class CapacityUnit(str, Enum):
    CC = "CC"
    KW = "kW"
    W = "W"
    KG = "KG"
    TON = "TON"

    @property
    def family(self) -> CapacityFamily:
        if self in {CapacityUnit.KW, CapacityUnit.W}:
            return CapacityFamily.EV
        if self in {CapacityUnit.KG, CapacityUnit.TON}:
            return CapacityFamily.COMMERCIAL_WEIGHT
        return CapacityFamily.ICE


_LITRE_TO_CC_MAP: dict[float, int] = {
    1.0: 998,
    1.2: 1197,
    1.3: 1329,
    1.4: 1395,
    1.5: 1496,
    1.6: 1598,
    1.8: 1798,
    2.0: 1998,
    2.2: 2198,
    2.4: 2362,
    2.5: 2494,
    2.8: 2755,
    3.0: 2997,
    3.5: 3456,
}

_UNIT_ALIASES: dict[str, CapacityUnit] = {
    "cc": CapacityUnit.CC,
    "c.c": CapacityUnit.CC,
    "c.c.": CapacityUnit.CC,
    "kw": CapacityUnit.KW,
    "kilowatt": CapacityUnit.KW,
    "kilowatts": CapacityUnit.KW,
    "w": CapacityUnit.W,
    "watt": CapacityUnit.W,
    "watts": CapacityUnit.W,
    "kg": CapacityUnit.KG,
    "kgs": CapacityUnit.KG,
    "kgm": CapacityUnit.KG,
    "kilogram": CapacityUnit.KG,
    "kilograms": CapacityUnit.KG,
    "ton": CapacityUnit.TON,
    "tons": CapacityUnit.TON,
    "tonne": CapacityUnit.TON,
    "tonnes": CapacityUnit.TON,
    "mt": CapacityUnit.TON,
    "tan": CapacityUnit.TON,
}

_UNIT_BOUNDS: dict[CapacityUnit, tuple[Decimal, Decimal]] = {
    CapacityUnit.CC: (Decimal("50"), Decimal("16000")),
    CapacityUnit.KW: (Decimal("1"), Decimal("2500")),
    CapacityUnit.W: (Decimal("1000"), Decimal("2500000")),
    CapacityUnit.KG: (Decimal("100"), Decimal("100000")),
    CapacityUnit.TON: (Decimal("0.5"), Decimal("100")),
}

_COMMERCIAL_VEHICLE_TYPES = frozenset({"lorry", "truck", "commercial", "evcommercial"})
_EV_PASSENGER_CAR_TYPES = frozenset({"evsalooncar", "evnonsalooncar"})
_EV_PASSENGER_CAR_MIN_KW = Decimal("25")
_EV_PASSENGER_CAR_MIN_W = Decimal("25000")


def _is_ev_passenger_car(vehicle_type: str | None) -> bool:
    return (vehicle_type or "").strip().lower() in _EV_PASSENGER_CAR_TYPES

_REJECT_SUBSTRINGS = (
    "tempat duduk",
    "pemandu",
    "penumpang",
    "seating",
    "passenger",
    "seats",
    "seat",
    "comprehensive",
    "market value",
    "agreed value",
    "sum insured",
    "chassis",
    "policy",
    "quotation",
    "excess",
    "n/a",
    "not applicable",
    "none",
    "nil",
    "unknown",
)

_CURRENCY_PREFIX_RE = re.compile(r"^\s*(?:RM|MYR)\b", re.IGNORECASE)
_NRIC_RE = re.compile(r"\b\d{6}-\d{2}-\d{4}\b")
_PLATE_PREFIX_RE = re.compile(r"^[A-Z]{1,3}\s*\d{1,4}\s*[A-Z]?$", re.IGNORECASE)

_NUM_PAT = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
_UNIT_PAT = r"(?:C\.C\.?|CC|KILOWATTS?|KW|WATTS?|W|KILOGRAMS?|KGM|KGS?|TONNES?|TONS?|TON|MT|TAN)"
_EXPLICIT_FULL_RE = re.compile(
    rf"^(?:(?:BDM|BTM|GVW)\s*[:\-]?\s*)?(?P<num>{_NUM_PAT})\s*(?P<unit>{_UNIT_PAT})$",
    re.IGNORECASE,
)
_EXPLICIT_SPAN_RE = re.compile(
    rf"(?<![A-Z0-9])(?P<num>{_NUM_PAT})\s*(?P<unit>{_UNIT_PAT})\b",
    re.IGNORECASE,
)
_PURE_NUM_RE = re.compile(rf"^(?:(?:BDM|BTM|GVW)\s*[:\-]?\s*)?(?P<num>{_NUM_PAT})$", re.IGNORECASE)


def _format_decimal_plain(val: Decimal) -> str:
    norm = val.normalize()
    if norm == norm.to_integral_value():
        return str(int(norm))
    s = format(norm, "f")
    return s.rstrip("0").rstrip(".") if "." in s else s


def _normalize_unit_token(raw_unit: str | None) -> CapacityUnit | None:
    if not raw_unit:
        return None
    cleaned = re.sub(r"\s+", "", raw_unit.strip().lower()).rstrip(".")
    if cleaned == "c.c":
        return CapacityUnit.CC
    return _UNIT_ALIASES.get(cleaned) or _UNIT_ALIASES.get(raw_unit.strip().lower())


@dataclass(frozen=True)
class VehicleCapacity:
    """Immutable canonical vehicle capacity value object."""

    value: Decimal
    unit: CapacityUnit
    family: CapacityFamily

    def format_canonical(self) -> str:
        """Format canonically without commas for storage parity (e.g. '12000 KG', '7.5 TON', '150 kW')."""
        return f"{_format_decimal_plain(self.value)} {self.unit.value}"

    def to_display_pdf(self) -> str:
        """Format for official Design 2 quotation PDF / Live Canvas."""
        num_str = _format_decimal_plain(self.value)
        if self.unit == CapacityUnit.CC:
            return f"{num_str} cc"
        return f"{num_str} {self.unit.value}"

    def to_ev_kw(self) -> Decimal:
        """Convert EV capacity to kW."""
        if self.unit == CapacityUnit.W:
            return (self.value / Decimal("1000")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        return self.value

    def to_weight_kg(self) -> Decimal:
        """Convert commercial weight capacity to KG."""
        if self.unit == CapacityUnit.TON:
            return (self.value * Decimal("1000")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        return self.value

    def to_road_tax_tuple(self) -> tuple[float, str]:
        """Convert to (numeric_value, road_tax_unit) where unit is 'cc', 'kw', or 'kg'."""
        if self.unit == CapacityUnit.TON:
            return float(self.value * Decimal("1000")), "kg"
        if self.unit == CapacityUnit.KG:
            return float(self.value), "kg"
        if self.unit == CapacityUnit.W:
            return float(self.value / Decimal("1000")), "kw"
        if self.unit == CapacityUnit.KW:
            return float(self.value), "kw"
        return float(self.value), "cc"

    def is_compatible_with(self, vehicle_type: str | None) -> bool:
        vt = (vehicle_type or "").strip().lower()
        if not vt:
            return True
        if vt in _COMMERCIAL_VEHICLE_TYPES:
            return self.family == CapacityFamily.COMMERCIAL_WEIGHT or self.unit == CapacityUnit.CC
        if vt.startswith("ev"):
            return self.family == CapacityFamily.EV
        return self.family == CapacityFamily.ICE


class VehicleCapacityParser:
    """Strict, comma-safe parser and sanitizer for Malaysian motor vehicle capacities."""

    @classmethod
    def _is_rejected_text(cls, raw_str: str) -> bool:
        low = raw_str.lower()
        if any(tok in low for tok in _REJECT_SUBSTRINGS):
            return True
        if _CURRENCY_PREFIX_RE.match(raw_str):
            return True
        if _NRIC_RE.search(raw_str):
            return True
        if _PLATE_PREFIX_RE.match(raw_str):
            return True
        return False

    @classmethod
    def _within_bounds(cls, num: Decimal, unit: CapacityUnit) -> bool:
        lo, hi = _UNIT_BOUNDS[unit]
        return lo <= num <= hi

    @classmethod
    def _parse_decimal(cls, num_str: str) -> Decimal | None:
        try:
            d = Decimal(num_str.replace(",", "").strip())
            return d if d > Decimal("0") else None
        except (InvalidOperation, ValueError):
            return None

    @classmethod
    def _resolve_with_unit(
        cls,
        num: Decimal,
        unit: CapacityUnit,
        *,
        is_commercial_heavy: bool,
        vehicle_type: str | None = None,
        is_ev: bool = False,
    ) -> VehicleCapacity | None:
        # Common-sense guard: a lorry labeled 15000 with a 'TON' column hint is 15000 KG, never 15000 TON.
        if unit == CapacityUnit.TON and is_commercial_heavy and Decimal("500") <= num <= Decimal("100000"):
            unit = CapacityUnit.KG
        # An EV never uses combustion CC; legacy insurer 'Cubic Capacity: 9400' placeholders must be rejected.
        if is_ev and unit == CapacityUnit.CC:
            return None
        if not cls._within_bounds(num, unit):
            return None
        if _is_ev_passenger_car(vehicle_type) and unit in {CapacityUnit.KW, CapacityUnit.W}:
            kw_val = (num / Decimal("1000")) if unit == CapacityUnit.W else num
            if kw_val < _EV_PASSENGER_CAR_MIN_KW:
                return None
        if unit == CapacityUnit.CC and num == num.to_integral_value():
            num = Decimal(int(num))
        elif unit in {CapacityUnit.KG, CapacityUnit.W} and num == num.to_integral_value():
            num = Decimal(int(num))
        return VehicleCapacity(value=num, unit=unit, family=unit.family)

    @classmethod
    def parse(
        cls,
        raw: str | int | float | None,
        *,
        vehicle_type: str | None = None,
        explicit_unit: str | None = None,
        allow_bare_number: bool = False,
        is_commercial_heavy: bool = False,
        is_ev: bool = False,
    ) -> VehicleCapacity | None:
        if raw is None:
            return None
        if isinstance(raw, (int, float)) and not isinstance(raw, bool):
            raw_str = str(raw)
        else:
            raw_str = str(raw).strip()

        if not raw_str:
            return None

        # Strip wrapping parentheses if the whole string is e.g. "(5,000 KG)"
        if raw_str.startswith("(") and raw_str.endswith(")"):
            raw_str = raw_str[1:-1].strip()
        raw_str = re.sub(r"\s+", " ", raw_str).strip()

        if not raw_str or cls._is_rejected_text(raw_str):
            return None

        vt_low = (vehicle_type or "").strip().lower()
        comm_flag = is_commercial_heavy or vt_low in _COMMERCIAL_VEHICLE_TYPES
        ev_flag = (is_ev or vt_low.startswith("ev")) and not comm_flag

        # 1. Explicit "<num> <unit>" match always wins and preserves source unit
        m_full = _EXPLICIT_FULL_RE.match(raw_str)
        if m_full:
            num = cls._parse_decimal(m_full.group("num"))
            unit = _normalize_unit_token(m_full.group("unit"))
            if num is None or unit is None:
                return None
            return cls._resolve_with_unit(
                num,
                unit,
                is_commercial_heavy=comm_flag,
                vehicle_type=vehicle_type,
                is_ev=ev_flag,
            )

        # 2. Pure numeric token (only when explicitly allowed or paired with an explicit_unit hint)
        hint_unit = _normalize_unit_token(explicit_unit)
        m_num = _PURE_NUM_RE.match(raw_str)
        if m_num and (allow_bare_number or hint_unit is not None):
            num = cls._parse_decimal(m_num.group("num"))
            if num is None:
                return None
            if hint_unit is not None:
                # Common-sense guard: e.g. lorry 15000 with TON hint -> 15000 KG
                if comm_flag and hint_unit == CapacityUnit.TON and Decimal("500") <= num <= Decimal("100000"):
                    return cls._resolve_with_unit(num, CapacityUnit.KG, is_commercial_heavy=True, vehicle_type=vehicle_type)
                if comm_flag and hint_unit == CapacityUnit.CC and Decimal("0.5") <= num <= Decimal("100"):
                    return cls._resolve_with_unit(num, CapacityUnit.TON, is_commercial_heavy=True, vehicle_type=vehicle_type)
                # Reject legacy CC dummy fields on EVs (e.g. 'Cubic Capacity: 9400' must never become 9.4 kW)
                if ev_flag and hint_unit == CapacityUnit.CC:
                    return None
                return cls._resolve_with_unit(
                    num,
                    hint_unit,
                    is_commercial_heavy=comm_flag,
                    vehicle_type=vehicle_type,
                    is_ev=ev_flag,
                )

            if comm_flag:
                if Decimal("0.5") <= num <= Decimal("100"):
                    return cls._resolve_with_unit(num, CapacityUnit.TON, is_commercial_heavy=True, vehicle_type=vehicle_type)
                if Decimal("500") <= num <= Decimal("100000"):
                    return cls._resolve_with_unit(num, CapacityUnit.KG, is_commercial_heavy=True, vehicle_type=vehicle_type)
                return None

            if ev_flag:
                if _is_ev_passenger_car(vehicle_type):
                    if _EV_PASSENGER_CAR_MIN_W <= num <= Decimal("2500000"):
                        return cls._resolve_with_unit(
                            num,
                            CapacityUnit.W,
                            is_commercial_heavy=False,
                            vehicle_type=vehicle_type,
                            is_ev=True,
                        )
                    if _EV_PASSENGER_CAR_MIN_KW <= num <= Decimal("2500"):
                        return cls._resolve_with_unit(
                            num,
                            CapacityUnit.KW,
                            is_commercial_heavy=False,
                            vehicle_type=vehicle_type,
                            is_ev=True,
                        )
                    return None
                min_w = Decimal("1000") if vt_low == "evmotorcycle" else Decimal("5000")
                if min_w <= num <= Decimal("2500000"):
                    return cls._resolve_with_unit(
                        num,
                        CapacityUnit.W,
                        is_commercial_heavy=False,
                        vehicle_type=vehicle_type,
                        is_ev=True,
                    )
                if Decimal("1") <= num <= Decimal("2500"):
                    return cls._resolve_with_unit(
                        num,
                        CapacityUnit.KW,
                        is_commercial_heavy=False,
                        vehicle_type=vehicle_type,
                        is_ev=True,
                    )
                return None

            # ICE passenger / motorcycle bare number inference
            raw_num_token = m_num.group("num")
            if "." in raw_num_token and Decimal("0.6") <= num <= Decimal("8.0"):
                mapped = _LITRE_TO_CC_MAP.get(round(float(num), 1), round(float(num) * 1000))
                return VehicleCapacity(value=Decimal(mapped), unit=CapacityUnit.CC, family=CapacityFamily.ICE)
            if Decimal("50") <= num <= Decimal("8000"):
                return VehicleCapacity(value=Decimal(round(float(num))), unit=CapacityUnit.CC, family=CapacityFamily.ICE)
            return None

        return None

    @classmethod
    def is_plausible_for_vehicle(
        cls,
        raw: str | int | float | None,
        *,
        vehicle_type: str | None = None,
        is_ev: bool = False,
    ) -> bool:
        """Return True when raw capacity parses cleanly and is physically plausible for vehicle_type."""
        parsed = cls.parse(
            raw,
            vehicle_type=vehicle_type,
            allow_bare_number=False,
            is_ev=is_ev,
        )
        return parsed is not None and parsed.is_compatible_with(vehicle_type)

    @classmethod
    def extract_from_text(
        cls,
        text: str | None,
        *,
        vehicle_type: str | None = None,
        is_commercial_heavy: bool = False,
        is_ev: bool = False,
    ) -> VehicleCapacity | None:
        """Extract the first valid explicit <number> <unit> capacity token from a text span."""
        if not text or not str(text).strip():
            return None
        raw_text = str(text).strip()
        if cls._is_rejected_text(raw_text):
            return None
        for m in _EXPLICIT_SPAN_RE.finditer(raw_text):
            parsed = cls.parse(
                m.group(0),
                vehicle_type=vehicle_type,
                allow_bare_number=False,
                is_commercial_heavy=is_commercial_heavy,
                is_ev=is_ev,
            )
            if parsed is not None:
                return parsed
        return None

    @classmethod
    def sanitize_for_storage(
        cls,
        raw: str | int | float | None,
        *,
        vehicle_type: str | None = None,
        explicit_unit: str | None = None,
        allow_bare_number: bool = False,
        is_commercial_heavy: bool = False,
        is_ev: bool = False,
    ) -> str:
        """Return canonical capacity string or empty string '' when invalid/absent."""
        parsed = cls.parse(
            raw,
            vehicle_type=vehicle_type,
            explicit_unit=explicit_unit,
            allow_bare_number=allow_bare_number,
            is_commercial_heavy=is_commercial_heavy,
            is_ev=is_ev,
        )
        return parsed.format_canonical() if parsed is not None else ""
