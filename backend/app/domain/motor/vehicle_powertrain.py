"""Single authoritative powertrain resolver and road-tax sanity invariants.

Strict priority order (no raw brand substring guessing like 'ora' inside 'Exora'):
  1. Explicit physical unit on capacity string (CC -> ICE/Hybrid, kW/W -> EV, KG/TON -> Commercial)
  2. Grounded powertrain from draft.fields["powertrain"] or VehicleModel.grounding_meta (DB cache / Google Search)
  3. Unambiguous technical markers with word boundaries (\\bEV\\b, \\bBEV\\b, \\bELECTRIC\\b, EV* types)
  4. Default: ICE
"""

from __future__ import annotations

from decimal import Decimal
import re

from app.domain.motor.vehicle_capacity import CapacityUnit, VehicleCapacityParser

MAX_PASSENGER_EV_KW = Decimal("1000")

_EXPLICIT_CC_RE = re.compile(r"\b\d+(?:\.\d+)?\s*(?:cc|c\.c\.?)\b", re.IGNORECASE)
_EXPLICIT_EV_POWER_RE = re.compile(
    r"(?<![a-z])\d+(?:\.\d+)?\s*(?:kw|kilowatts?|watts?|w)(?![a-z])",
    re.IGNORECASE,
)
_EXPLICIT_WEIGHT_RE = re.compile(r"\b\d+(?:\.\d+)?\s*(?:kg|kgs|kgm|kilograms?|ton|tons|tonne|tonnes|mt|tan)\b", re.IGNORECASE)
_STRICT_TECHNICAL_EV_RE = re.compile(
    r"\b(?:ev|bev|electric|zero[\s-]*emission)\b",
    re.IGNORECASE,
)
_EV_VEHICLE_TYPES = frozenset({"evsalooncar", "evnonsalooncar", "evmotorcycle", "evcommercial"})


def _clean_powertrain_token(raw: str | None) -> str | None:
    if not raw:
        return None
    norm = str(raw).strip().upper()
    if norm in {"EV", "BEV", "ELECTRIC"}:
        return "EV"
    if norm in {"HYBRID", "PHEV", "HEV", "MHEV"}:
        return "Hybrid"
    if norm in {"ICE", "PETROL", "DIESEL", "GASOLINE"}:
        return "ICE"
    return None


def has_explicit_ice_cc_unit(capacity_str: str | None) -> bool:
    """Return True when capacity explicitly specifies CC and does not specify kW/W."""
    text = (capacity_str or "").strip()
    if not text:
        return False
    return bool(_EXPLICIT_CC_RE.search(text)) and not bool(_EXPLICIT_EV_POWER_RE.search(text))


def has_explicit_ev_power_unit(capacity_str: str | None) -> bool:
    """Return True when capacity explicitly specifies kW or W (and is not a KG/TON weight)."""
    text = (capacity_str or "").strip()
    if not text or _EXPLICIT_WEIGHT_RE.search(text):
        return False
    return bool(_EXPLICIT_EV_POWER_RE.search(text))


def resolve_authoritative_powertrain(
    *,
    capacity_str: str | None = None,
    vehicle_type: str | None = None,
    draft_powertrain: str | None = None,
    model_grounding_meta: dict | None = None,
    car_brand: str | None = None,
    car_model: str | None = None,
) -> tuple[str, str]:
    """Return (powertrain, source_reason) where powertrain is 'ICE' | 'EV' | 'Hybrid'."""
    vtype_clean = (vehicle_type or "").strip().lower()
    cap_clean = (capacity_str or "").strip()
    draft_pt = _clean_powertrain_token(draft_powertrain)
    cached_pt = (
        _clean_powertrain_token(model_grounding_meta.get("powertrain"))
        if isinstance(model_grounding_meta, dict)
        else None
    )

    # 1. Explicit physical unit on the document wins over everything else
    parsed = (
        VehicleCapacityParser.parse(cap_clean, vehicle_type=vehicle_type, allow_bare_number=False)
        if cap_clean
        else None
    )
    if parsed is not None:
        if parsed.unit in {CapacityUnit.KW, CapacityUnit.W}:
            return "EV", "explicit_ev_power_unit"
        if parsed.unit == CapacityUnit.CC:
            # Explicit CC displacement can NEVER become kW for EV road tax
            if draft_pt == "Hybrid" or cached_pt == "Hybrid":
                return "Hybrid", "explicit_cc_with_hybrid"
            return "ICE", "explicit_ice_cc_unit"
        if parsed.unit in {CapacityUnit.KG, CapacityUnit.TON}:
            text_ev = f"{car_brand or ''} {car_model or ''}".strip()
            if vtype_clean == "evcommercial" or _STRICT_TECHNICAL_EV_RE.search(text_ev):
                return "EV", "explicit_weight_with_ev_marker"
            return "ICE", "explicit_commercial_weight_unit"

    # Fallback raw unit regex (when value is slightly outside parser bounds)
    if has_explicit_ev_power_unit(cap_clean):
        return "EV", "raw_ev_power_unit"
    if has_explicit_ice_cc_unit(cap_clean):
        if draft_pt == "Hybrid" or cached_pt == "Hybrid":
            return "Hybrid", "raw_cc_with_hybrid"
        return "ICE", "raw_ice_cc_unit"

    # 2. Grounded powertrain from extraction draft or persistent VehicleModel DB cache
    if draft_pt is not None:
        return draft_pt, "draft_grounded_powertrain"
    if cached_pt is not None:
        return cached_pt, "vehicle_model_cache_powertrain"

    # 3. Unambiguous technical markers only (zero bare brand substrings)
    if vtype_clean in _EV_VEHICLE_TYPES:
        return "EV", "explicit_ev_vehicle_type"
    combined_text = f"{car_brand or ''} {car_model or ''}".strip()
    if combined_text and _STRICT_TECHNICAL_EV_RE.search(combined_text):
        return "EV", "explicit_technical_ev_marker"

    return "ICE", "default_ice"


def is_ev_powertrain_for_road_tax(
    powertrain: str | None,
    capacity_str: str | None = None,
    vehicle_type: str | None = None,
) -> bool:
    """Return True strictly when road tax should use the 2026 ZEV EV kW tariff."""
    if has_explicit_ice_cc_unit(capacity_str):
        return False
    if capacity_str and _EXPLICIT_WEIGHT_RE.search(capacity_str):
        return False
    if has_explicit_ev_power_unit(capacity_str):
        return True
    if _clean_powertrain_token(powertrain) == "EV":
        return True
    return (vehicle_type or "").strip().lower() in _EV_VEHICLE_TYPES
