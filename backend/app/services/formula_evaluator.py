import ast
from decimal import Decimal
import operator
from typing import Any, Dict, Union

from app.domain.motor.money import ZERO, q2, to_decimal


class MissingFormulaVariableError(ValueError):
    """Raised when a formula references a variable that is missing or None."""


_KNOWN_FORMULA_VARS = frozenset({
    "windscreen_sum_insured",
    "windscreen_sum_covered",
    "vehicle_sum_insured",
    "sum_insured",
    "total_seats",
    "base_tp_premium",
    "accessories_sum_insured",
    "boom_sum_insured",
    "vehicle_age",
    "period_months",
    "rate",
    "days",
})

SYMBOLIC_TOKENS = {
    "statutory_unlimited": "Statutory Unlimited",
    "statutory_limit": "Statutory Limit",
    "100%_waiver": "100% Waiver",
    "100_percent_waiver": "100% Waiver",
    "unlimited": "Unlimited",
    "rebate_percentage": "Up to 30% Rebate",
    "tariff_betterment_scale": "Scale (0% - 40%)",
}


def evaluate_cart_tariff(rate: Decimal | float | int, days: Decimal | float | int) -> Decimal:
    # Example logic for CART tariff matrix
    return to_decimal(rate, ZERO) * to_decimal(days, ZERO)


def _safe_eval(node, context):
    bin_ops = {
        ast.Add: operator.add,
        ast.Sub: operator.sub,
        ast.Mult: operator.mul,
        ast.Div: operator.truediv,
        ast.FloorDiv: operator.floordiv,
    }
    un_ops = {
        ast.USub: operator.neg,
    }

    if isinstance(node, ast.Constant):  # python 3.8+
        if isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            return Decimal(str(node.value))
        return node.value
    elif isinstance(node, ast.Name):
        if node.id in context:
            if context[node.id] is None:
                raise MissingFormulaVariableError(f"Variable {node.id} is None")
            return context[node.id]
        if node.id in _KNOWN_FORMULA_VARS:
            raise MissingFormulaVariableError(f"Missing variable: {node.id}")
        raise ValueError(f"Unknown variable: {node.id}")
    elif isinstance(node, ast.BinOp):
        left = _safe_eval(node.left, context)
        right = _safe_eval(node.right, context)
        op_type = type(node.op)
        if op_type in bin_ops:
            return bin_ops[op_type](left, right)  # type: ignore
        raise ValueError(f"Unsupported binary operator: {op_type}")
    elif isinstance(node, ast.UnaryOp):
        operand = _safe_eval(node.operand, context)
        op_type = type(node.op)
        if op_type in un_ops:
            return un_ops[op_type](operand)  # type: ignore
        raise ValueError(f"Unsupported unary operator: {op_type}")
    elif isinstance(node, ast.Call):
        if isinstance(node.func, ast.Name):
            func_name = node.func.id
            args = [_safe_eval(arg, context) for arg in node.args]
            if func_name == "min":
                return min(*args)
            elif func_name == "max":
                return max(*args)
            elif func_name == "round":
                if len(args) >= 2:
                    return round(args[0], int(args[1]))
                return round(*args)
            elif func_name == "evaluate_cart_tariff":
                if len(args) == 2:
                    return evaluate_cart_tariff(args[0], args[1])
                raise ValueError("evaluate_cart_tariff takes 2 arguments: rate, days")
        raise ValueError("Unsupported function call in expression")
    else:
        raise ValueError(f"Unsupported AST node type: {type(node)}")


def _field_val(val: Any) -> Any:
    if isinstance(val, dict):
        return val.get("value")
    return val


def extract_evaluation_context(
    draft: Dict[str, Any],
    extras_list: list | None = None,
    *,
    auto_windscreen_amount: Decimal | None = None,
) -> Dict[str, Decimal]:
    """
    Extract relevant variables for mathematical evaluation from a draft/quotation dictionary.
    """
    if extras_list is None:
        extras_list = []

    context: Dict[str, Decimal] = {}

    # 1. vehicle_sum_insured
    sum_insured_keys = ["vehicle_sum_insured", "sum_insured", "market_value", "agreed_value", "coverage_amount"]
    vsi = ZERO
    for key in sum_insured_keys:
        if key in draft and draft[key] is not None:
            raw_val = _field_val(draft[key])
            if raw_val is not None:
                value_str = str(raw_val).replace(",", "").replace("RM", "").strip()
                parsed_vsi = to_decimal(value_str, ZERO)
                if parsed_vsi > ZERO:
                    vsi = parsed_vsi
                    break
    context["vehicle_sum_insured"] = vsi
    context["sum_insured"] = vsi

    # 2. total_seats
    raw_seats = _field_val(draft.get("total_seats") or draft.get("seating_capacity"))
    context["total_seats"] = to_decimal(raw_seats, Decimal("5")) if raw_seats is not None else Decimal("5")

    # 3. base_tp_premium
    raw_base_tp = _field_val(draft.get("base_tp_premium") or draft.get("basic_premium"))
    if raw_base_tp is not None:
        cleaned_tp = str(raw_base_tp).replace(",", "").replace("RM", "").strip()
        context["base_tp_premium"] = to_decimal(cleaned_tp, Decimal("150.00"))
    else:
        context["base_tp_premium"] = Decimal("150.00")

    # 4. windscreen_sum_insured (Strict zero-fallback: never invent RM 1,000.00 when unknown)
    raw_wsi = _field_val(draft.get("windscreen_sum_insured")) or _field_val(draft.get("windscreen"))
    wsi: Decimal | None = None
    if raw_wsi is not None:
        cleaned_wsi = str(raw_wsi).replace(",", "").replace("RM", "").replace("MYR", "").strip()
        if cleaned_wsi and any(c.isdigit() for c in cleaned_wsi):
            parsed_wsi = to_decimal(cleaned_wsi, ZERO)
            if parsed_wsi > ZERO:
                wsi = parsed_wsi

    if wsi is None and extras_list:
        for ex in extras_list:
            if ex.get("concept_key") == "windscreen" and ex.get("coverage_limit"):
                cleaned_cov = str(ex.get("coverage_limit")).replace(",", "").replace("RM", "").replace("MYR", "").strip()
                if cleaned_cov and any(c.isdigit() for c in cleaned_cov):
                    parsed_cov = to_decimal(cleaned_cov, ZERO)
                    if parsed_cov > ZERO:
                        wsi = parsed_cov
                break

    if wsi is None and auto_windscreen_amount is not None:
        auto_dec = to_decimal(auto_windscreen_amount, ZERO)
        if auto_dec > ZERO:
            wsi = q2(auto_dec)

    if wsi is not None:
        context["windscreen_sum_insured"] = wsi
        context["windscreen_sum_covered"] = wsi

    # 5. accessories_sum_insured, boom_sum_insured, vehicle_age, period_months
    for key in ["accessories_sum_insured", "boom_sum_insured", "vehicle_age"]:
        val = _field_val(draft.get(key))
        if val is not None:
            cleaned_k = str(val).replace(",", "").replace("RM", "").strip()
            context[key] = to_decimal(cleaned_k, ZERO)
        else:
            context[key] = ZERO

    pm = _field_val(draft.get("period_months"))
    context["period_months"] = to_decimal(pm, Decimal("12")) if pm is not None else Decimal("12")

    return context


def evaluate_formula(formula: str, context: Dict[str, Any]) -> Union[Decimal, str, None]:
    """
    Evaluate a coverage or cost formula against a given context.
    Returns a string if the formula represents a symbolic token.
    Returns a Decimal if the formula is a math expression.
    Returns None if a required formula variable is missing or None.
    """
    if not formula:
        return ""

    formula = formula.strip()

    if formula in SYMBOLIC_TOKENS:
        return SYMBOLIC_TOKENS[formula]

    dec_context: Dict[str, Decimal | None] = {
        k: (None if v is None else (v if isinstance(v, Decimal) else to_decimal(v, ZERO)))
        for k, v in context.items()
    }
    try:
        node = ast.parse(formula, mode="eval").body
        res = _safe_eval(node, dec_context)
        return res if isinstance(res, Decimal) else q2(res)
    except MissingFormulaVariableError:
        return None
    except Exception:
        # If it fails to evaluate as math, assume it's a literal string
        return formula
