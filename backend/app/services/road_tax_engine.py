"""JPJ Road Tax Engine and Calculator."""

from __future__ import annotations

import ast
from decimal import Decimal, ROUND_CEILING, ROUND_HALF_UP
import logging
import re
from datetime import date
from typing import Any

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.domain.motor.money import CENT, INF, ZERO, q2, to_decimal
from app.models.tables import RoadTaxRule

logger = logging.getLogger(__name__)

_ALLOWED_OPERATORS = {
    ast.Add: lambda a, b: a + b,
    ast.Sub: lambda a, b: a - b,
    ast.Mult: lambda a, b: a * b,
    ast.Div: lambda a, b: (a / b) if b != 0 else None,
}

_ALLOWED_UNARY_OPERATORS = {
    ast.UAdd: lambda a: +a,
    ast.USub: lambda a: -a,
}


def _eval_ast_node(node: ast.AST, cc: int) -> Decimal | None:
    if isinstance(node, ast.Expression):
        return _eval_ast_node(node.body, cc)
    if isinstance(node, ast.Constant):
        if isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            return Decimal(str(node.value))
        return None
    if isinstance(node, ast.Name):
        if node.id == "cc":
            return Decimal(cc)
        return None
    if isinstance(node, ast.BinOp):
        op_func = _ALLOWED_OPERATORS.get(type(node.op))
        if op_func is None:
            return None
        left = _eval_ast_node(node.left, cc)
        right = _eval_ast_node(node.right, cc)
        if left is None or right is None:
            return None
        try:
            res = op_func(left, right)
            return res if res is not None else None
        except (ZeroDivisionError, OverflowError, ValueError, ArithmeticError):
            return None
    if isinstance(node, ast.UnaryOp):
        op_func = _ALLOWED_UNARY_OPERATORS.get(type(node.op))
        if op_func is None:
            return None
        operand = _eval_ast_node(node.operand, cc)
        if operand is None:
            return None
        try:
            return op_func(operand)
        except (OverflowError, ValueError, ArithmeticError):
            return None
    if isinstance(node, ast.Call):
        if (
            isinstance(node.func, ast.Name)
            and node.func.id == "ceil"
            and len(node.args) == 1
            and not node.keywords
        ):
            arg_val = _eval_ast_node(node.args[0], cc)
            if arg_val is None:
                return None
            try:
                return arg_val.to_integral_value(rounding=ROUND_CEILING)
            except (OverflowError, ValueError, ArithmeticError):
                return None
        return None
    return None


def _eval_formula(formula: str, cc: int) -> Decimal | None:
    if not formula or not isinstance(formula, str):
        return None
    clean_formula = formula.strip()
    if not clean_formula:
        return None
    try:
        parsed = ast.parse(clean_formula, mode="eval")
        return _eval_ast_node(parsed, cc)
    except (SyntaxError, MemoryError, RecursionError) as exc:
        logger.warning("Road-tax formula evaluation failed for %r with cc=%s: %s", formula, cc, exc)
        return None


# ── 1. Peninsular / West Malaysia Rate Tables ────────────────────────────────

_WEST_MY_PRIVATE_CAR_RATES = (
    (1000, Decimal("20.00"), ZERO, 0),
    (1200, Decimal("55.00"), ZERO, 0),
    (1400, Decimal("70.00"), ZERO, 0),
    (1600, Decimal("90.00"), ZERO, 0),
    (1800, Decimal("200.00"), Decimal("0.40"), 1600),
    (2000, Decimal("280.00"), Decimal("0.50"), 1800),
    (2500, Decimal("380.00"), Decimal("1.00"), 2000),
    (3000, Decimal("880.00"), Decimal("2.50"), 2500),
    (INF, Decimal("2130.00"), Decimal("4.50"), 3000),
)

_WEST_MY_COMPANY_CAR_RATES = (
    (1000, Decimal("20.00"), ZERO, 0),
    (1200, Decimal("110.00"), ZERO, 0),
    (1400, Decimal("140.00"), ZERO, 0),
    (1600, Decimal("180.00"), ZERO, 0),
    (1800, Decimal("400.00"), Decimal("0.80"), 1600),
    (2000, Decimal("560.00"), Decimal("1.00"), 1800),
    (2500, Decimal("760.00"), Decimal("3.00"), 2000),
    (3000, Decimal("2260.00"), Decimal("7.50"), 2500),
    (INF, Decimal("6010.00"), Decimal("13.50"), 3000),
)

_WEST_MY_NON_SALOON_RATES = (
    (1000, Decimal("20.00"), ZERO, 0),
    (1200, Decimal("85.00"), ZERO, 1000),
    (1400, Decimal("100.00"), ZERO, 1200),
    (1600, Decimal("120.00"), ZERO, 1400),
    (1800, Decimal("300.00"), Decimal("0.30"), 1600),
    (2000, Decimal("360.00"), Decimal("0.40"), 1800),
    (2500, Decimal("440.00"), Decimal("0.80"), 2000),
    (3000, Decimal("840.00"), Decimal("1.60"), 2500),
    (INF, Decimal("1640.00"), Decimal("1.60"), 3000),
)

_WEST_MY_PRIVATE_MOTORCYCLE_RATES = (
    (150, Decimal("2.00")),
    (200, Decimal("30.00")),
    (250, Decimal("50.00")),
    (500, Decimal("100.00")),
    (800, Decimal("250.00")),
    (INF, Decimal("350.00")),
)

_WEST_MY_COMPANY_MOTORCYCLE_RATES = (
    (150, Decimal("2.00")),
    (200, Decimal("30.00")),
    (250, Decimal("50.00")),
    (500, Decimal("180.00")),
    (800, Decimal("250.00")),
    (INF, Decimal("350.00")),
)

# Backward-compat aliases for internal tests
_PRIVATE_CAR_RATES = _WEST_MY_PRIVATE_CAR_RATES
_COMPANY_CAR_RATES = _WEST_MY_COMPANY_CAR_RATES
_PRIVATE_MOTORCYCLE_RATES = _WEST_MY_PRIVATE_MOTORCYCLE_RATES
_COMPANY_MOTORCYCLE_RATES = _WEST_MY_COMPANY_MOTORCYCLE_RATES


# ── 2. East Malaysia (Sabah & Sarawak) Rate Tables ───────────────────────────

_EAST_MY_PRIVATE_CAR_RATES = (
    (1000, Decimal("20.00"), ZERO, 0),
    (1200, Decimal("44.00"), ZERO, 0),
    (1400, Decimal("56.00"), ZERO, 0),
    (1600, Decimal("72.00"), ZERO, 0),
    (1800, Decimal("160.00"), Decimal("0.32"), 1600),
    (2000, Decimal("224.00"), Decimal("0.25"), 1800),
    (2500, Decimal("304.00"), Decimal("0.50"), 2000),
    (3000, Decimal("554.00"), Decimal("1.00"), 2500),
    (INF, Decimal("1054.00"), Decimal("1.35"), 3000),
)

_EAST_MY_COMPANY_CAR_RATES = (
    (1000, Decimal("20.00"), ZERO, 0),
    (1200, Decimal("88.00"), ZERO, 0),
    (1400, Decimal("112.00"), ZERO, 0),
    (1600, Decimal("144.00"), ZERO, 0),
    (1800, Decimal("320.00"), Decimal("0.64"), 1600),
    (2000, Decimal("448.00"), Decimal("0.80"), 1800),
    (2500, Decimal("608.00"), Decimal("1.60"), 2000),
    (3000, Decimal("1408.00"), Decimal("3.00"), 2500),
    (INF, Decimal("2908.00"), Decimal("4.00"), 3000),
)

_EAST_MY_NON_SALOON_RATES = (
    (1000, Decimal("20.00"), ZERO, 0),
    (1200, Decimal("68.00"), ZERO, 1000),
    (1400, Decimal("80.00"), ZERO, 1200),
    (1600, Decimal("96.00"), ZERO, 1400),
    (1800, Decimal("240.00"), Decimal("0.24"), 1600),
    (2000, Decimal("288.00"), Decimal("0.32"), 1800),
    (2500, Decimal("352.00"), Decimal("0.64"), 2000),
    (3000, Decimal("672.00"), Decimal("1.28"), 2500),
    (INF, Decimal("1312.00"), Decimal("1.28"), 3000),
)

_EAST_MY_MOTORCYCLE_RATES = (
    (150, Decimal("2.00")),
    (200, Decimal("9.00")),
    (250, Decimal("12.00")),
    (500, Decimal("30.00")),
    (800, Decimal("90.00")),
    (INF, Decimal("140.00")),
)


# ── 3. FT Labuan (Duty Free 50% Concession) Rate Tables ──────────────────────

_LABUAN_PRIVATE_CAR_RATES = (
    (1000, Decimal("10.00"), ZERO, 0),
    (1200, Decimal("27.50"), ZERO, 0),
    (1400, Decimal("35.00"), ZERO, 0),
    (1600, Decimal("45.00"), ZERO, 0),
    (1800, Decimal("100.00"), Decimal("0.20"), 1600),
    (2000, Decimal("140.00"), Decimal("0.25"), 1800),
    (2500, Decimal("190.00"), Decimal("0.50"), 2000),
    (3000, Decimal("440.00"), Decimal("1.25"), 2500),
    (INF, Decimal("1065.00"), Decimal("2.25"), 3000),
)

_LABUAN_COMPANY_CAR_RATES = (
    (1000, Decimal("10.00"), ZERO, 0),
    (1200, Decimal("55.00"), ZERO, 0),
    (1400, Decimal("70.00"), ZERO, 0),
    (1600, Decimal("90.00"), ZERO, 0),
    (1800, Decimal("200.00"), Decimal("0.40"), 1600),
    (2000, Decimal("280.00"), Decimal("0.50"), 1800),
    (2500, Decimal("380.00"), Decimal("1.50"), 2000),
    (3000, Decimal("1130.00"), Decimal("3.75"), 2500),
    (INF, Decimal("3005.00"), Decimal("6.75"), 3000),
)

_LABUAN_NON_SALOON_RATES = (
    (1000, Decimal("10.00"), ZERO, 0),
    (1200, Decimal("42.50"), ZERO, 1000),
    (1400, Decimal("50.00"), ZERO, 1200),
    (1600, Decimal("60.00"), ZERO, 1400),
    (1800, Decimal("150.00"), Decimal("0.15"), 1600),
    (2000, Decimal("180.00"), Decimal("0.20"), 1800),
    (2500, Decimal("220.00"), Decimal("0.40"), 2000),
    (3000, Decimal("420.00"), Decimal("0.80"), 2500),
    (INF, Decimal("820.00"), Decimal("0.80"), 3000),
)

_LABUAN_MOTORCYCLE_RATES = (
    (150, Decimal("2.00")),
    (200, Decimal("15.00")),
    (250, Decimal("25.00")),
    (500, Decimal("50.00")),
    (800, Decimal("125.00")),
    (INF, Decimal("175.00")),
)


# ── 4. Commercial / Lorry Rates ──────────────────────────────────────────────

_COMMERCIAL_RATES = (
    (1600, Decimal("120.00")),
    (2500, Decimal("240.00")),
    (5000, Decimal("480.00")),
    (INF, Decimal("720.00")),
)


# ── 5. Electric Vehicle (ZEV) 2026 Rate Tables (Private & Company identical) ─
# Official Malaysian JPJ 2026 Rate Structure (Anthony Loke / MOT)

_EV_MOTORCYCLE_RATES = (
    (7500, Decimal("2.00")),
    (10000, Decimal("9.00")),
    (12500, Decimal("12.00")),
    (25000, Decimal("30.00")),
    (40000, Decimal("40.00")),
    (INF, Decimal("42.00")),
)


def _ceil_blocks(kw_dec: Decimal, floor_kw: Decimal) -> int:
    diff = (kw_dec - floor_kw) / Decimal("10")
    return int(diff.to_integral_value(rounding=ROUND_CEILING))


def calculate_ev_car_road_tax(kw: Decimal | float | int, jurisdiction: str = "West Malaysia") -> Decimal:
    """
    Official Malaysian JPJ 2026 EV passenger car road tax structure (announced by Anthony Loke, MOT).
    Applies equally to all electric passenger motorcars (Saloon, Non-Saloon, SUV, MPV).
    """
    kw_dec = to_decimal(kw, ZERO)
    if kw_dec <= ZERO:
        return ZERO
    if kw_dec <= Decimal("50"):
        rate = Decimal("20.00")
    elif kw_dec <= Decimal("100"):
        blocks = _ceil_blocks(kw_dec, Decimal("50"))
        rate = Decimal("20.00") + Decimal(blocks) * Decimal("10.00")
    elif kw_dec <= Decimal("210"):
        blocks = _ceil_blocks(kw_dec, Decimal("100"))
        rate = Decimal("80.00") + Decimal(blocks - 1) * Decimal("20.00")
    elif kw_dec <= Decimal("310"):
        blocks = _ceil_blocks(kw_dec, Decimal("210"))
        rate = Decimal("305.00") + Decimal(blocks - 1) * Decimal("30.00")
    elif kw_dec <= Decimal("410"):
        blocks = _ceil_blocks(kw_dec, Decimal("310"))
        rate = Decimal("615.00") + Decimal(blocks - 1) * Decimal("50.00")
    elif kw_dec <= Decimal("510"):
        blocks = _ceil_blocks(kw_dec, Decimal("410"))
        rate = Decimal("1140.00") + Decimal(blocks - 1) * Decimal("100.00")
    elif kw_dec <= Decimal("610"):
        blocks = _ceil_blocks(kw_dec, Decimal("510"))
        rate = Decimal("2165.00") + Decimal(blocks - 1) * Decimal("150.00")
    elif kw_dec <= Decimal("710"):
        blocks = _ceil_blocks(kw_dec, Decimal("610"))
        rate = Decimal("3695.00") + Decimal(blocks - 1) * Decimal("200.00")
    elif kw_dec <= Decimal("810"):
        blocks = _ceil_blocks(kw_dec, Decimal("710"))
        rate = Decimal("5745.00") + Decimal(blocks - 1) * Decimal("250.00")
    elif kw_dec <= Decimal("910"):
        blocks = _ceil_blocks(kw_dec, Decimal("810"))
        rate = Decimal("8295.00") + Decimal(blocks - 1) * Decimal("300.00")
    elif kw_dec <= Decimal("1010"):
        blocks = _ceil_blocks(kw_dec, Decimal("910"))
        rate = Decimal("11345.00") + Decimal(blocks - 1) * Decimal("350.00")
    else:
        blocks = _ceil_blocks(kw_dec, Decimal("1010"))
        rate = Decimal("14895.00") + Decimal(blocks - 1) * Decimal("400.00")

    if jurisdiction == "Labuan" and kw_dec > Decimal("100"):
        rate = rate * Decimal("0.5")
    elif jurisdiction in ("Sabah", "Sarawak"):
        rate = rate * Decimal("0.5")
    return rate.quantize(CENT, rounding=ROUND_HALF_UP)


def calculate_ev_motorcycle_road_tax(kw: Decimal | float | int, jurisdiction: str = "West Malaysia") -> Decimal:
    """Official Malaysian JPJ 2026 EV motorcycle road tax structure."""
    kw_dec = to_decimal(kw, ZERO)
    if kw_dec <= ZERO:
        return ZERO
    if kw_dec <= Decimal("7.5"):
        rate = Decimal("2.00")
    elif kw_dec <= Decimal("10.0"):
        rate = Decimal("9.00")
    elif kw_dec <= Decimal("12.5"):
        rate = Decimal("12.00")
    elif kw_dec <= Decimal("25.0"):
        rate = Decimal("30.00")
    elif kw_dec <= Decimal("40.0"):
        rate = Decimal("40.00")
    else:
        rate = Decimal("42.00")

    if jurisdiction in ("Sabah", "Sarawak", "Labuan"):
        rate = max(Decimal("2.00"), (rate * Decimal("0.5")).quantize(CENT, rounding=ROUND_HALF_UP))
    return rate.quantize(CENT, rounding=ROUND_HALF_UP)


def normalize_power_to_watts(power_val: Decimal | float | int | str | None) -> Decimal:
    """
    Normalize vehicle power into Watts (W).
    - If string has explicit 'kw' -> multiply by 1000.
    - If string has explicit 'w' (not 'kw') -> keep unchanged.
    - If numeric:
      - < 1000 -> considered kW (e.g. 50, 85, 150, 200) -> multiply by 1000.
      - >= 1000 -> considered Watts (e.g. 7500, 50000, 150000) -> keep unchanged.
    """
    if power_val is None:
        return ZERO
    val_str = str(power_val).strip().lower()
    num_match = re.search(r"[\d.]+", val_str)
    if not num_match:
        return ZERO
    num = to_decimal(num_match.group(0), ZERO)
    if num <= ZERO:
        return ZERO

    if "kw" in val_str:
        return num * Decimal("1000")
    if "w" in val_str:
        return num
    if num < Decimal("1000"):
        return num * Decimal("1000")
    return num


def _normalize_jurisdiction(j: str | None) -> str:
    if not j:
        return "West Malaysia"
    cleaned = j.strip().lower()
    if "sabah" in cleaned:
        return "Sabah"
    if "sarawak" in cleaned:
        return "Sarawak"
    if "labuan" in cleaned:
        return "Labuan"
    return "West Malaysia"


def calculate_road_tax(
    cc: Decimal | int | float | str | None,
    vehicle_type: str = "Car",
    owner_type: str = "Individual",
    jurisdiction: str = "West Malaysia",
    db: Session | None = None,
) -> Decimal:
    """Calculate Malaysian road tax dynamically using active DB rules or standard JPJ schedules."""
    if cc is None:
        return ZERO

    numeric_cc = ZERO
    if isinstance(cc, (Decimal, int, float)) and not isinstance(cc, bool):
        numeric_cc = to_decimal(cc, ZERO)
    else:
        m_num = re.search(r"[\d.]+", str(cc).strip())
        if m_num:
            numeric_cc = to_decimal(m_num.group(0), ZERO)
        else:
            return ZERO

    if numeric_cc <= ZERO:
        return ZERO
    engine_cc = int(numeric_cc.to_integral_value(rounding=ROUND_HALF_UP))
    raw_vtype = (vehicle_type or "Car").strip()
    low_vtype = raw_vtype.lower()
    norm_owner = (owner_type or "Individual").strip().capitalize()
    is_company = norm_owner in {"Company", "Corporate", "Business"} or "company" in low_vtype

    if "evsaloon" in low_vtype:
        norm_vtype = "EVSaloonCar"
    elif "evnonsaloon" in low_vtype or ("ev" in low_vtype and ("suv" in low_vtype or "non" in low_vtype or "mpv" in low_vtype)):
        norm_vtype = "EVNonSaloonCar"
    elif "evmotor" in low_vtype or ("ev" in low_vtype and ("bike" in low_vtype or "motor" in low_vtype)):
        norm_vtype = "EVMotorcycle"
    elif "evcommercial" in low_vtype:
        norm_vtype = "EVCommercial"
    elif "nonsaloon" in low_vtype or "non-saloon" in low_vtype or "suv" in low_vtype or "mpv" in low_vtype:
        norm_vtype = "NonSaloonCar"
    elif "motor" in low_vtype or "bike" in low_vtype:
        norm_vtype = "Motorcycle"
    elif "lorry" in low_vtype or "truck" in low_vtype or "commercial" in low_vtype:
        norm_vtype = "Lorry"
    else:
        norm_vtype = "Car"

    norm_jur = _normalize_jurisdiction(jurisdiction)

    # Auto-detect Commercial Vehicle if capacity denotes KG or TON/Tonne
    cc_lower = cc.lower() if isinstance(cc, str) else ""
    has_ton_token = bool(re.search(r"\b(?:ton(?:s|nes?)?|mt)\b", cc_lower))
    has_kg_token = bool(re.search(r"\b(?:kg|kilograms?|kgm)\b", cc_lower)) or "kg" in cc_lower
    has_weight_token = has_ton_token or has_kg_token
    if has_weight_token and norm_vtype not in {"Lorry", "Truck", "Commercial", "EVCommercial"}:
        norm_vtype = "Lorry"
    if has_ton_token and numeric_cc < Decimal("200"):
        engine_cc = int((numeric_cc * Decimal("1000")).to_integral_value(rounding=ROUND_HALF_UP))
    elif norm_vtype == "Lorry" and numeric_cc < Decimal("200"):
        # Commercial tonnage bare value (e.g. 11 for 11 TON) maps consistently to KG brackets
        engine_cc = int((numeric_cc * Decimal("1000")).to_integral_value(rounding=ROUND_HALF_UP))

    is_commercial_vtype = norm_vtype in {"Lorry", "Truck", "Commercial", "EVCommercial", "Others"}
    has_explicit_cc_token = bool(re.search(r"\b(?:cc|c\.c\.?)\b", cc_lower))
    has_explicit_ev_token = bool(re.search(r"(?<![a-z])(?:k?w|kilowatt|watt(?:s)?)(?![a-z])", cc_lower)) and not has_weight_token

    # Guardrail 1: Explicit CC displacement can NEVER enter the EV kW tariff branch
    if has_explicit_cc_token and not has_explicit_ev_token and norm_vtype in {"EVSaloonCar", "EVNonSaloonCar", "EVMotorcycle"}:
        logger.warning(
            "Road-tax sanity guard: refusing EV kW calculation for explicit CC input %r (vehicle_type=%s)",
            cc,
            vehicle_type,
        )
        if norm_vtype == "EVMotorcycle":
            norm_vtype = "Motorcycle"
        elif norm_vtype == "EVNonSaloonCar":
            norm_vtype = "NonSaloonCar"
        else:
            norm_vtype = "Car"

    # Guardrail 2: Commercial heavy weights (KG/TON) must NEVER fall through into passenger car CC slabs
    if has_weight_token and norm_vtype == "Lorry":
        if db is not None:
            matched_rule = find_matching_rule(
                db=db,
                cc=engine_cc,
                vehicle_type="Lorry",
                owner_type="Company" if is_company else "Individual",
                jurisdiction=norm_jur,
            )
            if matched_rule is not None:
                return q2(compute_rate(matched_rule, engine_cc))
        logger.warning(
            "Road-tax sanity guard: skipping passenger CC slab for weight-based commercial vehicle %r",
            cc,
        )
        return ZERO

    # Auto-detect Electric Vehicle if capacity denotes kW/W/Watts; NEVER coerce Commercial Lorries or CC engines to EV!
    is_ev_capacity = False
    if isinstance(cc, str) and has_explicit_ev_token:
        is_ev_capacity = True
    elif not is_commercial_vtype and not has_explicit_cc_token and isinstance(cc, (Decimal, int, float)) and not isinstance(cc, bool) and ZERO < to_decimal(cc, ZERO) <= Decimal("35"):
        is_ev_capacity = True

    if is_ev_capacity and not is_commercial_vtype and norm_vtype not in {"EVSaloonCar", "EVNonSaloonCar", "EVMotorcycle"}:
        if norm_vtype in {"Motorcycle", "Bike"}:
            norm_vtype = "EVMotorcycle"
        elif norm_vtype == "NonSaloonCar":
            norm_vtype = "EVNonSaloonCar"
        else:
            norm_vtype = "EVSaloonCar"

    # 1. Electric Vehicles (ZEV - 2026 JPJ Guideline)
    # Evaluated directly before DB bracket lookup so kW vs W inputs are normalized identically
    # and cannot collide with stale or mismatched-unit rows in road_tax_rules.
    if norm_vtype in {"EVSaloonCar", "EVNonSaloonCar", "EVMotorcycle"}:
        from app.domain.motor.vehicle_powertrain import MAX_PASSENGER_EV_KW

        watts = normalize_power_to_watts(cc)
        kw = watts / Decimal("1000")
        if norm_vtype == "EVMotorcycle":
            if kw > Decimal("200"):
                logger.warning("Road-tax sanity guard: implausible EV motorcycle power %s kW from %r", kw, cc)
                return ZERO
            return calculate_ev_motorcycle_road_tax(kw, norm_jur)
        if kw > MAX_PASSENGER_EV_KW:
            logger.warning(
                "Road-tax sanity guard: refusing implausible passenger EV power %s kW (> %s kW) from %r",
                kw,
                MAX_PASSENGER_EV_KW,
                cc,
            )
            return ZERO
        return calculate_ev_car_road_tax(kw, norm_jur)

    # 2. Try resolving through active DB rules if Session provided
    if db is not None:
        matched_rule = find_matching_rule(
            db=db,
            cc=engine_cc,
            vehicle_type=norm_vtype,
            owner_type="Company" if is_company else "Individual",
            jurisdiction=norm_jur,
        )
        if matched_rule is not None:
            return q2(compute_rate(matched_rule, engine_cc))

    # 2. Non-Saloon Car (SUV / MPV / 4x4 / Pickup - Identical for Individual & Company)
    if norm_vtype == "NonSaloonCar":
        if norm_jur in {"Sabah", "Sarawak"}:
            rates = _EAST_MY_NON_SALOON_RATES
        elif norm_jur == "Labuan":
            rates = _LABUAN_NON_SALOON_RATES
        else:
            rates = _WEST_MY_NON_SALOON_RATES

        for max_cc, base, per_cc, threshold in rates:
            if Decimal(engine_cc) <= Decimal(max_cc):
                if per_cc == ZERO:
                    return q2(base)
                return q2(base + (Decimal(engine_cc - threshold) * per_cc))

    # 3. Motorcycle
    if norm_vtype in {"Motorcycle", "Bike", "Motor"}:
        if norm_jur in {"Sabah", "Sarawak"}:
            rates = _EAST_MY_MOTORCYCLE_RATES
        elif norm_jur == "Labuan":
            rates = _LABUAN_MOTORCYCLE_RATES
        else:
            rates = _WEST_MY_COMPANY_MOTORCYCLE_RATES if is_company else _WEST_MY_PRIVATE_MOTORCYCLE_RATES

        for max_cc, rate in rates:
            if Decimal(engine_cc) <= Decimal(max_cc):
                return q2(rate)

    # 4. Lorry / Commercial vehicle
    if norm_vtype in {"Lorry", "Truck", "Commercial", "Others"}:
        for max_cc, rate in _COMMERCIAL_RATES:
            if Decimal(engine_cc) <= Decimal(max_cc):
                return q2(rate)

    # 5. Car (Private vs Company across Jurisdictions)
    if norm_jur in {"Sabah", "Sarawak"}:
        car_rates = _EAST_MY_COMPANY_CAR_RATES if is_company else _EAST_MY_PRIVATE_CAR_RATES
    elif norm_jur == "Labuan":
        car_rates = _LABUAN_COMPANY_CAR_RATES if is_company else _LABUAN_PRIVATE_CAR_RATES
    else:
        car_rates = _WEST_MY_COMPANY_CAR_RATES if is_company else _WEST_MY_PRIVATE_CAR_RATES

    for max_cc, base, per_cc, threshold in car_rates:
        if Decimal(engine_cc) <= Decimal(max_cc):
            if per_cc == ZERO:
                return q2(base)
            return q2(base + (Decimal(engine_cc - threshold) * per_cc))

    return ZERO


def calculate_breakdown(
    cc: Decimal | int | float | None,
    vehicle_type: str = "Car",
    owner_type: str = "Individual",
    jurisdiction: str = "West Malaysia",
    db: Session | None = None,
) -> dict[str, Any]:
    """Calculate road tax with detailed progressive breakdown for live UI testers."""
    cc_dec = to_decimal(cc, ZERO)
    if cc is None or cc_dec <= ZERO:
        return {
            "engine_cc": 0,
            "vehicle_type": vehicle_type,
            "owner_type": owner_type,
            "jurisdiction": jurisdiction,
            "base_rate": ZERO,
            "progressive_rate": ZERO,
            "excess_cc": 0,
            "progressive_amount": ZERO,
            "total_road_tax": ZERO,
            "formula_text": "Invalid engine CC",
            "matched_tier": "N/A",
        }

    engine_cc = int(cc_dec.to_integral_value(rounding=ROUND_HALF_UP))
    raw_vtype = (vehicle_type or "Car").strip()
    low_vtype = raw_vtype.lower()
    norm_owner = (owner_type or "Individual").strip().capitalize()
    is_company = norm_owner in {"Company", "Corporate", "Business"} or "company" in low_vtype

    if "evsaloon" in low_vtype:
        norm_vtype = "EVSaloonCar"
    elif "evnonsaloon" in low_vtype or ("ev" in low_vtype and ("suv" in low_vtype or "non" in low_vtype or "mpv" in low_vtype)):
        norm_vtype = "EVNonSaloonCar"
    elif "evmotor" in low_vtype or ("ev" in low_vtype and ("bike" in low_vtype or "motor" in low_vtype)):
        norm_vtype = "EVMotorcycle"
    elif "nonsaloon" in low_vtype or "non-saloon" in low_vtype or "suv" in low_vtype or "mpv" in low_vtype:
        norm_vtype = "NonSaloonCar"
    elif "motor" in low_vtype or "bike" in low_vtype:
        norm_vtype = "Motorcycle"
    elif "lorry" in low_vtype or "truck" in low_vtype or "commercial" in low_vtype:
        norm_vtype = "Lorry"
    else:
        norm_vtype = "Car"

    norm_jur = _normalize_jurisdiction(jurisdiction)

    # Electric Vehicles (ZEV - 2026 JPJ Guideline)
    if norm_vtype in {"EVSaloonCar", "EVNonSaloonCar", "EVMotorcycle"}:
        watts = normalize_power_to_watts(cc)
        kw = watts / Decimal("1000")
        if norm_vtype == "EVMotorcycle":
            rates = _EV_MOTORCYCLE_RATES
            for max_w, rate in rates:
                if watts <= Decimal(max_w):
                    tier_label = (
                        f"≤ {max_w} W ({(Decimal(max_w) / Decimal('1000')).normalize():f} kW)"
                        if max_w != INF
                        else "> 40,000 W (40 kW)"
                    )
                    return {
                        "engine_cc": int(watts),
                        "vehicle_type": "EVMotorcycle",
                        "owner_type": "Company" if is_company else "Individual",
                        "jurisdiction": norm_jur,
                        "base_rate": q2(rate),
                        "progressive_rate": ZERO,
                        "excess_cc": 0,
                        "progressive_amount": ZERO,
                        "total_road_tax": q2(rate),
                        "formula_text": f"Fixed JPJ 2026 EV rate for {tier_label}",
                        "matched_tier": tier_label,
                    }
            return {
                "engine_cc": int(watts),
                "vehicle_type": "EVMotorcycle",
                "owner_type": "Company" if is_company else "Individual",
                "jurisdiction": norm_jur,
                "base_rate": Decimal("42.00"),
                "progressive_rate": ZERO,
                "excess_cc": 0,
                "progressive_amount": ZERO,
                "total_road_tax": Decimal("42.00"),
                "formula_text": "Fixed JPJ 2026 EV rate for > 40,000 W",
                "matched_tier": "> 40,000 W",
            }
        else:
            total = calculate_ev_car_road_tax(kw, norm_jur)
            if kw <= Decimal("50"):
                tier_label = "≤ 50 kW"
                formula_text = "Official JPJ 2026 rate: RM 20.00 flat"
            elif kw <= Decimal("100"):
                blocks = _ceil_blocks(kw, Decimal("50"))
                tier_label = "50.1 – 100 kW"
                formula_text = f"RM 20.00 + ({blocks} blocks × RM 10.00) = RM {total:.2f}"
            elif kw <= Decimal("210"):
                blocks = _ceil_blocks(kw, Decimal("100"))
                tier_label = "100.1 – 210 kW"
                formula_text = f"RM 80.00 + ({blocks - 1} blocks × RM 20.00) = RM {total:.2f}"
            elif kw <= Decimal("310"):
                blocks = _ceil_blocks(kw, Decimal("210"))
                tier_label = "210.1 – 310 kW"
                formula_text = f"RM 305.00 + ({blocks - 1} blocks × RM 30.00) = RM {total:.2f}"
            elif kw <= Decimal("410"):
                blocks = _ceil_blocks(kw, Decimal("310"))
                tier_label = "310.1 – 410 kW"
                formula_text = f"RM 615.00 + ({blocks - 1} blocks × RM 50.00) = RM {total:.2f}"
            elif kw <= Decimal("510"):
                blocks = _ceil_blocks(kw, Decimal("410"))
                tier_label = "410.1 – 510 kW"
                formula_text = f"RM 1,140.00 + ({blocks - 1} blocks × RM 100.00) = RM {total:.2f}"
            elif kw <= Decimal("610"):
                blocks = _ceil_blocks(kw, Decimal("510"))
                tier_label = "510.1 – 610 kW"
                formula_text = f"RM 2,165.00 + ({blocks - 1} blocks × RM 150.00) = RM {total:.2f}"
            else:
                blocks = _ceil_blocks(kw, Decimal("610"))
                tier_label = "> 610 kW"
                formula_text = f"RM 3,695.00 + ({blocks - 1} blocks × RM 200.00) = RM {total:.2f}"

            return {
                "engine_cc": int(watts),
                "vehicle_type": norm_vtype,
                "owner_type": "Company" if is_company else "Individual",
                "jurisdiction": norm_jur,
                "base_rate": total,
                "progressive_rate": ZERO,
                "excess_cc": int(kw),
                "progressive_amount": ZERO,
                "total_road_tax": total,
                "formula_text": formula_text,
                "matched_tier": tier_label,
            }

    # Non-Saloon Car
    if norm_vtype == "NonSaloonCar":
        if norm_jur in {"Sabah", "Sarawak"}:
            rates = _EAST_MY_NON_SALOON_RATES
        elif norm_jur == "Labuan":
            rates = _LABUAN_NON_SALOON_RATES
        else:
            rates = _WEST_MY_NON_SALOON_RATES

        for max_cc, base, per_cc, threshold in rates:
            if Decimal(engine_cc) <= Decimal(max_cc):
                excess_cc = max(0, engine_cc - threshold) if per_cc > ZERO else 0
                prog_amount = q2(Decimal(excess_cc) * per_cc)
                total = q2(base + prog_amount)
                tier_label = f"{threshold + 1} – {max_cc} cc" if max_cc != INF else f"Over {threshold} cc"

                if per_cc == ZERO:
                    formula_text = f"Flat base rate for {tier_label}"
                else:
                    formula_text = f"RM {base:.2f} + ({excess_cc} cc × RM {per_cc:.2f})"

                return {
                    "engine_cc": engine_cc,
                    "vehicle_type": "NonSaloonCar",
                    "owner_type": "Company" if is_company else "Individual",
                    "jurisdiction": norm_jur,
                    "base_rate": q2(base),
                    "progressive_rate": q2(per_cc),
                    "excess_cc": excess_cc,
                    "progressive_amount": prog_amount,
                    "total_road_tax": total,
                    "formula_text": formula_text,
                    "matched_tier": tier_label,
                }

    # Motorcycle
    if norm_vtype in {"Motorcycle", "Bike", "Motor"}:
        if norm_jur in {"Sabah", "Sarawak"}:
            rates = _EAST_MY_MOTORCYCLE_RATES
        elif norm_jur == "Labuan":
            rates = _LABUAN_MOTORCYCLE_RATES
        else:
            rates = _WEST_MY_COMPANY_MOTORCYCLE_RATES if is_company else _WEST_MY_PRIVATE_MOTORCYCLE_RATES

        for max_cc, rate in rates:
            if Decimal(engine_cc) <= Decimal(max_cc):
                tier_label = f"Up to {max_cc} cc" if max_cc != INF else "Over 800 cc"
                return {
                    "engine_cc": engine_cc,
                    "vehicle_type": "Motorcycle",
                    "owner_type": "Company" if is_company else "Individual",
                    "jurisdiction": norm_jur,
                    "base_rate": q2(rate),
                    "progressive_rate": ZERO,
                    "excess_cc": 0,
                    "progressive_amount": ZERO,
                    "total_road_tax": q2(rate),
                    "formula_text": f"Flat rate for {tier_label}",
                    "matched_tier": tier_label,
                }

    # Lorry / Commercial
    if norm_vtype in {"Lorry", "Truck", "Commercial", "Others"}:
        for max_cc, rate in _COMMERCIAL_RATES:
            if Decimal(engine_cc) <= Decimal(max_cc):
                tier_label = f"Up to {max_cc} cc" if max_cc != INF else "Over 5,000 cc"
                return {
                    "engine_cc": engine_cc,
                    "vehicle_type": "Lorry",
                    "owner_type": "Company" if is_company else "Individual",
                    "jurisdiction": norm_jur,
                    "base_rate": q2(rate),
                    "progressive_rate": ZERO,
                    "excess_cc": 0,
                    "progressive_amount": ZERO,
                    "total_road_tax": q2(rate),
                    "formula_text": f"Commercial tariff for {tier_label}",
                    "matched_tier": tier_label,
                }

    # Car
    if norm_jur in {"Sabah", "Sarawak"}:
        car_rates = _EAST_MY_COMPANY_CAR_RATES if is_company else _EAST_MY_PRIVATE_CAR_RATES
    elif norm_jur == "Labuan":
        car_rates = _LABUAN_COMPANY_CAR_RATES if is_company else _LABUAN_PRIVATE_CAR_RATES
    else:
        car_rates = _WEST_MY_COMPANY_CAR_RATES if is_company else _WEST_MY_PRIVATE_CAR_RATES

    for max_cc, base, per_cc, threshold in car_rates:
        if Decimal(engine_cc) <= Decimal(max_cc):
            excess_cc = max(0, engine_cc - threshold) if per_cc > ZERO else 0
            prog_amount = q2(Decimal(excess_cc) * per_cc)
            total = q2(base + prog_amount)
            tier_label = f"{threshold + 1} – {max_cc} cc" if max_cc != INF else f"Over {threshold} cc"

            if per_cc == ZERO:
                formula_text = f"Flat base rate for {tier_label}"
            else:
                formula_text = f"RM {base:.2f} + ({excess_cc} cc × RM {per_cc:.2f})"

            return {
                "engine_cc": engine_cc,
                "vehicle_type": "Car",
                "owner_type": "Company" if is_company else "Individual",
                "jurisdiction": norm_jur,
                "base_rate": q2(base),
                "progressive_rate": q2(per_cc),
                "excess_cc": excess_cc,
                "progressive_amount": prog_amount,
                "total_road_tax": total,
                "formula_text": formula_text,
                "matched_tier": tier_label,
            }

    return {
        "engine_cc": engine_cc,
        "vehicle_type": norm_vtype,
        "owner_type": norm_owner,
        "jurisdiction": norm_jur,
        "base_rate": ZERO,
        "progressive_rate": ZERO,
        "excess_cc": 0,
        "progressive_amount": ZERO,
        "total_road_tax": ZERO,
        "formula_text": "No matching rate tier found",
        "matched_tier": "N/A",
    }


def find_matching_rule(
    db: Session,
    cc: int,
    vehicle_type: str = "Car",
    owner_type: str = "Individual",
    jurisdiction: str = "West Malaysia",
) -> RoadTaxRule | None:
    today = date.today()
    norm_jur = _normalize_jurisdiction(jurisdiction)
    rules = db.scalars(
        select(RoadTaxRule).where(
            and_(
                RoadTaxRule.status == "active",
                RoadTaxRule.vehicle_type == vehicle_type,
                RoadTaxRule.owner_type == owner_type,
                RoadTaxRule.jurisdiction == norm_jur,
                RoadTaxRule.min_cc <= cc,
                or_(RoadTaxRule.max_cc.is_(None), RoadTaxRule.max_cc >= cc),
                RoadTaxRule.effective_from <= today,
                or_(RoadTaxRule.effective_to.is_(None), RoadTaxRule.effective_to >= today),
            )
        )
    ).all()
    if len(rules) >= 1:
        return rules[0]
    return None


def compute_rate(rule: RoadTaxRule, cc: int) -> Decimal:
    if rule.formula:
        result = _eval_formula(rule.formula, cc)
        if result is not None:
            return result
    return q2(rule.base_rate) if rule.base_rate is not None else ZERO


def parse_engine_capacity(
    capacity: str | Decimal | int | float | None,
    vehicle_type: str | None = None,
) -> tuple[Decimal, str]:
    """Parse raw capacity input into (numeric_value, unit). Unit is 'cc', 'kw', or 'kg'."""
    if capacity is None:
        return ZERO, "cc"
    from app.domain.motor.vehicle_capacity import CapacityUnit, VehicleCapacityParser

    parsed = VehicleCapacityParser.parse(capacity, vehicle_type=vehicle_type, allow_bare_number=True)
    if parsed is not None:
        if parsed.unit == CapacityUnit.TON:
            return parsed.value * Decimal("1000"), "kg"
        if parsed.unit == CapacityUnit.KG:
            return parsed.value, "kg"
        if parsed.unit == CapacityUnit.W:
            return parsed.value / Decimal("1000"), "kw"
        if parsed.unit == CapacityUnit.KW:
            return parsed.value, "kw"
        return parsed.value, "cc"

    val_str = str(capacity).strip().lower()
    m = re.search(r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?", val_str)
    if not m:
        return ZERO, "cc"
    num = to_decimal(m.group(0).replace(",", ""), ZERO)
    if num <= ZERO and m.group(0).replace(",", "") not in {"0", "0.0"}:
        return ZERO, "cc"
    if re.search(r"\b(?:ton(?:s|nes?)?|mt|tan)\b", val_str):
        return (num * Decimal("1000") if num < Decimal("200") else num), "kg"
    if re.search(r"\b(?:kg|kilograms?|kgm)\b", val_str) or "kg" in val_str:
        return num, "kg"
    if re.search(r"(?<![a-z])(?:k?w|kilowatt|watt(?:s)?)(?![a-z])", val_str):
        if "kw" in val_str or "kilowatt" in val_str:
            return num, "kw"
        return (num / Decimal("1000") if num >= Decimal("1000") else num), "kw"
    if "cc" in val_str:
        return num, "cc"
    vt_low = (vehicle_type or "").strip().lower()
    if vt_low in {"lorry", "truck", "commercial", "evcommercial"}:
        return (num * Decimal("1000") if num < Decimal("200") else num), "kg"
    if ZERO < num <= Decimal("35"):
        return num, "kw"
    return num, "cc"


def calculate_road_tax_unified(
    capacity: str | Decimal | int | float | None,
    unit: str | None = None,
    vehicle_type: str = "Car",
    owner_type: str = "Individual",
    jurisdiction: str = "West Malaysia",
    db: Session | None = None,
) -> dict[str, Any]:
    """Calculate road tax and return structured result with unit and formatted display."""
    raw_num, detected_unit = parse_engine_capacity(capacity, vehicle_type=vehicle_type)
    final_unit = (unit or detected_unit or "cc").lower().strip()
    if final_unit == "ton":
        raw_num = raw_num * Decimal("1000") if raw_num < Decimal("200") else raw_num
        final_unit = "kg"
    elif final_unit == "w":
        raw_num = raw_num / Decimal("1000") if raw_num >= Decimal("1000") else raw_num
        final_unit = "kw"

    if vehicle_type and vehicle_type.lower() in {"lorry", "truck", "commercial", "evcommercial"} and final_unit == "kw":
        final_unit = "kg"

    if final_unit == "kw":
        cc_token = f"{raw_num} kW"
        vtype = vehicle_type if vehicle_type.startswith("EV") else "EVSaloonCar"
    elif final_unit == "kg":
        cc_token = f"{raw_num} KG"
        vtype = "Lorry"
    else:
        cc_token = f"{raw_num} CC"
        vtype = vehicle_type if not vehicle_type.startswith("EV") and vehicle_type != "Lorry" else "Car"

    tax = calculate_road_tax(
        cc=cc_token,
        vehicle_type=vtype,
        owner_type=owner_type,
        jurisdiction=jurisdiction,
        db=db,
    )
    kw_display = (
        f"{raw_num:.1f}"
        if raw_num == raw_num.to_integral_value()
        else f"{raw_num.normalize():f}"
    )
    return {
        "road_tax": tax,
        "capacity": raw_num,
        "unit": final_unit,
        "vehicle_type": vtype,
        "formatted_capacity": (
            f"{raw_num:,.0f} KG" if final_unit == "kg"
            else (f"{kw_display} kW" if final_unit == "kw" else f"{raw_num:,.0f} CC")
        ),
    }


