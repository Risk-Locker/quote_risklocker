"""NCD Evaluation, Betterment Scale, and Ranking Rules for Marketing Comparison."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from app.domain.motor.money import INF, ZERO, q2, to_decimal
from app.models.tables import TenureComparisonEntry

# Malaysian Private Car NCD Rate Scale (ordered 1st year to 6th+ year max)
NCD_RATE_SCALE = [Decimal("0.0"), Decimal("25.0"), Decimal("30.0"), Decimal("38.33"), Decimal("45.0"), Decimal("55.0")]
COMMERCIAL_NCD_SCALE = [Decimal("0.0"), Decimal("15.0"), Decimal("20.0"), Decimal("25.0")]
VALID_NCD_TIERS = (
    Decimal("0"),
    Decimal("15"),
    Decimal("20"),
    Decimal("25"),
    Decimal("30"),
    Decimal("38.33"),
    Decimal("45"),
    Decimal("55"),
)


def _format_ncd_key(val: Decimal) -> str:
    q = q2(val)
    if q == q.to_integral_value():
        return str(int(q))
    return format(q.normalize(), "f")


def _extract_pdf_ncd_from_session(s_obj: Any, *, ignore_manual_override: bool = False) -> Decimal | None:
    """Extract NCD percentage from a session's draft / extraction record (0..55%)."""
    from app.services.marketing_comparison.benefits_extractor import _extract_ncd_from_draft

    draft = getattr(s_obj, "draft", None)
    fields = draft.fields if (draft is not None and isinstance(getattr(draft, "fields", None), dict)) else {}
    ncd_obj = fields.get("ncd_percent")
    is_manual_draft = isinstance(ncd_obj, dict) and ncd_obj.get("status") == "manual_override"

    if ignore_manual_override and is_manual_draft:
        det = ncd_obj.get("detected_value")
        if det not in (None, ""):
            d_det = to_decimal(str(det).replace("%", "").strip(), Decimal("-1"))
            if ZERO <= d_det <= Decimal("100"):
                return q2(d_det)
        ext_only = _extract_ncd_from_draft({}, s_obj=s_obj)
        if ext_only is not None:
            return q2(to_decimal(ext_only))
        return None

    ext_val = _extract_ncd_from_draft(fields, s_obj=s_obj)
    if ext_val is not None:
        return q2(to_decimal(ext_val))
    return None


def resolve_tenure_ncd_from_sessions(
    tenure: Any,
    sessions: list[Any],
    *,
    db: Any = None,
    ignore_manual_override_on_drafts: bool = False,
) -> dict[str, Any]:
    """Resolve authoritative NCD for a single tenure strictly from its own documents & manual state.

    Priority for THIS tenure ONLY (never reads from or writes to previous/future tenures):
    1. Explicit manual override on this tenure (`ncd_source == 'manual'`) unless overridden by caller.
    2. Issued Cover Note PDF on this tenure (`ncd_source == 'covernote'`).
    3. Active non-referred Quotation PDFs on this tenure (`ncd_source == 'quotation'`).
    4. None (never auto-step or guess on empty shells).
    """
    from collections import Counter
    from app.extraction.referred_case import is_referred_case_session
    from app.services.marketing_comparison.covernote_classifier import is_covernote_document

    tenure_id = getattr(tenure, "id", None)
    active_sessions = [
        s
        for s in (sessions or [])
        if (tenure_id is None or getattr(s, "tenure_id", None) == tenure_id)
        and getattr(s, "status", None) != "trash"
        and not getattr(s, "is_test", False)
        and getattr(s, "is_tenure_active", True) is not False
        and getattr(s, "duplicate_resolution", None) not in ("superseded", "superseded_pruned")
        and getattr(s, "document_type", None) != "unlinked_covernote"
        and not is_referred_case_session(s)
    ]

    def _is_cn(s: Any) -> bool:
        if db is not None:
            return bool(is_covernote_document(s, db))
        return getattr(s, "document_type", None) == "covernote"

    cn_session = None
    covernote_id = getattr(tenure, "covernote_session_id", None)
    if covernote_id:
        cn_session = next((s for s in active_sessions if getattr(s, "id", None) == covernote_id), None)
    if cn_session is None:
        cn_session = next((s for s in active_sessions if _is_cn(s)), None)

    quote_sessions = [
        s
        for s in active_sessions
        if s is not cn_session and not _is_cn(s)
    ]

    cn_ncd = _extract_pdf_ncd_from_session(cn_session, ignore_manual_override=ignore_manual_override_on_drafts) if cn_session else None

    quote_readings: list[tuple[Any, Decimal]] = []
    for qs in quote_sessions:
        q_val = _extract_pdf_ncd_from_session(qs, ignore_manual_override=ignore_manual_override_on_drafts)
        if q_val is not None:
            quote_readings.append((qs, q_val))

    ncd_conflict: dict[str, Any] | None = None
    chosen_quote_ncd: Decimal | None = None
    if quote_readings:
        distinct_keys = sorted({_format_ncd_key(v) for _, v in quote_readings}, key=lambda x: Decimal(x))
        if len(distinct_keys) > 1:
            ncd_conflict = {
                "has_conflict": True,
                "values": [q2(Decimal(k)) for k in distinct_keys],
                "by_company": [
                    {
                        "company": getattr(qs, "detected_company", None) or "Quotation",
                        "ncd": q2(val),
                        "session_id": getattr(qs, "id", None),
                    }
                    for qs, val in quote_readings
                ],
                "message": f"Uploaded quotations disagree on NCD ({', '.join(f'{k}%' for k in distinct_keys)}).",
            }
        counts = Counter(_format_ncd_key(v) for _, v in quote_readings)
        top_count = counts.most_common(1)[0][1]
        tied_keys = {k for k, c in counts.items() if c == top_count}
        # Tie-breaker: most recently created quotation session
        sorted_readings = sorted(
            quote_readings,
            key=lambda pair: getattr(pair[0], "created_at", None) or datetime.min.replace(tzinfo=timezone.utc),
            reverse=True,
        )
        for _, val in sorted_readings:
            if _format_ncd_key(val) in tied_keys:
                chosen_quote_ncd = val
                break

    pdf_ncd = cn_ncd if cn_ncd is not None else chosen_quote_ncd
    pdf_source = "covernote" if cn_ncd is not None else ("quotation" if chosen_quote_ncd is not None else None)

    cur_source = getattr(tenure, "ncd_source", None)
    cur_val = to_decimal(tenure.ncd_percentage) if getattr(tenure, "ncd_percentage", None) is not None else None

    if cur_source == "manual" and cur_val is not None and not ignore_manual_override_on_drafts:
        resolved_val = q2(cur_val)
        resolved_source = "manual"
    elif pdf_ncd is not None:
        resolved_val = q2(pdf_ncd)
        resolved_source = pdf_source
    elif cur_val is not None and cur_source == "manual":
        resolved_val = q2(cur_val)
        resolved_source = "manual"
    elif cur_val is not None and not ignore_manual_override_on_drafts and not active_sessions:
        resolved_val = q2(cur_val)
        resolved_source = cur_source
    else:
        resolved_val = None
        resolved_source = None

    reported_pdf_ncd = pdf_ncd
    if cur_source == "manual" and not ignore_manual_override_on_drafts:
        raw_cn = _extract_pdf_ncd_from_session(cn_session, ignore_manual_override=True) if cn_session else None
        if raw_cn is not None:
            reported_pdf_ncd = raw_cn
        elif quote_sessions:
            raw_qs = [
                _extract_pdf_ncd_from_session(qs, ignore_manual_override=True)
                for qs in quote_sessions
            ]
            raw_qs_valid = [v for v in raw_qs if v is not None]
            if raw_qs_valid:
                reported_pdf_ncd = raw_qs_valid[0]

    return {
        "ncd_percentage": resolved_val,
        "ncd_source": resolved_source,
        "pdf_ncd": reported_pdf_ncd,
        "pdf_source": pdf_source,
        "ncd_conflict": ncd_conflict,
    }


def sync_tenure_ncd_from_documents(
    db: Any,
    tenure: Any,
    *,
    sessions: list[Any] | None = None,
    force_covernote: bool = False,
    reset_manual: bool = False,
) -> dict[str, Any]:
    """Synchronize `tenure.ncd_percentage` and `tenure.ncd_source` strictly from this tenure's own PDFs."""
    from sqlalchemy import select
    from sqlalchemy.orm import selectinload
    from app.models.tables import Session as SessionModel, UploadedFile

    if sessions is None:
        sessions = list(
            db.scalars(
                select(SessionModel)
                .options(
                    selectinload(SessionModel.draft),
                    selectinload(SessionModel.uploaded_file).selectinload(UploadedFile.extraction_record),
                )
                .where(
                    SessionModel.tenure_id == tenure.id,
                    SessionModel.status != "trash",
                )
                .order_by(SessionModel.created_at.desc())
            ).all()
        )

    cur_source = getattr(tenure, "ncd_source", None)
    if cur_source == "manual" and not force_covernote and not reset_manual and tenure.ncd_percentage is not None:
        res = resolve_tenure_ncd_from_sessions(tenure, sessions, db=db)
        return res

    res = resolve_tenure_ncd_from_sessions(
        tenure,
        sessions,
        db=db,
        ignore_manual_override_on_drafts=bool(force_covernote or reset_manual),
    )

    if force_covernote and res["pdf_source"] == "covernote" and res["pdf_ncd"] is not None:
        tenure.ncd_percentage = res["pdf_ncd"]
        tenure.ncd_source = "covernote"
        res["ncd_percentage"] = res["pdf_ncd"]
        res["ncd_source"] = "covernote"
    elif reset_manual:
        tenure.ncd_percentage = res["pdf_ncd"]
        tenure.ncd_source = res["pdf_source"]
        res["ncd_percentage"] = res["pdf_ncd"]
        res["ncd_source"] = res["pdf_source"]
    elif res["pdf_ncd"] is not None:
        tenure.ncd_percentage = res["pdf_ncd"]
        tenure.ncd_source = res["pdf_source"]
        res["ncd_percentage"] = res["pdf_ncd"]
        res["ncd_source"] = res["pdf_source"]

    return res


def calculate_ncd_pair(
    ncd_value: Decimal | float | None, is_commercial: bool = False
) -> tuple[Decimal | None, Decimal | None]:
    """Calculate (current_ncd, next_ncd) according to Malaysian PIAM NCD Rate Scale.

    Private Car scale:
    0% (1st Yr) -> 25% (2nd Yr) -> 30% (3rd Yr) -> 38.33% (4th Yr) -> 45% (5th Yr) -> 55% (6th+ Yr max).

    Commercial / Motorcycle scale:
    0% (1st Yr) -> 15% (2nd Yr) -> 20% (3rd Yr) -> 25% (4th+ Yr max).

    The PDF quotation displays the active policy term's NCD (current_ncd).
    The upcoming renewal tenure's NCD (next_ncd) advances to the next step, or stays at the max cap (55% or 25%).
    """
    if ncd_value is None:
        return None, None
    val = to_decimal(ncd_value, Decimal("-1"))
    if val < ZERO:
        return None, None

    scale = COMMERCIAL_NCD_SCALE if is_commercial else NCD_RATE_SCALE

    # Find closest tier in scale
    best_idx = 0
    min_diff = INF
    for idx, tier in enumerate(scale):
        diff = abs(tier - val)
        if diff < min_diff:
            min_diff = diff
            best_idx = idx

    current_ncd = scale[best_idx]
    next_idx = min(len(scale) - 1, best_idx + 1)
    next_ncd = scale[next_idx]
    return current_ncd, next_ncd


def calculate_vehicle_age(
    manufacture_year: int | None, coverage_start_date: datetime | str | None
) -> int:
    """Calculate vehicle age in completed years anchored on registration/manufacture date.

    Uses exact completed calendar years via dateutil.relativedelta. A vehicle aged
    9 years 11 months 29 days is strictly 9 completed years, NOT 10 years.
    """
    if not manufacture_year or manufacture_year <= 1900:
        return 0
    from app.domain.betterment_engine import calculate_exact_vehicle_age
    from datetime import date

    reg_date = date(manufacture_year, 1, 1)
    return calculate_exact_vehicle_age(reg_date, coverage_start_date)


def format_betterment_waiver_display(
    waiver_betterment: bool,
    betterment_rate: Decimal | float | None = None,
    *,
    bare_no: bool = False,
    not_applicable: bool = False,
) -> str:
    """Format Betterment Waiver display label strictly without percentages:

    - 'Yes': Betterment is waived / exempt
    - 'No': Betterment co-payment applies (percentage determined at claim)
    - 'Not Applicable': Motorcycle, Lorry, TPO/TPFT, MMIP, or >10 years old
    """
    if not_applicable:
        return "Not Applicable"
    if waiver_betterment:
        return "Yes"
    if bare_no:
        return "No"
    return "No"


def normalize_betterment_display(
    raw_display: str | None,
    waiver_betterment: bool,
    betterment_rate: Decimal | float | None = None,
) -> str:
    """Normalize legacy DB betterment_display strings into Yes / No / Not Applicable."""
    txt = str(raw_display or "").strip()
    low = txt.lower()
    if not txt:
        return format_betterment_waiver_display(waiver_betterment)
    if low in ("not applicable", "not_applicable", "n/a (third party)", "n/a", "na"):
        return "Not Applicable"
    if low == "no (0%)" or low.startswith("yes"):
        m_legacy_pct = re.match(r"^yes\s*\((\d+(?:\.\d+)?)%\)$", txt, re.IGNORECASE)
        if m_legacy_pct and to_decimal(m_legacy_pct.group(1), ZERO) > ZERO:
            return "No"
        return "Yes"
    if low.startswith("no"):
        return "No"
    return "Yes" if waiver_betterment else "No"


def get_standard_betterment_rate(age_in_years: int) -> tuple[Decimal | None, str]:
    """Return percentage-free Betterment Waiver status for age >= 5 years (or Yes for < 5)."""
    if age_in_years < 5:
        return None, "Yes"
    if age_in_years > 10:
        return None, "Not Applicable"
    return None, "No"


def check_has_betterment_peril(
    f: dict | None = None,
    combined_text: str = "",
    raw_w: Any = None,
    *,
    selections: Any = None,
    concepts_by_id: dict[str, Any] | None = None,
) -> bool:
    """Check if quotation draft fields, perils, or benefit selections explicitly include betterment waiver."""
    if raw_w is not None:
        raw_str = str(raw_w).strip().lower()
        if raw_str in ("true", "yes", "1", "included"):
            return True
        if raw_str in ("false", "no", "0", "not included", "excluded", "none", "n/a", "not_applicable"):
            return False

    if selections:
        from app.domain.quote_sync_engine import selection_is_betterment

        c_map = concepts_by_id or {}
        for sel in selections:
            if getattr(sel, "state", None) != "current":
                continue
            if not selection_is_betterment(sel, c_map):
                continue
            ev = getattr(sel, "evidence_snapshot", None)
            src = str(ev.get("source") or "").strip().lower() if isinstance(ev, dict) else ""
            if (
                getattr(sel, "cost_status", None) == "paid"
                or src in {"extracted_addon", "extracted_upgrade", "extraction", "comparison_sync", "manual"}
                or (isinstance(ev, dict) and ev.get("manually_edited"))
            ):
                return True

    txt = (combined_text or "").lower()
    if f and isinstance(f, dict):
        parts: list[str] = []
        for k, v in f.items():
            if str(k).lower() in ("waiver_of_betterment", "betterment_rate"):
                raw_v = v.get("value") if isinstance(v, dict) else v
                if str(raw_v or "").strip().lower() in ("false", "no", "0", "not included", "excluded", "none", "n/a"):
                    continue
            parts.append(str(v).lower())
        txt += " " + " ".join(parts)

    # Strip negated/disclaimer phrasing before matching positive betterment waiver evidence
    cleaned_txt = re.sub(
        r"\b(?:without|excluding|excluded|not\s+included|not\s+covered|no)\s+(?:waiver\s+of\s+betterment|betterment\s+waiver|betterment)\b",
        " ",
        txt,
        flags=re.IGNORECASE,
    )
    cleaned_txt = re.sub(
        r"\b(?:waiver\s+of\s+betterment|betterment\s+waiver)\s*[:\-]\s*(?:not\s+included|not\s+covered|excluded|no|none|n/a|0(?:\.0+)?)\b",
        " ",
        cleaned_txt,
        flags=re.IGNORECASE,
    )
    cleaned_txt = re.sub(
        r"\b(?:subject\s+to\s+betterment|scale\s+of\s+betterment|betterment\s+(?:applies|scale|deduction\s+applies))\b",
        " ",
        cleaned_txt,
        flags=re.IGNORECASE,
    )

    keywords = (
        "waiver of betterment",
        "betterment waiver",
        "car spare parts waiver",
        "spare parts waiver",
        "waiver for betterment",
        "waiver of betterment contribution",
        "exemption of betterment",
    )
    if any(k in cleaned_txt for k in keywords):
        return True
    if re.search(r"\b(?:endorsement|endt\.?|end\.?)\s*(?:113|0?30)\b", cleaned_txt, re.IGNORECASE):
        return True
    return False


def evaluate_betterment_rules(
    yom: int | None,
    quote_year: int | None,
    company_name: str | None = None,
    has_betterment_peril: bool = False,
    is_comprehensive_private: bool = True,
    registration_date: Any = None,
    coverage_start_date: Any = None,
    coverage_type: str | None = None,
    company_obj: Any = None,
) -> tuple[bool, float | None, str]:
    """Evaluate Betterment Waiver and Betterment Co-Payment Rate based on DB underwriting rules.

    Uses exact completed calendar years via calculate_exact_vehicle_age when registration_date is available,
    or completed years (`quote_y - veh_yom`) without off-by-1 thresholds when only YOM is provided.
    Third Party (TPO) and Third Party Fire & Theft (TPFT) policies do not cover Own Damage collision
    repair, so Betterment Waiver is strictly 'No' with rate=None.
    """
    from app.domain.betterment_engine import _to_date, calculate_exact_vehicle_age
    from app.services.marketing_comparison.company_rules import resolve_company_betterment_rule

    cov_raw = str(coverage_type or "").strip().lower()
    cov_clean = re.sub(
        r"\bcomprehensive\b(?=\s+(?:lite|plus)\s*\(\s*(?:tpft|tpo|third\s+party))",
        "",
        cov_raw,
        flags=re.IGNORECASE,
    ).strip()
    is_non_od_third_party = cov_clean in {
        "third party",
        "tpo",
        "tp",
        "third_party",
        "third party only",
        "tpft",
        "third_party_fire_theft",
    } or any(
        k in cov_clean
        for k in ("third party", "third_party", "tpo", "tpft", "fire & theft", "fire and theft")
    )

    auto_waive, max_waiver_years, _ = resolve_company_betterment_rule(
        company_name=company_name,
        company_obj=company_obj,
    )
    if is_non_od_third_party or not is_comprehensive_private or (max_waiver_years <= 0 and not auto_waive):
        return False, None, "Not Applicable"

    dt_cov = _to_date(coverage_start_date)
    quote_y = dt_cov.year if dt_cov is not None else (quote_year or datetime.now().year)
    veh_yom = yom if (yom and yom > 1900) else None

    if registration_date:
        veh_age = calculate_exact_vehicle_age(registration_date, coverage_start_date or f"{quote_y}-01-01")
        is_under_5 = veh_age < 5
        within_waiver_cap = veh_age <= max_waiver_years
        over_cap = max_waiver_years > 0 and veh_age > max_waiver_years
    elif veh_yom:
        veh_age = max(0, quote_y - veh_yom)
        is_under_5 = veh_age < 5
        within_waiver_cap = veh_age <= max_waiver_years
        over_cap = max_waiver_years > 0 and veh_age > max_waiver_years
    else:
        veh_age = 0
        is_under_5 = False
        within_waiver_cap = True  # Unknown age: honor insurer waiver cap if peril added
        over_cap = False

    # 1st Condition: Vehicles under 5 completed years are exempt from betterment -> Yes
    if is_under_5:
        return True, None, "Yes"

    # Vehicles over the maximum waiver cap (>10 years) -> Not Applicable
    if over_cap:
        return False, None, "Not Applicable"

    # 2nd Condition: Insurers with automatic waiver (e.g. QBE Comprehensive Private up to 10 completed years)
    if auto_waive and is_comprehensive_private:
        if (registration_date or veh_yom) and within_waiver_cap:
            return True, None, "Yes"
        if not (registration_date or veh_yom):
            return True, None, "Yes"
        return False, None, "Not Applicable"

    # 3rd Condition: Non-auto-waive insurers require betterment peril/endorsement (5-10 years)
    if not has_betterment_peril:
        return False, None, "No"

    if within_waiver_cap:
        return True, None, "Yes"
    return False, None, "Not Applicable"


def calculate_betterment_rate(
    age_in_years: int, company_name: str | None = None, company_obj: Any = None,
) -> tuple[float | None, str]:
    """Backward-compatible helper returning percentage-free betterment waiver label."""
    from app.services.marketing_comparison.company_rules import resolve_company_betterment_rule

    auto_waive, max_years, _ = resolve_company_betterment_rule(company_name=company_name, company_obj=company_obj)
    if age_in_years < 5:
        return None, "Yes"
    if max_years > 0 and age_in_years > max_years:
        return None, "Not Applicable"
    if auto_waive and age_in_years <= max_years:
        return None, "Yes"
    return None, "No"


from app.domain.motor.towing_matrix import resolve_towing_entitlement
from app.domain.motor.winner_ranking_rules import apply_towing_advantage_rule


def normalize_towing_km(
    raw_towing: Any,
    combined_text: str = "",
    company_name: str | None = None,
    *,
    vehicle_type: str | None = None,
) -> str:
    """Normalize towing benefit into authoritative Malaysian towing entitlement (RM, km, or Unlimited)."""
    if vehicle_type:
        from app.extraction.entity_classifier import is_motorcycle_or_lorry

        if is_motorcycle_or_lorry(vehicle_type=vehicle_type):
            return "Not Included"
    val_str = str(raw_towing or "").strip()
    if re.search(
        r"(?i)(?<!\d)0(?:\.0+)?\s*km\b|\b(?:no towing|without towing|not included|tiada|nil)\b|^(?:none|no|0(?:\.0+)?|(?:rm|myr)\s*0(?:\.0+)?)$",
        val_str,
    ):
        return "Not Included"

    # Preserve explicit Unlimited (or specific driver plan unlimited tiers)
    if val_str and "unlimited" in val_str.lower():
        return val_str if re.search(r"plan\s*\d+", val_str, re.IGNORECASE) else "Unlimited"

    # Preserve explicit user-entered RM or KM caps verbatim cleanly (e.g. RM 100, RM 400, 50 km, 100 km)
    m_explicit_rm = re.match(r"^(?:rm|myr)\s*([\d,]+(?:\.\d{1,2})?)$", val_str, re.IGNORECASE)
    if m_explicit_rm:
        amt = q2(m_explicit_rm.group(1).replace(",", ""))
        return f"RM {int(amt):,}" if amt == amt.to_integral_value() else f"RM {amt:,.2f}"

    m_explicit_km = re.match(r"^(\d+(?:\.\d+)?)\s*(?:km|kilomet(?:er|re)s?)$", val_str, re.IGNORECASE)
    if m_explicit_km:
        km_f = to_decimal(m_explicit_km.group(1), ZERO)
        return f"{int(km_f)} km" if km_f == km_f.to_integral_value() else f"{km_f.normalize()} km"

    m_raw_num = re.match(r"^(\d+)$", val_str)
    if m_raw_num:
        val = int(m_raw_num.group(1))
        comp_l = (company_name or "").lower()
        if val in (100, 200, 300, 400, 500, 600) and any(c in comp_l for c in ("qbe", "lonpac", "sompo", "tune")):
            return f"RM {val}"
        return f"{val} km"

    entitlement = resolve_towing_entitlement(
        company_name=company_name,
        package_or_rider=val_str,
        raw_document_text=combined_text,
    )
    return entitlement.formatted


def _towing_sort_value(towing_str: str | None) -> Decimal:
    """Sort helper for towing distance: higher is better (negative for ASC sort)."""
    s = (towing_str or "").lower().strip()
    if "unlimited" in s:
        return Decimal("-999999")
    s_clean = s.replace(",", "")
    m = re.search(r"(\d+)", s_clean)
    if m:
        num = to_decimal(m.group(1), ZERO)
        if "rm" in s:
            num = num * Decimal("0.5")
        return -num
    return ZERO


def rank_comparison_entries(
    entries: list[TenureComparisonEntry],
    explicit_winning_company_id: str | None = None,
    explicit_winning_ref: str | None = None,
    auto_recommend_rank1: bool = True,
    *,
    is_towing_excluded: bool = False,
) -> list[TenureComparisonEntry]:
    """Rank entries using the 4-tier Best Deal criteria, respecting manual_rank and is_hidden:
    1. total_payable ASC (lowest premium)
    2. excess ASC (lower excess)
    3. betterment waiver (Yes > No / Not Applicable)
    4. towing distance DESC (higher towing km; ignored for Motorcycle/Lorry)
    """
    visible_entries = [e for e in entries if not getattr(e, "is_hidden", False)]
    hidden_entries = [e for e in entries if getattr(e, "is_hidden", False)]

    manual_ranked = [
        e for e in visible_entries if e.manual_rank is not None and e.manual_rank > 0
    ]
    auto_ranked = [
        e for e in visible_entries if e.manual_rank is None or e.manual_rank <= 0
    ]

    def sort_key(e: TenureComparisonEntry):
        tot = to_decimal(e.total_payable, INF) if e.total_payable else INF
        if tot <= ZERO:
            tot = INF
        exc = to_decimal(e.excess, ZERO) if e.excess is not None else ZERO
        b_disp_l = str(getattr(e, "betterment_display", "") or "").strip().lower()
        bet = ZERO if (bool(getattr(e, "waiver_betterment", False)) or b_disp_l == "yes") else Decimal("1")
        tow = ZERO if is_towing_excluded else _towing_sort_value(e.towing_km or e.towing_limit)
        return (tot, exc, bet, tow)

    auto_sorted = sorted(auto_ranked, key=sort_key)
    if not is_towing_excluded:
        auto_sorted = apply_towing_advantage_rule(auto_sorted)

    used_ranks: set[int] = {
        e.manual_rank for e in manual_ranked if e.manual_rank is not None
    }
    for e in manual_ranked:
        e.rank = e.manual_rank

    curr_rank = 1
    for e in auto_sorted:
        while curr_rank in used_ranks:
            curr_rank += 1
        e.rank = curr_rank
        used_ranks.add(curr_rank)
        curr_rank += 1

    base_hidden_rank = max(used_ranks, default=0) + 1
    for idx, e in enumerate(hidden_entries):
        e.rank = base_hidden_rank + idx

    all_sorted = sorted(entries, key=lambda x: x.rank or 999)

    has_explicit_winners = any(e.is_recommended for e in visible_entries)
    if explicit_winning_company_id or explicit_winning_ref:
        for e in visible_entries:
            if explicit_winning_company_id and e.company_id == explicit_winning_company_id:
                e.is_recommended = True
            elif explicit_winning_ref and e.notes and explicit_winning_ref in e.notes:
                e.is_recommended = True
    elif not has_explicit_winners and auto_recommend_rank1 and visible_entries:
        min_rank_entry = min(visible_entries, key=lambda x: x.rank or 999)
        min_rank_entry.is_recommended = True
        for e in visible_entries:
            if e.id != min_rank_entry.id:
                e.is_recommended = False

    return all_sorted
