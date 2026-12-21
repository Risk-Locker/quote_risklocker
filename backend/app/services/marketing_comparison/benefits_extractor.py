"""Benefits and Figures Extractor for Marketing Comparison.

Extracts sums insured, basic figures, motor premiums, valuation types,
policy excess, windscreen coverage, towing limits, and peril breakdowns
from raw session extractions and drafts.
"""

from __future__ import annotations

import re
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, load_only
from app.domain.motor.money import ZERO, q2, q_rate, to_decimal
from app.domain.quote_sync_engine import is_manual_cleared_field, is_manual_draft_field
from app.models.tables import (
    BenefitConcept,
    CatalogOffering,
    CompanyBenefitCondition,
    DraftBenefitSelection,
    ExtractionBenefitLine,
    ExtractionRecord,
    InsuranceCompany,
    Session as SessionModel,
)
from app.extraction.page_filter import extract_operative_text_from_record
from app.services.benefit_evaluation_engine import BenefitEvaluationEngine, EvaluatedBenefit
from app.services.marketing_comparison.ncd_evaluator import (
    check_has_betterment_peril,
    evaluate_betterment_rules,
    get_standard_betterment_rate,
    normalize_towing_km,
    calculate_vehicle_age,
)
from app.services.marketing_comparison.towing_evaluator import (
    resolve_insurer_towing_limit,
)

def _get_loaded_attr(obj: Any, attr: str, default: Any = None) -> Any:
    """Read an attribute without triggering SQLAlchemy lazy loading for unloaded fields."""
    if obj is None:
        return default
    try:
        from sqlalchemy import inspect as sa_inspect

        state = sa_inspect(obj)
        if attr in state.unloaded:
            return default
    except Exception:
        pass
    val = getattr(obj, attr, default)
    return default if val is None else val


def _get_operative_ext_text_and_pds_pages(ext_rec: Any) -> tuple[str, set[int]]:
    """Return non-PDS operative document text and excluded PDS page numbers."""
    if not ext_rec:
        return "", set()
    return extract_operative_text_from_record(
        page_text=_get_loaded_attr(ext_rec, "page_text"),
        raw_text=_get_loaded_attr(ext_rec, "raw_text"),
        ocr_text=_get_loaded_attr(ext_rec, "ocr_text"),
    )


def _extract_vehicle_year_from_draft(f: dict[str, Any]) -> int | None:
    """Extract vehicle manufacture year from draft fields."""
    for key in ("vehicle_year", "year_make", "manufacture_year", "year_of_manufacture", "yom", "year"):
        val = _extract_val(f.get(key))
        if val:
            try:
                s = str(val).strip()
                m = re.search(r"\b(19\d{2}|20\d{2})\b", s)
                if m:
                    return int(m.group(1))
            except (ValueError, TypeError):
                pass
    return None


def _extract_val(val: Any) -> Any:
    """Recursively unwrap ExtractionField dictionary objects."""
    if isinstance(val, dict):
        return _extract_val(val.get("value"))
    return val


def _to_float(val: Any) -> Decimal:
    raw = _extract_val(val)
    if raw is None or isinstance(raw, bool):
        return ZERO
    if isinstance(raw, (int, float, Decimal)):
        d_val = to_decimal(raw, ZERO)
        return min(max(d_val, Decimal("-9999999999.99")), Decimal("9999999999.99"))
    s = str(raw).replace("RM", "").replace("rm", "").replace(",", "").strip()
    d_val = to_decimal(s, ZERO)
    return min(max(d_val, Decimal("-9999999999.99")), Decimal("9999999999.99"))


def _safe_str(val: Any) -> str:
    raw = _extract_val(val)
    if raw is None:
        return ""
    return str(raw).strip()


_SCALAR_REVIEW_FIELD_MAP: dict[str, str] = {
    "insurance_company": "company_name",
    "company_name": "company_name",
    "sum_insured": "sum_insured",
    "coverage_amount": "sum_insured",
    "market_value": "sum_insured",
    "agreed_value": "sum_insured",
    "motor_premium": "motor_premium",
    "premium": "motor_premium",
    "premium_due": "motor_premium",
    "basic_premium": "motor_premium",
    "basic_contribution": "motor_premium",
    "towing": "towing_limit",
    "towing_limit": "towing_limit",
    "excess": "excess",
    "excess_amount": "excess",
    "windscreen": "windscreen_sum_insured",
    "windscreen_sum_insured": "windscreen_sum_insured",
    "special_perils": "special_perils",
    "llp": "llp",
    "llop": "llop",
    "llp_llop": "llp_llop",
    "valuation_type": "valuation_type",
    "waiver_of_betterment": "waiver_betterment",
    "betterment_rate": "waiver_betterment",
}


def extract_draft_review_flags(
    f: dict[str, Any],
    *,
    towing_uncertain: bool = False,
    towing_reason: str | None = None,
    selection_flags: dict[str, str] | None = None,
    sum_insured: float | None = None,
    motor_premium: float | None = None,
    coverage_type: str | None = None,
    manual_overrides: list[str] | tuple[str, ...] | set[str] = (),
    confirmed_fields: list[str] | tuple[str, ...] | set[str] = (),
) -> dict[str, str]:
    """Compute uncertain/missing field -> reason flags for comparison entries from draft & bundle extraction."""
    flags: dict[str, str] = {}
    skip = {str(x).strip() for x in manual_overrides if x} | {str(x).strip() for x in confirmed_fields if x}
    if "towing_km" in skip:
        skip.add("towing_limit")

    if isinstance(f, dict):
        for raw_key, raw_obj in f.items():
            if not isinstance(raw_obj, dict):
                continue
            target_key = _SCALAR_REVIEW_FIELD_MAP.get(str(raw_key))
            if not target_key or target_key in skip:
                continue
            status_val = str(raw_obj.get("status") or "").strip().lower()
            conf_raw = raw_obj.get("confidence")
            low_conf = False
            if conf_raw is not None:
                conf_dec = to_decimal(conf_raw, Decimal("1.0"))
                low_conf = conf_dec < Decimal("0.72")
            if status_val == "check_needed" or low_conf:
                reason = str(raw_obj.get("message") or "").strip() or (
                    "Low extraction confidence — please verify" if low_conf else "Needs verification"
                )
                flags.setdefault(target_key, reason)

    if towing_uncertain and "towing_limit" not in skip:
        flags["towing_limit"] = towing_reason or "Plan level uncertain — defaulted to Plan 1. Please verify."

    if isinstance(selection_flags, dict):
        for fk, reason in selection_flags.items():
            if fk not in skip and reason:
                flags.setdefault(fk, reason)

    cov_low = str(coverage_type or "").lower()
    is_non_comp = "third party" in cov_low or "tpo" in cov_low or "tpft" in cov_low
    if sum_insured is not None and not is_non_comp and to_decimal(sum_insured, ZERO) <= ZERO and "sum_insured" not in skip:
        flags.setdefault("sum_insured", "Sum insured missing or 0 — please verify quotation")
    if motor_premium is not None and to_decimal(motor_premium, ZERO) <= ZERO and "motor_premium" not in skip:
        flags.setdefault("motor_premium", "Motor premium missing or 0 — please verify quotation")

    return flags


def extract_tenure_review_flags(
    tenure: Any,
    sessions: list[Any] | None = None,
    resolved_fields: dict[str, Any] | None = None,
) -> dict[str, str]:
    """Compute uncertain/missing vehicle & tenure ledger review flags using resolved ledger state first."""
    from app.extraction.candidate_finder import (
        is_blocked_vehicle_field_value,
        is_placeholder_customer_name,
    )

    flags: dict[str, str] = {}
    rf = resolved_fields or {}
    tv = getattr(tenure, "tracked_vehicle", None)

    veh_no = str(rf.get("vehicle_no") or getattr(tenure, "vehicle_no", "") or getattr(tv, "vehicle_no", "") or "").strip()
    plate_undetected = bool(rf.get("is_plate_undetected")) if "is_plate_undetected" in rf else bool(getattr(tenure, "is_plate_undetected", False))
    if plate_undetected or not veh_no or veh_no.upper() == "N/A" or is_blocked_vehicle_field_value(veh_no):
        flags["vehicle_no"] = "Vehicle plate undetected — verify registration no."

    resolved_brand = str(getattr(tenure, "car_brand", "") or getattr(tv, "car_brand", "") or "").strip()
    resolved_model = str(rf.get("vehicle_model") or getattr(tenure, "vehicle_model", "") or getattr(tv, "car_model", "") or "").strip()
    if (not resolved_brand or is_blocked_vehicle_field_value(resolved_brand)) and (not resolved_model or is_blocked_vehicle_field_value(resolved_model)):
        flags["vehicle_model"] = "Vehicle brand/model missing — please verify"

    resolved_cc = str(rf.get("engine_cc") or getattr(tenure, "engine_cc", "") or getattr(tv, "engine_cc", "") or "").strip()
    if not resolved_cc:
        flags["engine_cc"] = "Engine capacity (CC/kW) missing — verify for road tax"

    resolved_cust = str(rf.get("customer_name") or getattr(tenure, "customer_name", "") or "").strip()
    resolved_yom = rf.get("manufacture_year") or getattr(tv, "manufacture_year", None)

    resolved_present = {
        "vehicle_no": bool(veh_no and veh_no.upper() != "N/A" and not is_blocked_vehicle_field_value(veh_no) and not plate_undetected),
        "vehicle_model": bool((resolved_model and not is_blocked_vehicle_field_value(resolved_model)) or (resolved_brand and not is_blocked_vehicle_field_value(resolved_brand))),
        "engine_cc": bool(resolved_cc),
        "customer_name": bool(resolved_cust and not is_placeholder_customer_name(resolved_cust)),
        "manufacture_year": bool(resolved_yom),
    }

    for s in sessions or []:
        f = getattr(getattr(s, "draft", None), "fields", None)
        if not isinstance(f, dict):
            continue
        for draft_key, target_key in (
            ("vehicle_no", "vehicle_no"),
            ("car_model", "vehicle_model"),
            ("engine_cc", "engine_cc"),
            ("customer_name", "customer_name"),
            ("vehicle_year", "manufacture_year"),
        ):
            if resolved_present.get(target_key):
                continue
            obj = f.get(draft_key)
            if isinstance(obj, dict) and obj.get("status") == "check_needed":
                flags.setdefault(target_key, str(obj.get("message") or "Extracted value needs verification"))
    return flags


def _extract_ncd_from_draft(
    f: dict[str, Any],
    s_obj: Any = None,
    scalar_decisions: dict[str, Any] | None = None,
) -> float | None:
    """Extract numeric NCD percentage from draft fields and session extraction records.
    
    Supports NCD, NCB (No Claim Bonus), DTT (Diskaun Tanpa Tuntutan), and Malaysian rate scale bounds (0..55%).
    """
    sd = scalar_decisions if scalar_decisions is not None else getattr(getattr(s_obj, "draft", None), "scalar_decisions", None)
    for manual_nk in ("ncd_percent", "ncd_percentage", "ncd"):
        if is_manual_cleared_field(f, manual_nk, scalar_decisions=sd):
            return None

    for k in (
        "ncd_percent",
        "ncd_percentage",
        "ncd",
        "ncb",
        "ncb_percent",
        "ncb_percentage",
        "dtt_percent",
        "no_claim_discount",
        "no_claim_bonus",
        "ncd_rate",
        "ncb_rate",
    ):
        raw = f.get(k)
        if raw is not None and raw != "":
            val = _extract_val(raw)
            if isinstance(val, (int, float, Decimal)) and not isinstance(val, bool):
                fval = to_decimal(val, ZERO)
                if ZERO <= fval <= Decimal("100"):
                    return fval
            s = str(val).strip()
            m = re.search(r"(\d+(?:\.\d+)?)", s)
            if m:
                fval = to_decimal(m.group(1), Decimal("-1"))
                if ZERO <= fval <= Decimal("100"):
                    return fval

    # Fallback to extraction record candidates & raw/ocr text on session object
    if s_obj:
        up_file = _get_loaded_attr(s_obj, "uploaded_file")
        ext_rec = _get_loaded_attr(up_file, "extraction_record") if up_file else None
        if ext_rec:
            cands = _get_loaded_attr(ext_rec, "candidates", {}) or {}
            if isinstance(cands, dict):
                valid_tiers = {Decimal("0"), Decimal("15"), Decimal("20"), Decimal("25"), Decimal("30"), Decimal("38.33"), Decimal("45"), Decimal("55")}
                ranked_cands: list[tuple[int, int, Decimal, Decimal]] = []
                for ck in ("ncd_percent", "ncd", "ncb", "no_claim_discount", "no_claim_bonus", "dtt"):
                    cv = cands.get(ck)
                    if not cv:
                        continue
                    items = cv if isinstance(cv, list) else [cv]
                    for it in items:
                        it_v = it.get("value") if isinstance(it, dict) else it
                        src_m = str(it.get("source_method") or it.get("source") or "").lower() if isinstance(it, dict) else ""
                        sc = to_decimal(it.get("score"), ZERO) if isinstance(it, dict) else Decimal("0.5")
                        s_it = str(it_v or "").strip()
                        if not s_it or not re.fullmatch(r"\d{1,2}(?:\.\d+)?%?", s_it):
                            continue
                        d_m = to_decimal(s_it.rstrip("%"), Decimal("-1"))
                        if ZERO <= d_m <= Decimal("55"):
                            prio = 3 if ("gemini" in src_m or "vision" in src_m) else (2 if ("semantic" in src_m or "profile" in src_m) else 1)
                            is_tier = 1 if any(abs(d_m - t) <= Decimal("0.05") for t in valid_tiers) else 0
                            ranked_cands.append((prio, is_tier, sc, d_m))
                if ranked_cands:
                    ranked_cands.sort(key=lambda x: (x[0], x[1], x[2]), reverse=True)
                    return ranked_cands[0][3]

            text_to_search = (_get_loaded_attr(ext_rec, "ocr_text", "") or "") + "\n" + (_get_loaded_attr(ext_rec, "raw_text", "") or "")
            if text_to_search:
                patterns = [
                    r"(?i)less\s*[:\-]?\s*(?:ncd|ncb|dtt)\s*\(?\s*([0-9]{1,2}(?:\.[0-9]+)?)\s*%\s*\)?",
                    r"(?i)(?:ncd|ncb|dtt|no\s+claim\s+discount|no\s+claim\s+bonus)\s*(?:percentage|rate|entitlement|%|/dtt|/ncb)?\s*(?:[:=\-]|\bat\b|\()?\s*([0-9]{1,2}(?:\.[0-9]+)?)\s*%",
                    r"(?i)\b([0-9]{1,2}(?:\.\d+)?)\s*%\s*(?:ncd|ncb|dtt)\b",
                    r"(?i)n\.c\.d\.?\s*[:=\-]?\s*\(?\s*([0-9]{1,2}(?:\.[0-9]+)?)\s*%",
                    r"(?i)n\.c\.b\.?\s*[:=\-]?\s*\(?\s*([0-9]{1,2}(?:\.[0-9]+)?)\s*%",
                ]
                for line in text_to_search.splitlines():
                    low_ln = line.lower()
                    if any(sk in low_ln for sk in ("1st year", "2nd year", "3rd year", "4th year", "5th year", "scale of", "maximum of 55", "relief", "endorsement 111")):
                        continue
                    for p in patterns:
                        m = re.search(p, line)
                        if m:
                            fval = to_decimal(m.group(1), Decimal("-1"))
                            if ZERO <= fval <= Decimal("55"):
                                return fval
    return None


def detect_runner_fee_from_id(ic_or_passport: str | None = None) -> Decimal:
    """Universal flat runner fee: strictly RM 20.00 across the entire platform."""
    return Decimal("20.00")


def _extract_exact_basic_figure(
    f: dict[str, Any],
    company_name: str = "",
    s_obj: Any = None,
    *,
    allow_heavy_ocr_scan: bool = True,
) -> tuple[float, str]:
    """Extract exact basic figure and term label:
    - For Etiqa, STMB: exact term "Basic Contribution"
    - For Berjaya Sompo, QBE, AmAssurance, Tune Protect, Lonpac, and others: exact term "Basic Premium"
    """
    norm_name = (company_name or "").lower()
    is_takaful = any(k in norm_name for k in ("etiqa", "stmb", "takaful"))
    term_label = "Basic Contribution" if is_takaful else "Basic Premium"

    cov_amt = _extract_vehicle_sum_insured(f, s_obj=s_obj)
    ncd_pct = _to_float(f.get("ncd_percent"))

    def is_valid_bp(amt: Decimal) -> bool:
        if amt <= ZERO:
            return False
        # If car sum insured is >= 10,000, basic premium cannot be < 50 RM or equal to NCD percent
        if cov_amt >= Decimal("10000"):
            if amt < Decimal("50"):
                return False
            if ncd_pct > ZERO and abs(amt - ncd_pct) < Decimal("0.01"):
                return False
        return True

    # 1. Direct candidate keys in standard preference order
    candidate_keys = (
        (
            "basic_contribution",
            "gross_basic_contribution",
            "contribution_before_ncd",
            "sumbangan_asas",
            "basic_premium_vehicle",
            "basic_premium",
        )
        if is_takaful
        else (
            "basic_premium_vehicle",
            "basic_premium",
            "gross_basic_premium",
            "premium_before_ncd",
            "premium_asas",
            "basic_contribution",
            "coverage_premium",
            "base_tp_premium",
            "basic_premium_total",
        )
    )
    for k in candidate_keys:
        val = _to_float(f.get(k))
        if is_valid_bp(val):
            return val, term_label

    # 2. Iterate keys with flexible regex (supporting underscores, dashes, spaces, and Malay terms)
    basic_regex = re.compile(
        r"(?i)(?:basic[_\s-]*(?:contribution|premium)|(?:premium|sumbangan)[_\s-]*asas)"
    )
    for raw_k, raw_v in f.items():
        if basic_regex.search(raw_k):
            val = _to_float(raw_v)
            if is_valid_bp(val):
                return val, term_label
        if isinstance(raw_v, list):
            for item in raw_v:
                if isinstance(item, dict) and any(
                    basic_regex.search(str(item.get(ik, "")))
                    for ik in ("label", "name", "desc", "key")
                ):
                    val = _to_float(item.get("amount") or item.get("value"))
                    if is_valid_bp(val):
                        return val, term_label

    # 3. Fallback: Extraction record candidates on session object
    if s_obj:
        try:
            up_file = _get_loaded_attr(s_obj, "uploaded_file")
            ext_rec = _get_loaded_attr(up_file, "extraction_record") if up_file else None
            if ext_rec:
                operative_txt, pds_pages = _get_operative_ext_text_and_pds_pages(ext_rec)
                # 3a. 2D Spatial Words Alignment on extraction_record (excluding PDS pages)
                words = _get_loaded_attr(ext_rec, "words", []) if allow_heavy_ocr_scan else []
                if isinstance(words, list) and words:
                    words_by_page: dict[int, list[tuple[Decimal, Decimal, Decimal, str]]] = {}
                    anchors: list[tuple[int, Decimal, Decimal]] = []
                    for w in words:
                        if not isinstance(w, dict):
                            continue
                        try:
                            w_page = int(w.get("page", 1))
                        except (ValueError, TypeError):
                            w_page = 1
                        if w_page in pds_pages:
                            continue
                        raw_txt = str(w.get("text", ""))
                        w_top = to_decimal(w.get("top"), ZERO)
                        w_x0 = to_decimal(w.get("x0"), ZERO)
                        w_x1 = to_decimal(w.get("x1"), ZERO)
                        words_by_page.setdefault(w_page, []).append((w_top, w_x0, w_x1, raw_txt))
                        if raw_txt.lower().strip(" :*") in (
                            "basic",
                            "premium asas",
                            "caruman asas",
                            "sumbangan asas",
                        ):
                            anchors.append((w_page, w_top, w_x1))

                    top_tol = Decimal("5")
                    for w_page, w_top, w_x1 in anchors:
                        row_texts = [
                            rw_txt
                            for rw_top, rw_x0, _rw_x1, rw_txt in words_by_page.get(w_page, ())
                            if abs(rw_top - w_top) <= top_tol and rw_x0 > w_x1
                        ]
                        if not row_texts:
                            continue
                        row_str = " ".join(row_texts)
                        row_str_no_date = re.sub(r"\b\d{1,2}[/-]\d{1,2}[/-]\d{4}\b", "", row_str)
                        row_str_no_date = re.sub(r"\(\d+(?:\.\d+)?\s*%\)|\d+(?:\.\d+)?\s*%", "", row_str_no_date)
                        m = re.findall(r"[\d,]+\.\d{2}", row_str_no_date)
                        if m:
                            for amt_str in reversed(m):
                                spatial_val = _to_float(amt_str)
                                if is_valid_bp(spatial_val):
                                    return spatial_val, term_label

                cands = _get_loaded_attr(ext_rec, "candidates", {}) or {}
                if isinstance(cands, dict):
                    for ck in (
                        "basic_premium_vehicle",
                        "basic_premium",
                        "basic_contribution",
                        "premium_before_ncd",
                    ):
                        c_val = cands.get(ck)
                        if isinstance(c_val, list) and c_val:
                            for item in c_val:
                                if isinstance(item, dict):
                                    item_page = item.get("page")
                                    if item_page is not None and int(item_page) in pds_pages:
                                        continue
                                    item_v = item.get("value")
                                else:
                                    item_v = item
                                val = _to_float(item_v)
                                if is_valid_bp(val):
                                    return val, term_label
                        elif c_val:
                            val = _to_float(c_val)
                            if is_valid_bp(val):
                                return val, term_label
                # 4. Fallback: OCR / Operative text regex scan on extraction_record
                text_to_search = operative_txt
                if text_to_search:
                    m = re.search(
                        r"(?i)(?:basic\s+premium|premium\s+asas|basic\s+contribution|sumbangan\s+asas)[\s\S]{0,60}?(?:RM|MYR)?\s*([\d,]+\.\d{2})",
                        text_to_search,
                    )
                    if m:
                        val = _to_float(m.group(1))
                        if is_valid_bp(val):
                            return val, term_label
        except Exception:
            pass

    # 5. Fallback: BNM Motor Tariff Formula Derivation
    # Basic Premium = (Gross Premium - Extras) / (1 - NCD%)
    try:
        gross_amt = _extract_vehicle_motor_premium(f)
        if gross_amt > Decimal("50") and ZERO < ncd_pct < Decimal("100"):
            extras_amt = _to_float(f.get("total_optional_cover_amount") or f.get("optional_cover_amount"))
            if extras_amt <= ZERO:
                benefits_list = f.get("detected_benefits") or f.get("benefits") or []
                if isinstance(benefits_list, list):
                    extras_amt = sum(
                        (_to_float(b.get("premium_cost") or b.get("cost"))
                         for b in benefits_list
                         if isinstance(b, dict) and bool(b.get("is_optional_cover", True))),
                        ZERO,
                    )
            derived_bp = (gross_amt - extras_amt) / (Decimal("1") - (ncd_pct / Decimal("100")))
            if is_valid_bp(derived_bp):
                return q2(derived_bp), term_label
    except Exception:
        pass

    return ZERO, term_label


def calculate_exact_rate(basic_amt: Decimal | float, sum_insured: Decimal | float) -> tuple[str, Decimal]:
    """Calculate exact rate factor rounded to 6 decimal places using Decimal and ROUND_HALF_UP."""
    basic_dec = to_decimal(basic_amt, ZERO)
    sum_dec = to_decimal(sum_insured, ZERO)
    if sum_dec <= ZERO or basic_dec <= ZERO:
        return "0.000000", Decimal("0.000000")
    rate_dec = (basic_dec / sum_dec).quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)
    return f"{rate_dec:.6f}", rate_dec


def format_canonical_perils(combined_text: str, tokens: list[str] | None = None) -> list[str]:
    """Extract canonical short peril/add-on tags in standard Malaysian market order."""
    token_str = " ".join(tokens) if tokens else ""
    text = (combined_text + " " + token_str).lower()
    found: list[str] = []
    seen: set[str] = set()

    # Parse compact endorsement lists (e.g. "Endorsements Attached: 02, 57, 72, 89, 97, 100, 112")
    end_matches = re.findall(
        r"(?:endorsements?|clauses?|perils?)\s*(?:attached|attaching|applied)?\s*[:\-]\s*([0-9a-zA-Z,\s\(\)\.\/]+)",
        text,
        re.IGNORECASE,
    )
    end_tokens: set[str] = set()
    for em in end_matches:
        for t in re.split(r"[,;\s]+", em):
            t_clean = re.sub(r"[^0-9a-zA-Z]", "", t).lower()
            if t_clean:
                end_tokens.add(t_clean)

    def add(tag: str):
        if tag not in seen:
            seen.add(tag)
            found.append(tag)

    # 1. Telematics (Drive Less Save More)
    if any(k in text for k in ("drive less save more", "telematics", "pay as you drive", "mileage based")):
        add("TELEMATICS")

    # 2. Towing upgrade / 24/7 Unlimited / Towing Assistance / Endorsement 89
    if any(k in text for k in ("towing", "tunda", "24/7 emergency", "unlimited towing", "towing mileage", "extra towing", "towing upgrade", "towing assistance", "breakdown assistance", "auto assist", "tele bantuan", "mestari assist", "e-assist", "road rangers")) or re.search(r"\b(?:endorsement|end|end\.)\s*89\b", text) or ("89" in end_tokens):
        add("TOWING")

    # 3. LLP (Legal Liability to Passengers / Endorsement 100) — exclude 'LLP for Negligent Acts' (which is LLOP)
    text_for_llp = re.sub(r"\bllp\s+for\s+negligent\s+acts?\b", " ", text, flags=re.IGNORECASE)
    if any(k in text_for_llp for k in ("legal liability to passenger", "liability to passenger", "legal liability to pax", "lltp", "end 100", "endorsement 100", "end. 100")) or re.search(r"\bllp\b", text_for_llp) or re.search(r"\b(?:endorsement|end|end\.)\s*100\b", text_for_llp) or ("100" in end_tokens):
        add("LLP")

    # 4. LLOP (Legal Liability of Passengers / Endorsement 72)
    if any(k in text for k in ("legal liability of passenger", "liability of passenger", "negligent act", "end 72", "endorsement 72", "end. 72")) or re.search(r"\bllop\b", text) or re.search(r"\b(?:endorsement|end|end\.)\s*72\b", text) or ("72" in end_tokens):
        add("LLOP")

    # 5. EV Wall Charger
    if any(k in text for k in ("ev home wall charger", "wall charger", "ev charger", "ev coverage")):
        add("EV CHARGE")

    # Strip negated lines/clauses so "Not Covered: Key Care / Compassionate / All Drivers" never false-triggers
    _neg_clause_re = re.compile(
        r"\b(?:not\s+covered|not\s+included|tidak\s+termasuk|tiada\s+perlindungan|excluded|excluding|without)\b",
        re.IGNORECASE,
    )
    non_negated_text = "\n".join(
        ln for ln in text.splitlines() if not _neg_clause_re.search(ln)
    ) or text

    # 6. PA (Personal Accident to Driver / Endorsement N4)
    if (
        any(k in non_negated_text for k in ("personal accident", "pa to driver", "driver & passenger pa", "driver passenger protection", "driver and passenger protection", "driver passenger protector", "driver pa", "oto 360", "motor pa plus", "autobuddy"))
        or re.search(r"\b(?:dpa|dppp?|sdpa)\b", non_negated_text)
        or (re.search(r"\bpa\b", non_negated_text) and "driver" in non_negated_text)
        or ("n4" in end_tokens)
    ):
        add("PA")

    # 7. Compassionate Benefit
    if any(k in non_negated_text for k in ("compassionate benefit", "compassionate allowance", "compassionate")):
        add("COMPASSIONATE")

    # 8. Loss & Theft (Special Relief Allowance)
    if any(k in non_negated_text for k in ("special relief allowance", "total loss and theft", "loss and theft", "theft allowance")):
        add("LOSS & THEFT")

    # 9. Flood / Special Perils / Endorsement 57
    from app.services.marketing_comparison.special_perils import has_special_perils_evidence
    if has_special_perils_evidence(text=text, endorsements=end_tokens):
        add("FLOOD")

    # 10. Windscreen / Endorsement 97 / Endorsement 89
    if any(k in non_negated_text for k in ("windscreen", "cermin", "w/screen", "pecahan cermin")) or re.search(r"\b(?:endorsement|end|end\.)\s*(?:89|97)\b", non_negated_text) or bool({"89", "97"}.intersection(end_tokens)):
        add("WINDSCREEN")

    # 11. Key Care
    if any(k in non_negated_text for k in ("key care", "key replacement", "replacement of key")):
        add("KEY CARE")

    # 12. CART / Loss of Use / Endorsement 112
    if any(k in non_negated_text for k in ("assessed repair time", "loss of use")) or re.search(r"\bcart\b", non_negated_text) or re.search(r"\b(?:endorsement|end|end\.)\s*112\b", non_negated_text) or ("112" in end_tokens):
        add("CART")

    # 13. Current Year NCD Relief / Endorsement 111
    if any(k in non_negated_text for k in ("ncd relief", "current year ncd", "relief of ncd")) or re.search(r"\b(?:endorsement|end|end\.)\s*111\b", non_negated_text) or ("111" in end_tokens):
        add("NCD RELIEF")

    # 14. Waiver of Betterment / Endorsement 113 / Endorsement 030 (ignore bare disclaimer mentions)
    text_for_bet = re.sub(
        r"\b(?:without|excluding|excluded|not\s+included|not\s+covered|no)\s+(?:waiver\s+of\s+betterment|betterment\s+waiver|betterment)\b",
        " ",
        text,
        flags=re.IGNORECASE,
    )
    text_for_bet = re.sub(
        r"\b(?:subject\s+to\s+betterment|scale\s+of\s+betterment|betterment\s+(?:applies|scale|deduction\s+applies))\b",
        " ",
        text_for_bet,
        flags=re.IGNORECASE,
    )
    if (
        any(
            k in text_for_bet
            for k in (
                "waiver of betterment",
                "betterment waiver",
                "car spare parts waiver",
                "spare parts waiver",
                "waiver for betterment",
                "waiver of betterment contribution",
                "exemption of betterment",
            )
        )
        or re.search(r"\b(?:endorsement|endt\.?|end\.?)\s*(?:113|0?30)\b", text_for_bet)
        or bool({"113", "30", "030"}.intersection(end_tokens))
    ):
        add("BETTERMENT")

    # 15. Strike, Riot & Civil Commotion / Endorsement 25 / Endorsement 101
    if any(k in non_negated_text for k in ("strike, riot", "strike riot", "civil commotion")) or re.search(r"\bsrcc\b", non_negated_text) or re.search(r"\b(?:endorsement|end|end\.)\s*(?:25|101)\b", non_negated_text) or bool({"25", "101"}.intersection(end_tokens)):
        add("SRCC")

    # 16. All Drivers / Endorsement 108
    if any(k in non_negated_text for k in ("all drivers", "unnamed drivers", "semua pemandu")) or re.search(r"\b(?:endorsement|end|end\.)\s*108\b", non_negated_text) or ("108" in end_tokens):
        add("ALL DRIVERS")

    # 17. Conditional Dynamic Add-ons (E-Hailing, Child Safety, Full Respray, EV Battery)
    if re.search(r"\b(?:e[\s\-]?hailing|ehailing)\b", text) and not re.search(
        r"\b(?:does\s+not\s+cover|not\s+covered|not\s+included|tidak\s+termasuk|exclud(?:ing|ed))\b[^\n]{0,40}\b(?:e[\s\-]?hailing|ehailing)\b",
        text,
    ):
        add("E-HAILING")
    if any(k in text for k in ("child car seat", "child safety seat", "child restraint")):
        add("CHILD SEAT")
    if any(k in text for k in ("full respray", "respray", "spray paint", "repainting")):
        add("RESPRAY")
    if any(k in text for k in ("ev battery", "battery depletion", "out of charge")):
        add("EV BATTERY")

    return found


def _extract_vehicle_basic_premium(f: dict[str, Any], company_name: str = "", s_obj: Any = None) -> Decimal:
    """Extract basic premium / basic contribution before NCD."""
    val, _ = _extract_exact_basic_figure(f, company_name, s_obj=s_obj)
    if val > ZERO:
        return val
    cov_amt = _extract_vehicle_sum_insured(f, s_obj=s_obj)
    ncd_pct = _to_float(f.get("ncd_percent"))
    for k in (
        "basic_premium_vehicle",
        "basic_premium",
        "basic_contribution",
        "gross_basic_premium",
        "premium_before_ncd",
        "premium_asas",
        "sumbangan_asas",
    ):
        v = _to_float(f.get(k))
        if v > ZERO:
            if cov_amt >= Decimal("10000"):
                if v < Decimal("50") or (ncd_pct > ZERO and abs(v - ncd_pct) < Decimal("0.01")):
                    continue
            return v
    return ZERO


def _extract_vehicle_sum_insured(
    f: dict[str, Any],
    s_obj: Any = None,
    scalar_decisions: dict[str, Any] | None = None,
) -> Decimal:
    """Disambiguate vehicle sum insured from accessory endorsement limits (e.g. windscreen RM 4,000, PA RM 25,000)."""
    sd = scalar_decisions if scalar_decisions is not None else getattr(getattr(s_obj, "draft", None), "scalar_decisions", None)

    # 0. Universal User Edit Sovereignty: manual sum_insured/coverage_amount always wins (incl. Motorcycle < 10,000 & TPO)
    for manual_si_key in ("sum_insured", "coverage_amount"):
        if is_manual_draft_field(f, manual_si_key, scalar_decisions=sd):
            if is_manual_cleared_field(f, manual_si_key, scalar_decisions=sd):
                return ZERO
            return max(ZERO, _to_float(f.get(manual_si_key)))

    # 1. Malaysian Motor Tariff Invariant: Third Party / TPO policies have ZERO vehicle sum insured
    cov_val = str(_extract_val(f.get("coverage_type")) or "").strip().lower()
    if any(k in cov_val for k in ("third party", "third_party", "tpo")) and not any(k in cov_val for k in ("fire", "tpft")):
        return ZERO

    vtype_s = str(_extract_val(f.get("vehicle_type")) or "").strip().lower()
    if not vtype_s and s_obj is not None:
        tv_si = getattr(s_obj, "tracked_vehicle", None) or getattr(getattr(s_obj, "tenure", None), "tracked_vehicle", None)
        if tv_si is not None:
            vtype_s = str(getattr(tv_si, "vehicle_type", "") or "").strip().lower()
    cmodel_s = str(_extract_val(f.get("car_model")) or "").strip().lower()
    prod_s = str(_extract_val(f.get("product_name")) or "").strip().lower()
    is_moto_si = any(
        tok in f"{vtype_s} {cmodel_s} {prod_s}"
        for tok in ("motorcycle", "motor cycle", "motosikal", "evmotorcycle", "companymotorcycle", "scooter", "kapcai")
    )
    min_si_threshold = Decimal("500") if is_moto_si else Decimal("10000")

    c_cov = _to_float(f.get("coverage_amount"))
    c_sum = _to_float(f.get("sum_insured"))
    c_mkt = _to_float(f.get("market_value"))
    c_agr = _to_float(f.get("agreed_value"))

    chassis_digits = re.sub(r"\D", "", str(_extract_val(f.get("chassis_no")) or ""))
    engine_digits = re.sub(r"\D", "", str(_extract_val(f.get("engine_no")) or ""))

    def _is_suspicious_chassis_or_engine(num: Decimal) -> bool:
        n_str = str(int(num))
        if chassis_digits and len(chassis_digits) >= 5 and (n_str in chassis_digits or chassis_digits in n_str):
            return True
        if engine_digits and len(engine_digits) >= 5 and (n_str in engine_digits or engine_digits in n_str):
            return True
        return False

    val_type_raw = str(_extract_val(f.get("valuation_type")) or "").strip().lower()
    if (
        "agreed" in val_type_raw
        and c_agr >= min_si_threshold
        and not _is_suspicious_chassis_or_engine(c_agr)
        and (
            c_sum == ZERO
            or (c_mkt > ZERO and c_sum == c_mkt and c_agr != c_mkt)
            or (c_cov == c_agr and c_sum != c_agr)
        )
    ):
        return c_agr

    if c_sum >= min_si_threshold and not _is_suspicious_chassis_or_engine(c_sum):
        return c_sum
    if c_cov >= min_si_threshold and not _is_suspicious_chassis_or_engine(c_cov):
        return c_cov

    major_candidates = [c for c in [c_mkt, c_agr] if c >= min_si_threshold and not _is_suspicious_chassis_or_engine(c)]
    if major_candidates:
        return max(major_candidates)

    # Ground-truth fallback: scan PDF text blocks or OCR text for vehicle agreed value or sum insured
    if s_obj:
        up_file = _get_loaded_attr(s_obj, "uploaded_file")
        ext_rec = _get_loaded_attr(up_file, "extraction_record") if up_file else None
        if ext_rec:
            operative_txt, pds_pages = _get_operative_ext_text_and_pds_pages(ext_rec)
            # Check blocks first (e.g. Sompo: 'RM 161,000.00 \n VCC655 \n Vehicle Agreed Value'), skipping PDS pages
            blocks = _get_loaded_attr(ext_rec, "blocks", []) or []
            for b in blocks:
                if isinstance(b, dict) and b.get("page") is not None and int(b["page"]) in pds_pages:
                    continue
                b_text = b.get("text", "") if isinstance(b, dict) else str(b)
                if any(k in b_text.lower() for k in ("agreed value", "sum insured", "sum covered", "nilai yang dipersetujui")):
                    m_b = re.findall(r"(?:RM|MYR)?\s*([\d,]{3,}(?:\.\d{2})?)", b_text, re.IGNORECASE)
                    if m_b:
                        nums = [_to_float(x) for x in m_b if _to_float(x) >= min_si_threshold and not _is_suspicious_chassis_or_engine(_to_float(x))]
                        if nums:
                            return max(nums)
            combined_txt = operative_txt
            # Strict regex: must immediately follow the label with colon/dash, avoiding cross-label jumping into chassis number
            m_txt = re.findall(r"(?i)(?:vehicle\s*agreed\s*value|vehicle\s*sum\s*insured|sum\s*insured\s*\(agreed\s*value\)|sum\s*covered)\s*[:=\-]?\s*(?:RM|MYR)?\s*([\d,]{3,}(?:\.\d{2})?)", combined_txt)
            if m_txt:
                nums = [_to_float(x) for x in m_txt if _to_float(x) >= min_si_threshold and not _is_suspicious_chassis_or_engine(_to_float(x))]
                if nums:
                    return max(nums)

    all_candidates = [c for c in [c_sum, c_cov, c_mkt, c_agr] if c > ZERO and not _is_suspicious_chassis_or_engine(c)]
    return max(all_candidates) if all_candidates else ZERO


def _is_truthy_field(raw: Any) -> bool:
    """Return True when an extracted boolean-like draft field indicates enabled."""
    return str(_extract_val(raw) or "").strip().lower() in ("1", "true", "yes")


def _extract_vehicle_motor_premium(
    f: dict[str, Any],
    s_obj: Any = None,
    scalar_decisions: dict[str, Any] | None = None,
) -> Decimal:
    """Extract motor insurance premium payable to underwriter (including SST and stamp duty)."""
    from app.domain.quote_sync_engine import resolve_canonical_motor_premium_decimal

    sd = scalar_decisions if scalar_decisions is not None else getattr(getattr(s_obj, "draft", None), "scalar_decisions", None)
    for manual_pk in ("premium", "motor_premium"):
        if is_manual_draft_field(f, manual_pk, scalar_decisions=sd):
            if is_manual_cleared_field(f, manual_pk, scalar_decisions=sd):
                return ZERO
            return q2(max(ZERO, _to_float(f.get(manual_pk))))

    canonical = resolve_canonical_motor_premium_decimal(f, scalar_decisions=sd)
    if canonical > ZERO and any(f.get(k) not in (None, "", {}) for k in ("motor_premium", "premium", "premium_due")):
        return q2(canonical)

    explicit = _to_float(f.get("motor_premium") or f.get("total_payable"))
    if explicit > ZERO:
        return q2(explicit)

    total_amt = _to_float(f.get("total_amount"))
    if total_amt > ZERO:
        rt_inc = _to_float(f.get("roadtax") or f.get("road_tax_amount")) if _is_truthy_field(f.get("include_road_tax")) else ZERO
        rf_inc = _to_float(f.get("service_fee") or f.get("runner_fee")) if _is_truthy_field(f.get("include_runner_fee")) else ZERO
        fee_added = rt_inc + rf_inc
        total_dec = total_amt
        if fee_added > ZERO and total_dec > fee_added:
            uw_candidate = total_dec - fee_added
            gross = _to_float(f.get("gross_premium"))
            prem = _to_float(f.get("premium"))
            expected_uw: Decimal | None = None
            if gross > ZERO:
                sst = _to_float(f.get("service_tax"))
                stamp_raw = _to_float(f.get("stamp_duty"))
                stamp = stamp_raw if stamp_raw > ZERO else Decimal("10.00")
                expected_uw = gross + sst + stamp
            elif prem > ZERO:
                extras = _to_float(f.get("total_optional_cover_amount"))
                expected_uw = prem + extras
            if expected_uw is not None and abs(uw_candidate - expected_uw) < abs(total_dec - expected_uw):
                return q2(uw_candidate)
        return q2(total_amt)

    gross = _to_float(f.get("gross_premium"))
    if gross > 0.0:
        return gross
    return _to_float(
        f.get("basic_premium_vehicle")
        or f.get("basic_premium")
        or f.get("premium")
        or f.get("insurance_premium")
    )


def _extract_valuation_type(
    f: dict[str, Any],
    s_obj: Any = None,
    scalar_decisions: dict[str, Any] | None = None,
) -> tuple[str, bool]:
    """Determine agreed value, market value, or not applicable with ground-truth verification."""
    sd = scalar_decisions if scalar_decisions is not None else getattr(getattr(s_obj, "draft", None), "scalar_decisions", None)
    vt_node = f.get("valuation_type")
    val_type_str = _safe_str(vt_node).lower()
    vt_is_manual = is_manual_draft_field(f, "valuation_type", scalar_decisions=sd)

    if "not applicable" in val_type_str or val_type_str in {"not_applicable", "n/a", "na", "tidak berkenaan", "[n/a]"}:
        return "not_applicable", False
    if "market" in val_type_str or "pasaran" in val_type_str or val_type_str in {"market_value", "mv"}:
        return "market_value", False
    if "agreed" in val_type_str or "dipersetujui" in val_type_str or val_type_str in {"agreed_value", "av"}:
        return "agreed_value", True
    if vt_is_manual:
        return "market_value", False

    agr_val = _extract_val(f.get("agreed_value"))
    if agr_val in [True, "Yes", "yes", "true", "True", "1"]:
        return "agreed_value", True

    if s_obj:
        up_file = getattr(s_obj, "uploaded_file", None)
        ext_rec = getattr(up_file, "extraction_record", None) if up_file else None
        if ext_rec:
            operative_txt, _pds_pages = _get_operative_ext_text_and_pds_pages(ext_rec)
            combined = operative_txt.lower()
            if combined:
                # Check for explicit negation first: e.g. "AGREED VALUE : NO" (STMB)
                if re.search(r"(?i)agreed\s*value\s*[:]?\s*(?:no|tidak|\b0\b|false)", combined):
                    return "market_value", False
                # Check for explicit agreed value markers: e.g. "Vehicle Agreed Value" (Sompo), "Sum Insured (Agreed Value)" (QBE)
                if any(k in combined for k in ("vehicle agreed value", "(agreed value)", "nilai yang dipersetujui", "agreed value clause")):
                    return "agreed_value", True

    return "market_value", False


def extract_strict_schedule_excess(text: str) -> float | None:
    """Strictly extract policy excess from schedule tables, rejecting instructional disclaimers."""
    if not text:
        return None
    narrative_pattern = re.compile(
        r"(?i)(?:is applicable|shall be borne|under 21|bawah 21|provisional|percubaan|learner|sementara|if you|increase to|penalty|in the event|unnamed driver|holding a|holds a)"
    )
    patterns = [
        r"(?i)policy\s+excess\s*:\s*(?:RM|MYR)?\s*(\d[\d,]*(?:\.\d{2})?)",
        r"(?i)(?:(\d[\d,]*(?:\.\d{2})?)\s*(?:RM|MYR)?\s*voluntary\s+excess|voluntary\s+excess\s*(?:RM|MYR)?\s*(\d[\d,]*(?:\.\d{2})?))",
        r"(?i)excess\s+all\s+claims\s*:\s*(?:RM|MYR)?\s*(\d[\d,]*(?:\.\d{2})?)",
        r"(?i)\*?\s*excess\s+amount\s*:\s*(?:RM|MYR)?\s*(\d[\d,]*(?:\.\d{2})?)",
        r"(?i)excess\s+lebihan\s*\(\s*(?:MYR|RM)?\s*(\d[\d,]*(?:\.\d{2})?)\s*\)",
        r"(?i)excess\s*(?:/\s*lebihan)?\s*[:]?\s*(?:RM|MYR)?\s*(\d[\d,]*(?:\.\d{2})?)",
    ]
    for line in text.splitlines():
        clean_line = line.strip()
        if not clean_line or narrative_pattern.search(clean_line):
            continue
        for pat in patterns:
            m = re.search(pat, clean_line)
            if m:
                valid_groups = [g for g in m.groups() if g is not None and g.strip()]
                if not valid_groups:
                    continue
                val_str = valid_groups[0].strip().replace(",", "")
                if re.match(r"^\d+(?:\.\d+)?$", val_str):
                    return to_decimal(val_str, ZERO)
    return None


def _extract_excess(
    f: dict[str, Any],
    s_obj: Any = None,
    scalar_decisions: dict[str, Any] | None = None,
) -> Decimal:
    """Extract voluntary / policy excess strictly from the policy schedule.
    
    Invariant: Compulsory excess (e.g. RM 400 statutory conditional excess for under 21 / provisional drivers)
    must NEVER be reported as the policy excess for auto-extraction.
    Manual user edits always take priority over PDF scans and the RM 400 statutory filter.
    """
    sd = scalar_decisions if scalar_decisions is not None else getattr(getattr(s_obj, "draft", None), "scalar_decisions", None)
    # 0. Universal User Edit Sovereignty: manual excess wins before raw PDF scan & RM 400 statutory zeroing
    for manual_ex_key in ("excess_amount", "excess", "policy_excess"):
        if is_manual_draft_field(f, manual_ex_key, scalar_decisions=sd):
            if is_manual_cleared_field(f, manual_ex_key, scalar_decisions=sd):
                return ZERO
            return max(ZERO, _to_float(f.get(manual_ex_key)))

    # 1. Fallback to raw text scan on session extraction record if available
    if s_obj:
        up_file = getattr(s_obj, "uploaded_file", None)
        ext_rec = getattr(up_file, "extraction_record", None) if up_file else None
        if ext_rec:
            operative_txt, _pds_pages = _get_operative_ext_text_and_pds_pages(ext_rec)
            strict_val = extract_strict_schedule_excess(operative_txt)
            if strict_val is not None:
                return strict_val

    # 2. Check explicit schedule fields
    for k in ("policy_excess", "voluntary_excess", "excess_all_claims"):
        if k in f and f[k] is not None and f[k] != "":
            return _to_float(f[k])

    ex_amt = _to_float(f.get("excess_amount"))
    # In Malaysia, RM 400 is almost universally the statutory compulsory excess for under-21 drivers.
    # If the quote reports 400 and there is a compulsory excess indicator, treat policy excess as 0.00.
    if ex_amt == Decimal("400"):
        return ZERO

    if ex_amt > ZERO:
        return ex_amt

    raw_ex = f.get("excess")
    if raw_ex is not None and raw_ex != "":
        val = _to_float(raw_ex)
        if val == Decimal("400"):
            return ZERO
        return val

    return ZERO


_WS_NEG_CLAUSE_RE = re.compile(
    r"\b(?:not\s+covered|not\s+included|tidak\s+termasuk|tiada\s+perlindungan|excluded|excluding|without|no\s+windscreen)\b",
    re.IGNORECASE,
)
_WS_ZERO_MONEY_RE = re.compile(r"\b(?:rm|myr)\s*0+(?:\.0+)?\b|\b0+\.00\s*$", re.IGNORECASE)
_WS_POSITIVE_MONEY_RE = re.compile(r"\b(?:rm|myr)\s*[1-9][0-9,]*(?:\.[0-9]+)?\b", re.IGNORECASE)


def _has_positive_windscreen_mention(
    *,
    ws_explicitly_removed: bool,
    active_domains: set[str],
    ext_lines: list[Any],
    peril_tokens: list[str],
    end_tokens: set[str],
    fields: dict[str, Any],
) -> bool:
    """Return True ONLY when the source quotation positively mentions windscreen as an active cover."""
    if ws_explicitly_removed:
        return False
    if "windscreen" in active_domains:
        return True

    for el in ext_lines or ():
        el_text = f"{getattr(el, 'raw_label', '') or ''} {getattr(el, 'normalized_label', '') or ''}".lower()
        if any(w in el_text for w in ("windscreen", "w/screen", "cermin")):
            if _WS_NEG_CLAUSE_RE.search(el_text):
                continue
            ev_blob = ""
            if isinstance(getattr(el, "extracted_value", None), dict):
                ev_blob = " ".join(str(v) for v in el.extracted_value.values() if v is not None)
            if ev_blob and _WS_NEG_CLAUSE_RE.search(ev_blob):
                continue
            return True

    for tok in peril_tokens or ():
        for raw_ln in str(tok).splitlines():
            ln = raw_ln.strip()
            if not ln:
                continue
            low = ln.lower()
            has_ws_kw = (
                any(w in low for w in ("windscreen", "w/screen", "cermin", "pecahan cermin"))
                or bool(re.search(r"\b(?:endorsement|end|end\.)\s*89\b", low))
            )
            if not has_ws_kw:
                continue
            if _WS_NEG_CLAUSE_RE.search(ln):
                continue
            # Reject explicit zero-only lines such as "Windscreen Cover: RM 0.00" or "Windscreen 0.00"
            if _WS_ZERO_MONEY_RE.search(ln) and not _WS_POSITIVE_MONEY_RE.search(ln):
                continue
            return True

    if "89" in end_tokens:
        return True

    for k in ("windscreen_sum_insured", "windscreen_coverage", "windscreen"):
        raw = _extract_val(fields.get(k)) if isinstance(fields, dict) else None
        if raw is None or isinstance(raw, bool):
            continue
        s_raw = str(raw).strip()
        if not s_raw or _WS_NEG_CLAUSE_RE.search(s_raw):
            continue
        low_raw = s_raw.lower()
        if low_raw in {"included", "yes", "true", "covered", "1"} or _is_valid_windscreen_amt(_to_float(raw)):
            return True

    return False


def _is_valid_windscreen_amt(val: float | None) -> bool:
    """Validate windscreen coverage amount bounds.
    
    In Malaysia, private car windscreen protection coverage ranges between RM 300 and RM 30,000.
    Rejects calendar years (e.g. 2020..2035) and policy/quotation reference numbers (e.g. 283233).
    """
    if val is None or val <= 0.0:
        return False
    return 500.0 <= val <= 50000.0 and int(val) not in range(2020, 2035)


def _extract_windscreen_from_draft(f: dict[str, Any]) -> float | None:
    """Extract numeric windscreen coverage sum insured directly from draft fields."""
    if not f or not isinstance(f, dict):
        return None
    for k in ("windscreen", "windscreen_sum_insured", "windscreen_coverage", "cermin"):
        v = f.get(k)
        raw = v.get("value") if isinstance(v, dict) else v
        amt = _to_float(raw)
        if amt > 0.0 and _is_valid_windscreen_amt(amt):
            return amt
    return None


def prefetch_comparison_benefit_context(
    db: Session,
    sessions: list[SessionModel],
    extra_company_ids: list[str | None] | None = None,
) -> dict[str, Any]:
    """Batch-load all benefit selections, concepts, extraction lines, records, companies, and towing offerings."""
    draft_ids = sorted({s.draft_id for s in sessions if getattr(s, "draft_id", None)})
    file_ids = sorted({s.uploaded_file_id for s in sessions if getattr(s, "uploaded_file_id", None)})
    cat_rev_ids = sorted({
        s.draft.catalog_revision_id
        for s in sessions
        if getattr(s, "draft", None) and getattr(s.draft, "catalog_revision_id", None)
    })
    comp_ids: set[str] = {c for c in (extra_company_ids or []) if c}
    for s in sessions:
        if getattr(s, "company_id", None):
            comp_ids.add(s.company_id)
        if getattr(s, "draft", None) and getattr(s.draft, "company_id", None):
            comp_ids.add(s.draft.company_id)
        if getattr(s, "uploaded_file", None) and getattr(s.uploaded_file, "insurance_company_id", None):
            comp_ids.add(s.uploaded_file.insurance_company_id)

    selections_by_draft: dict[str, list[DraftBenefitSelection]] = {}
    all_selections_by_draft: dict[str, list[DraftBenefitSelection]] = {}
    concept_ids: set[str] = set()
    if draft_ids:
        for sel in db.scalars(
            select(DraftBenefitSelection).where(DraftBenefitSelection.draft_id.in_(draft_ids))
        ).all():
            all_selections_by_draft.setdefault(sel.draft_id, []).append(sel)
            if sel.state == "current":
                selections_by_draft.setdefault(sel.draft_id, []).append(sel)
            if sel.concept_id:
                concept_ids.add(sel.concept_id)

    concepts_by_id: dict[str, BenefitConcept] = {}
    if concept_ids:
        for c in db.scalars(select(BenefitConcept).where(BenefitConcept.id.in_(list(concept_ids)))).all():
            concepts_by_id[c.id] = c

    ext_records_by_file: dict[str, ExtractionRecord] = {}
    ext_lines_by_file: dict[str, list[ExtractionBenefitLine]] = {}
    if file_ids:
        for rec in db.scalars(
            select(ExtractionRecord)
            .options(
                load_only(
                    ExtractionRecord.id,
                    ExtractionRecord.uploaded_file_id,
                    ExtractionRecord.raw_text,
                    ExtractionRecord.ocr_text,
                    ExtractionRecord.page_text,
                    ExtractionRecord.benefit_lines,
                    ExtractionRecord.method_summary,
                )
            )
            .where(ExtractionRecord.uploaded_file_id.in_(file_ids))
        ).all():
            ext_records_by_file[rec.uploaded_file_id] = rec

        for el, f_id in db.execute(
            select(ExtractionBenefitLine, ExtractionRecord.uploaded_file_id)
            .join(ExtractionRecord, ExtractionBenefitLine.extraction_record_id == ExtractionRecord.id)
            .where(ExtractionRecord.uploaded_file_id.in_(file_ids))
        ).all():
            ext_lines_by_file.setdefault(f_id, []).append(el)

    companies_by_id: dict[str, InsuranceCompany] = {}
    conditions_by_company: dict[str, list[CompanyBenefitCondition]] = {}
    if comp_ids:
        comp_id_list = list(comp_ids)
        for comp in db.scalars(select(InsuranceCompany).where(InsuranceCompany.id.in_(comp_id_list))).all():
            companies_by_id[comp.id] = comp
        from sqlalchemy import or_
        from app.models.tables import CompanyBenefitProfile

        active_prof_ids = list(
            db.scalars(
                select(CompanyBenefitProfile.id).where(
                    CompanyBenefitProfile.is_active == True,
                )
            ).all()
        )
        cond_filter = (
            or_(
                CompanyBenefitCondition.profile_id.in_(active_prof_ids),
                CompanyBenefitCondition.profile_id.is_(None),
            )
            if active_prof_ids
            else CompanyBenefitCondition.profile_id.is_(None)
        )
        for cond in db.scalars(
            select(CompanyBenefitCondition).where(
                CompanyBenefitCondition.company_id.in_(comp_id_list),
                CompanyBenefitCondition.is_active == True,
                cond_filter,
            )
        ).all():
            conditions_by_company.setdefault(cond.company_id, []).append(cond)

    towing_by_rev: dict[str, CatalogOffering] = {}
    if cat_rev_ids:
        for off in db.scalars(
            select(CatalogOffering)
            .join(BenefitConcept, CatalogOffering.concept_id == BenefitConcept.id)
            .where(
                CatalogOffering.catalog_revision_id.in_(cat_rev_ids),
                BenefitConcept.concept_key.in_(["towing", "emergency-towing", "towing-assistance"]),
            )
        ).all():
            towing_by_rev.setdefault(off.catalog_revision_id, off)

    from sqlalchemy import or_ as _or
    from sqlalchemy.orm import selectinload as _selectinload
    from app.models.tables import (
        BenefitCatalog,
        BenefitCatalogRevision,
        BenefitProfile,
        CompanyBenefitBundle,
        CompanyBenefitBundleTier,
    )

    bundles_by_company: dict[str, list[CompanyBenefitBundle]] = {}
    if comp_ids:
        active_prof_id = db.scalars(
            select(BenefitProfile.id).where(BenefitProfile.is_active.is_(True))
        ).first()
        b_stmt = (
            select(CompanyBenefitBundle)
            .where(
                CompanyBenefitBundle.company_id.in_(list(comp_ids)),
                CompanyBenefitBundle.is_active.is_(True),
            )
            .options(
                _selectinload(CompanyBenefitBundle.tiers).selectinload(CompanyBenefitBundleTier.effects)
            )
            .order_by(CompanyBenefitBundle.sort_order.asc(), CompanyBenefitBundle.name.asc())
        )
        if active_prof_id:
            b_stmt = b_stmt.where(
                _or(
                    CompanyBenefitBundle.profile_id == active_prof_id,
                    CompanyBenefitBundle.profile_id.is_(None),
                )
            )
        else:
            b_stmt = b_stmt.where(CompanyBenefitBundle.profile_id.is_(None))
        for bundle in db.scalars(b_stmt).all():
            bundles_by_company.setdefault(bundle.company_id, []).append(bundle)

    catalog_rev_names: dict[str, str] = {}
    if cat_rev_ids:
        for rev_id, cat_name in db.execute(
            select(BenefitCatalogRevision.id, BenefitCatalog.name)
            .join(BenefitCatalog, BenefitCatalogRevision.catalog_id == BenefitCatalog.id)
            .where(BenefitCatalogRevision.id.in_(cat_rev_ids))
        ).all():
            if rev_id and cat_name:
                catalog_rev_names[str(rev_id)] = str(cat_name)

    from app.services.marketing_comparison.dynamic_addons import (
        load_company_addon_and_bundle_catalogs_batch,
    )

    addon_catalogs_by_company = (
        load_company_addon_and_bundle_catalogs_batch(
            db,
            list(comp_ids),
            catalog_revision_ids=cat_rev_ids,
        )
        if comp_ids
        else {}
    )

    return {
        "selections_by_draft": selections_by_draft,
        "all_selections_by_draft": all_selections_by_draft,
        "concepts_by_id": concepts_by_id,
        "ext_records_by_file": ext_records_by_file,
        "ext_lines_by_file": ext_lines_by_file,
        "companies_by_id": companies_by_id,
        "conditions_by_company": conditions_by_company,
        "towing_by_rev": towing_by_rev,
        "bundles_by_company": bundles_by_company,
        "catalog_rev_names": catalog_rev_names,
        "addon_catalogs_by_company": addon_catalogs_by_company,
    }


def _resolve_comparison_benefits(
    db: Session,
    session: SessionModel | None,
    company_id: str | None,
    f: dict[str, Any],
    windscreen_target: float | None = None,
    prefetched: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Single source of truth for extracting Special Perils, Windscreen, LLP, and Towing.
    
    Reads from:
    1. DraftBenefitSelection records
    2. ExtractionBenefitLine records
    3. CompanyBenefitCondition dynamic rules
    4. QuotationDraft scalar fields
    """
    tokens: list[str] = []
    
    # 1. Draft Benefit Selections (strictly state == 'current' for active detection;
    #    track inactive selections to respect explicit Workspace removals over raw PDF fallback)
    draft_id = session.draft_id if session else None
    all_selections: list[DraftBenefitSelection] = []
    if draft_id:
        if prefetched is not None:
            all_selections = list(
                (prefetched.get("all_selections_by_draft") or prefetched["selections_by_draft"]).get(draft_id, ())
            )
        else:
            all_selections = list(
                db.scalars(
                    select(DraftBenefitSelection).where(DraftBenefitSelection.draft_id == draft_id)
                ).all()
            )
    selections = [s for s in all_selections if s.state == "current"]
    inactive_selections = [s for s in all_selections if s.state in ("removed", "available_addon")]

    concept_ids = {s.concept_id for s in all_selections if s.concept_id}
    concepts: dict[str, BenefitConcept] = {}
    if concept_ids:
        if prefetched is not None:
            concepts = {cid: prefetched["concepts_by_id"][cid] for cid in concept_ids if cid in prefetched["concepts_by_id"]}
        else:
            c_list = list(db.scalars(select(BenefitConcept).where(BenefitConcept.id.in_(concept_ids))).all())
            concepts = {c.id: c for c in c_list}

    def _classify_sel_domains(sel: DraftBenefitSelection) -> set[str]:
        matched: set[str] = set()
        c = concepts.get(sel.concept_id) if sel.concept_id else None
        ckey = (c.concept_key if c else "") or ""
        skey = sel.selection_key or ""
        lbl = sel.label_override or (c.label if c else "") or ""
        blob = f"{ckey} {skey} {lbl}".lower()
        if any(w in blob for w in ("windscreen", "w/screen", "cermin")):
            matched.add("windscreen")
        if any(w in blob for w in ("special-peril", "special_peril", "special peril", "flood", "banjir", "peril khas")):
            matched.add("special-perils")
        if any(w in blob for w in ("legal-liability-of-passengers", "legal_liability_of_passengers", "legal liability of passenger", "liability of passenger", "negligent act", "llna")) or re.search(r"\bllop\b", blob):
            matched.add("llop")
        blob_no_llna = re.sub(r"\bllp\s+for\s+negligent\s+acts?\b", " ", blob)
        if any(w in blob_no_llna for w in ("legal-liability-to-passengers", "legal_liability_to_passengers", "legal liability to passenger", "liability to passenger", "lltp")) or (re.search(r"\bllp\b", blob_no_llna) and "llop" not in matched):
            matched.add("llp")
        if "betterment" in blob:
            matched.add("betterment")
        if any(w in blob for w in ("ehailing", "e-hailing", "e hailing", "private hire")):
            matched.add("ehailing")
        if any(w in blob for w in ("strike-riot", "strike, riot", "strike riot", "civil commotion", "srcc")):
            matched.add("srcc")
        if any(w in blob for w in ("child-car-seat", "child-seat", "child car seat", "child safety seat")):
            matched.add("child_seat")
        if any(w in blob for w in ("spray-paint", "respray", "repaint")):
            matched.add("respray")
        if any(w in blob for w in ("battery-depletion", "ev-battery", "battery depletion", "out of charge")):
            matched.add("ev_battery")
        if any(w in blob for w in ("wall-charger", "charger-liability", "charging-cable", "wall charger")):
            matched.add("ev_other")
        if any(w in blob for w in ("towing", "emergency-towing", "towing-assistance", "roadside assistance")):
            matched.add("towing")
        return matched

    active_domains: set[str] = set()
    for s in selections:
        active_domains.update(_classify_sel_domains(s))
    inactive_domains: set[str] = set()
    for s in inactive_selections:
        inactive_domains.update(_classify_sel_domains(s))
    disabled_domains = inactive_domains - active_domains

    towing_sel_display: str | None = None
    for s in selections:
        if s.label_override:
            tokens.append(s.label_override)
        if s.selection_key:
            tokens.append(s.selection_key)
        c = concepts.get(s.concept_id) if s.concept_id else None
        if c:
            if c.label:
                tokens.append(c.label)
            if c.concept_key:
                tokens.append(c.concept_key)
        if isinstance(s.typed_value_override, dict) and s.typed_value_override.get("display_text"):
            disp_txt = str(s.typed_value_override["display_text"])
            tokens.append(disp_txt)
            if "towing" in _classify_sel_domains(s) and not towing_sel_display:
                towing_sel_display = disp_txt
        elif "towing" in _classify_sel_domains(s) and not towing_sel_display:
            lbl_cand = str(s.label_override or (c.label if c else "") or "").strip()
            if lbl_cand:
                towing_sel_display = lbl_cand
                
    # 2. Extraction Benefit Lines & Extraction Record text
    from app.services.marketing_comparison.covernote_classifier import is_covernote_document

    is_covernote_session = bool(
        session and (
            getattr(session, "document_type", "") == "covernote"
            or is_covernote_document(session, db)
        )
    )
    structured_tokens: list[str] = list(tokens)
    has_structured_benefits = bool(selections)
    ext_rec = None
    ext_lines: list[ExtractionBenefitLine] = []
    operative_txt = ""
    _excluded_states = {"not_selected", "omitted", "rejected", "excluded", "declined"}
    _excluded_scopes = {"quotation_available", "pds"}

    def _is_active_ext_line(item: Any) -> bool:
        if isinstance(item, dict):
            inc = str(item.get("inclusion_state") or "").strip().lower()
            sc = str(item.get("source_scope") or "").strip().lower()
        else:
            inc = str(getattr(item, "inclusion_state", "") or "").strip().lower()
            sc = str(getattr(item, "source_scope", "") or "").strip().lower()
        return inc not in _excluded_states and sc not in _excluded_scopes

    if session and session.uploaded_file_id:
        if prefetched is not None:
            ext_lines = list(prefetched["ext_lines_by_file"].get(session.uploaded_file_id, ()))
            ext_rec = prefetched["ext_records_by_file"].get(session.uploaded_file_id)
        else:
            ext_lines = list(
                db.scalars(
                    select(ExtractionBenefitLine)
                    .join(ExtractionRecord, ExtractionBenefitLine.extraction_record_id == ExtractionRecord.id)
                    .where(ExtractionRecord.uploaded_file_id == session.uploaded_file_id)
                ).all()
            )
            ext_rec = db.scalar(
                select(ExtractionRecord)
                .options(
                    load_only(
                        ExtractionRecord.id,
                        ExtractionRecord.uploaded_file_id,
                        ExtractionRecord.raw_text,
                        ExtractionRecord.ocr_text,
                        ExtractionRecord.page_text,
                        ExtractionRecord.benefit_lines,
                        ExtractionRecord.method_summary,
                    )
                )
                .where(ExtractionRecord.uploaded_file_id == session.uploaded_file_id)
            )
        operative_txt, pds_pages = _get_operative_ext_text_and_pds_pages(ext_rec)
        ext_lines = [
            el for el in ext_lines
            if _is_active_ext_line(el)
            and (
                not pds_pages
                or getattr(el, "page_number", None) is None
                or int(el.page_number) not in pds_pages
            )
        ]
        for el in ext_lines:
            if el.raw_label:
                tokens.append(el.raw_label)
                structured_tokens.append(el.raw_label)
                has_structured_benefits = True
            if el.normalized_label:
                tokens.append(el.normalized_label)
                structured_tokens.append(el.normalized_label)
                has_structured_benefits = True

        if ext_rec and isinstance(ext_rec.benefit_lines, list):
            for bl in ext_rec.benefit_lines:
                if isinstance(bl, dict):
                    if not _is_active_ext_line(bl):
                        continue
                    bl_page = bl.get("page_number") or bl.get("page")
                    if bl_page is not None and pds_pages and int(bl_page) in pds_pages:
                        continue
                    for bk in ("raw_label", "normalized_label", "label", "benefit_name", "description"):
                        if bl.get(bk):
                            val_str = str(bl[bk])
                            tokens.append(val_str)
                            structured_tokens.append(val_str)
                            has_structured_benefits = True

    is_ai_extracted = bool(
        selections
        or any(str(getattr(el, "line_id", "") or "").startswith(("gemini_", "rescan_gemini_")) for el in ext_lines)
        or (
            ext_rec is not None
            and (
                any("gemini" in str(m or "").lower() for m in (getattr(ext_rec, "method_summary", None) or ()))
                or any(
                    isinstance(bl, dict) and str(bl.get("line_id") or "").startswith(("gemini_", "rescan_gemini_"))
                    for bl in (getattr(ext_rec, "benefit_lines", None) or ())
                )
            )
        )
    )
    if not is_ai_extracted and ext_rec and operative_txt and not is_covernote_session:
        tokens.append(operative_txt)

    # 3. Add clean scalar fields text (ignore raw JSON/evidence blocks)
    scalar_tokens: list[str] = []
    for k in ("special_perils", "optional_covers", "benefits_selected", "extra_benefits", "llp", "llop", "llp_llop", "towing", "towing_limit", "windscreen_coverage", "windscreen_sum_insured"):
        val = f.get(k)
        if val:
            if isinstance(val, dict):
                clean_v = val.get("value") or val.get("detected_value")
                if clean_v:
                    scalar_tokens.append(str(clean_v))
            elif isinstance(val, list):
                for item in val:
                    if isinstance(item, dict):
                        clean_item = item.get("value") or item.get("detected_value") or item.get("label")
                        if clean_item:
                            scalar_tokens.append(str(clean_item))
                    else:
                        scalar_tokens.append(str(item))
            else:
                scalar_tokens.append(str(val))
    tokens.extend(scalar_tokens)
    structured_tokens.extend(scalar_tokens)

    # Never dump raw multi-page PDF text into peril/towing detection on AI-extracted sessions.
    # Keep raw fallback ONLY for legacy pre-AI sessions that have zero structured benefits/selections.
    perils_used_raw_fallback = False
    if is_ai_extracted or has_structured_benefits:
        peril_tokens = list(structured_tokens)
    elif is_covernote_session:
        peril_tokens = list(structured_tokens)
        p1_txt = ""
        ext_rec_pages = _get_loaded_attr(ext_rec, "page_text", None) if ext_rec else None
        if isinstance(ext_rec_pages, list) and ext_rec_pages:
            first_pg = ext_rec_pages[0]
            if isinstance(first_pg, dict):
                p1_txt = str(first_pg.get("text") or "")
        elif operative_txt:
            p1_txt = operative_txt
        if p1_txt:
            p1_cut = re.split(
                r"(?im)^\s*(?:section\s+a\s*[:\-]|general\s+exceptions|important\s+notice|endorsement\s+wording)\b",
                p1_txt,
                maxsplit=1,
            )[0].strip()
            if p1_cut:
                peril_tokens.append(p1_cut)
                perils_used_raw_fallback = True
    else:
        peril_tokens = list(tokens)

    combined_text = " ".join(tokens).lower()
    peril_combined_text = " ".join(peril_tokens).lower()
    peril_combined_text_lines = "\n".join(str(t) for t in peril_tokens if t).lower()

    # Parse compact endorsement lists (e.g. "Endorsements Attached: 02, 57, 72, 89, 97, 100, 112")
    end_matches = re.findall(
        r"(?:endorsements?|clauses?|perils?)\s*(?:attached|attaching|applied)?\s*[:\-]\s*([0-9a-zA-Z,\s\(\)\.\/]+)",
        peril_combined_text,
        re.IGNORECASE,
    )
    end_tokens: set[str] = set()
    for em in end_matches:
        for t in re.split(r"[,;\s]+", em):
            t_clean = re.sub(r"[^0-9a-zA-Z]", "", t).lower()
            if t_clean:
                end_tokens.add(t_clean)

    # --- SPECIAL PERILS ---
    # Genuine perils: flood, typhoon, storm, landslide, peril khas, special perils, or Endorsement 57
    from app.services.marketing_comparison.special_perils import (
        has_special_perils_evidence,
        is_special_perils_value_included,
    )
    sd = getattr(getattr(session, "draft", None), "scalar_decisions", None)
    sp_field_raw = f.get("special_perils")
    sp_manual_override = is_manual_draft_field(f, "special_perils", scalar_decisions=sd)
    if "special-perils" in disabled_domains and not sp_manual_override:
        has_special_perils = False
    elif sp_manual_override:
        has_special_perils = (
            False
            if is_manual_cleared_field(f, "special_perils", scalar_decisions=sd)
            else is_special_perils_value_included(_extract_val(sp_field_raw))
        )
    else:
        has_special_perils = has_special_perils_evidence(
            text=peril_combined_text_lines,
            endorsements=end_tokens,
            benefit_lines=ext_lines,
            fields=f,
        )
    special_perils_val = "Included" if has_special_perils else None

    # --- WINDSCREEN ---
    windscreen_amount: float | None = None
    ws_key = "windscreen_sum_insured" if is_manual_draft_field(f, "windscreen_sum_insured", scalar_decisions=sd) else (
        "windscreen" if is_manual_draft_field(f, "windscreen", scalar_decisions=sd) else None
    )
    ws_field_raw = f.get(ws_key) if ws_key else (f.get("windscreen_sum_insured") or f.get("windscreen"))
    ws_manual_override = ws_key is not None
    ws_explicitly_removed = (
        ("windscreen" in disabled_domains and not ws_manual_override)
        or (ws_manual_override and (
            is_manual_cleared_field(f, ws_key, scalar_decisions=sd)
            or not _is_valid_windscreen_amt(_to_float(ws_field_raw))
        ))
    )

    if not ws_explicitly_removed:
        # Priority 1: Check ExtractionBenefitLine records for explicit extracted limit
        if ext_lines:
            for el in ext_lines:
                el_text = f"{el.raw_label or ''} {el.normalized_label or ''}".lower()
                if any(w in el_text for w in ("windscreen", "w/screen", "cermin")):
                    # Check candidate mappings first (contains coverage_limit)
                    for m in (el.candidate_mappings or []):
                        if isinstance(m, dict) and m.get("coverage_limit"):
                            v = _to_float(m.get("coverage_limit"))
                            if _is_valid_windscreen_amt(v):
                                windscreen_amount = v
                                break
                    if windscreen_amount:
                        break
                    # Check extracted value
                    if isinstance(el.extracted_value, dict):
                        v = _to_float(el.extracted_value.get("coverage_limit") or el.extracted_value.get("limit") or el.extracted_value.get("sum_insured") or el.extracted_value.get("value") or el.extracted_value.get("amount"))
                        if _is_valid_windscreen_amt(v):
                            windscreen_amount = v
                            break
                    cand_cl = getattr(el, "coverage_limit", None)
                    if cand_cl:
                        v = _to_float(cand_cl)
                        if _is_valid_windscreen_amt(v):
                            windscreen_amount = v
                            break
                    if windscreen_amount:
                        break

    # Priority 2: Check DraftBenefitSelection records
    if not ws_explicitly_removed and windscreen_amount is None:
        for s in selections:
            s_text = f"{s.label_override or ''} {s.selection_key or ''}".lower()
            if "windscreen" in s_text or "cermin" in s_text:
                if isinstance(s.typed_value_override, dict):
                    t_amt = _to_float(s.typed_value_override.get("coverage") or s.typed_value_override.get("coverage_limit") or s.typed_value_override.get("limit") or s.typed_value_override.get("sum_insured") or s.typed_value_override.get("amount") or s.typed_value_override.get("value"))
                    if _is_valid_windscreen_amt(t_amt):
                        windscreen_amount = t_amt
                        break
                m = re.search(r"(?:rm|myr)\s*([0-9]{1,3}(?:,[0-9]{3})+(?:\.[0-9]+)?|[1-9][0-9]{2,4}(?:\.[0-9]+)?)", s.label_override or "", re.IGNORECASE)
                if m:
                    amt = _to_float(m.group(1).replace(",", ""))
                    if _is_valid_windscreen_amt(amt):
                        windscreen_amount = amt
                        break

    # Priority 3: Check scalar draft fields (windscreen_coverage or windscreen_sum_insured or optional_cover_amount)
    if not ws_explicitly_removed and windscreen_amount is None:
        cand_ws = _to_float(f.get("windscreen_coverage") or f.get("windscreen_sum_insured") or f.get("windscreen"))
        if _is_valid_windscreen_amt(cand_ws):
            windscreen_amount = cand_ws
        elif any(w in str(f.get("optional_covers") or "").lower() for w in ("windscreen", "cermin")) and f.get("optional_cover_amount"):
            cand_opt = _to_float(f.get("optional_cover_amount"))
            if _is_valid_windscreen_amt(cand_opt):
                windscreen_amount = cand_opt

    # Priority 4: Explicit line-level currency tokens mentioning windscreen (never search entire document)
    if not ws_explicitly_removed and windscreen_amount is None:
        lines_to_check: list[str] = []
        for tok in peril_tokens:
            if "\n" in tok:
                lines_to_check.extend(tok.splitlines())
            else:
                lines_to_check.append(tok)

        for line in lines_to_check:
            line_clean = line.strip()
            line_lower = line_clean.lower()
            if "windscreen" in line_lower or "cermin" in line_lower or "w/screen" in line_lower:
                # Pattern 1: Explicit sum in parentheses or after prefix e.g. "Windscreen (RM10000.00)" or "Windscreen Damage RM 10,000.00"
                m = re.search(
                    r"(?:windscreen|w/screen|cermin)[^\d\n\r]{0,40}?(?:\(|rm\s*|myr\s*)?([1-9][0-9]{0,2}(?:,[0-9]{3})+(?:\.[0-9]+)?|[1-9][0-9]{2,4}(?:\.[0-9]+)?)(?![0-9])",
                    line_clean,
                    re.IGNORECASE,
                )
                if m:
                    amt = _to_float(m.group(1).replace(",", ""))
                    if _is_valid_windscreen_amt(amt):
                        windscreen_amount = amt
                        break
                # Pattern 2: General RM on the exact same line
                m2 = re.search(
                    r"(?:rm|myr)\s*([1-9][0-9]{0,2}(?:,[0-9]{3})+(?:\.[0-9]+)?|[1-9][0-9]{2,4}(?:\.[0-9]+)?)(?![0-9])",
                    line_clean,
                    re.IGNORECASE,
                )
                if m2:
                    amt = _to_float(m2.group(1).replace(",", ""))
                    if _is_valid_windscreen_amt(amt):
                        windscreen_amount = amt
                        break

    windscreen_mentioned = _has_positive_windscreen_mention(
        ws_explicitly_removed=ws_explicitly_removed,
        active_domains=active_domains,
        ext_lines=ext_lines,
        peril_tokens=peril_tokens,
        end_tokens=end_tokens,
        fields=f,
    )

    # Priority 5: Fallback to tenure target windscreen ONLY when windscreen is positively mentioned
    if not ws_explicitly_removed and windscreen_amount is None and windscreen_mentioned:
        if windscreen_target and _is_valid_windscreen_amt(to_decimal(windscreen_target, ZERO)):
            windscreen_amount = to_decimal(windscreen_target, ZERO)

    # --- LLP & LLOP (Separated) ---
    _llp_exclude_re = re.compile(
        r"\b(?:offence\s+under\s+the\s+law|without\s+extending|against\s+claims\s+from\s+passengers|"
        r"excludes?|not\s+covered|not\s+included|tidak\s+termasuk)\b",
        re.IGNORECASE,
    )
    _llp_pos_re = re.compile(
        r"\b(?:legal\s+liability\s+to\s+passengers?|liability\s+to\s+passengers?|lltp|llp)\b",
        re.IGNORECASE,
    )
    _llop_pos_re = re.compile(
        r"\b(?:legal\s+liability\s+of\s+passengers?|liability\s+of\s+passengers?|"
        r"llp\s+for\s+negligent\s+acts?|negligent\s+acts?|llop|llna)\b",
        re.IGNORECASE,
    )

    llp_only_raw = f.get("llp")
    llp_only_manual = is_manual_draft_field(f, "llp", scalar_decisions=sd)
    llop_only_raw = f.get("llop")
    llop_only_manual = is_manual_draft_field(f, "llop", scalar_decisions=sd)
    llp_comb_raw = f.get("llp_llop")
    llp_comb_manual = is_manual_draft_field(f, "llp_llop", scalar_decisions=sd)

    if "llp" in disabled_domains and not llp_only_manual:
        has_llp = False
    elif llp_only_manual:
        has_llp = (
            False
            if is_manual_cleared_field(f, "llp", scalar_decisions=sd)
            else is_special_perils_value_included(_extract_val(llp_only_raw))
        )
    elif "llp" in active_domains or "100" in end_tokens or bool(re.search(r"\b(?:endorsement|endt?\.?)\s*100\b", peril_combined_text)):
        has_llp = True
    else:
        has_llp = any(
            _llp_pos_re.search(re.sub(r"\bllp\s+for\s+negligent\s+acts?\b", " ", ln, flags=re.IGNORECASE))
            and not _llp_exclude_re.search(ln)
            for tok in peril_tokens
            for ln in str(tok).splitlines()
            if ln.strip()
        )

    if "llop" in disabled_domains and not llop_only_manual:
        has_llop = False
    elif llop_only_manual:
        has_llop = (
            False
            if is_manual_cleared_field(f, "llop", scalar_decisions=sd)
            else is_special_perils_value_included(_extract_val(llop_only_raw))
        )
    elif "llop" in active_domains or "72" in end_tokens or bool(re.search(r"\b(?:endorsement|endt?\.?)\s*72\b", peril_combined_text)):
        has_llop = True
    else:
        has_llop = any(
            _llop_pos_re.search(ln) and not _llp_exclude_re.search(ln)
            for tok in peril_tokens
            for ln in str(tok).splitlines()
            if ln.strip()
        )

    llp_val = "Included" if has_llp else None
    llop_val = "Included" if has_llop else None
    if not llp_only_manual and not llop_only_manual and llp_comb_manual:
        llp_llop_val = (
            None
            if is_manual_cleared_field(f, "llp_llop", scalar_decisions=sd)
            else ("Included" if is_special_perils_value_included(_extract_val(llp_comb_raw)) else None)
        )
    else:
        llp_llop_val = "Included" if (has_llp or has_llop) else None

    # --- TOWING ---
    from app.domain.quote_sync_engine import resolve_session_company_id

    target_comp_id = company_id or resolve_session_company_id(session)
    comp_obj = None
    comp_name_str = ""
    if target_comp_id:
        comp_obj = prefetched["companies_by_id"].get(target_comp_id) if prefetched is not None else db.get(InsuranceCompany, target_comp_id)
        if comp_obj and comp_obj.name:
            comp_name_str = comp_obj.name
    if not comp_name_str and session:
        comp_name_str = getattr(session, "detected_company", "") or ""
    if not comp_name_str:
        comp_name_str = _safe_str(f.get("insurance_company"))

    towing_uncertain = False
    towing_uncertain_reason: str | None = None
    bundle_towing_km: str | None = None
    selection_review_flags: dict[str, str] = {}

    for sel in selections:
        sel_ev_chk = getattr(sel, "evidence_snapshot", None)
        if isinstance(sel_ev_chk, dict) and sel_ev_chk.get("plan_tier_uncertain"):
            sel_c = concepts.get(sel.concept_id) if sel.concept_id else None
            sel_blob = " ".join([
                str(sel.selection_key or ""),
                str(sel.label_override or ""),
                str(getattr(sel_c, "label", "") or ""),
            ]).lower()
            fk = (
                "towing_limit"
                if any(k in sel_blob for k in ("towing", "private car 365", "motor pa", "smart driver", "e-assist", "oto 360", "autobuddy", "motorshield", "motor easy"))
                else "extra_addons"
            )
            selection_review_flags.setdefault(
                fk,
                str(sel_ev_chk.get("needs_review_reason") or "").strip()
                or f"Plan level uncertain on {sel.label_override or getattr(sel_c, 'label', 'benefit')} — please verify.",
            )

    from app.extraction.entity_classifier import is_motorcycle_or_lorry

    vtype_ctx = _safe_str(f.get("vehicle_type"))
    if not vtype_ctx and session is not None:
        tv_ctx = getattr(session, "tracked_vehicle", None)
        if tv_ctx is None and getattr(session, "tenure", None) is not None:
            tv_ctx = getattr(session.tenure, "tracked_vehicle", None)
        if tv_ctx is not None:
            vtype_ctx = str(getattr(tv_ctx, "vehicle_type", "") or "").strip()
    cmodel_ctx = _safe_str(f.get("car_model"))
    towing_excluded_vehicle = is_motorcycle_or_lorry(
        vehicle_type=vtype_ctx,
        car_model=cmodel_ctx,
        capacity_str=_safe_str(f.get("engine_cc")),
    )

    # Resolve authoritative active DB CompanyBenefitBundle & towing upgrade before legacy fallback
    towing_manual_key = (
        "towing_limit"
        if is_manual_draft_field(f, "towing_limit", scalar_decisions=sd)
        else ("towing" if is_manual_draft_field(f, "towing", scalar_decisions=sd) else None)
    )
    towing_field_raw = f.get(towing_manual_key) if towing_manual_key else (f.get("towing") or f.get("towing_limit"))
    towing_manual_override = towing_manual_key is not None
    disabled_bundle_aliases: list[str] = []
    disabled_bundle_ids: set[str] = set()
    selected_bundle_dict: dict[str, Any] | None = None
    sb_manual = is_manual_draft_field(f, "selected_bundle", scalar_decisions=sd)
    if sb_manual:
        if not is_manual_cleared_field(f, "selected_bundle", scalar_decisions=sd):
            raw_sb = _extract_val(f.get("selected_bundle"))
            if isinstance(raw_sb, dict) and raw_sb.get("bundle_id"):
                selected_bundle_dict = dict(raw_sb)
    if target_comp_id:
        from app.models.tables import BenefitCatalog, BenefitCatalogRevision
        from app.services.bundle_plan_matcher import match_bundle_for_selection, match_bundle_for_text, resolve_bundle_tier
        from app.services.company_benefit_bundle_service import load_active_company_bundles

        if prefetched is not None and "bundles_by_company" in prefetched:
            comp_bundles = prefetched["bundles_by_company"].get(target_comp_id) or []
        else:
            comp_bundles = load_active_company_bundles(db, target_comp_id)

        if comp_bundles:
            cat_name = ""
            if session and getattr(session, "draft", None):
                cat_rev_id = getattr(session.draft, "catalog_revision_id", None)
                if cat_rev_id:
                    if prefetched is not None and "catalog_rev_names" in prefetched:
                        cat_name = prefetched["catalog_rev_names"].get(str(cat_rev_id), "")
                    elif db is not None:
                        rev_row = db.execute(
                            select(BenefitCatalog.name)
                            .join(BenefitCatalogRevision, BenefitCatalogRevision.catalog_id == BenefitCatalog.id)
                            .where(BenefitCatalogRevision.id == cat_rev_id)
                        ).scalar_one_or_none()
                        if rev_row:
                            cat_name = str(rev_row)
            active_bundle_ids: set[str] = set()
            matched_bundle = None
            matched_sel = None
            for sel in selections:
                mb = match_bundle_for_selection(sel, None, concepts.get(sel.concept_id) if sel.concept_id else None, comp_bundles, catalog_name=cat_name)
                if mb is not None:
                    active_bundle_ids.add(str(mb.id))
                    if matched_bundle is None:
                        matched_bundle = mb
                        matched_sel = sel
            inactive_bundle_ids: set[str] = set()
            for sel in inactive_selections:
                sel_ev_inact = getattr(sel, "evidence_snapshot", None)
                if isinstance(sel_ev_inact, dict) and sel_ev_inact.get("deactivated_by_comparison_sync"):
                    continue
                mb_inact = match_bundle_for_selection(sel, None, concepts.get(sel.concept_id) if sel.concept_id else None, comp_bundles, catalog_name=cat_name)
                if mb_inact is not None:
                    inactive_bundle_ids.add(str(mb_inact.id))
            disabled_bundle_ids = inactive_bundle_ids - active_bundle_ids
            for b in comp_bundles:
                if str(b.id) in disabled_bundle_ids:
                    for al in (getattr(b, "name", None), getattr(b, "bundle_key", None), *(getattr(b, "match_aliases", None) or [])):
                        al_s = str(al or "").strip().lower()
                        if al_s and al_s not in disabled_bundle_aliases:
                            disabled_bundle_aliases.append(al_s)
            if matched_bundle is None and not sb_manual:
                eligible_bundles = [b for b in comp_bundles if str(b.id) not in disabled_bundle_ids]
                matched_bundle = match_bundle_for_text(combined_text, eligible_bundles, catalog_name=cat_name)
            if matched_bundle is not None:
                chosen_tier, is_unc = resolve_bundle_tier(
                    matched_bundle,
                    selection=matched_sel,
                    extra_text=combined_text,
                )
                if chosen_tier is not None:
                    sel_ev = (getattr(matched_sel, "evidence_snapshot", None) or {}) if matched_sel else {}
                    if isinstance(sel_ev, dict) and sel_ev.get("plan_tier_uncertain") is False:
                        is_unc = False
                    elif isinstance(sel_ev, dict) and sel_ev.get("plan_tier_uncertain") is True:
                        is_unc = True
                    # Find towing effect in chosen tier (upgrade_to_box2 or add_to_box2 targeting towing)
                    eff_match = None
                    for eff in sorted(getattr(chosen_tier, "effects", []) or [], key=lambda x: getattr(x, "sort_order", 0)):
                        eff_type = str(getattr(eff, "effect_type", "") or "")
                        if eff_type == "hide_from_box1":
                            continue
                        disp_title = str(getattr(eff, "display_title", "") or "")
                        tc = str(getattr(eff, "target_concept_id", "") or "")
                        target_concept = next((c for k, c in concepts.items() if str(k) == tc), None)
                        target_key = str(getattr(target_concept, "concept_key", "") or "").lower()
                        if eff_type in ("upgrade_to_box2", "add_to_box2") and (
                            target_key == "towing" or "towing" in disp_title.lower()
                        ):
                            eff_match = eff
                            break
                    tier_tow_val: str | None = None
                    if eff_match is not None:
                        cv = str(getattr(eff_match, "comparison_value", "") or "").strip()
                        if not cv:
                            tl_raw = str(getattr(eff_match, "display_title", "") or "")
                            if "unlimited" in tl_raw.lower():
                                cv = "Unlimited"
                            else:
                                m_cv = re.search(r"((?:rm\s*)?[\d,]+\s*(?:km)?)", tl_raw, re.IGNORECASE)
                                cv = m_cv.group(1).strip() if m_cv else tl_raw
                        if cv:
                            tier_tow_val = cv
                            if not towing_excluded_vehicle and not towing_manual_override and "towing" not in disabled_domains:
                                bundle_towing_km = cv
                                towing_uncertain = bool(is_unc)
                                if towing_uncertain:
                                    towing_uncertain_reason = (
                                        f"Plan level not detected on {matched_bundle.name} — defaulted to {chosen_tier.label}. Please verify."
                                    )
                                    selection_review_flags["towing_limit"] = towing_uncertain_reason
                    if not sb_manual:
                        selected_bundle_dict = {
                            "bundle_id": str(matched_bundle.id),
                            "bundle_key": str(matched_bundle.bundle_key),
                            "bundle_name": str(matched_bundle.name),
                            "tier_id": str(chosen_tier.id),
                            "tier_key": str(chosen_tier.tier_key),
                            "tier_label": str(chosen_tier.label),
                            "towing_effect": tier_tow_val,
                        }
    if not comp_name_str and session and getattr(session, "draft", None) and getattr(session.draft, "company_id", None):
        d_cid = session.draft.company_id
        comp_obj = prefetched["companies_by_id"].get(d_cid) if prefetched is not None else db.get(InsuranceCompany, d_cid)
        if comp_obj and comp_obj.name:
            comp_name_str = comp_obj.name
    if not comp_name_str:
        comp_name_str = str(f.get("insurance_company") or f.get("company_name") or f.get("insurer") or getattr(session, "detected_company", None) or "")

    towing_limit_val: str | None = None
    # Grounding from CatalogOfferings in draft catalog revision
    if session and getattr(session, "draft", None) and getattr(session.draft, "catalog_revision_id", None):
        cat_rev_id = session.draft.catalog_revision_id
        if prefetched is not None:
            tow_offering = prefetched["towing_by_rev"].get(cat_rev_id)
        else:
            tow_offering = db.scalar(
                select(CatalogOffering)
                .join(BenefitConcept, CatalogOffering.concept_id == BenefitConcept.id)
                .where(
                    CatalogOffering.catalog_revision_id == cat_rev_id,
                    BenefitConcept.concept_key.in_(["towing", "emergency-towing", "towing-assistance"]),
                )
            )
        if tow_offering:
            if tow_offering.display_value and any(c.isdigit() for c in tow_offering.display_value):
                towing_limit_val = tow_offering.display_value
            elif isinstance(tow_offering.typed_value, dict) and tow_offering.typed_value.get("value"):
                t_val = str(tow_offering.typed_value.get("value")).strip()
                t_unit = tow_offering.typed_value.get("unit") or "KM"
                if re.match(r"^\d[\d,]*(?:\.\d+)?$", t_val):
                    towing_limit_val = f"{t_val} {t_unit}"
                else:
                    towing_limit_val = t_val

    towing_field_raw = (
        f.get(towing_manual_key)
        if towing_manual_key
        else (f.get("towing_limit") if f.get("towing_limit") is not None else f.get("towing"))
    )
    raw_towing = _safe_str(towing_field_raw)

    if towing_manual_override:
        if not raw_towing or (towing_manual_key and is_manual_cleared_field(f, towing_manual_key, scalar_decisions=sd)):
            clean_towing = "Not Included"
        else:
            clean_towing = normalize_towing_km(raw_towing, combined_text="", company_name=comp_name_str)
    elif towing_excluded_vehicle:
        clean_towing = "Not Included"
    elif "towing" in disabled_domains and not towing_manual_override:
        clean_towing = "Not Included"
    elif (
        bundle_towing_km
        and towing_uncertain
        and not disabled_bundle_ids
        and (
            (towing_sel_display and "unlimited" in towing_sel_display.lower())
            or bool(re.search(r"\bunlimited\s+(?:towing|mileage|distance|auto\s+assistance)\b", peril_combined_text))
        )
    ):
        clean_towing = "Unlimited"
        towing_uncertain = False
        towing_uncertain_reason = None
        selection_review_flags.pop("towing_limit", None)
    elif bundle_towing_km and not towing_manual_override:
        clean_towing = bundle_towing_km
    elif towing_sel_display and "unlimited" in towing_sel_display.lower() and not towing_manual_override:
        clean_towing = "Unlimited"
    else:
        effective_ext_towing = towing_sel_display or raw_towing
        clean_towing = resolve_insurer_towing_limit(
            company_name=comp_name_str,
            combined_text=peril_combined_text if is_covernote_session else combined_text,
            extracted_towing=effective_ext_towing,
            catalog_display_value=towing_limit_val,
            company_obj=comp_obj,
            disabled_bundle_aliases=disabled_bundle_aliases,
            vehicle_type=vtype_ctx,
            is_towing_excluded=towing_excluded_vehicle,
        )
        if clean_towing == "-":
            clean_towing = None

    canonical_perils_list = format_canonical_perils(peril_combined_text_lines, peril_tokens)

    # Build detailed perils breakdown with exact price detection
    detailed_perils: list[dict[str, Any]] = []
    seen_peril_names: set[str] = set()

    # 1. From ExtractionBenefitLine records (reusing already-loaded ext_lines)
    if ext_lines or (session and session.uploaded_file_id):
        for el in ext_lines:
            lbl = el.raw_label or el.normalized_label
            if not lbl:
                continue
            lbl_clean = lbl.strip()
            norm_k = lbl_clean.lower()
            if norm_k in seen_peril_names:
                continue

            cost_val = 0.0
            limit_val = None
            ev = el.evidence if isinstance(el.evidence, dict) else {}
            if ev.get("premium_cost"):
                cost_val = _to_float(ev.get("premium_cost"))
            if ev.get("coverage_limit"):
                limit_val = str(ev.get("coverage_limit"))

            for m in (el.candidate_mappings or []):
                if isinstance(m, dict):
                    if cost_val == 0.0 and m.get("premium_cost"):
                        cost_val = _to_float(m.get("premium_cost"))
                    if not limit_val and m.get("coverage_limit"):
                        limit_val = str(m.get("coverage_limit"))

            seen_peril_names.add(norm_k)
            detailed_perils.append({
                "name": lbl_clean,
                "coverage_limit": limit_val,
                "premium_cost": cost_val,
                "has_cost": cost_val > 0.0,
                "is_included": cost_val == 0.0 or "included" in str(ev.get("value", "")).lower() or "free" in str(ev.get("value", "")).lower(),
            })

        # Also fallback to ext_rec.benefit_lines if ext_lines was empty
        if not detailed_perils and ext_rec and isinstance(ext_rec.benefit_lines, list):
            for bl in ext_rec.benefit_lines:
                if not isinstance(bl, dict) or not _is_active_ext_line(bl):
                    continue
                lbl = bl.get("raw_label") or bl.get("label") or bl.get("benefit_name") or bl.get("description")
                if not lbl:
                    continue
                lbl_clean = str(lbl).strip()
                norm_k = lbl_clean.lower()
                if norm_k in seen_peril_names:
                    continue
                cost_val = _to_float(bl.get("premium_cost") or bl.get("amount") or bl.get("cost"))
                limit_val = bl.get("coverage_limit") or bl.get("limit") or bl.get("sum_insured")
                seen_peril_names.add(norm_k)
                detailed_perils.append({
                    "name": lbl_clean,
                    "coverage_limit": str(limit_val) if limit_val else None,
                    "premium_cost": cost_val,
                    "has_cost": cost_val > 0.0,
                    "is_included": cost_val == 0.0 or "included" in str(bl.get("value", "")).lower(),
                })

    # 2. Synthesize canonical items if not already populated in detailed_perils
    def _is_peril_already_represented(keywords: tuple[str, ...]) -> bool:
        return any(any(kw in name for kw in keywords) for name in seen_peril_names)

    if windscreen_amount and not _is_peril_already_represented(("windscreen", "cermin", "w/screen")):
        ws_cost = q2(to_decimal(windscreen_amount, ZERO) * Decimal("0.15"))
        seen_peril_names.add("windscreen protection")
        detailed_perils.append({
            "name": "Windscreen Protection",
            "coverage_limit": f"RM {windscreen_amount:,.2f}",
            "premium_cost": ws_cost,
            "has_cost": True,
            "is_included": False,
        })

    if (is_special_perils_value_included(special_perils_val) or "FLOOD" in canonical_perils_list) and not _is_peril_already_represented(("special peril", "flood", "banjir", "peril khas", "storm", "natural disaster")):
        seen_peril_names.add("special perils (flood & storm)")
        detailed_perils.append({
            "name": "Special Perils (Flood & Storm)",
            "coverage_limit": "Vehicle Sum Insured",
            "premium_cost": 0.0,
            "has_cost": False,
            "is_included": True,
        })

    if ("LLP" in canonical_perils_list or llp_val) and not _is_peril_already_represented(("liability to passenger", "lltp", "legal liability to passengers")):
        seen_peril_names.add("legal liability to passengers (llp)")
        detailed_perils.append({
            "name": "Legal Liability to Passengers (LLP)",
            "coverage_limit": "Statutory",
            "premium_cost": 41.85,
            "has_cost": True,
            "is_included": False,
        })

    if ("LLOP" in canonical_perils_list or llop_val) and not _is_peril_already_represented(("liability of passenger", "llop", "negligent act", "llna")):
        seen_peril_names.add("legal liability of passengers (llop)")
        detailed_perils.append({
            "name": "Legal Liability of Passengers (LLOP)",
            "coverage_limit": "Statutory",
            "premium_cost": 7.50,
            "has_cost": True,
            "is_included": False,
        })

    if clean_towing and not _is_peril_already_represented(("towing", "roadside", "tunda")):
        seen_peril_names.add("roadside towing")
        detailed_perils.append({
            "name": f"Roadside Towing ({clean_towing})",
            "coverage_limit": clean_towing,
            "premium_cost": 0.0,
            "has_cost": False,
            "is_included": True,
        })

    if "CART" in canonical_perils_list and not _is_peril_already_represented(("cart", "assessed repair time", "loss of use")):
        seen_peril_names.add("cart")
        detailed_perils.append({
            "name": "Compensation for Assessed Repair Time (CART)",
            "coverage_limit": "Policy Schedule / Endorsement 112",
            "premium_cost": 0.0,
            "has_cost": False,
            "is_included": True,
        })

    if "BETTERMENT" in canonical_perils_list and not _is_peril_already_represented(("betterment", "waiver of betterment")):
        seen_peril_names.add("betterment")
        detailed_perils.append({
            "name": "Waiver of Betterment",
            "coverage_limit": "Waived / Endorsement 113",
            "premium_cost": 0.0,
            "has_cost": False,
            "is_included": True,
        })

    if "NCD RELIEF" in canonical_perils_list and not _is_peril_already_represented(("ncd relief", "current year ncd")):
        seen_peril_names.add("ncd relief")
        detailed_perils.append({
            "name": "Current Year NCD Relief",
            "coverage_limit": "Endorsement 111",
            "premium_cost": 0.0,
            "has_cost": False,
            "is_included": True,
        })

    if "PA" in canonical_perils_list and not _is_peril_already_represented(("personal accident", "driver pa", "oto 360", "motor pa plus", "dpa", "dppp", "dpp", "sdpa", "autobuddy", "cash care")):
        seen_peril_names.add("personal accident")
        detailed_perils.append({
            "name": "Personal Accident (Driver & Passengers)",
            "coverage_limit": "Endorsement N4 / Rider",
            "premium_cost": 0.0,
            "has_cost": False,
            "is_included": True,
        })

    if "SRCC" in canonical_perils_list and not _is_peril_already_represented(("strike", "riot", "srcc", "civil commotion")):
        seen_peril_names.add("srcc")
        detailed_perils.append({
            "name": "Strike, Riot & Civil Commotion (SRCC)",
            "coverage_limit": "Endorsement 25/101",
            "premium_cost": 0.0,
            "has_cost": False,
            "is_included": True,
        })

    if "ALL DRIVERS" in canonical_perils_list and not _is_peril_already_represented(("all drivers", "unnamed drivers", "semua pemandu")):
        seen_peril_names.add("all drivers")
        detailed_perils.append({
            "name": "All Drivers Coverage",
            "coverage_limit": "Endorsement 108",
            "premium_cost": 0.0,
            "has_cost": False,
            "is_included": True,
        })

    # Bypass normalization for manual overrides
    if towing_manual_override:
        clean_towing = (
            "Not Included"
            if (not raw_towing or (towing_manual_key and is_manual_cleared_field(f, towing_manual_key, scalar_decisions=sd)))
            else raw_towing
        )
    if sp_manual_override:
        raw_sp_ov = _safe_str(sp_field_raw)
        special_perils_val = (
            None
            if is_manual_cleared_field(f, "special_perils", scalar_decisions=sd)
            else (raw_sp_ov if is_special_perils_value_included(raw_sp_ov) else None)
        )
    if llp_only_manual:
        raw_llp_ov = _safe_str(llp_only_raw)
        llp_val = (
            None
            if is_manual_cleared_field(f, "llp", scalar_decisions=sd)
            else (raw_llp_ov if is_special_perils_value_included(raw_llp_ov) else None)
        )
    if llop_only_manual:
        raw_llop_ov = _safe_str(llop_only_raw)
        llop_val = (
            None
            if is_manual_cleared_field(f, "llop", scalar_decisions=sd)
            else (raw_llop_ov if is_special_perils_value_included(raw_llop_ov) else None)
        )
    if llp_comb_manual and not llp_only_manual and not llop_only_manual:
        raw_comb_ov = _safe_str(llp_comb_raw)
        llp_llop_val = (
            None
            if is_manual_cleared_field(f, "llp_llop", scalar_decisions=sd)
            else (raw_comb_ov if is_special_perils_value_included(raw_comb_ov) else None)
        )
    else:
        llp_llop_val = (
            "Included"
            if (is_special_perils_value_included(llp_val) or is_special_perils_value_included(llop_val))
            else None
        )
    if ws_manual_override:
        ws_v = _to_float(ws_field_raw)
        windscreen_amount = None if ws_explicitly_removed else (ws_v if _is_valid_windscreen_amt(ws_v) else None)

    # --- 3. Unified Benefit Evaluation Engine ---
    plan_name = str(f.get("plan_name") or f.get("product_name") or f.get("product_tier") or combined_text)
    
    base_benefits = []
    if windscreen_amount:
        base_benefits.append(EvaluatedBenefit(concept_id="windscreen", display_title="Windscreen Protection", display_description=f"RM {windscreen_amount:,.2f}"))
    if is_special_perils_value_included(special_perils_val):
        base_benefits.append(EvaluatedBenefit(concept_id="special_perils", display_title="Special Perils (Flood & Storm)", display_description=special_perils_val))
    if is_special_perils_value_included(llp_val):
        base_benefits.append(EvaluatedBenefit(concept_id="llp", display_title="Legal Liability to Passengers (LLP)", display_description=llp_val))
    if is_special_perils_value_included(llop_val):
        base_benefits.append(EvaluatedBenefit(concept_id="llop", display_title="Legal Liability of Passengers (LLOP)", display_description=llop_val))
    if clean_towing:
        base_benefits.append(EvaluatedBenefit(concept_id="towing", display_title="Roadside Towing", display_description=clean_towing))
    for sel in selections:
        if sel.state in ("current", "included", "selected") and sel.concept_id:
            sel_cid = str(sel.concept_id)
            if not any(b.concept_id == sel_cid for b in base_benefits):
                tv_o = sel.typed_value_override if isinstance(sel.typed_value_override, dict) else {}
                sel_desc = str(tv_o.get("display_text") or tv_o.get("value") or sel.label_override or "")
                base_benefits.append(
                    EvaluatedBenefit(
                        concept_id=sel_cid,
                        display_title=str(sel.label_override or sel.selection_key or sel_cid)[:50],
                        display_description=sel_desc[:120],
                    )
                )
        
    target_comp_id = company_id or resolve_session_company_id(session)

    if target_comp_id and base_benefits:
        preloaded_conds = (
            prefetched["conditions_by_company"].get(target_comp_id, [])
            if prefetched is not None
            else None
        )
        evaluated = BenefitEvaluationEngine.evaluate_benefits_for_plan(
            db=db,
            company_id=target_comp_id,
            profile_id=None,
            base_benefits=base_benefits,
            plan_name=plan_name,
            preloaded_conditions=preloaded_conds,
        )
        
        # Apply the evaluated results back to scalars
        eval_map = {b.concept_id: b for b in evaluated if not b.is_hidden}
        
        if "windscreen" not in eval_map and not ws_manual_override:
            windscreen_amount = None
        
        if "special_perils" not in eval_map and not sp_manual_override:
            special_perils_val = None
        elif "special_perils" in eval_map and eval_map["special_perils"].is_modified and not sp_manual_override:
            special_perils_val = eval_map["special_perils"].display_description
                
        if "llp" not in eval_map and not llp_only_manual:
            llp_val = None
        elif "llp" in eval_map and eval_map["llp"].is_modified and not llp_only_manual:
            llp_val = eval_map["llp"].display_description

        if "llop" not in eval_map and not llop_only_manual:
            llop_val = None
        elif "llop" in eval_map and eval_map["llop"].is_modified and not llop_only_manual:
            llop_val = eval_map["llop"].display_description

        if not llp_comb_manual:
            llp_llop_val = "Included" if (is_special_perils_value_included(llp_val) or is_special_perils_value_included(llop_val)) else None
                
        if "towing" not in eval_map and not towing_manual_override:
            clean_towing = None
        else:
            if "towing" in eval_map and eval_map["towing"].is_modified and not towing_manual_override:
                clean_towing = getattr(eval_map["towing"], "display_value", None) or eval_map["towing"].display_description
                
        # Update detailed_perils based on engine overrides
        for dp in detailed_perils:
            n_lower = dp["name"].lower()
            if "towing" in n_lower:
                if "towing" not in eval_map and not towing_manual_override:
                    dp["name"] = "HIDDEN"
                elif "towing" in eval_map and eval_map["towing"].is_modified:
                    dp["name"] = eval_map["towing"].display_title if eval_map["towing"].display_title != "Roadside Towing" else dp["name"]
                    dp["coverage_limit"] = getattr(eval_map["towing"], "display_value", None) or eval_map["towing"].display_description
            elif "special peril" in n_lower or "flood" in n_lower:
                if "special_perils" not in eval_map and not sp_manual_override:
                    dp["name"] = "HIDDEN"
                elif "special_perils" in eval_map and eval_map["special_perils"].is_modified:
                    dp["name"] = eval_map["special_perils"].display_title if eval_map["special_perils"].display_title != "Special Perils (Flood & Storm)" else dp["name"]
                    dp["coverage_limit"] = eval_map["special_perils"].display_description
            elif "llop" in n_lower or "liability of passenger" in n_lower:
                if "llop" not in eval_map and not llop_only_manual:
                    dp["name"] = "HIDDEN"
                elif "llop" in eval_map and eval_map["llop"].is_modified:
                    dp["name"] = eval_map["llop"].display_title if eval_map["llop"].display_title != "Legal Liability of Passengers (LLOP)" else dp["name"]
                    dp["coverage_limit"] = eval_map["llop"].display_description
            elif "llp" in n_lower or "liability to passenger" in n_lower:
                if "llp" not in eval_map and not llp_only_manual:
                    dp["name"] = "HIDDEN"
                elif "llp" in eval_map and eval_map["llp"].is_modified:
                    dp["name"] = eval_map["llp"].display_title if eval_map["llp"].display_title != "Legal Liability to Passengers (LLP)" else dp["name"]
                    dp["coverage_limit"] = eval_map["llp"].display_description

        # Remove hidden perils
        detailed_perils = [dp for dp in detailed_perils if dp["name"] != "HIDDEN"]

    from app.services.marketing_comparison.dynamic_addons import (
        extract_dynamic_addons_with_meta,
        load_company_addon_and_bundle_catalog,
    )

    comp_addon_cat: dict[str, Any] = {}
    if prefetched is not None and "addon_catalogs_by_company" in prefetched and target_comp_id:
        comp_addon_cat = prefetched["addon_catalogs_by_company"].get(str(target_comp_id)) or {}
    elif target_comp_id and db is not None:
        cat_rev_id_arg = (
            getattr(session.draft, "catalog_revision_id", None)
            if (session and getattr(session, "draft", None))
            else None
        )
        comp_addon_cat = load_company_addon_and_bundle_catalog(
            db,
            str(target_comp_id),
            catalog_revision_id=cat_rev_id_arg,
        )

    has_pub_cat = bool(comp_addon_cat.get("has_published_catalog"))
    extra_addons_map, custom_addon_defs = extract_dynamic_addons_with_meta(
        selections=selections,
        concepts_by_id=concepts,
        disabled_domains=disabled_domains,
        ext_lines=ext_lines,
        combined_text=peril_combined_text_lines,
        end_tokens=end_tokens,
        draft_fields=f,
        offered_keys=comp_addon_cat.get("offered_keys") if has_pub_cat else None,
        offered_items=comp_addon_cat.get("offered_items") if has_pub_cat else None,
        bundle_concept_ids=comp_addon_cat.get("bundle_concept_ids") or None,
    )

    # Enforce authoritative manual peril toggles and disabled domains onto canonical_perils_list
    has_sp_resolved = is_special_perils_value_included(special_perils_val)
    has_llp_resolved = is_special_perils_value_included(llp_val)
    has_llop_resolved = is_special_perils_value_included(llop_val)
    has_covernote_towing_evidence = (
        not is_covernote_session
        or towing_manual_override
        or "towing" in active_domains
        or bool(towing_sel_display)
        or bool(bundle_towing_km)
        or "89" in end_tokens
        or any(
            k in peril_combined_text
            for k in ("towing", "tunda", "unlimited towing", "towing assistance", "breakdown assistance")
        )
        or bool(re.search(r"\b(?:endorsement|end|end\.)\s*89\b", peril_combined_text))
    )
    has_towing_resolved = bool(
        has_covernote_towing_evidence
        and clean_towing
        and str(clean_towing).strip().lower() not in {"no towing", "none", "-", "not included"}
    ) and "towing" not in disabled_domains
    has_ws_resolved = bool(not ws_explicitly_removed and windscreen_amount is not None and windscreen_amount > 0)
    bet_wb_node = f.get("waiver_of_betterment")
    bet_wb_manual = is_manual_draft_field(f, "waiver_of_betterment", scalar_decisions=sd)
    bet_wb_val = _safe_str(bet_wb_node).lower()
    bet_explicitly_no = bet_wb_manual and (
        is_manual_cleared_field(f, "waiver_of_betterment", scalar_decisions=sd)
        or bet_wb_val not in {"included", "yes", "true", "1", "waived"}
    )
    bet_explicitly_yes = bet_wb_manual and bet_wb_val in {"included", "yes", "true", "1", "waived"}

    ip_override = f.get("included_perils")
    ip_manual = is_manual_draft_field(f, "included_perils", scalar_decisions=sd)
    if ip_manual and isinstance(_extract_val(ip_override), list):
        base_tags = list(dict.fromkeys(str(p).strip().upper() for p in _extract_val(ip_override) if str(p).strip()))
        # Keep scalar/dynamic-addon tags synchronized with authoritative field states
        managed_state: dict[str, bool] = {
            "WINDSCREEN": has_ws_resolved,
            "TOWING": has_towing_resolved,
            "FLOOD": has_sp_resolved,
            "LLP": has_llp_resolved,
            "LLOP": has_llop_resolved,
            "E-HAILING": extra_addons_map.get("ehailing") == "Yes",
            "SRCC": "srcc" not in disabled_domains and extra_addons_map.get("srcc") == "Yes",
            "CHILD SEAT": extra_addons_map.get("child_seat") == "Yes",
            "RESPRAY": extra_addons_map.get("respray") == "Yes",
            "EV BATTERY": extra_addons_map.get("ev_battery") == "Yes",
            "EV CHARGE": extra_addons_map.get("ev_other") == "Yes",
        }
        if bet_explicitly_yes:
            managed_state["BETTERMENT"] = True
        elif bet_explicitly_no or "betterment" in disabled_domains:
            managed_state["BETTERMENT"] = False

        canonical_perils_list = [t for t in base_tags if managed_state.get(t, True)]
        for tag, is_on in managed_state.items():
            if is_on and tag not in canonical_perils_list:
                canonical_perils_list.append(tag)
    else:
        tag_suppression: list[tuple[bool, str]] = [
            (not has_ws_resolved, "WINDSCREEN"),
            (not has_towing_resolved, "TOWING"),
            (not has_sp_resolved, "FLOOD"),
            (not has_llp_resolved, "LLP"),
            (not has_llop_resolved, "LLOP"),
            ("betterment" in disabled_domains or bet_explicitly_no, "BETTERMENT"),
            (extra_addons_map.get("ehailing") != "Yes", "E-HAILING"),
            ("srcc" in disabled_domains or extra_addons_map.get("srcc") != "Yes", "SRCC"),
            (extra_addons_map.get("child_seat") != "Yes", "CHILD SEAT"),
            (extra_addons_map.get("respray") != "Yes", "RESPRAY"),
            (extra_addons_map.get("ev_battery") != "Yes", "EV BATTERY"),
            (extra_addons_map.get("ev_other") != "Yes", "EV CHARGE"),
        ]
        suppressed_tags = {tag for cond, tag in tag_suppression if cond}
        canonical_perils_list = [tag for tag in canonical_perils_list if tag not in suppressed_tags]
        for add_tag, add_on in (
            ("WINDSCREEN", has_ws_resolved),
            ("TOWING", has_towing_resolved),
            ("FLOOD", has_sp_resolved),
            ("LLP", has_llp_resolved),
            ("LLOP", has_llop_resolved),
            ("BETTERMENT", bet_explicitly_yes),
            ("E-HAILING", extra_addons_map.get("ehailing") == "Yes"),
            ("SRCC", "srcc" not in disabled_domains and extra_addons_map.get("srcc") == "Yes"),
            ("CHILD SEAT", extra_addons_map.get("child_seat") == "Yes"),
            ("RESPRAY", extra_addons_map.get("respray") == "Yes"),
            ("EV BATTERY", extra_addons_map.get("ev_battery") == "Yes"),
            ("EV CHARGE", extra_addons_map.get("ev_other") == "Yes"),
        ):
            if add_on and add_tag not in canonical_perils_list:
                canonical_perils_list.append(add_tag)

    return {
        "special_perils": special_perils_val,
        "windscreen_sum_insured": windscreen_amount,
        "windscreen_mentioned": bool(not ws_explicitly_removed and (windscreen_mentioned or (windscreen_amount is not None and windscreen_amount > 0))),
        "llp": llp_val,
        "llop": llop_val,
        "llp_llop": llp_llop_val,
        "towing_limit": clean_towing,
        "towing_km": clean_towing,
        "towing_uncertain": towing_uncertain,
        "towing_uncertain_reason": towing_uncertain_reason,
        "selection_review_flags": selection_review_flags,
        "extra_addons": extra_addons_map,
        "custom_addon_defs": custom_addon_defs,
        "selected_bundle": selected_bundle_dict,
        "combined_text": combined_text,
        "perils_used_raw_fallback": perils_used_raw_fallback,
        "canonical_perils": canonical_perils_list,
        "canonical_perils_formatted": ", ".join(canonical_perils_list),
        "detailed_perils": detailed_perils,
    }


def _is_valid_extracted_qno(candidate: str | None) -> bool:
    """Strict validator for insurer quotation numbers: rejects dates, internal codes, and common headers."""
    if not candidate:
        return False
    cand = candidate.strip()
    if len(cand) < 4:
        return False
    cu = cand.upper()
    if re.match(r"^RL(?:\d{2}|-)", cu):
        return False
    _stopwords = {
        "INSURED", "LIBERTY", "TAKAFUL", "POLICYHOLDER", "TOTAL", "PREMIUM",
        "VEHICLE", "DATE", "TIME", "PAGE", "HTTPS", "HTTP", "WWW", "REGISTRATION",
        "MOTOR", "SCHEDULE", "PROPOSAL", "GENERAL", "INSURANCE", "BERHAD", "COMPANY"
    }
    if any(cu.startswith(w) for w in _stopwords):
        return False
    # Reject pure dates (e.g. 04-04-2025 or 2026-05-07)
    if re.match(r"^\d{1,4}[-/]\d{1,2}[-/]\d{1,4}$", cand):
        return False
    return any(c.isdigit() for c in cand)


def _extract_source_quotation_no(session: SessionModel | Any | None = None, draft_fields: dict[str, Any] | None = None) -> str | None:
    """
    Extract the underwriter's exact quotation reference from the uploaded PDF/draft.
    Prioritizes quotation_no / quotation_number / quote_no from draft fields,
    falling back to regex over raw extraction text / OCR text if not yet indexed in fields.
    NEVER returns internal RiskLocker references (RL26...) or pure dates or generic words.
    """
    if not session and not draft_fields:
        return None

    fields = draft_fields or (session.draft.fields if session and session.draft and isinstance(session.draft.fields, dict) else {})

    for key in ("quotation_no", "quotation_number", "quote_no", "quote_number", "source_quotation_no", "schedule_no", "policy_no"):
        val = fields.get(key)
        raw_val = val.get("value") if isinstance(val, dict) else val
        if raw_val and str(raw_val).strip():
            clean = str(raw_val).strip()
            if _is_valid_extracted_qno(clean):
                return clean

    # Check extraction record raw_text or ocr_text if available
    if session and session.uploaded_file and getattr(session.uploaded_file, "extraction_record", None):
        er = session.uploaded_file.extraction_record
        text_corpus = (er.raw_text or "") + "\n" + (er.ocr_text or "")
        if text_corpus:
            patterns = [
                # Berjaya Sompo: QM followed by 8 digits
                r"\b(QM\d{8})\b",
                # STMB / Takaful: QF followed by 7-8 digits and optional sub-quote
                r"\b(QF\d{7,8}(?:-\d{3})?)\b",
                r"qno=(QF\d{7,8}(?:-\d{3})?)",
                # Etiqa: FL followed by year/digits (e.g. FL22026M-00867209-001)
                r"\b(FL\d{5,}[A-Z0-9-]*)\b",
                # QBE: MPA-XX-XX-XXXXXX
                r"\b(MPA-\d{2}-\d{2}-\d{6,8})\b",
                # AmGen / Liberty: Quotation Ref No.QC590226-001 or code tokens
                r"Quotation\s*Ref(?:\s*No\.?|\s*No|\.?)[:\s]*([A-Z0-9-]{6,30})",
                r"\b([Q][BCD]\d{6}(?:-\d{1,3})?)\b",
                # Lonpac: QJV...
                r"\b(QJV[A-Z0-9]+)\b",
                # Tune: QT-... or numeric quote no
                r"\b(QT-[A-Z0-9]{7,12})\b",
                r"Quotation\s*No\.?\s*[:\-]?\s*(Q\d{6,})",
                r"\b(1000\d{6})\b",
                # Sompo layout: code placed directly before 'Quotation no.'
                r"\b([A-Za-z0-9][A-Za-z0-9\-_/]{5,25})\s*\r?\n\s*Quotation\s*no\.?",
                # Multi-line bilingual label formats
                r"(?i)\b(?:quotation\s*(?:no\.?|number|#)?|quote\s*(?:no\.?|number|#)?|no\.?\s*sebutharga|sebutharga\s*no\.?)\s*(?:\r?\n\s*no\.?\s*(?:quotation|sebut\s*harga))?\s*[:\-]?\s*([A-Za-z0-9][A-Za-z0-9\-_/]{4,35})",
                r"(?i)\b(?:proposal\s*(?:no\.?|number|#)?|schedule\s*(?:no\.?|number|#)?)\s*[:\-]?\s*([A-Za-z0-9][A-Za-z0-9\-_/]{4,35})\b",
            ]
            for pat in patterns:
                m = re.search(pat, text_corpus, re.I)
                if m:
                    candidate = m.group(1).strip()
                    if _is_valid_extracted_qno(candidate):
                        if session and session.draft and isinstance(session.draft.fields, dict):
                            session.draft.fields["quotation_no"] = {"value": candidate, "status": "ready", "message": ""}
                        return candidate

    return None


