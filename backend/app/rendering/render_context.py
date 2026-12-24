"""Build immutable, deterministic quotation benefit-card render context."""

from __future__ import annotations

import json
import re
from decimal import Decimal, InvalidOperation

from app.domain.benefit_pricing import (
    is_selection_included_in_premium,
    parse_money_decimal,
    unapplied_selection_amount,
)
from app.domain.motor.currency_rounding import apply_5sen_ceiling_rounding
from app.domain.motor.money import ZERO, q2, to_decimal
from hashlib import sha256
from typing import Any, Iterable

from pydantic import ValidationError

from app.domain.benefits import BenefitValue, MoneyAmount


class RenderContextError(ValueError):
    pass


def canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def canonical_context_hash(context: dict) -> str:
    return sha256(canonical_json(context).encode("utf-8")).hexdigest()


def _number(value: Any) -> str:
    try:
        number = Decimal(str(value))
    except Exception:
        raise RenderContextError("Benefit value is incomplete or invalid.") from None
    if number == number.to_integral_value():
        return f"{int(number):,}"
    return format(number, ",f")


def _money(value: Any, currency: str | None) -> str:
    prefix = "RM" if currency == "MYR" else (currency.upper() if currency else "")
    return f"{prefix} {_number(value)}".strip()


def format_money_amount(raw_price: dict | None) -> str:
    """Render a stored MoneyAmount-like price dict; tolerant of legacy shapes."""
    if not raw_price:
        return ""
    try:
        price = MoneyAmount.model_validate(raw_price)
        return _money(price.amount, price.currency)
    except Exception:
        amount = (raw_price or {}).get("amount") if (raw_price or {}).get("amount") is not None else (raw_price or {}).get("value")
        currency = (raw_price or {}).get("currency") or "MYR"
        if amount is None:
            return ""
        try:
            return _money(amount, currency)
        except RenderContextError:
            return ""


_BUNDLE_TIER_SUFFIX_RE = re.compile(
    r"(?:\s*[-–/:]\s*|\s*\(\s*|\s+)"
    r"(?:(?:plans?|pelan|tier|pakej)\s*(?:no\.?\s*)?(?:(?:\d+|[a-d])(?:\s*[-–/,&to]+\s*(?:\d+|[a-d]))*|ev)|ev\s*plan)"
    r"(?:\s*/\s*(?:ev\s*plan|(?:plans?|pelan)\s*(?:\d+|[a-d])))?\s*\)?\s*$",
    re.IGNORECASE,
)


def _format_bundle_title_with_tier(base_label: str, tier_label: str) -> str:
    """Format multi-tier bundle title with exact active plan tier and zero duplicate plan suffixes."""
    clean_tier = (tier_label or "").strip()
    raw_base = (base_label or "").strip()
    if not clean_tier:
        return raw_base
    clean_base = raw_base
    for _ in range(3):
        stripped = _BUNDLE_TIER_SUFFIX_RE.sub("", clean_base).strip(" -–/:,")
        if stripped == clean_base or not stripped:
            break
        clean_base = stripped
    if not clean_base:
        clean_base = raw_base
    return f"{clean_base} - {clean_tier}"


def _is_redundant_tier_value(val: str | None, tier_label: str | None, resolved_label: str = "") -> bool:
    """True when coverage value only repeats a plan/tier token already conveyed by the bundle title."""
    val_s = (val or "").strip()
    if not val_s:
        return False
    val_l = val_s.lower()
    tier_l = (tier_label or "").strip().lower()
    if tier_l and val_l == tier_l:
        return True
    if re.fullmatch(
        r"(?:(?:plans?|pelan|tier|pakej)\s*(?:no\.?\s*)?(?:\d+|[a-d])(?:\s*[-–/,&to]+\s*(?:\d+|[a-d]))*|"
        r"(?:\d+|[a-d])(?:\s*[-–/,&to]+\s*(?:\d+|[a-d]))+|"
        r"ev\s*plan|driver\s*plan\s*\d+|included)",
        val_l,
        re.IGNORECASE,
    ):
        return True
    if resolved_label and val_l in resolved_label.lower() and not any(u in val_l for u in ("rm", "myr", "km", "%")):
        return True
    return False


def _clean_extra_label(raw_label: str) -> str:
    """Normalize common legal liability acronyms without altering curated titles."""
    label = (raw_label or "").strip()
    lower = label.lower()
    if "legal liability to passenger" in lower or lower == "lltp":
        return "Legal Liability to Passengers (LLTP)"
    if "legal liability of passenger" in lower or lower == "llop":
        return "Legal Liability of Passengers (LLOP)"
    return label


def build_extras(selections: Iterable[Any], concepts: Iterable[Any], offerings: Iterable[Any] | None = None) -> list[dict]:
    """Staff-added priced extras shown above the coverage premium."""
    concepts_list = list(concepts)
    concepts_by_id = {str(item.id): item for item in concepts_list}
    concept_labels = {str(item.id): item.label for item in concepts_list}
    offerings_by_id = {str(item.id): item for item in (offerings or [])}
    extras: list[dict] = []
    for sel in selections:
        if sel.state != "current":
            continue
        offering = offerings_by_id.get(str(getattr(sel, "catalog_offering_id", None)))
        price = getattr(sel, "price", None) or getattr(offering, "optional_price", None)
        cost_status = getattr(sel, "cost_status", None)
        if cost_status == "included" and not getattr(sel, "price", None):
            continue
        if not price:
            continue
        concept = concepts_by_id.get(str(getattr(sel, "concept_id", None)))
        disp_ovr = (getattr(concept, "display_overrides", {}) or {}) if concept else {}
        show_cov = True
        if disp_ovr.get("enabled") and disp_ovr.get("showCoverage") is False:
            show_cov = False
        elif disp_ovr.get("showCoverage") is False:
            show_cov = False

        concept_id_str = str(getattr(sel, "concept_id", None))
        concept_title = concept_labels.get(concept_id_str)
        offering_override = getattr(offering, "label_override", None)
        sel_override = getattr(sel, "label_override", None)
        evidence = getattr(sel, "evidence_snapshot", {}) or {}
        if not isinstance(evidence, dict):
            evidence = {}
        is_manual_edit = bool(evidence.get("manually_edited") or getattr(sel, "item_kind", None) == "custom")

        # Display Title Resolution Hierarchy:
        # 1. Manual staff edit from Review Workspace (if staff explicitly edited this card)
        # 2. Offering marketing override (if configured on the specific insurer offering)
        # 3. Global Benefit Title from database concept (the curated max ~3 words title)
        # 4. Explicit selection override or fallback default
        if is_manual_edit and sel_override and str(sel_override).strip():
            raw_label = str(sel_override).strip()
        elif offering_override and str(offering_override).strip():
            raw_label = str(offering_override).strip()
        elif concept_title and str(concept_title).strip():
            raw_label = str(concept_title).strip()
        elif sel_override and str(sel_override).strip():
            raw_label = str(sel_override).strip()
        else:
            raw_label = "Extra benefit"

        label = _clean_extra_label(raw_label)
        label = re.sub(r"(\bplan\s*\d+)\s*\(RM\s*[\d,.]+\)", r"\1", label, flags=re.I).strip()
        if not show_cov:
            label = re.sub(r"\s*\(RM\s*[\d,.]+\)", "", label, flags=re.I).strip()

        price_num: Decimal | None = None
        if isinstance(price, dict):
            p_val = price.get("amount") or price.get("value")
            p_cleaned = re.sub(r"[^0-9.]", "", str(p_val))
            if p_cleaned:
                price_num = to_decimal(p_cleaned, ZERO)
        elif isinstance(price, (Decimal, int, float)) and not isinstance(price, bool):
            price_num = to_decimal(price, ZERO)

        limit_val = getattr(sel, "coverage_limit", None)
        if not limit_val:
            ev = getattr(sel, "evidence_snapshot", None)
            if isinstance(ev, dict) and ev.get("coverage_limit"):
                limit_val = ev.get("coverage_limit")
        if not limit_val:
            typed = getattr(sel, "typed_value_override", None) or getattr(offering, "typed_value", None)
            if isinstance(typed, dict):
                if typed.get("coverage_limit"):
                    limit_val = typed.get("coverage_limit")
                elif typed.get("semantic_role") in {"insured_limit", "limit"} and typed.get("value"):
                    limit_val = typed.get("value")

        limit_str = ""
        if limit_val and show_cov:
            s = str(limit_val).strip()
            is_plan_name = bool(re.search(r"\b(plan|tier|level|package|option)\s*\d+\b", s, re.I))
            if not is_plan_name and not any(w in s.lower() for w in ("included", "foc", "n/a", "none", "standard", "covered")):
                clean_num_str = re.sub(r"[^0-9.]", "", s)
                if clean_num_str:
                    num = to_decimal(clean_num_str, ZERO)
                    # Only show coverage limit if it is positive, >= 100 (or explicitly RM), and distinct from the add-on price
                    if (num >= Decimal("100") or (s.upper().startswith("RM") and num > ZERO)) and (
                        price_num is None or abs(num - price_num) > Decimal("0.01")
                    ):
                        limit_formatted = f"RM {int(num):,}" if num == int(num) else f"RM {num:,.2f}"
                        limit_str = f"({limit_formatted})"

        unapplied_dec = unapplied_selection_amount(sel, offering=offering)
        extras.append({
            "selection_id": sel.id,
            "concept_id": getattr(sel, "concept_id", None),
            "concept_key": getattr(concept, "concept_key", None),
            "display_overrides": disp_ovr,
            "show_coverage": show_cov,
            "label": label,
            "coverage_limit": limit_str,
            "price": price,
            "included_in_premium": is_selection_included_in_premium(sel),
            "unapplied_amount": f"{unapplied_dec:.2f}",
            "sort_order": int(getattr(sel, "sort_order", 0) or 0),
        })
    extras.sort(key=lambda item: (item["sort_order"], item["label"].casefold(), item["selection_id"]))
    return extras


def _is_field_flag_enabled(fields: dict, key: str) -> bool:
    raw = (fields or {}).get(key)
    val = raw.get("value") if isinstance(raw, dict) else raw
    if val is None:
        return True
    return str(val).strip().lower() not in {"false", "0", "no"}


def adjusted_total_text(
    fields: dict,
    extras: list[dict],
    round_total: bool = False,
    *,
    include_road_tax: bool | None = None,
    include_runner_fee: bool | None = None,
) -> str:
    """Total premium including staff-added extras; deterministic from extracted values."""
    extras_total = Decimal("0")
    for extra in extras:
        if extra.get("included_in_premium"):
            extras_total += parse_money_decimal(extra.get("unapplied_amount"))
            continue
        raw_price = extra.get("price") or {}
        amount = raw_price.get("amount") if raw_price.get("amount") is not None else raw_price.get("value")
        if amount is not None:
            try:
                extras_total += Decimal(re.sub(r"[^\d.]", "", str(amount)))
            except (InvalidOperation, TypeError, ValueError):
                pass

    p_raw = (fields or {}).get("premium")
    p_val = p_raw.get("value") if isinstance(p_raw, dict) else p_raw
    base_prem = None
    if p_val:
        try:
            clean_p = re.sub(r"[^\d.]", "", str(p_val))
            if clean_p:
                base_prem = Decimal(clean_p)
        except (InvalidOperation, TypeError, ValueError):
            base_prem = None

    inc_rt = _is_field_flag_enabled(fields, "include_road_tax") if include_road_tax is None else bool(include_road_tax)
    inc_rf = _is_field_flag_enabled(fields, "include_runner_fee") if include_runner_fee is None else bool(include_runner_fee)

    rt_raw = (fields or {}).get("roadtax")
    rt_val = rt_raw.get("value") if isinstance(rt_raw, dict) else rt_raw
    rt_str = str(rt_val or "").strip()
    has_explicit_rt = bool(rt_str)
    rt_num = Decimal("0")
    if inc_rt and has_explicit_rt:
        try:
            clean_rt = re.sub(r"[^\d.]", "", rt_str)
            if clean_rt:
                rt_num = Decimal(clean_rt)
        except Exception:
            pass
    if inc_rt and not has_explicit_rt and (fields or {}).get("engine_cc"):
        from app.services.road_tax_service import calculate_road_tax
        cc_raw = (fields or {}).get("engine_cc")
        cc_val = cc_raw.get("value") if isinstance(cc_raw, dict) else cc_raw
        if cc_val:
            try:
                cc_digits = re.sub(r"[^\d.]", "", str(cc_val))
                clean_cc = to_decimal(cc_digits, ZERO) if cc_digits else ZERO
                if clean_cc > ZERO:
                    vtype_raw = (fields or {}).get("vehicle_type")
                    vtype_val = vtype_raw.get("value") if isinstance(vtype_raw, dict) else vtype_raw
                    ctype_raw = (fields or {}).get("client_type")
                    ctype_val = ctype_raw.get("value") if isinstance(ctype_raw, dict) else ctype_raw
                    cname_raw = (fields or {}).get("insured_name") or (fields or {}).get("customer_name")
                    cname_val = cname_raw.get("value") if isinstance(cname_raw, dict) else cname_raw
                    cmodel_raw = (fields or {}).get("car_model")
                    cmodel_val = cmodel_raw.get("value") if isinstance(cmodel_raw, dict) else cmodel_raw
                    cbrand_raw = (fields or {}).get("car_brand")
                    cbrand_val = cbrand_raw.get("value") if isinstance(cbrand_raw, dict) else cbrand_raw
                    from app.extraction.entity_classifier import classify_vehicle_ev_status, is_corporate_name
                    is_corp = (
                        str(ctype_val or "").lower() in {"company", "corporate", "business"}
                        or "company" in str(vtype_val or "").lower()
                        or is_corporate_name(str(cname_val or ""))
                    )
                    is_ev, ev_cat = classify_vehicle_ev_status(str(cbrand_val or ""), str(cmodel_val or ""), str(cc_val or ""))
                    vtype_to_use = ev_cat if (is_ev and ev_cat) else str(vtype_val or "Car")
                    rt_calc = calculate_road_tax(
                        clean_cc,
                        vtype_to_use,
                        owner_type="Company" if is_corp else "Individual",
                    )
                    if rt_calc > ZERO:
                        rt_num = Decimal(f"{rt_calc:.2f}")
            except Exception:
                pass

    sf_raw = (fields or {}).get("service_fee") or (fields or {}).get("runner_fee")
    sf_val = sf_raw.get("value") if isinstance(sf_raw, dict) else sf_raw
    sf_num = Decimal("0")
    if inc_rf and sf_val:
        try:
            clean_sf = re.sub(r"[^\d.]", "", str(sf_val))
            if clean_sf:
                sf_num = Decimal(clean_sf)
        except Exception:
            pass

    if base_prem is not None and base_prem > 0:
        from app.domain.motor.discount_calculator import calculate_motor_discount

        pct_raw = (fields or {}).get("motor_discount_pct")
        pct_val = pct_raw.get("value") if isinstance(pct_raw, dict) else pct_raw
        flat_raw = (fields or {}).get("quotation_discount")
        flat_val = flat_raw.get("value") if isinstance(flat_raw, dict) else flat_raw
        disc_bd = calculate_motor_discount(base_prem + extras_total, pct_val or 0, flat_val or 0)
        eff_net_motor = (
            apply_5sen_ceiling_rounding(disc_bd.net_motor_premium)
            if round_total
            else disc_bd.net_motor_premium
        )
        total = (eff_net_motor + rt_num + sf_num).quantize(Decimal("0.01"))
    else:
        tot_raw = (fields or {}).get("total_amount")
        tot_val = tot_raw.get("value") if isinstance(tot_raw, dict) else tot_raw
        try:
            clean_tot = re.sub(r"[^\d.]", "", str(tot_val or ""))
            total = Decimal(clean_tot) if clean_tot else Decimal("0")
        except (InvalidOperation, TypeError, ValueError):
            return ""
        if total == 0:
            return ""

    if round_total:
        total = apply_5sen_ceiling_rounding(total)
        return f"{total:,.2f}"

    if total == total.to_integral_value():
        return f"{int(total):,}"
    return format(total, ",f")


def format_benefit_value(raw_value: dict | None) -> str:
    if raw_value is None:
        return ""
    try:
        value = BenefitValue.model_validate(raw_value)
    except ValidationError as exc:
        raise RenderContextError("Benefit value is incomplete or invalid.") from exc
    if value.display_text:
        return value.display_text
    if value.type == "distance":
        base = "Unlimited" if value.unlimited else f"{_number(value.value)} {value.unit}"
        return f"{base} · {value.region}" if value.region else base
    if value.type == "money":
        return _money(value.value, value.currency)
    if value.type == "percentage":
        base = f"{_number(value.value)}% of {value.basis}"
        return f"{base} · cap {_money(value.cap.amount, value.cap.currency)}" if value.cap else base
    if value.type == "per_day":
        base = f"{_money(value.value, value.currency)} per day · up to {value.max_days} days"
        return f"{base} · cap {_number(value.aggregate_cap)}" if value.aggregate_cap is not None else base
    if value.type == "region":
        return str(value.region)
    if value.type == "boolean":
        return ""
    if value.type == "enum":
        return str(value.enum_key)
    if value.type == "package_plan":
        return str(value.plan_key)
    if value.type == "formula":
        return str(value.expression)
    if value.value is not None:
        suffix = f" {value.unit}" if value.unit else ""
        return f"{value.value}{suffix}"
    return ""


def _index(rows: Iterable[Any]) -> dict[str, Any]:
    return {str(item.id): item for item in rows}


def _is_valid_price(price: Any) -> bool:
    if not price:
        return False
    if isinstance(price, (int, float)):
        return price > 0
    if isinstance(price, str):
        s = price.strip().lower()
        if not s:
            return False
        clean = re.sub(r"^(rm|myr)\s*", "", s).strip()
        if clean in {"", "0", "00", "0.0", "0.00", "null", "none", "quoted", "as quoted", "foc", "included"}:
            return False
        if "%" in s:
            return True
        cleaned_price = re.sub(r"[^0-9.]", "", clean)
        if not cleaned_price:
            return False
        return to_decimal(cleaned_price, ZERO) > ZERO
    if isinstance(price, dict):
        disp = str(price.get("display_text") or "").strip().lower()
        if disp:
            clean_disp = re.sub(r"^(rm|myr)\s*", "", disp).strip()
            if clean_disp in {"", "0", "00", "0.0", "0.00", "null", "none", "quoted", "as quoted", "foc", "included"}:
                return False
            if "%" in disp:
                return False
        val = price.get("value") if price.get("value") is not None else price.get("amount")
        if val is not None:
            val_str = str(val).strip()
            if "%" in val_str or any(w in val_str.lower() for w in ("sum insured", "sum covered", "accessory")):
                return False
            cleaned_val = re.sub(r"[^0-9.]", "", val_str)
            if cleaned_val:
                return to_decimal(cleaned_val, ZERO) > ZERO
        return False
    return False


def _card(
    *,
    selection: Any | None,
    offering: Any,
    concept: Any,
    typed_value: dict | None,
    label: str | None = None,
    asset_id: str | None = None,
    facet_id: str | None = None,
    branch_key: str | None = None,
    eval_context: dict | None = None,
    insurer_catalog: list[dict] | None = None,
    active_conditional_descriptions: dict[str, str] | None = None,
    active_conditional_titles: dict[str, str] | None = None,
    active_conditional_values: dict[str, str] | None = None,
    active_conditional_empty_values: set[str] | None = None,
    promoted_addon_concept_ids: set[str] | None = None,
    bundle_card_meta_by_sel_id: dict[str, dict[str, Any]] | None = None,
    bundle_promoted_overrides: dict[str, dict[str, Any]] | None = None,
    company_baseline_descriptions: dict[str, str] | None = None,
    company_baseline_costs: dict[str, str] | None = None,
    visual_profile_assets: dict[str, str] | None = None,
    windscreen_meta: dict[str, Any] | None = None,
) -> dict:
    from app.domain.benefits import benefit_auto_coverage_domain

    auto_cov_domain = benefit_auto_coverage_domain(getattr(concept, "concept_key", None), getattr(concept, "label", None))
    is_windscreen_concept = auto_cov_domain == "windscreen"
    is_active_selection_card = selection is not None and getattr(selection, "state", None) == "current"
    suppress_ws_auto_calc = (
        is_windscreen_concept
        and (windscreen_meta or {}).get("source") == "auto_calc"
        and not is_active_selection_card
    )
    card_eval_context = (
        {
            k: v
            for k, v in (eval_context or {}).items()
            if k not in {"windscreen_sum_insured", "windscreen_sum_covered", "windscreen"}
        }
        if suppress_ws_auto_calc
        else eval_context
    )

    price = getattr(selection, "price", None) or getattr(offering, "optional_price", None)
    cost_status = getattr(selection, "cost_status", None) or getattr(offering, "cost_status", "foc")
    if not cost_status:
        cost_status = "foc"

    has_selection_price = selection is not None and hasattr(selection, "price") and selection.price is not None
    is_selection_explicit_foc = selection is not None and getattr(selection, "cost_status", None) in {"foc", "included"} and getattr(selection, "price", None) is None
    sel_typed_raw = getattr(selection, "typed_value_override", None) if selection is not None else None
    is_limit_cleared = bool(
        isinstance(sel_typed_raw, dict)
        and "display_text" in sel_typed_raw
        and str(sel_typed_raw.get("display_text") or "").strip() == ""
        and sel_typed_raw.get("value") in (None, "")
    )
    is_limit_hidden = bool(
        isinstance(sel_typed_raw, dict)
        and (sel_typed_raw.get("hide_limit") is True or sel_typed_raw.get("hideCoverage") is True)
    )
    has_selection_value_override = bool(
        isinstance(sel_typed_raw, dict)
        and (
            is_limit_cleared
            or (sel_typed_raw.get("display_text") is not None and str(sel_typed_raw.get("display_text")).strip() != "")
            or sel_typed_raw.get("value") is not None
            or sel_typed_raw.get("unlimited") is True
            or sel_typed_raw.get("plan_key")
            or sel_typed_raw.get("enum_key")
        )
    )
    has_selection_typed = has_selection_value_override or is_limit_hidden

    # Dynamic company baseline cost calculation (only if user hasn't explicitly set price or FOC)
    if not has_selection_price and not is_selection_explicit_foc:
        if company_baseline_costs and concept and getattr(concept, "id", None):
            raw_b_cost = company_baseline_costs.get(str(concept.id))
            if raw_b_cost and raw_b_cost.strip():
                s_cost = raw_b_cost.strip()
                if "%" in s_cost:
                    # Formula rate, e.g. "15% of Sum Covered" or "0.30% of Sum Insured"
                    is_windscreen_cost = is_windscreen_concept or "windscreen" in s_cost.lower()
                    if is_windscreen_cost:
                        windscreen_val = (
                            (card_eval_context or {}).get("windscreen_sum_covered")
                            or (card_eval_context or {}).get("windscreen")
                            or (card_eval_context or {}).get("windscreen_sum_insured")
                        )
                        clean_w = re.sub(r"[^0-9.]", "", str(windscreen_val)) if windscreen_val is not None else ""
                        w_dec = to_decimal(clean_w, ZERO) if clean_w else ZERO
                        if w_dec > ZERO:
                            calc_val = q2(w_dec * Decimal("0.15"))
                            price = {"type": "money", "amount": calc_val, "value": calc_val, "currency": "MYR"}
                        else:
                            # Never fall through to vehicle_sum_insured for windscreen percentage costs
                            price = None
                    else:
                        pct_match = re.search(r"([0-9.]+)\s*%", s_cost)
                        vsi_val = (eval_context or {}).get("vehicle_sum_insured") or (eval_context or {}).get("sum_insured")
                        vsi_dec = to_decimal(vsi_val, ZERO)
                        if pct_match and vsi_dec > ZERO:
                            rate = to_decimal(pct_match.group(1), ZERO)
                            calc_val = q2(vsi_dec * (rate / Decimal("100")))
                            if calc_val > ZERO:
                                price = {"type": "money", "amount": calc_val, "value": calc_val, "currency": "MYR"}
                            else:
                                price = None
                        else:
                            # Cannot reliably calculate cost: suppress price badge to avoid wrong numbers (e.g. MYR 0.30)
                            price = None
                else:
                    cleaned_b = re.sub(r"[^0-9.]", "", s_cost)
                    num_val = q2(cleaned_b) if cleaned_b else ZERO
                    if num_val > ZERO:
                        price = {"type": "money", "amount": num_val, "value": num_val, "currency": "MYR"}
                    else:
                        price = None

    if not _is_valid_price(price):
        price = None

    catalog_def = None
    if insurer_catalog and concept and hasattr(concept, "concept_key"):
        for item in insurer_catalog:
            if item.get("concept_key") == concept.concept_key:
                catalog_def = item
                break

    if catalog_def and card_eval_context:
        from app.services.formula_evaluator import evaluate_formula
        if catalog_def.get("coverage_formula") and not has_selection_typed:
            try:
                calc_val = evaluate_formula(catalog_def["coverage_formula"], card_eval_context)
                if calc_val is not None:
                    if is_windscreen_concept and isinstance(calc_val, Decimal):
                        calc_dec = q2(calc_val)
                        typed_value = {"type": "money", "value": calc_dec, "currency": "MYR", "display_text": f"RM {calc_dec:,.2f}"}
                    else:
                        typed_value = {"type": "string", "display_text": str(calc_val)}
            except Exception:
                pass

        if catalog_def.get("cost_formula") and not has_selection_price and not is_selection_explicit_foc:
            try:
                cost_res = evaluate_formula(catalog_def["cost_formula"], card_eval_context)
                if cost_res is not None:
                    cost_dec = q2(cost_res)
                    price = {"amount": cost_dec, "currency": "MYR"}
                    if cost_dec == ZERO:
                        cost_status = "foc"
                    else:
                        cost_status = "paid"
                elif is_windscreen_concept:
                    price = None
            except Exception:
                pass

    # Universal Windscreen2U / evaluated windscreen coverage & 15% premium across ALL insurers (active selections only for auto_calc)
    ws_eval_raw = (card_eval_context or {}).get("windscreen_sum_insured") or (card_eval_context or {}).get("windscreen_sum_covered")
    ws_eval_dec = q2(to_decimal(ws_eval_raw, ZERO)) if ws_eval_raw is not None else ZERO
    if is_windscreen_concept and not has_selection_typed and ws_eval_dec > ZERO:
        typed_value = {"type": "money", "value": ws_eval_dec, "currency": "MYR", "display_text": f"RM {ws_eval_dec:,.2f}"}
        if not has_selection_price and not is_selection_explicit_foc and price is None:
            ws_cost_dec = q2(ws_eval_dec * Decimal("0.15"))
            price = {"amount": ws_cost_dec, "value": ws_cost_dec, "currency": "MYR"}
            cost_status = "paid"

    # Disambiguate coverage amount (typed_value / card_val) from price / cost
    is_manual_selection_edit = bool(
        isinstance(getattr(selection, "evidence_snapshot", None), dict)
        and (
            selection.evidence_snapshot.get("manually_edited")
            or str(selection.evidence_snapshot.get("source") or "").lower() == "manual"
        )
    )
    if typed_value and not is_manual_selection_edit:
        t_val = (typed_value.get("amount") if typed_value.get("amount") is not None else typed_value.get("value")) if isinstance(typed_value, dict) else typed_value
        if not t_val and isinstance(typed_value, dict):
            t_val = typed_value.get("display_text")
        price_candidates = [price, getattr(selection, "price", None), getattr(offering, "optional_price", None)]
        matched_price = False
        for cand_p in price_candidates:
            if not cand_p:
                continue
            p_val = (cand_p.get("amount") if cand_p.get("amount") is not None else cand_p.get("value")) if isinstance(cand_p, dict) else cand_p
            if p_val is not None and t_val is not None:
                p_clean = re.sub(r"[^0-9.]", "", str(p_val))
                t_clean = re.sub(r"[^0-9.]", "", str(t_val))
                p_num = to_decimal(p_clean, ZERO) if p_clean else None
                t_num = to_decimal(t_clean, ZERO) if t_clean else None
                if p_num is not None and t_num is not None and p_num > ZERO and abs(p_num - t_num) < Decimal("0.01"):
                    matched_price = True
                    break
        if matched_price:
            ev_lim = (getattr(selection, "evidence_snapshot", None) or {}).get("coverage_limit")
            disp = getattr(offering, "display_value", None)
            if ev_lim and str(ev_lim).strip() != str(t_val).strip():
                typed_value = {"type": "string", "display_text": str(ev_lim)}
            elif disp and str(disp).strip() and str(disp).strip() != str(t_val).strip():
                typed_value = {"type": "string", "display_text": str(disp)}
            else:
                typed_value = None

    try:
        card_val = format_benefit_value(typed_value) if typed_value is not None else ""
    except RenderContextError:
        if isinstance(typed_value, dict):
            card_val = str(typed_value.get("display_text") or typed_value.get("value") or "")
        else:
            card_val = ""

    concept_id_key = str(getattr(concept, "id", None) or "")
    is_promoted_addon = concept_id_key in (promoted_addon_concept_ids or set())
    is_addon_ctx = bool(
        is_promoted_addon
        or getattr(selection, "state", None) == "available_addon"
        or getattr(offering, "role", None) in {"addon_option", "bundle_component"}
        or getattr(offering, "offering_kind", None) in {"optional", "upgrade"}
    )

    if is_limit_cleared or (not has_selection_value_override and concept_id_key in (active_conditional_empty_values or set())):
        card_val = ""
        if not has_selection_value_override:
            typed_value = None
    else:
        # Tiered Display Value Resolution:
        # 1. Manual Workspace Selection override (`selection.typed_value_override`)
        # 2. Dynamic CompanyBenefitCondition (`replacement_value`)
        # 3. CatalogOffering (`display_value`) fallback
        cond_val = (active_conditional_values or {}).get(concept_id_key)
        if not has_selection_value_override and cond_val and str(cond_val).strip():
            card_val = str(cond_val).strip()
        elif not card_val and not has_selection_value_override and offering is not None and getattr(offering, "display_value", None):
            card_val = str(offering.display_value).strip()

        # Strict check for catalog/automatic values: card_val must contain digits or be 'unlimited'
        if card_val and not has_selection_value_override:
            has_digits = any(c.isdigit() for c in card_val)
            is_unlimited = "unlimited" in card_val.strip().lower()
            # Plan / Tier suppression for non-addon cards: keep plan numbers on add-ons / promoted cards
            is_plan_indicator = (
                False
                if is_addon_ctx
                else bool(re.match(r"^(?:plan|tier|pakej|pkg)\s*[a-z0-9]+$", card_val.strip(), re.IGNORECASE) or re.match(r"^\d{1,2}$", card_val.strip()))
            )
            if is_plan_indicator:
                card_val = ""
            elif not has_digits and not is_unlimited:
                card_val = ""
            elif card_val.strip().lower() in {"included standard cover", "included", "foc", "as quoted", "selected", "yes", "true", "standard", "optional"}:
                card_val = ""
            elif len(card_val.split()) > 5 and not re.match(r"^(?:rm|myr)\s*[\d,]+", card_val.strip(), re.IGNORECASE):
                # Never leak multi-word catalog prose sentences into the crisp coverage metric badge
                card_val = ""

        # If card_val is empty, but evidence_snapshot has an extracted coverage limit (e.g. RM 4,000):
        ev_lim = (getattr(selection, "evidence_snapshot", None) or {}).get("coverage_limit")
        if (
            not has_selection_value_override
            and concept_id_key not in (active_conditional_empty_values or set())
            and ev_lim
            and (not card_val or card_val.lower() in {"included standard cover", "included", "foc", "as quoted", "selected", "optional"})
        ):
            ev_str = str(ev_lim).strip()
            if ev_str.lower() in {"included standard cover", "included", "foc", "as quoted", "selected", "yes", "true", "standard", "optional"}:
                card_val = ""
            else:
                has_digits = any(c.isdigit() for c in ev_str)
                is_unlimited = ev_str.lower() == "unlimited"
                is_plan_indicator = (
                    False
                    if is_addon_ctx
                    else bool(re.match(r"^(?:plan|tier|pakej|pkg)\s*[a-z0-9]+$", ev_str.strip(), re.IGNORECASE) or re.match(r"^\d{1,2}$", ev_str.strip()))
                )
                if is_plan_indicator:
                    card_val = ""
                elif has_digits and not ev_str.startswith("RM") and not is_addon_ctx:
                    card_val = f"RM {ev_str}"
                elif has_digits or is_unlimited:
                    card_val = ev_str
                else:
                    card_val = ""

    ev_snap = getattr(selection, "evidence_snapshot", None)
    ev_source = str(ev_snap.get("source") or "").strip().lower() if isinstance(ev_snap, dict) else ""
    has_line_provenance = isinstance(ev_snap, dict) and bool(ev_snap.get("source_line_id"))
    sel_id_str = str(getattr(selection, "id", None) or getattr(selection, "selection_key", "") or "") if selection is not None else ""
    bundle_meta = (bundle_card_meta_by_sel_id or {}).get(sel_id_str)
    bundle_eff = (
        (bundle_promoted_overrides or {}).get(concept_id_key)
        if (selection is not None and getattr(selection, "state", None) == "current")
        else None
    )
    is_manual_target_edit = bool(
        ev_source == "manual"
        or (isinstance(ev_snap, dict) and ev_snap.get("manually_edited"))
    )
    is_detected = (
        getattr(selection, "source_kind", None) == "extracted"
        or getattr(selection, "source", None) == "extracted"
        or ev_source.startswith("extracted")
        or ev_source == "gemini_multimodal"
        or has_line_provenance
    )

    # Strict Zero-Fallback Windscreen Guard:
    # When windscreen is neither manually set, detected in the quotation, driven by an active
    # CompanyBenefitCondition, nor unambiguously resolved from Windscreen2U, suppress generic
    # catalog defaults (e.g. offering.display_value = RM 1,000) so unknown vehicles stay blank.
    cond_val_ws = (active_conditional_values or {}).get(concept_id_key)
    if (
        is_windscreen_concept
        and not has_selection_typed
        and not has_selection_value_override
        and not is_manual_target_edit
        and not is_detected
        and not (cond_val_ws and str(cond_val_ws).strip())
        and ws_eval_dec <= ZERO
    ):
        typed_value = None
        card_val = ""
        if not has_selection_price and not is_selection_explicit_foc:
            price = None
    elif (
        is_windscreen_concept
        and not has_selection_value_override
        and not is_detected
        and ws_eval_dec <= ZERO
        and not (cond_val_ws and str(cond_val_ws).strip())
        and not is_limit_cleared
    ):
        # Also clear pre-populated offering.display_value when no quote/Windscreen2U value exists
        if offering is not None and getattr(offering, "display_value", None) and card_val == str(offering.display_value).strip():
            card_val = ""
            typed_value = None
            if not has_selection_price and not is_selection_explicit_foc:
                price = None

    # Strict Zero-Fake-Coverage Guard: suppress monetary amounts on non-(Windscreen/Towing/Betterment)
    # cards unless manually edited by the user or driven by an explicit bundle effect.
    if (
        card_val
        and not is_manual_target_edit
        and auto_cov_domain == "none"
        and re.match(r"^\s*(?:rm|myr)?\s*[\d,]+(?:\.\d{1,2})?\s*$", card_val, re.IGNORECASE)
        and not re.fullmatch(r"\d{1,2}", card_val.strip())
    ):
        card_val = ""
        if isinstance(typed_value, dict) and typed_value.get("type") == "money":
            typed_value = None

    if bundle_meta and bundle_meta.get("force_box2") and getattr(selection, "state", None) == "current":
        cost_status = "paid"
    if bundle_eff is not None and not getattr(selection, "state", None) == "available_addon":
        cost_status = "bundle_included"
        price = None

    is_purchased_extra = (cost_status == "paid" and price is not None) or is_detected
    is_pure_default = catalog_def.get("category") == "default" and not is_detected and not is_purchased_extra if catalog_def else False
    is_addon = bool(
        bundle_eff is not None
        or (bundle_meta and bundle_meta.get("force_box2"))
        or getattr(selection, "state", None) == "available_addon"
        or getattr(offering, "role", None) in {"addon_option", "bundle_component"}
        or getattr(offering, "offering_kind", None) in {"optional", "upgrade"}
        or (catalog_def and catalog_def.get("category") == "addon")
    )

    # Resolve description through 7-tier precedence:
    # 1. Selection override (typed_value_override["description"] or manual edit)
    # 2. Dynamic conditional upgrade (company_benefit_conditions / bundle when trigger is active)
    # 3. Scenario catalog offering override (CatalogOffering.description_override — Tier Custom in Catalog Builder)
    # 4. Company master baseline description (CompanyBenefitConfig.baseline_description)
    # 5. Insurer matrix catalog fallback (benefit_catalog_matrix.py)
    # 6. Master concept default (BenefitConcept.description)
    # 7. Fallback ("")
    concept_id_key = str(getattr(concept, "id", None) or "")
    sel_typed = getattr(selection, "typed_value_override", None)
    sel_desc = sel_typed.get("description") if isinstance(sel_typed, dict) and sel_typed.get("description") else getattr(selection, "description_override", None)
    cond_desc = (active_conditional_descriptions or {}).get(concept_id_key)
    offering_desc = getattr(offering, "description_override", None)
    comp_base_desc = (company_baseline_descriptions or {}).get(concept_id_key)
    cat_desc = catalog_def.get("description") if catalog_def and catalog_def.get("description") else None
    concept_desc = getattr(concept, "description", None)

    if sel_desc and str(sel_desc).strip():
        final_desc = str(sel_desc).strip()
    elif cond_desc and cond_desc.strip():
        final_desc = cond_desc.strip()
    elif offering_desc and str(offering_desc).strip():
        final_desc = str(offering_desc).strip()
    elif comp_base_desc and comp_base_desc.strip():
        final_desc = comp_base_desc.strip()
    elif cat_desc and str(cat_desc).strip():
        final_desc = cat_desc.strip()
    elif concept_desc and str(concept_desc).strip():
        final_desc = str(concept_desc).strip()
    else:
        final_desc = ""

    is_custom_desc = bool(
        (sel_desc and str(sel_desc).strip())
        or (cond_desc and cond_desc.strip())
        or (offering_desc and str(offering_desc).strip())
        or (comp_base_desc and comp_base_desc.strip())
    )

    effective_asset_id = (visual_profile_assets.get(str(concept.id)) if visual_profile_assets and concept else None) or asset_id or getattr(concept, "default_asset_id", None)

    has_manual_label_edit = bool(
        getattr(selection, "label_override", None)
        and (
            is_manual_target_edit
            or (
                ev_source != "comparison_sync"
                and not (bundle_meta and bundle_meta.get("selected_bundle_tier_display_title"))
            )
        )
    )
    resolved_label = (
        getattr(selection, "label_override", None)
        if has_manual_label_edit
        else (
            (active_conditional_titles or {}).get(concept_id_key)
            or label
            or getattr(offering, "label_override", None)
            or concept.label
        )
    )
    resolved_value = card_val
    resolved_desc = final_desc
    resolved_sort_order = int(getattr(offering, "sort_order", 0) or 0)
    resolved_effect_order = 0
    resolved_icon_hint = (
        str(sel_typed.get("icon_hint")).strip()
        if isinstance(sel_typed, dict) and sel_typed.get("icon_hint")
        else None
    )

    if bundle_meta:
        tier_lbl = str(bundle_meta.get("selected_bundle_tier_label") or "").strip()
        tier_disp_title = str(bundle_meta.get("selected_bundle_tier_display_title") or "").strip()
        tier_disp_desc = str(bundle_meta.get("selected_bundle_tier_display_description") or "").strip()
        if not has_manual_label_edit and tier_disp_title:
            resolved_label = tier_disp_title
        elif bundle_meta.get("has_plan_tiers") and tier_lbl:
            resolved_label = _format_bundle_title_with_tier(resolved_label, tier_lbl)
        if not (sel_desc and str(sel_desc).strip()) and tier_disp_desc:
            resolved_desc = tier_disp_desc
            is_custom_desc = True
        if _is_redundant_tier_value(resolved_value, tier_lbl, resolved_label):
            resolved_value = ""

    if bundle_eff is not None:
        is_promoted_addon = True
        is_pure_default = False
        cost_status = "bundle_included"
        price = None
        resolved_sort_order = int(bundle_eff.get("parent_sort_order", resolved_sort_order) or 0)
        resolved_effect_order = int(bundle_eff.get("effect_sort_order", 0) or 0) + 1
        if bundle_eff.get("icon_hint"):
            resolved_icon_hint = str(bundle_eff["icon_hint"])
        if not is_manual_target_edit:
            if bundle_eff.get("display_title"):
                resolved_label = str(bundle_eff["display_title"]).strip()
            eff_val = bundle_eff.get("display_value")
            resolved_value = str(eff_val).strip() if eff_val is not None else ""
            if bundle_eff.get("display_description"):
                resolved_desc = str(bundle_eff["display_description"]).strip()

    is_custom_selection = bool(
        getattr(selection, "item_kind", None) == "custom"
        or str(getattr(selection, "selection_key", "") or "").startswith("custom:")
    )
    is_bundle_effect_card = bundle_eff is not None
    card_payload = {
        "card_key": f"{getattr(selection, 'id', 'offer')}:{offering.id}:{facet_id or 'parent'}",
        "entitlement_key": str(getattr(selection, "id", f"offer:{offering.id}")),
        "selection_id": getattr(selection, "id", None),
        "offering_id": offering.id,
        "offering_key": getattr(offering, "offering_key", f"custom:{getattr(selection, 'id', 'offer')}"),
        "concept_id": concept.id,
        "concept_key": concept.concept_key,
        "facet_id": facet_id,
        "branch_key": branch_key,
        # Precedence for title/label: Manual Selection override -> Conditional/Bundle title -> Offering/Concept default
        "label": resolved_label,
        "has_manual_override": bool(has_selection_typed or getattr(selection, "label_override", None)),
        "has_manual_value_override": has_selection_value_override,
        "hide_coverage": False if (is_bundle_effect_card and not is_manual_target_edit) else is_limit_hidden,
        "description": resolved_desc,
        "is_custom": is_custom_selection,
        "is_custom_description": is_custom_desc or is_bundle_effect_card,
        "description_override": offering_desc,
        "conditional_description": cond_desc if cond_desc else None,
        "value": resolved_value,
        "typed_value": (
            {**(typed_value if isinstance(typed_value, dict) else {"type": "custom", "display_text": resolved_value}), "hide_limit": True}
            if (is_limit_hidden and not (is_bundle_effect_card and not is_manual_target_edit))
            else typed_value
        ),
        "price": None if is_bundle_effect_card else price,
        "optional_price": None if is_bundle_effect_card else getattr(offering, "optional_price", None),
        "initial_price": None if is_bundle_effect_card else getattr(offering, "optional_price", None),
        "detected_cost": None if is_bundle_effect_card else (getattr(selection, "evidence_snapshot", None) or {}).get("premium_cost"),
        "detected_limit": (getattr(selection, "evidence_snapshot", None) or {}).get("coverage_limit"),
        "asset_id": effective_asset_id,
        "cost_status": cost_status,
        "sort_order": resolved_sort_order,
        "bundle_effect_order": resolved_effect_order,
        "is_detected": is_detected,
        "is_pure_default": is_pure_default,
        "is_addon": is_addon,
        "promoted_to_addon": is_promoted_addon,
        "is_bundle_effect": is_bundle_effect_card,
        "is_extra": bool(
            is_promoted_addon
            or is_bundle_effect_card
            or (bundle_meta and bundle_meta.get("force_box2"))
            or cost_status in {"paid", "bundle_included"}
            or getattr(selection, "item_kind", None) == "extra"
            or (isinstance(price, dict) and to_decimal(price.get("amount") or price.get("value") or 0, ZERO) > ZERO)
        ),
        "group_id": getattr(selection, "package_plan_id", None),
        "display_overrides": getattr(concept, "display_overrides", {}) or {},
        "value_source": (
            "manual"
            if (is_manual_target_edit or has_selection_value_override)
            else (
                "detected"
                if (is_detected or (is_windscreen_concept and bool(resolved_value) and (windscreen_meta or {}).get("source") == "detected"))
                else (
                    "auto_calc"
                    if (is_windscreen_concept and is_active_selection_card and bool(resolved_value) and (windscreen_meta or {}).get("source") == "auto_calc")
                    else None
                )
            )
        ),
        "auto_calc_detail": (
            f"Windscreen2U: {windscreen_meta['matched_label']}"
            if (
                is_windscreen_concept
                and is_active_selection_card
                and bool(resolved_value)
                and not (is_manual_target_edit or has_selection_value_override)
                and not is_detected
                and (windscreen_meta or {}).get("source") == "auto_calc"
                and (windscreen_meta or {}).get("matched_label")
            )
            else None
        ),
    }
    if resolved_icon_hint:
        card_payload["icon_hint"] = resolved_icon_hint
    if bundle_eff is not None:
        card_payload.update(
            {
                "parent_bundle_id": bundle_eff.get("parent_bundle_id"),
                "parent_bundle_name": bundle_eff.get("parent_bundle_name"),
                "bundle_parent_selection_id": bundle_eff.get("parent_selection_id"),
                "bundle_parent_label": bundle_eff.get("parent_bundle_name"),
                "parent_offering_id": bundle_eff.get("parent_offering_id"),
            }
        )
    if bundle_meta:
        card_payload.update(
            {
                "is_bundle": True,
                "has_plan_tiers": bool(bundle_meta.get("has_plan_tiers")),
                "bundle_id": bundle_meta.get("bundle_id"),
                "bundle_name": bundle_meta.get("bundle_name"),
                "selected_bundle_tier_id": bundle_meta.get("selected_bundle_tier_id"),
                "selected_bundle_tier_label": bundle_meta.get("selected_bundle_tier_label"),
                "plan_tier_uncertain": bool(bundle_meta.get("plan_tier_uncertain")),
                "needs_review_reason": bundle_meta.get("needs_review_reason"),
                "available_bundle_tiers": bundle_meta.get("available_bundle_tiers") or [],
            }
        )
    return card_payload



def _expanded_cards(
    selection: Any,
    offering: Any,
    concept: Any,
    facets_by_id: dict[str, Any],
    eval_context: dict | None = None,
    insurer_catalog: list[dict] | None = None,
    active_conditional_descriptions: dict[str, str] | None = None,
    active_conditional_titles: dict[str, str] | None = None,
    active_conditional_values: dict[str, str] | None = None,
    active_conditional_empty_values: set[str] | None = None,
    promoted_addon_concept_ids: set[str] | None = None,
    bundle_card_meta_by_sel_id: dict[str, dict[str, Any]] | None = None,
    bundle_promoted_overrides: dict[str, dict[str, Any]] | None = None,
    company_baseline_descriptions: dict[str, str] | None = None,
    company_baseline_costs: dict[str, str] | None = None,
    visual_profile_assets: dict[str, str] | None = None,
    windscreen_meta: dict[str, Any] | None = None,
) -> list[dict]:
    sel_ovr = getattr(selection, "typed_value_override", None)
    has_val_ovr = bool(
        isinstance(sel_ovr, dict)
        and (
            "display_text" in sel_ovr
            or sel_ovr.get("value") is not None
            or sel_ovr.get("unlimited") is True
            or sel_ovr.get("plan_key")
            or sel_ovr.get("enum_key")
        )
    )
    typed_value = sel_ovr if has_val_ovr else (offering.typed_value or sel_ovr)
    facet_ids = list(offering.presentation_facet_ids or [])
    if not facet_ids:
        return [_card(
            selection=selection,
            offering=offering,
            concept=concept,
            typed_value=typed_value,
            eval_context=eval_context,
            insurer_catalog=insurer_catalog,
            active_conditional_descriptions=active_conditional_descriptions,
            active_conditional_titles=active_conditional_titles,
            active_conditional_values=active_conditional_values,
            active_conditional_empty_values=active_conditional_empty_values,
            promoted_addon_concept_ids=promoted_addon_concept_ids,
            bundle_card_meta_by_sel_id=bundle_card_meta_by_sel_id,
            bundle_promoted_overrides=bundle_promoted_overrides,
            company_baseline_descriptions=company_baseline_descriptions,
            company_baseline_costs=company_baseline_costs,
            visual_profile_assets=visual_profile_assets,
            windscreen_meta=windscreen_meta,
        )]
    cards: list[dict] = []
    for facet_id in facet_ids:
        facet = facets_by_id.get(str(facet_id))
        if not facet or facet.status != "active" or facet.parent_concept_id != concept.id:
            raise RenderContextError("A published presentation facet is unavailable or belongs to another concept.")
        cards.append(_card(
            selection=selection,
            offering=offering,
            concept=concept,
            typed_value=typed_value,
            label=facet.label,
            asset_id=facet.asset_id or concept.default_asset_id,
            facet_id=facet.id,
            eval_context=eval_context,
            insurer_catalog=insurer_catalog,
            active_conditional_descriptions=active_conditional_descriptions,
            active_conditional_titles=active_conditional_titles,
            active_conditional_values=active_conditional_values,
            active_conditional_empty_values=active_conditional_empty_values,
            promoted_addon_concept_ids=promoted_addon_concept_ids,
            bundle_card_meta_by_sel_id=bundle_card_meta_by_sel_id,
            bundle_promoted_overrides=bundle_promoted_overrides,
            company_baseline_descriptions=company_baseline_descriptions,
            company_baseline_costs=company_baseline_costs,
            visual_profile_assets=visual_profile_assets,
            windscreen_meta=windscreen_meta,
        ))
    return cards


def resolve_benefit_cards(
    *,
    selections: list[Any],
    offerings: list[Any],
    concepts: list[Any],
    relations: list[Any],
    facets: list[Any],
    plans: list[Any] | None = None,
    eval_context: dict | None = None,
    insurer_catalog: list[dict] | None = None,
    company_conditions: list[Any] | None = None,
    company_configs: list[Any] | None = None,
    company_bundles: list[Any] | None = None,
    catalog_name: str | None = None,
    visual_profile_assets: dict[str, str] | None = None,
    betterment_policy_context: dict[str, Any] | None = None,
    windscreen_meta: dict[str, Any] | None = None,
    is_towing_excluded: bool = False,
) -> dict[str, list[dict]]:
    """Resolve current and available cards solely from pinned rows and decisions."""
    _global_card = globals().get("_card")
    _global_expanded_cards = globals().get("_expanded_cards")

    retired_concept_ids = {str(getattr(c, "id", "")) for c in concepts if getattr(c, "status", "active") == "retired"}
    concepts_by_id = {k: v for k, v in _index(concepts).items() if k not in retired_concept_ids}
    current = [item for item in selections if item.state == "current" and str(item.concept_id or "") not in retired_concept_ids]

    offerings_by_id = _index(offerings)
    plans_by_id = _index(plans or [])

    # Dynamic conditional upgrades from company rules (sort wildcard rules first so specific plan filters win)
    active_concept_ids = {str(item.concept_id) for item in current if item.concept_id}
    active_concept_keys = {
        str(getattr(concepts_by_id.get(str(item.concept_id)), "concept_key", "") or "")
        for item in current
        if item.concept_id and str(item.concept_id) in concepts_by_id
    }
    concept_id_by_key = {
        str(getattr(c, "concept_key", "")): str(c.id)
        for c in concepts_by_id.values()
        if getattr(c, "concept_key", None)
    }
    active_conditional_descriptions: dict[str, str] = {}
    active_conditional_titles: dict[str, str] = {}
    active_conditional_values: dict[str, str] = {}
    active_conditional_empty_values: set[str] = set()
    promoted_addon_concept_ids: set[str] = set()
    hidden_concept_ids: set[str] = set()

    # Bundled Benefits ("Mystery Box") evaluation takes precedence over legacy 1-to-1 conditions
    from app.services.bundle_plan_matcher import bundle_matches_catalog, match_bundle_for_selection, resolve_bundle_tier

    bundle_card_meta_by_sel_id: dict[str, dict[str, Any]] = {}
    bundle_promoted_overrides: dict[str, dict[str, Any]] = {}
    bundle_handled_target_ids: set[str] = set()
    active_bundle_ids: set[str] = set()
    if company_bundles:
        for sel in current:
            off_obj = offerings_by_id.get(str(getattr(sel, "catalog_offering_id", "") or ""))
            conc_obj = concepts_by_id.get(str(getattr(sel, "concept_id", "") or ""))
            matched_bundle = match_bundle_for_selection(
                sel,
                off_obj,
                conc_obj,
                company_bundles,
                catalog_name=catalog_name,
            )
            if matched_bundle is None:
                continue
            active_bundle_ids.add(str(matched_bundle.id))
            tier, is_uncertain = resolve_bundle_tier(matched_bundle, selection=sel, offering=off_obj)
            sorted_tiers = sorted(
                list(getattr(matched_bundle, "tiers", None) or []),
                key=lambda t: (int(getattr(t, "sort_order", 0) or 0), str(getattr(t, "tier_key", "") or "")),
            )
            tiers_summary = [
                {
                    "id": str(t.id),
                    "tier_key": str(t.tier_key),
                    "label": str(t.label),
                    "display_title": getattr(t, "display_title", None),
                    "display_description": getattr(t, "display_description", None),
                    "is_default_fallback": bool(getattr(t, "is_default_fallback", False)),
                    "effects": [
                        {
                            "target_concept_id": str(getattr(eff, "target_concept_id", "") or ""),
                            "effect_type": str(getattr(eff, "effect_type", "upgrade_to_box2") or "upgrade_to_box2"),
                            "display_title": getattr(eff, "display_title", None),
                            "display_value": getattr(eff, "display_value", None),
                            "display_description": getattr(eff, "display_description", None),
                            "icon_hint": getattr(eff, "icon_hint", None),
                        }
                        for eff in sorted(
                            list(getattr(t, "effects", None) or []),
                            key=lambda eff: (int(getattr(eff, "sort_order", 0) or 0), str(getattr(eff, "id", ""))),
                        )
                    ],
                }
                for t in sorted_tiers
            ]
            ev_snap = getattr(sel, "evidence_snapshot", None)
            if not isinstance(ev_snap, dict):
                ev_snap = {}
            sel_key_id = str(getattr(sel, "id", None) or getattr(sel, "selection_key", "") or "")
            if sel_key_id:
                bundle_card_meta_by_sel_id[sel_key_id] = {
                    "is_bundle": True,
                    "has_plan_tiers": bool(getattr(matched_bundle, "has_plan_tiers", False)),
                    "force_box2": bool(getattr(matched_bundle, "force_box2", True)),
                    "bundle_id": str(matched_bundle.id),
                    "bundle_key": str(getattr(matched_bundle, "bundle_key", "") or ""),
                    "bundle_name": str(matched_bundle.name),
                    "selected_bundle_tier_id": str(tier.id) if tier else None,
                    "selected_bundle_tier_label": str(tier.label) if tier else None,
                    "selected_bundle_tier_display_title": getattr(tier, "display_title", None) if tier else None,
                    "selected_bundle_tier_display_description": getattr(tier, "display_description", None) if tier else None,
                    "plan_tier_uncertain": bool(is_uncertain),
                    "needs_review_reason": ev_snap.get("needs_review_reason")
                    or (
                        f"Plan level not detected on {matched_bundle.name} — defaulted to {tier.label}. Please verify."
                        if (is_uncertain and tier)
                        else None
                    ),
                    "available_bundle_tiers": tiers_summary,
                }
            parent_sort_order = int(
                getattr(off_obj, "sort_order", None)
                if getattr(off_obj, "sort_order", None) is not None
                else (getattr(sel, "sort_order", 0) or 0)
            )
            if tier is not None:
                sorted_effects = sorted(
                    list(getattr(tier, "effects", None) or []),
                    key=lambda eff: (int(getattr(eff, "sort_order", 0) or 0), str(getattr(eff, "id", ""))),
                )
                for eff in sorted_effects:
                    t_cid = str(getattr(eff, "target_concept_id", "") or "")
                    if not t_cid:
                        continue
                    bundle_handled_target_ids.add(t_cid)
                    eff_type = str(getattr(eff, "effect_type", "upgrade_to_box2") or "upgrade_to_box2")
                    if eff_type == "hide_from_box1":
                        hidden_concept_ids.add(t_cid)
                    else:
                        promoted_addon_concept_ids.add(t_cid)
                        bundle_promoted_overrides[t_cid] = {
                            "effect_type": eff_type,
                            "target_concept_id": t_cid,
                            "display_title": getattr(eff, "display_title", None),
                            "display_value": getattr(eff, "display_value", None),
                            "display_description": getattr(eff, "display_description", None),
                            "icon_hint": getattr(eff, "icon_hint", None),
                            "parent_bundle_id": str(matched_bundle.id),
                            "parent_bundle_name": str(matched_bundle.name),
                            "parent_selection_id": sel_key_id or None,
                            "parent_offering_id": str(getattr(sel, "catalog_offering_id", "") or "") or None,
                            "parent_sort_order": parent_sort_order,
                            "effect_sort_order": int(getattr(eff, "sort_order", 0) or 0),
                        }

    def _plan_filter_matches(plan_filter_raw: str, trig_sels: list[Any]) -> bool:
        filter_term = str(plan_filter_raw).strip().lower()
        norm_filter = re.sub(r"[-_]+", " ", filter_term).strip()
        m_plan = re.fullmatch(r"(?:plan|tier|pakej|p)?\s*([0-9]+|[a-z])\b", norm_filter)
        for s in trig_sels:
            off_obj = offerings_by_id.get(str(getattr(s, "catalog_offering_id", "") or ""))
            plan_obj = plans_by_id.get(str(getattr(s, "package_plan_id", "") or ""))
            ev_snap = getattr(s, "evidence_snapshot", None) if isinstance(getattr(s, "evidence_snapshot", None), dict) else {}
            cov = str(getattr(s, "coverage_limit", "") or ev_snap.get("coverage_limit") or "").lower()
            ext_lbl = str(ev_snap.get("extracted_label") or "").lower()
            ext_plan = str(ev_snap.get("plan_tier") or "").lower()
            ext_raw = str(ev_snap.get("raw_text") or "").lower()
            lbl = str(getattr(s, "label_override", "") or getattr(off_obj, "label_override", "") or "").lower()
            off_k = str(getattr(off_obj, "offering_key", "") or getattr(s, "selection_key", "") or "").lower()
            plan = str(getattr(s, "package_plan_id", "") or getattr(plan_obj, "name", "") or getattr(plan_obj, "plan_key", "") or "").lower()
            tv = getattr(s, "typed_value_override", None) or getattr(off_obj, "typed_value", None) or {}
            plan_k = str(tv.get("plan_key", "") if isinstance(tv, dict) else "").lower()
            disp = str((tv.get("display_text") or tv.get("value") or "") if isinstance(tv, dict) else "").lower()
            raw_combined = f"{cov} {ext_lbl} {ext_plan} {ext_raw} {lbl} {off_k} {plan} {plan_k} {disp}"
            # Strip range strings like "1-4" or "1 - 4" so unpicked ranges never false-match a specific plan
            range_free = re.sub(r"\b\d+\s*[-–/]\s*\d+\b", " ", raw_combined)
            combined_haystack = re.sub(r"\s+", " ", range_free.replace("_", " ").replace("-", " ")).strip()
            if m_plan:
                tok = re.escape(m_plan.group(1))
                if re.search(rf"\b(?:(?:plan|tier|pakej)\s*)?{tok}\b|\bp{tok}\b", combined_haystack):
                    return True
            else:
                if re.search(rf"\b{re.escape(filter_term)}\b", range_free) or re.search(rf"\b{re.escape(norm_filter)}\b", combined_haystack):
                    return True
        return False

    sorted_conditions = sorted(
        company_conditions or [],
        key=lambda c: (1 if (getattr(c, "trigger_plan_filter", None) and str(getattr(c, "trigger_plan_filter", "")).strip()) else 0),
    )
    for cond in sorted_conditions:
        if not getattr(cond, "is_active", True):
            continue
        raw_trig = str(getattr(cond, "trigger_concept_id", "") or "")
        trig_id = concept_id_by_key.get(raw_trig, raw_trig)
        if trig_id in active_concept_ids or raw_trig in active_concept_keys:
            plan_filter = getattr(cond, "trigger_plan_filter", None)
            if not plan_filter or not str(plan_filter).strip():
                matched = True
            else:
                trig_sels = [s for s in current if str(s.concept_id) == trig_id]
                matched = _plan_filter_matches(str(plan_filter), trig_sels)
            if matched:
                raw_target = str(getattr(cond, "target_concept_id", "") or "")
                target_id = concept_id_by_key.get(raw_target, raw_target)
                if target_id in bundle_handled_target_ids:
                    continue
                action = getattr(cond, "action_type", "replace_description") or "replace_description"
                if action == "hide_target" or getattr(cond, "replacement_description", "") == "__HIDE__":
                    hidden_concept_ids.add(target_id)
                else:
                    if action == "promote_to_addon":
                        promoted_addon_concept_ids.add(target_id)
                    if cond.replacement_description is not None:
                        active_conditional_descriptions[target_id] = cond.replacement_description
                    rep_title = getattr(cond, "replacement_title", None)
                    if rep_title and str(rep_title).strip():
                        active_conditional_titles[target_id] = str(rep_title).strip()
                    rep_val = getattr(cond, "replacement_value", None)
                    if rep_val is not None and str(rep_val).strip():
                        active_conditional_values[target_id] = str(rep_val).strip()
                        active_conditional_empty_values.discard(target_id)
                    elif action == "promote_to_addon":
                        active_conditional_values.pop(target_id, None)
                        active_conditional_empty_values.add(target_id)

    company_baseline_descriptions: dict[str, str] = {
        str(cfg.concept_id): cfg.baseline_description
        for cfg in (company_configs or [])
        if getattr(cfg, "concept_id", None) and getattr(cfg, "baseline_description", None) and str(cfg.baseline_description).strip()
    }

    company_baseline_costs: dict[str, str] = {
        str(cfg.concept_id): cfg.baseline_cost
        for cfg in (company_configs or [])
        if getattr(cfg, "concept_id", None) and getattr(cfg, "baseline_cost", None) and str(cfg.baseline_cost).strip()
    }

    disabled_concept_ids: set[str] = {
        str(cfg.concept_id)
        for cfg in (company_configs or [])
        if getattr(cfg, "concept_id", None) and getattr(cfg, "is_enabled", True) is False
    }

    def _card(**kwargs):
        kwargs["eval_context"] = eval_context
        kwargs["insurer_catalog"] = insurer_catalog
        kwargs["active_conditional_descriptions"] = active_conditional_descriptions
        kwargs["active_conditional_titles"] = active_conditional_titles
        kwargs["active_conditional_values"] = active_conditional_values
        kwargs["active_conditional_empty_values"] = active_conditional_empty_values
        kwargs["promoted_addon_concept_ids"] = promoted_addon_concept_ids
        kwargs["bundle_card_meta_by_sel_id"] = bundle_card_meta_by_sel_id
        kwargs["bundle_promoted_overrides"] = bundle_promoted_overrides
        kwargs["company_baseline_descriptions"] = company_baseline_descriptions
        kwargs["company_baseline_costs"] = company_baseline_costs
        kwargs["windscreen_meta"] = windscreen_meta
        if "visual_profile_assets" not in kwargs:
            kwargs["visual_profile_assets"] = visual_profile_assets
        assert _global_card is not None
        return _global_card(**kwargs)

    def _expanded_cards(selection, offering, concept, facets_by_id, visual_profile_assets=visual_profile_assets):
        assert _global_expanded_cards is not None
        return _global_expanded_cards(
            selection,
            offering,
            concept,
            facets_by_id,
            eval_context=eval_context,
            insurer_catalog=insurer_catalog,
            active_conditional_descriptions=active_conditional_descriptions,
            active_conditional_titles=active_conditional_titles,
            active_conditional_values=active_conditional_values,
            active_conditional_empty_values=active_conditional_empty_values,
            promoted_addon_concept_ids=promoted_addon_concept_ids,
            bundle_card_meta_by_sel_id=bundle_card_meta_by_sel_id,
            bundle_promoted_overrides=bundle_promoted_overrides,
            company_baseline_descriptions=company_baseline_descriptions,
            company_baseline_costs=company_baseline_costs,
            visual_profile_assets=visual_profile_assets,
            windscreen_meta=windscreen_meta,
        )

    offerings_by_id = _index(offerings)
    facets_by_id = _index(facets)
    removed_offering_ids = {
        str(item.catalog_offering_id)
        for item in selections
        if item.catalog_offering_id and item.state == "removed"
    }
    removed_concepts = {
        str(item.concept_id)
        for item in selections
        if item.concept_id and item.state == "removed"
    }
    selected_offering_ids = {
        str(item.catalog_offering_id)
        for item in selections
        if item.catalog_offering_id and item.state in {"current", "superseded", "removed"}
    }
    current_by_concept: dict[str, list[Any]] = {}
    for item in current:
        concept_id = str(item.concept_id or "")
        current_by_concept.setdefault(concept_id, []).append(item)
    duplicates = [key for key, items in current_by_concept.items() if key and len(items) > 1]
    if duplicates:
        raise RenderContextError("A benefit concept has more than one current selection.")

    current_cards: list[dict] = []
    for item in sorted(current, key=lambda row: (int(row.sort_order or 0), str(row.selection_key))):
        if item.item_kind == "custom":
            if item.concept_id and str(item.concept_id) in retired_concept_ids:
                continue
            concept = concepts_by_id.get(str(item.concept_id))
            concept = concept or type("CustomConcept", (), {
                "id": item.concept_id or f"custom:{item.id}", "concept_key": item.selection_key,
                "label": item.label_override or "Custom benefit", "default_asset_id": None,
            })()
            pseudo = type("CustomOffering", (), {
                "id": f"custom:{item.id}", "label_override": item.label_override,
                "typed_value": item.typed_value_override, "sort_order": item.sort_order,
                "optional_price": item.price,
                "presentation_facet_ids": [],
            })()
            current_cards.append(_card(selection=item, offering=pseudo, concept=concept, typed_value=item.typed_value_override, visual_profile_assets=visual_profile_assets))
            continue
        offering = offerings_by_id.get(str(item.catalog_offering_id))
        if not offering or offering.status not in {"active", "compatibility"}:
            concept = concepts_by_id.get(str(item.concept_id))
            if not concept:
                continue
            pseudo = type("FallbackOffering", (), {
                "id": str(item.catalog_offering_id or item.id),
                "label_override": item.label_override,
                "typed_value": item.typed_value_override,
                "sort_order": item.sort_order,
                "optional_price": item.price,
                "presentation_facet_ids": [],
            })()
            current_cards.append(_card(selection=item, offering=pseudo, concept=concept, typed_value=item.typed_value_override, visual_profile_assets=visual_profile_assets))
            continue
        concept = concepts_by_id.get(str(offering.concept_id))
        if not concept:
            continue
        current_cards.extend(_expanded_cards(item, offering, concept, facets_by_id, visual_profile_assets=visual_profile_assets))

    outgoing: dict[str, list[Any]] = {}
    for item in relations:
        if item.relation_kind == "replaces":
            outgoing.setdefault(str(item.from_offering_id), []).append(item)
    offered_ids: set[str] = set()
    available_cards: list[dict] = []

    available_selected = [item for item in selections if item.state == "available_addon"]
    available_selected_by_offering = {str(item.catalog_offering_id): item for item in available_selected if item.catalog_offering_id}
    available_selected_by_concept = {str(item.concept_id): item for item in available_selected if item.concept_id}

    for item in current:
        if not item.catalog_offering_id:
            continue
        edges = sorted(outgoing.get(str(item.catalog_offering_id), []), key=lambda edge: (int(edge.sort_order or 0), str(edge.branch_key or ""), str(edge.to_offering_id)))
        for edge in edges:
            target = offerings_by_id.get(str(edge.to_offering_id))
            if not target or target.status not in {"active", "compatibility"} or target.id in selected_offering_ids or target.id in offered_ids or target.id in removed_offering_ids or str(target.concept_id) in removed_concepts or str(target.concept_id) in disabled_concept_ids:
                continue
            concept = concepts_by_id.get(str(target.concept_id))
            if not concept:
                continue
            matching_sel = available_selected_by_offering.get(str(target.id)) or available_selected_by_concept.get(str(target.concept_id))
            ucard = _card(
                selection=matching_sel,
                offering=target,
                concept=concept,
                typed_value=(matching_sel.typed_value_override if matching_sel else None) or target.typed_value,
                branch_key=edge.branch_key,
                visual_profile_assets=visual_profile_assets,
            )
            ucard["is_upgrade_edge"] = True
            available_cards.append(ucard)
            offered_ids.add(target.id)

        # Also support same-concept upgrade options without requiring an explicit edge
        if item.concept_id:
            same_concept_upgrades = [
                off for off in offerings
                if str(off.concept_id) == str(item.concept_id)
                and off.id != item.catalog_offering_id
                and off.id not in selected_offering_ids
                and off.id not in offered_ids
                and off.id not in removed_offering_ids
                and str(off.concept_id) not in removed_concepts
                and str(off.concept_id) not in disabled_concept_ids
                and off.status in {"active", "compatibility"}
                and (off.offering_kind in {"upgrade", "optional"} or getattr(off, "role", None) in {"addon_option", "bundle_component"})
            ]
            for off in sorted(same_concept_upgrades, key=lambda row: (int(row.sort_order or 0), str(row.offering_key))):
                concept = concepts_by_id.get(str(off.concept_id))
                if concept:
                    matching_sel = available_selected_by_offering.get(str(off.id)) or available_selected_by_concept.get(str(off.concept_id))
                    ucard = _card(
                        selection=matching_sel,
                        offering=off,
                        concept=concept,
                        typed_value=(matching_sel.typed_value_override if matching_sel else None) or off.typed_value,
                        branch_key=getattr(off, "branch_key", None),
                        visual_profile_assets=visual_profile_assets,
                    )
                    ucard["is_upgrade_edge"] = True
                    available_cards.append(ucard)
                    offered_ids.add(off.id)

    active_concepts = {str(item.concept_id) for item in current if item.concept_id}
    optionals_by_concept: dict[str, list[Any]] = {}
    for item in offerings:
        is_optional = (
            getattr(item, "offering_kind", None) == "optional"
            or getattr(item, "role", None) in {"addon_option", "bundle_component"}
        )
        if is_optional and item.status in {"active", "compatibility"}:
            optionals_by_concept.setdefault(str(item.concept_id), []).append(item)
    for concept_id, items in optionals_by_concept.items():
        if concept_id in active_concepts or concept_id in removed_concepts or concept_id in disabled_concept_ids or any(str(item.id) in offered_ids for item in items):
            continue
        first = min(items, key=lambda item: (int(item.sort_order or 0), str(item.offering_key)))
        concept = concepts_by_id.get(concept_id)
        if concept and str(first.id) not in selected_offering_ids and str(first.id) not in offered_ids and str(first.id) not in removed_offering_ids:
            matching_sel = available_selected_by_offering.get(str(first.id)) or available_selected_by_concept.get(concept_id)
            available_cards.append(_card(
                selection=matching_sel,
                offering=first,
                concept=concept,
                typed_value=(matching_sel.typed_value_override if matching_sel else None) or first.typed_value,
                visual_profile_assets=visual_profile_assets,
            ))
            offered_ids.add(first.id)

    for item in sorted(available_selected, key=lambda row: (int(row.sort_order or 0), str(row.selection_key))):
        is_freeform_custom = (
            getattr(item, "item_kind", None) == "custom"
            and str(getattr(item, "selection_key", "") or "").startswith("custom:")
        )
        if not is_freeform_custom and item.concept_id and (str(item.concept_id) in active_concepts or str(item.concept_id) in removed_concepts or str(item.concept_id) in disabled_concept_ids):
            continue
        if getattr(item, "item_kind", None) == "custom":
            concept = concepts_by_id.get(str(item.concept_id))
            concept = concept or type("CustomConcept", (), {
                "id": item.concept_id or f"custom:{item.id}", "concept_key": item.selection_key,
                "label": item.label_override or "Custom benefit", "default_asset_id": None,
            })()
            pseudo = type("CustomOffering", (), {
                "id": f"custom:{item.id}", "label_override": item.label_override,
                "typed_value": item.typed_value_override, "sort_order": item.sort_order,
                "optional_price": item.price,
                "presentation_facet_ids": [],
            })()
            available_cards.append(_card(selection=item, offering=pseudo, concept=concept, typed_value=item.typed_value_override, visual_profile_assets=visual_profile_assets))
            continue
        offering = offerings_by_id.get(str(item.catalog_offering_id))
        if not offering or offering.id in offered_ids or str(offering.concept_id) in disabled_concept_ids:
            continue
        concept = concepts_by_id.get(str(offering.concept_id))
        if concept:
            available_cards.append(_card(selection=item, offering=offering, concept=concept, typed_value=item.typed_value_override or offering.typed_value, visual_profile_assets=visual_profile_assets))
            offered_ids.add(offering.id)


    if hidden_concept_ids:
        current_cards = [card for card in current_cards if str(card.get("concept_id") or "") not in hidden_concept_ids]
        available_cards = [card for card in available_cards if str(card.get("concept_id") or "") not in hidden_concept_ids]

    def _dedupe_legacy_accidental_death(cards: list[dict]) -> list[dict]:
        has_pa_coverage = any(str(card.get("concept_key") or "") == "pa-coverage" for card in cards)
        if not has_pa_coverage:
            return cards
        return [
            card
            for card in cards
            if not (
                str(card.get("concept_key") or "") == "accidental-death"
                and card.get("price") is None
                and not card.get("has_manual_override")
                and str(card.get("cost_status") or "included") in {"included", "foc", ""}
            )
        ]

    current_cards = _dedupe_legacy_accidental_death(current_cards)

    # Emit any unlocked bundle Box 2 cards whose target concept wasn't already present in current selections
    # (e.g. `add_to_box2` extras like Key Replacement, or Towing if base Towing wasn't seeded)
    emitted_current_cids = {str(card.get("concept_id") or "") for card in current_cards}
    for t_cid, eff_spec in bundle_promoted_overrides.items():
        if t_cid in emitted_current_cids or t_cid in hidden_concept_ids:
            continue
        t_concept = concepts_by_id.get(t_cid)
        if not t_concept:
            continue
        eff_asset = (visual_profile_assets.get(t_cid) if visual_profile_assets else None) or getattr(t_concept, "default_asset_id", None)
        eff_val = str(eff_spec.get("display_value") or "").strip() if eff_spec.get("display_value") is not None else ""
        synth_card = {
            "card_key": f"bundle_eff:{eff_spec['parent_bundle_id']}:{t_cid}",
            "entitlement_key": f"bundle_eff:{eff_spec['parent_bundle_id']}:{t_cid}",
            "selection_id": None,
            "offering_id": f"bundle_eff:{t_cid}",
            "offering_key": f"bundle_eff:{t_cid}",
            "concept_id": t_concept.id,
            "concept_key": t_concept.concept_key,
            "facet_id": None,
            "branch_key": None,
            "label": str(eff_spec.get("display_title") or t_concept.label).strip(),
            "has_manual_override": False,
            "has_manual_value_override": False,
            "hide_coverage": False,
            "description": str(eff_spec.get("display_description") or getattr(t_concept, "description", None) or "").strip(),
            "is_custom_description": True,
            "description_override": None,
            "conditional_description": None,
            "value": eff_val,
            "typed_value": None,
            "price": None,
            "optional_price": None,
            "initial_price": None,
            "detected_cost": None,
            "detected_limit": None,
            "asset_id": eff_asset,
            "cost_status": "bundle_included",
            "sort_order": int(eff_spec.get("parent_sort_order", 0) or 0),
            "bundle_effect_order": int(eff_spec.get("effect_sort_order", 0) or 0) + 1,
            "is_detected": True,
            "is_pure_default": False,
            "is_addon": True,
            "promoted_to_addon": True,
            "is_bundle_effect": True,
            "is_extra": True,
            "parent_bundle_id": eff_spec.get("parent_bundle_id"),
            "parent_bundle_name": eff_spec.get("parent_bundle_name"),
            "bundle_parent_selection_id": eff_spec.get("parent_selection_id"),
            "bundle_parent_label": eff_spec.get("parent_bundle_name"),
            "parent_offering_id": eff_spec.get("parent_offering_id"),
            "group_id": None,
            "display_overrides": getattr(t_concept, "display_overrides", {}) or {},
        }
        if eff_spec.get("icon_hint"):
            synth_card["icon_hint"] = str(eff_spec["icon_hint"])
        current_cards.append(synth_card)
        emitted_current_cids.add(t_cid)

    current_cards = _dedupe_legacy_accidental_death(current_cards)

    all_sel_by_id = {str(getattr(s, "id", "") or ""): s for s in selections if getattr(s, "id", None)}

    def _is_custom_card(card: dict) -> bool:
        if card.get("is_custom") is True:
            return True
        for k in ("offering_id", "offering_key", "concept_key", "card_key"):
            raw_v = str(card.get(k) or "")
            if raw_v.startswith("custom:"):
                return True
        if ":custom:" in str(card.get("card_key") or ""):
            return True
        sid = str(card.get("selection_id") or "")
        sel_obj = all_sel_by_id.get(sid)
        if sel_obj is not None and (
            getattr(sel_obj, "item_kind", None) == "custom"
            or str(getattr(sel_obj, "selection_key", "") or "").startswith("custom:")
        ):
            return True
        return False

    # Age- and insurer-driven Betterment Waiver placement (DB policy_rules + tracked/draft vehicle age)
    if betterment_policy_context is not None:
        from app.domain.benefits import benefit_auto_coverage_domain

        def _is_bet_card_or_concept(concept_key: str | None, label: str | None) -> bool:
            return benefit_auto_coverage_domain(concept_key, label) == "betterment"

        sel_by_id = all_sel_by_id

        def _is_explicit_bet_card(card_dict: dict) -> bool:
            if _is_custom_card(card_dict):
                return True
            sid = str(card_dict.get("selection_id") or "")
            sel_obj = sel_by_id.get(sid)
            if sel_obj is None:
                return False
            if str(getattr(sel_obj, "selection_key", "") or "").startswith("custom:"):
                return True
            ev = getattr(sel_obj, "evidence_snapshot", None)
            if isinstance(ev, dict):
                src = str(ev.get("source") or "").strip().lower()
                if ev.get("manually_edited") is True or src == "manual":
                    return True
            return False

        def _is_purchased_or_active_bet_card(card_dict: dict) -> bool:
            if _is_explicit_bet_card(card_dict):
                return True
            sid = str(card_dict.get("selection_id") or "")
            sel_obj = sel_by_id.get(sid)
            if sel_obj is None:
                return False
            if getattr(sel_obj, "state", None) != "current":
                return False
            if getattr(sel_obj, "cost_status", None) == "paid" or getattr(sel_obj, "source_line_id", None):
                return True
            ev = getattr(sel_obj, "evidence_snapshot", None)
            if isinstance(ev, dict):
                src = str(ev.get("source") or "").strip().lower()
                if src in {"extracted_addon", "extracted_upgrade", "extraction", "extracted", "comparison_sync", "gemini_multimodal"}:
                    return True
            return False

        bet_concept = next(
            (
                c for c in concepts_by_id.values()
                if _is_bet_card_or_concept(getattr(c, "concept_key", None), getattr(c, "label", None))
            ),
            None,
        )
        bet_cid = str(bet_concept.id) if bet_concept else ""
        bet_removed = bool(bet_cid and bet_cid in removed_concepts)
        bet_disabled = bool(bet_cid and bet_cid in disabled_concept_ids)
        placement = str(betterment_policy_context.get("placement") or "")
        pol_val = str(betterment_policy_context.get("display_value") or "").strip()
        pol_desc = str(betterment_policy_context.get("description") or "").strip()

        if placement == "hidden":
            current_cards = [
                c for c in current_cards
                if not _is_bet_card_or_concept(c.get("concept_key"), c.get("label")) or _is_explicit_bet_card(c)
            ]
            available_cards = [
                c for c in available_cards
                if not _is_bet_card_or_concept(c.get("concept_key"), c.get("label")) or _is_explicit_bet_card(c)
            ]
        elif placement == "box1_free":
            has_explicit_addon_move = any(
                _is_bet_card_or_concept(c.get("concept_key"), c.get("label")) and _is_explicit_bet_card(c)
                for c in available_cards
            )
            available_cards = [
                c for c in available_cards
                if not _is_bet_card_or_concept(c.get("concept_key"), c.get("label")) or _is_explicit_bet_card(c)
            ]
            existing_bet_cur = next(
                (c for c in current_cards if _is_bet_card_or_concept(c.get("concept_key"), c.get("label"))),
                None,
            )
            if existing_bet_cur is not None:
                if not _is_explicit_bet_card(existing_bet_cur) or not existing_bet_cur.get("has_manual_value_override"):
                    if not existing_bet_cur.get("has_manual_value_override"):
                        existing_bet_cur["value"] = ""
                    if not _is_explicit_bet_card(existing_bet_cur):
                        existing_bet_cur["cost_status"] = "included"
                        existing_bet_cur["is_addon"] = False
                        existing_bet_cur["is_extra"] = False
                        existing_bet_cur["is_pure_default"] = True
                        existing_bet_cur["price"] = None
                        existing_bet_cur["optional_price"] = None
                        if pol_desc and not existing_bet_cur.get("is_custom_description"):
                            existing_bet_cur["description"] = pol_desc
            elif bet_concept is not None and not bet_removed and not bet_disabled and not has_explicit_addon_move:
                bet_offering = next(
                    (
                        o for o in offerings
                        if str(o.concept_id) == bet_cid and getattr(o, "status", "active") in {"active", "compatibility"}
                    ),
                    None,
                )
                synth_offering = bet_offering or type(
                    "PolicyBettermentOffering",
                    (),
                    {
                        "id": f"policy:{bet_cid}",
                        "offering_key": "betterment-protection",
                        "concept_id": bet_concept.id,
                        "role": "included",
                        "offering_kind": "base",
                        "label_override": None,
                        "description_override": pol_desc or None,
                        "typed_value": None,
                        "display_value": None,
                        "optional_price": None,
                        "sort_order": int(getattr(bet_concept, "sort_order", 40) or 40),
                        "presentation_facet_ids": [],
                    },
                )()
                bet_card = _card(
                    selection=None,
                    offering=synth_offering,
                    concept=bet_concept,
                    typed_value=None,
                    visual_profile_assets=visual_profile_assets,
                )
                bet_card["cost_status"] = "included"
                bet_card["is_addon"] = False
                bet_card["is_extra"] = False
                bet_card["is_pure_default"] = True
                bet_card["price"] = None
                bet_card["optional_price"] = None
                bet_card["value"] = ""
                if pol_desc:
                    bet_card["description"] = pol_desc
                current_cards.append(bet_card)
        elif placement == "box2_optional":
            kept_current: list[dict] = []
            demoted_to_addon: list[dict] = []
            for c in current_cards:
                if not _is_bet_card_or_concept(c.get("concept_key"), c.get("label")):
                    kept_current.append(c)
                    continue
                sel_obj = sel_by_id.get(str(c.get("selection_id") or ""))
                if sel_obj is not None and str(getattr(sel_obj, "selection_key", "") or "").startswith("custom:"):
                    kept_current.append(c)
                    continue
                if _is_purchased_or_active_bet_card(c):
                    c["cost_status"] = "paid"
                    c["is_addon"] = True
                    c["is_extra"] = True
                    c["is_pure_default"] = False
                    if not c.get("has_manual_value_override"):
                        c["value"] = ""
                    if pol_desc and not c.get("is_custom_description"):
                        c["description"] = pol_desc
                    kept_current.append(c)
                else:
                    c["cost_status"] = "paid"
                    c["is_addon"] = True
                    c["is_extra"] = False
                    c["is_pure_default"] = False
                    if not c.get("has_manual_value_override"):
                        c["value"] = ""
                    if pol_desc and not c.get("is_custom_description"):
                        c["description"] = pol_desc
                    demoted_to_addon.append(c)
            current_cards = kept_current

            has_bet_in_current = any(_is_bet_card_or_concept(c.get("concept_key"), c.get("label")) for c in current_cards)
            if not has_bet_in_current:
                for dc in demoted_to_addon:
                    if not any(_is_bet_card_or_concept(c.get("concept_key"), c.get("label")) for c in available_cards):
                        available_cards.append(dc)
                has_bet_in_avail = any(_is_bet_card_or_concept(c.get("concept_key"), c.get("label")) for c in available_cards)
                if not has_bet_in_avail and bet_concept is not None and not bet_removed and not bet_disabled:
                    bet_offering = next(
                        (
                            o for o in offerings
                            if str(o.concept_id) == bet_cid
                            and getattr(o, "status", "active") in {"active", "compatibility"}
                            and (getattr(o, "offering_kind", None) in {"optional", "upgrade"} or getattr(o, "role", None) in {"addon_option", "bundle_component"})
                        ),
                        None,
                    ) or next(
                        (
                            o for o in offerings
                            if str(o.concept_id) == bet_cid and getattr(o, "status", "active") in {"active", "compatibility"}
                        ),
                        None,
                    )
                    synth_offering = bet_offering or type(
                        "PolicyBettermentOffering",
                        (),
                        {
                            "id": f"policy:{bet_cid}",
                            "offering_key": "betterment-protection",
                            "concept_id": bet_concept.id,
                            "role": "addon_option",
                            "offering_kind": "optional",
                            "label_override": None,
                            "description_override": pol_desc or None,
                            "typed_value": None,
                            "display_value": None,
                            "optional_price": None,
                            "sort_order": int(getattr(bet_concept, "sort_order", 40) or 40),
                            "presentation_facet_ids": [],
                        },
                    )()
                    bet_card = _card(
                        selection=None,
                        offering=synth_offering,
                        concept=bet_concept,
                        typed_value=None,
                        visual_profile_assets=visual_profile_assets,
                    )
                    bet_card["cost_status"] = "paid"
                    bet_card["is_addon"] = True
                    bet_card["is_extra"] = False
                    bet_card["is_pure_default"] = False
                    bet_card["value"] = ""
                    if pol_desc:
                        bet_card["description"] = pol_desc
                    available_cards.append(bet_card)

            for c in available_cards:
                if _is_bet_card_or_concept(c.get("concept_key"), c.get("label")) and not _is_explicit_bet_card(c):
                    if not c.get("has_manual_value_override"):
                        c["value"] = ""
                    if pol_desc and not c.get("is_custom_description"):
                        c["description"] = pol_desc

    # Emit unchecked Box 2 preview cards for bundle effects marked show_unchecked_in_box2
    # whenever their parent bundle is currently unselected in available_cards.
    if company_bundles:
        avail_card_by_cid: dict[str, dict] = {}
        for av_card in available_cards:
            if av_card.get("is_bundle_preview"):
                continue
            av_cid = str(av_card.get("concept_id") or "")
            if av_cid and av_cid not in avail_card_by_cid:
                avail_card_by_cid[av_cid] = av_card
        emitted_preview_cids: set[str] = set()
        for bundle in company_bundles:
            if not getattr(bundle, "is_active", True):
                continue
            if str(bundle.id) in active_bundle_ids:
                continue
            if not bundle_matches_catalog(bundle, catalog_name):
                continue
            trigger_cids = [str(getattr(bundle, "primary_concept_id", "") or "")] + [
                str(cid) for cid in (getattr(bundle, "trigger_concept_ids", None) or []) if cid
            ]
            parent_card = next(
                (avail_card_by_cid[tcid] for tcid in trigger_cids if tcid and tcid in avail_card_by_cid),
                None,
            )
            if parent_card is None:
                continue
            sorted_tiers = sorted(
                list(getattr(bundle, "tiers", None) or []),
                key=lambda t: (int(getattr(t, "sort_order", 0) or 0), str(getattr(t, "tier_key", "") or "")),
            )
            for tier in sorted_tiers:
                sorted_effects = sorted(
                    list(getattr(tier, "effects", None) or []),
                    key=lambda eff: (int(getattr(eff, "sort_order", 0) or 0), str(getattr(eff, "id", ""))),
                )
                for eff in sorted_effects:
                    if not bool(getattr(eff, "show_unchecked_in_box2", False)):
                        continue
                    eff_type = str(getattr(eff, "effect_type", "upgrade_to_box2") or "upgrade_to_box2")
                    if eff_type == "hide_from_box1":
                        continue
                    t_cid = str(getattr(eff, "target_concept_id", "") or "")
                    if (
                        not t_cid
                        or t_cid in bundle_handled_target_ids
                        or t_cid in hidden_concept_ids
                        or t_cid in disabled_concept_ids
                        or t_cid in removed_concepts
                        or t_cid in avail_card_by_cid
                        or t_cid in emitted_preview_cids
                    ):
                        continue
                    t_concept = concepts_by_id.get(t_cid)
                    if not t_concept:
                        continue
                    eff_asset = (visual_profile_assets.get(t_cid) if visual_profile_assets else None) or getattr(t_concept, "default_asset_id", None)
                    preview_val = str(getattr(eff, "display_value", None) or "").strip() or str(getattr(eff, "comparison_value", None) or "").strip()
                    preview_card_id = f"bundle_preview:{bundle.id}:{tier.id}:{t_cid}"
                    preview_card: dict[str, Any] = {
                        "card_key": preview_card_id,
                        "entitlement_key": preview_card_id,
                        "selection_id": None,
                        "offering_id": preview_card_id,
                        "offering_key": f"bundle_preview:{t_concept.concept_key}",
                        "concept_id": t_concept.id,
                        "concept_key": t_concept.concept_key,
                        "facet_id": None,
                        "branch_key": None,
                        "label": str(getattr(eff, "display_title", None) or t_concept.label).strip(),
                        "has_manual_override": False,
                        "has_manual_value_override": False,
                        "hide_coverage": False,
                        "description": str(getattr(eff, "display_description", None) or getattr(t_concept, "description", None) or "").strip(),
                        "is_custom_description": True,
                        "description_override": None,
                        "conditional_description": None,
                        "value": preview_val,
                        "typed_value": None,
                        "price": None,
                        "optional_price": None,
                        "initial_price": None,
                        "detected_cost": None,
                        "detected_limit": None,
                        "asset_id": eff_asset,
                        "cost_status": "optional",
                        "sort_order": int(parent_card.get("sort_order", 0) or 0),
                        "bundle_effect_order": int(getattr(eff, "sort_order", 0) or 0) + 1,
                        "is_detected": False,
                        "is_pure_default": False,
                        "is_addon": True,
                        "promoted_to_addon": False,
                        "is_bundle_effect": False,
                        "is_extra": False,
                        "is_bundle_preview": True,
                        "is_upgrade_edge": True,
                        "parent_bundle_id": str(bundle.id),
                        "parent_bundle_tier_id": str(tier.id),
                        "parent_bundle_name": str(bundle.name),
                        "bundle_parent_label": str(bundle.name),
                        "bundle_parent_selection_id": parent_card.get("selection_id"),
                        "parent_offering_id": parent_card.get("offering_id"),
                        "parent_concept_id": str(parent_card.get("concept_id") or bundle.primary_concept_id),
                        "group_id": None,
                        "display_overrides": getattr(t_concept, "display_overrides", {}) or {},
                    }
                    if getattr(eff, "icon_hint", None):
                        preview_card["icon_hint"] = str(eff.icon_hint)
                    available_cards.append(preview_card)
                    emitted_preview_cids.add(t_cid)

    # Motorcycles & Lorries have NO towing / roadside assistance
    effective_towing_excluded = bool(is_towing_excluded) or bool(
        isinstance(betterment_policy_context, dict) and betterment_policy_context.get("is_commercial_or_moto")
    )
    if effective_towing_excluded:
        def _is_towing_or_roadside_card(card: dict) -> bool:
            ck = str(card.get("concept_key") or "").lower()
            lbl = str(card.get("label") or card.get("title") or "").lower()
            if _is_custom_card(card):
                return False
            return any(tok in f"{ck} {lbl}" for tok in ("towing", "roadside assistance", "battery depletion"))

        current_cards = [c for c in current_cards if not _is_towing_or_roadside_card(c)]
        available_cards = [c for c in available_cards if not _is_towing_or_roadside_card(c)]

    # Strictly guarantee no duplicate benefits between current_benefits and available_addons
    current_concept_ids = {str(card.get("concept_id")) for card in current_cards if card.get("concept_id")}
    current_concept_keys = {str(card.get("concept_key")) for card in current_cards if card.get("concept_key")}
    current_labels = {re.sub(r"[^a-z0-9]+", " ", str(card.get("label") or "").lower()).strip() for card in current_cards if card.get("label")}

    deduped_available_cards: list[dict] = []
    seen_addon_keys: set[str] = set()
    for card in available_cards:
        if _is_custom_card(card):
            dedup_key = f"custom:{card.get('selection_id') or card.get('card_key') or ''}"
            if dedup_key in seen_addon_keys:
                continue
            seen_addon_keys.add(dedup_key)
            deduped_available_cards.append(card)
            continue
        cid = str(card.get("concept_id") or "")
        ckey = str(card.get("concept_key") or "")
        lbl_norm = re.sub(r"[^a-z0-9]+", " ", str(card.get("label") or "").lower()).strip()
        if cid and cid in bundle_handled_target_ids:
            continue
        is_upgrade = bool(card.get("is_upgrade_edge") or card.get("branch_key"))
        if not is_upgrade:
            if cid and cid in current_concept_ids:
                continue
            if ckey and ckey in current_concept_keys:
                continue
            if lbl_norm and lbl_norm in current_labels:
                continue
        dedup_key = f"{ckey or cid or lbl_norm}:{card.get('branch_key') or card.get('offering_id') or ''}"
        if dedup_key in seen_addon_keys:
            continue
        seen_addon_keys.add(dedup_key)
        deduped_available_cards.append(card)

    order = lambda card: (card["sort_order"], int(card.get("bundle_effect_order", 0) or 0), card["label"].casefold(), card["card_key"])
    current_sorted = sorted(current_cards, key=order)
    addons_sorted = sorted(deduped_available_cards, key=order)
    plan_rows = {str(item.id): item for item in (plans or [])}
    groups: list[dict] = []
    for card in current_sorted:
        group_id = card.get("group_id")
        if not group_id:
            continue
        group = next((item for item in groups if item["plan_id"] == group_id), None)
        if group is None:
            plan = plan_rows.get(group_id)
            group = {
                "plan_id": group_id,
                "plan_key": getattr(plan, "plan_key", "") or "",
                "plan_label": getattr(plan, "name", "") or "Package plan",
                "cards": [],
            }
            groups.append(group)
        cards_list = group["cards"]
        if isinstance(cards_list, list):
            cards_list.append(card)
    groups.sort(key=lambda item: (int(getattr(plan_rows.get(item["plan_id"]), "sort_order", 0) or 0), item["plan_key"]))
    return {
        "current_benefits": current_sorted,
        "available_addons": addons_sorted,
        "groups": groups,
    }
