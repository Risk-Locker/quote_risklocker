"""Pure Decimal arithmetic and quantization helpers for monetary and actuarial math."""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from app.domain.motor.discount_calculator import to_decimal_clean

ZERO = Decimal("0.00")
CENT = Decimal("0.01")
RATE_QUANT = Decimal("0.0001")
INF = Decimal("Infinity")


def to_decimal(value: Any, default: Decimal = ZERO) -> Decimal:
    """Safely coerce numeric/string/dict inputs to Decimal, rejecting booleans."""
    if value is None or isinstance(value, bool):
        return default
    if isinstance(value, dict):
        inner = value.get("amount") if value.get("amount") is not None else value.get("value")
        if inner is None or isinstance(inner, bool):
            return default
        return to_decimal_clean(inner, default)
    return to_decimal_clean(value, default)


def q2(value: Any, default: Decimal = ZERO) -> Decimal:
    """Quantize a monetary value to 2 decimal places using ROUND_HALF_UP."""
    return to_decimal(value, default).quantize(CENT, rounding=ROUND_HALF_UP)


def q_rate(value: Any, places: int = 4, default: Decimal = ZERO) -> Decimal:
    """Quantize a rate/factor value to `places` decimal places using ROUND_HALF_UP."""
    quantum = Decimal(10) ** (-places)
    return to_decimal(value, default).quantize(quantum, rounding=ROUND_HALF_UP)
