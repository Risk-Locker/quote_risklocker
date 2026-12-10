"""5-Sen Ceiling & Whole-Ringgit Rounding Engine.

Authoritative domain engine for 5-sen ceiling rounding (rounding strictly UP
to the next multiple of RM 0.05) and whole-Ringgit ceiling rounding.

5-Sen Ceiling Rules:
- .00 -> .00
- .01, .02, .03, .04 -> .05
- .05 -> .05
- .06, .07, .08, .09 -> .10
- e.g. 0.14 -> 0.15, 0.17 -> 0.20, 45.97 -> 46.00

All calculations are strictly performed using Python `decimal.Decimal`
with integer arithmetic on quantized cents to eliminate IEEE 754 float drift.
"""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP, ROUND_CEILING
from typing import Literal, Union

# Cent quantization template (2 decimal places)
_CENT_QUANTUM = Decimal("0.01")

# BNM 5-cent delta mapping for digit (0-9)
_BNM_DELTA_MAP: dict[int, int] = {
    0: 0,
    1: -1,
    2: -2,
    3: 2,
    4: 1,
    5: 0,
    6: -1,
    7: -2,
    8: 2,
    9: 1,
}

NumericType = Union[Decimal, str, int, float]


def _to_decimal(val: NumericType | None) -> Decimal:
    """Safely convert any numeric input to a 2-decimal quantized Decimal."""
    if val is None:
        return Decimal("0.00")
    if isinstance(val, Decimal):
        return val.quantize(_CENT_QUANTUM, rounding=ROUND_HALF_UP)
    # Convert via str to avoid binary float artifacts
    return Decimal(str(val)).quantize(_CENT_QUANTUM, rounding=ROUND_HALF_UP)


def apply_5sen_ceiling_rounding(amount: NumericType | None) -> Decimal:
    """Round monetary amount strictly UP (ceiling) to the nearest 5 sen (RM 0.05).

    Examples:
        0.00 -> 0.00
        0.14 -> 0.15
        0.15 -> 0.15
        0.17 -> 0.20
        45.97 -> 46.00
    """
    dec = _to_decimal(amount)
    total_cents = int((dec * 100).to_integral_value(rounding=ROUND_HALF_UP))
    if total_cents == 0:
        return Decimal("0.00")
    if total_cents < 0:
        abs_cents = abs(total_cents)
        rem = abs_cents % 5
        rounded_abs = abs_cents if rem == 0 else abs_cents + (5 - rem)
        return (Decimal(-rounded_abs) / Decimal(100)).quantize(_CENT_QUANTUM)
    rem = total_cents % 5
    rounded_cents = total_cents if rem == 0 else total_cents + (5 - rem)
    return (Decimal(rounded_cents) / Decimal(100)).quantize(_CENT_QUANTUM)


def apply_bnm_cash_rounding(amount: NumericType | None) -> Decimal:
    """Round monetary amount strictly UP to the next 5 sen (RM 0.05).

    Args:
        amount: Monetary amount in MYR (Decimal, str, int, float, or None).

    Returns:
        Decimal quantized to 2 decimal places ending in .x0 or .x5.
    """
    return apply_5sen_ceiling_rounding(amount)


def apply_whole_ringgit_rounding(amount: NumericType | None) -> Decimal:
    """Round up to the nearest whole Ringgit (ceiling integer).

    Examples:
        1300.01 -> 1301.00
        1300.29 -> 1301.00
        1300.98 -> 1301.00
        1300.00 -> 1300.00
    """
    dec = _to_decimal(amount)
    if dec == Decimal("0.00"):
        return Decimal("0.00")
    return dec.to_integral_value(rounding=ROUND_CEILING).quantize(_CENT_QUANTUM)


def calculate_bnm_rounding_adjustment(amount: NumericType | None) -> Decimal:
    """Calculate the BNM rounding adjustment (delta between rounded and exact amount).

    Positive delta represents rounding up; negative delta represents rounding down.
    Equation: adjustment = rounded_amount - exact_amount
    """
    exact = _to_decimal(amount)
    rounded = apply_bnm_cash_rounding(exact)
    return (rounded - exact).quantize(_CENT_QUANTUM)


def format_currency_with_precision(
    amount: NumericType | None,
    mode: Literal["exact", "rounded_5cent", "rounded_ringgit", "whole_ringgit", "whole"] = "exact",
) -> str:
    """Format currency in MYR with Malaysian comma separation and selected precision.

    Args:
        amount: Monetary value in MYR.
        mode:
            - 'exact': 2 decimal places preserved (e.g. "4,530.15", "4,530.12").
            - 'rounded_5cent': 5¢ cash rounded (e.g. "4,530.15", "4,530.10").
            - 'whole_ringgit' / 'whole': Whole ringgit rounded up without cents (e.g. "1,301").
            - 'rounded_ringgit': Whole ringgit rounded with .00 (e.g. "4,530.00").

    Returns:
        Formatted string (e.g. "4,530.15" or "1,301").
    """
    exact = _to_decimal(amount)
    if mode == "rounded_5cent":
        target = apply_bnm_cash_rounding(exact)
        return f"{target:,.2f}"
    elif mode in ("whole_ringgit", "whole"):
        target = apply_whole_ringgit_rounding(exact)
        return f"{int(target):,}"
    elif mode == "rounded_ringgit":
        target = Decimal(int((exact).to_integral_value(rounding=ROUND_HALF_UP))).quantize(_CENT_QUANTUM)
        return f"{target:,.2f}"
    else:
        return f"{exact:,.2f}"

