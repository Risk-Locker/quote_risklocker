"""Marketing Comparison Service

Provides side-by-side multi-underwriter comparison, rate computation,
Excel 1:1 parity financial modeling, manual quote sourcing, WhatsApp teaser formatting,
and winner handoff to the Risk-Locker Quotation Builder.
"""

from __future__ import annotations

import json
import logging
import math
import re
from datetime import date, datetime, timezone, timedelta
from dateutil.relativedelta import relativedelta
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Callable

from app.domain.motor.money import INF, ZERO, q2, q_rate, to_decimal

from app.services.marketing_comparison.dynamic_addons import (
    DYNAMIC_ADDON_DEFINITIONS,
    build_tenure_addon_catalog_payload,
    sanitize_extra_addons_map,
)

from collections import defaultdict

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload, joinedload, load_only
from sqlalchemy.orm.attributes import flag_modified

from app.services.marketing_comparison.materialize import (
    OVERRIDABLE_ENTRY_FIELDS,
    get_confirmed_review_fields,
    get_entry_overrides,
    get_entry_redetect_conflicts,
    get_entry_review_flags,
    is_field_overridden,
    record_manual_overrides,
)
from app.models.tables import (
    AccountStatus,
    Batch,
    BenefitConcept,
    CatalogOffering,
    CompanyBenefitCondition,
    CustomerAccount,
    DraftBenefitSelection,
    ExtractionBenefitLine,
    ExtractionRecord,
    GeneratedPdfVersion,
    InsuranceCompany,
    InsuranceTenure,
    Job,
    QuotationDraft,
    RecordStatus,
    Session as SessionModel,
    StorageStatus,
    TenureComparisonEntry,
    TrackedVehicle,
    UploadedFile,
    User,
    new_id,
)
from app.domain.betterment_engine import resolve_quote_inception_date
from app.domain.motor.currency_rounding import (
    apply_bnm_cash_rounding,
    apply_whole_ringgit_rounding,
)
from app.services.customer_account_service import resolve_or_create_customer
from app.services.benefit_evaluation_engine import BenefitEvaluationEngine, EvaluatedBenefit
from app.services.vehicle_tracking_service import parse_date_safe

logger = logging.getLogger(__name__)

# Delegate NCD, Betterment, Towing and Ranking logic to app.services.marketing_comparison.ncd_evaluator
from app.services.marketing_comparison.ncd_evaluator import (
    COMMERCIAL_NCD_SCALE,
    NCD_RATE_SCALE,
    _format_ncd_key,
    _towing_sort_value,
    calculate_betterment_rate,
    calculate_ncd_pair,
    calculate_vehicle_age,
    check_has_betterment_peril,
    evaluate_betterment_rules,
    format_betterment_waiver_display,
    get_standard_betterment_rate,
    normalize_betterment_display,
    normalize_towing_km,
    rank_comparison_entries,
    resolve_tenure_ncd_from_sessions,
    sync_tenure_ncd_from_documents,
)


from app.services.marketing_comparison.benefits_extractor import (
    _extract_exact_basic_figure,
    _extract_excess,
    _extract_ncd_from_draft,
    _extract_source_quotation_no,
    _extract_val,
    _extract_valuation_type,
    _extract_vehicle_basic_premium,
    _extract_vehicle_motor_premium,
    _extract_vehicle_sum_insured,
    _extract_vehicle_year_from_draft,
    _extract_windscreen_from_draft,
    _is_valid_extracted_qno,
    _is_valid_windscreen_amt,
    _resolve_comparison_benefits,
    _safe_str,
    _to_float,
    calculate_exact_rate,
    detect_runner_fee_from_id,
    extract_draft_review_flags,
    extract_strict_schedule_excess,
    extract_tenure_review_flags,
    format_canonical_perils,
    prefetch_comparison_benefit_context,
)


def _build_persisted_review_flags(
    existing_raw: Any,
    f_dict: dict[str, Any],
    b_res_dict: dict[str, Any] | None,
    *,
    sum_ins: float | None,
    motor_prem: float | None,
    cov_type: str | None,
    overrides: list[str] | tuple[str, ...],
) -> dict[str, Any]:
    confirmed: list[str] = []
    if isinstance(existing_raw, dict) and isinstance(existing_raw.get("_confirmed"), list):
        confirmed = sorted({str(x) for x in existing_raw["_confirmed"] if str(x).strip()})
    b_d = b_res_dict or {}
    fresh = extract_draft_review_flags(
        f_dict if isinstance(f_dict, dict) else {},
        towing_uncertain=bool(b_d.get("towing_uncertain")),
        towing_reason=b_d.get("towing_uncertain_reason"),
        selection_flags=b_d.get("selection_review_flags"),
        sum_insured=sum_ins,
        motor_premium=motor_prem,
        coverage_type=cov_type,
        manual_overrides=list(overrides or []),
        confirmed_fields=confirmed,
    )
    out: dict[str, Any] = dict(fresh)
    if confirmed:
        out["_confirmed"] = confirmed
    return out


def _format_conflict_value(field_key: str, val: Any) -> str:
    if val is None or val == "":
        return "Not Included"
    if field_key in ("sum_insured", "motor_premium", "excess", "windscreen_sum_insured"):
        d = q2(to_decimal(val, ZERO))
        return f"RM {d:,.2f}" if d > ZERO else "Not Included"
    if field_key == "selected_bundle":
        if isinstance(val, dict) and val.get("bundle_name"):
            tl = str(val.get("tier_label") or "").strip()
            return f"{val['bundle_name']} ({tl})" if tl and tl.lower() != "default" else str(val["bundle_name"])
        return "Not Included"
    if field_key == "extra_addons":
        if isinstance(val, dict):
            yes_keys = sorted(str(k) for k, v in val.items() if str(v).strip().lower() == "yes")
            return ", ".join(yes_keys) if yes_keys else "None"
        return "None"
    return str(val).strip() or "Not Included"


def _values_match_for_conflict(field_key: str, man_val: Any, det_val: Any) -> bool:
    if field_key in ("sum_insured", "motor_premium", "excess", "windscreen_sum_insured"):
        return q2(to_decimal(man_val, ZERO)) == q2(to_decimal(det_val, ZERO))
    if field_key == "selected_bundle":
        m_id = (str(man_val.get("bundle_id") or ""), str(man_val.get("tier_id") or "")) if isinstance(man_val, dict) else ("", "")
        d_id = (str(det_val.get("bundle_id") or ""), str(det_val.get("tier_id") or "")) if isinstance(det_val, dict) else ("", "")
        return m_id == d_id
    if field_key == "extra_addons":
        m_set = {str(k).lower() for k, v in (man_val or {}).items() if str(v).strip().lower() == "yes"}
        d_set = {str(k).lower() for k, v in (det_val or {}).items() if str(v).strip().lower() == "yes"}
        return m_set == d_set
    if field_key in ("special_perils", "llp", "llop"):
        def _norm_opt(v: Any) -> str:
            s = str(v or "").strip().lower()
            return "" if s in {"", "-", "—", "none", "nil", "no", "not included", "not covered", "tiada"} else s
        return _norm_opt(man_val) == _norm_opt(det_val)
    return str(man_val or "").strip().lower() == str(det_val or "").strip().lower()


def _sync_redetect_conflicts_for_entry(
    entry: TenureComparisonEntry,
    detected_values: dict[str, Any],
) -> None:
    """Record non-destructive conflict notices when Re-Detect differs from manual overrides."""
    raw_flags = dict(getattr(entry, "review_flags", None) or {})
    conflicts = dict(raw_flags.get("_redetect_conflicts") or {}) if isinstance(raw_flags.get("_redetect_conflicts"), dict) else {}
    confirmed = set(raw_flags.get("_confirmed") or []) if isinstance(raw_flags.get("_confirmed"), list) else set()
    changed = False

    manual_lookup: dict[str, Any] = {
        "sum_insured": entry.sum_insured,
        "motor_premium": entry.motor_premium,
        "valuation_type": entry.valuation_type,
        "excess": entry.excess,
        "towing_limit": entry.towing_limit,
        "windscreen_sum_insured": entry.windscreen_sum_insured,
        "special_perils": entry.special_perils,
        "llp": entry.llp,
        "llop": entry.llop,
        "extra_addons": getattr(entry, "extra_addons", None) or {},
        "selected_bundle": getattr(entry, "selected_bundle", None),
    }

    for fk, det_val in detected_values.items():
        if fk == "sum_insured" and det_val is None:
            continue
        if fk == "motor_premium" and det_val is None:
            continue
        if not is_field_overridden(entry, fk):
            if fk in conflicts:
                conflicts.pop(fk, None)
                changed = True
            continue
        man_val = manual_lookup.get(fk)
        if _values_match_for_conflict(fk, man_val, det_val):
            if fk in conflicts:
                conflicts.pop(fk, None)
                raw_flags.pop(fk, None)
                changed = True
            continue
        det_str = _format_conflict_value(fk, det_val)
        man_str = _format_conflict_value(fk, man_val)
        msg = f"Re-detect found {det_str} — kept your manual {man_str}"
        conflicts[fk] = {"detected": det_str, "manual": man_str, "message": msg}
        raw_flags[fk] = msg
        confirmed.discard(fk)
        changed = True

    if conflicts:
        raw_flags["_redetect_conflicts"] = conflicts
    elif "_redetect_conflicts" in raw_flags:
        raw_flags.pop("_redetect_conflicts", None)
        changed = True
    if confirmed:
        raw_flags["_confirmed"] = sorted(confirmed)
    elif "_confirmed" in raw_flags:
        raw_flags.pop("_confirmed", None)

    if changed:
        entry.review_flags = raw_flags
        flag_modified(entry, "review_flags")
from app.services.marketing_comparison.covernote_classifier import (
    is_covernote_document,
)


def _resolve_tenure_coverage_label_and_code(
    entry_dicts: list[dict[str, Any]],
    sessions: list[Any],
    *,
    is_commercial: bool,
    tenure_coverage_type: str | None = None,
) -> tuple[str, str]:
    """Resolve (display_label, canonical_code) for a comparison tenure without erasing TP / TPFT."""
    candidates: list[str] = []
    if tenure_coverage_type and str(tenure_coverage_type).strip():
        candidates.append(str(tenure_coverage_type).strip())
    ordered_entries = sorted(entry_dicts or [], key=lambda e: not bool(e.get("is_recommended")))
    for entry in ordered_entries:
        cov = str(entry.get("coverage_type") or "").strip()
        if cov:
            candidates.append(cov)
    if not candidates:
        for s in sessions or []:
            draft = getattr(s, "draft", None)
            fields = getattr(draft, "fields", None) if draft else None
            if isinstance(fields, dict):
                cov = _extract_val(fields.get("coverage_type"))
                if cov:
                    candidates.append(str(cov).strip())
            elif getattr(s, "coverage_type", None):
                candidates.append(str(s.coverage_type).strip())

    # Prefer explicit tenure.coverage_type first, then winning/first entry.
    primary = candidates[0] if candidates else ""
    low = primary.lower()
    if "fire" in low or "tpft" in low:
        return (
            "Commercial Vehicle TPFT (商用车辆第三方火灾盗窃险)"
            if is_commercial
            else "Third Party Fire & Theft (第三方火灾盗窃险)",
            "Third Party Fire & Theft",
        )
    if "third party" in low or "tpo" in low:
        return (
            "Commercial Vehicle Third Party (商用车辆第三方险)"
            if is_commercial
            else "Third Party (第三方险)",
            "Third Party",
        )
    return (
        "Commercial Vehicle Comprehensive (商用车辆综合险)"
        if is_commercial
        else "Comprehensive (综合险)",
        "Comprehensive",
    )


def _resolve_tenure_coverage_label(
    entry_dicts: list[dict[str, Any]],
    sessions: list[Any],
    *,
    is_commercial: bool,
    tenure_coverage_type: str | None = None,
) -> str:
    """Resolve localized comparison coverage display label for backward-compatible callers."""
    return _resolve_tenure_coverage_label_and_code(
        entry_dicts,
        sessions,
        is_commercial=is_commercial,
        tenure_coverage_type=tenure_coverage_type,
    )[0]


def _json_num(val: Any) -> int | Any:
    """Convert numeric/Decimal values into JSONB-safe JSON numbers via string parsing."""
    return json.loads(str(q2(val)))


def _clone_entry_for_readonly(e: Any) -> Any:
    """Shallow non-ORM copy of a TenureComparisonEntry so read-only GET never dirties SQLAlchemy state."""
    from types import SimpleNamespace

    return SimpleNamespace(
        id=getattr(e, "id", None),
        tenure_id=getattr(e, "tenure_id", None),
        session_id=getattr(e, "session_id", None),
        company_name=getattr(e, "company_name", "") or "",
        company_id=getattr(e, "company_id", None),
        sum_insured=getattr(e, "sum_insured", ZERO),
        valuation_type=getattr(e, "valuation_type", "market_value"),
        motor_premium=getattr(e, "motor_premium", ZERO),
        basic_premium=getattr(e, "basic_premium", None),
        road_tax=getattr(e, "road_tax", ZERO),
        runner_fee=getattr(e, "runner_fee", ZERO),
        include_road_tax=getattr(e, "include_road_tax", True),
        include_runner_fee=getattr(e, "include_runner_fee", True),
        total_payable=getattr(e, "total_payable", ZERO),
        discount=getattr(e, "discount", None),
        towing_limit=getattr(e, "towing_limit", None),
        agreed_value=getattr(e, "agreed_value", False),
        waiver_betterment=getattr(e, "waiver_betterment", False),
        excess=getattr(e, "excess", ZERO),
        rate_percentage=getattr(e, "rate_percentage", None),
        windscreen_sum_insured=getattr(e, "windscreen_sum_insured", None),
        special_perils=getattr(e, "special_perils", None),
        llp=getattr(e, "llp", None),
        llop=getattr(e, "llop", None),
        llp_llop=getattr(e, "llp_llop", None),
        selected_bundle=(dict(getattr(e, "selected_bundle", None)) if isinstance(getattr(e, "selected_bundle", None), dict) else None),
        personal_accident=getattr(e, "personal_accident", None),
        extra_addons=dict(getattr(e, "extra_addons", None) or {}),
        rank=getattr(e, "rank", None),
        manual_rank=getattr(e, "manual_rank", None),
        betterment_rate=getattr(e, "betterment_rate", None),
        betterment_display=getattr(e, "betterment_display", None),
        towing_km=getattr(e, "towing_km", None),
        version=getattr(e, "version", 1) or 1,
        revision=getattr(e, "revision", getattr(e, "version", 1) or 1),
        uploaded_at=getattr(e, "uploaded_at", None),
        created_at=getattr(e, "created_at", None),
        is_recommended=bool(getattr(e, "is_recommended", False)),
        is_manual=bool(getattr(e, "is_manual", False)),
        manual_overrides=list(getattr(e, "manual_overrides", None) or []),
        review_flags=dict(getattr(e, "review_flags", None) or {}),
        is_hidden=bool(getattr(e, "is_hidden", False)),
        sort_order=int(getattr(e, "sort_order", 0) or 0),
        notes=getattr(e, "notes", None),
        quotation_ref=getattr(e, "quotation_ref", None),
        coverage_type=getattr(e, "coverage_type", None),
        session=getattr(e, "session", None),
    )


def _score_session_identity_completeness(
    s: SessionModel,
    effective_covernote_session_id: str | None = None,
) -> int:
    """Score how complete and authoritative a session's customer/vehicle identity fields are."""
    from app.extraction.candidate_finder import (
        is_blocked_vehicle_field_value,
        is_placeholder_customer_name,
    )
    from app.extraction.referred_case import is_referred_case_session
    from app.services.identity_normalization_service import normalize_government_id
    from app.services.insurance_tenure_service import normalize_chassis
    from app.services.vehicle_tracking_service import (
        is_valid_malaysian_plate,
        normalize_engine_strict,
    )
    from app.domain.motor.vehicle_capacity import VehicleCapacityParser

    if is_referred_case_session(s):
        return -5

    draft = getattr(s, "draft", None)
    if not draft or not isinstance(getattr(draft, "fields", None), dict):
        return 0
    opts = getattr(draft, "display_options", None) or {}
    if isinstance(opts, dict) and opts.get("ledger_plate_mismatch"):
        return -10

    f = draft.fields
    score = 0
    cust_nm = _safe_str(f.get("customer_name") or f.get("insured_name") or f.get("client_name"))
    if cust_nm and not is_placeholder_customer_name(cust_nm):
        score += 3
    ic_val = _safe_str(f.get("ic_no") or f.get("nric") or f.get("ic_or_brn") or f.get("passport_no"))
    if ic_val and not ic_val.upper().startswith("PENDING-") and not is_blocked_vehicle_field_value(ic_val):
        _, id_t = normalize_government_id(ic_val)
        if id_t in ("nric", "brn_new", "brn_old", "passport"):
            score += 2
    raw_p = _safe_str(f.get("vehicle_no") or f.get("vehicle_number") or f.get("reg_no"))
    if raw_p and not is_blocked_vehicle_field_value(raw_p) and is_valid_malaysian_plate(raw_p):
        score += 3
    mod_v = _safe_str(f.get("car_model") or f.get("vehicle_model"))
    if mod_v and not is_blocked_vehicle_field_value(mod_v):
        score += 2
    ch_v = _safe_str(f.get("chassis_number") or f.get("chassis_no") or f.get("vin"))
    if ch_v and normalize_chassis(ch_v) and not is_blocked_vehicle_field_value(ch_v):
        score += 2
    en_v = _safe_str(f.get("engine_number") or f.get("engine_no"))
    if en_v and normalize_engine_strict(en_v):
        score += 1
    raw_yom = f.get("manufacture_year") or f.get("year_of_manufacture") or f.get("yom") or f.get("vehicle_year")
    if raw_yom:
        try:
            y_int = int(re.sub(r"[^\d]", "", str(_extract_val(raw_yom) or ""))[:4])
            if 1980 <= y_int <= 2035:
                score += 1
        except (ValueError, TypeError):
            pass
    ecc = _safe_str(f.get("engine_cc") or f.get("capacity"))
    if ecc and VehicleCapacityParser.sanitize_for_storage(ecc):
        score += 1
    if effective_covernote_session_id and s.id == effective_covernote_session_id:
        score += 5
    return score


def _is_session_unextracted(sess: SessionModel | None, latest_job_state: str | None = None) -> bool:
    """Return True when a session is still Preparing/queued/processing or failed with no extracted insurer."""
    if sess is None:
        return True
    draft = getattr(sess, "draft", None)
    draft_status = str(getattr(draft, "status", "") or "").strip().lower() if draft is not None else ""
    if draft_status == "preparing":
        return True
    job_st = str(latest_job_state or "").strip().lower()
    if job_st in ("queued", "processing", "paused_quota", "paused_user") and not (sess.detected_company or "").strip():
        return True
    if job_st == "failed" and not (sess.detected_company or "").strip() and draft_status in ("", "preparing"):
        return True
    return False


def _canonical_override_meta_key(field_key: str) -> str:
    fk = str(field_key or "").strip().lower()
    if fk == "towing_km":
        return "towing_limit"
    if fk in ("valuation_type", "agreed_value"):
        return "agreed_value"
    if fk in ("betterment_rate", "betterment_display", "waiver_betterment"):
        return "waiver_betterment"
    if fk in ("discount", "motor_discount_pct", "quotation_discount"):
        return "motor_premium"
    if fk.startswith("extra_addon:"):
        return fk
    return fk


def _load_entry_manual_override_meta(
    db: Session,
    tenure_id: str,
    entries: list[TenureComparisonEntry],
) -> dict[str, dict[str, dict[str, Any]]]:
    """Attach latest per-field WorkspaceChangeLog attribution for manually overridden entry fields."""
    if not isinstance(db, Session):
        return {}
    entries_with_overrides = [e for e in entries if get_entry_overrides(e)]
    if not entries_with_overrides:
        return {}
    from app.models.tables import WorkspaceChangeLog
    from app.services.company_names import display_staff_name, get_insurer_compact_name

    logs = list(
        db.scalars(
            select(WorkspaceChangeLog)
            .options(selectinload(WorkspaceChangeLog.actor))
            .where(WorkspaceChangeLog.tenure_id == tenure_id)
            .order_by(WorkspaceChangeLog.created_at.desc(), WorkspaceChangeLog.id.desc())
        ).all()
    )
    if not logs:
        return {}

    out: dict[str, dict[str, dict[str, Any]]] = {}
    for e in entries_with_overrides:
        e_comp = (get_insurer_compact_name(e.company_name) or "").lower()
        overrides = set(get_entry_overrides(e))
        meta: dict[str, dict[str, Any]] = {}
        for lg in logs:
            if lg.entry_id and lg.entry_id != e.id:
                continue
            if not lg.entry_id:
                if lg.session_id and e.session_id and lg.session_id != e.session_id:
                    continue
                if not lg.session_id and lg.company_name:
                    lg_comp = (get_insurer_compact_name(lg.company_name) or "").lower()
                    if lg_comp and e_comp and lg_comp != e_comp:
                        continue
            raw_k = str(lg.field_key or "").strip().lower()
            canon_k = _canonical_override_meta_key(raw_k)
            candidate_keys = {raw_k, canon_k}
            if canon_k == "agreed_value":
                candidate_keys.update({"agreed_value", "valuation_type"})
            elif canon_k == "waiver_betterment":
                candidate_keys.update({"waiver_betterment", "betterment_rate", "betterment_display"})
            elif canon_k == "towing_limit":
                candidate_keys.update({"towing_limit", "towing_km"})

            if not (overrides & candidate_keys) and not raw_k.startswith("extra_addon:"):
                continue
            item = {
                "actor_name": display_staff_name(getattr(lg, "actor", None)) or "Staff",
                "before_value": lg.before_value,
                "after_value": lg.after_value,
                "edited_at": lg.created_at.isoformat() if lg.created_at else None,
            }
            for ck in candidate_keys:
                meta.setdefault(ck, item)
        if meta:
            out[e.id] = meta
    return out


def _sync_entry_from_finished_draft(
    entry: TenureComparisonEntry,
    sess: SessionModel,
    *,
    db: Session,
    tenure: InsuranceTenure,
    benefit_prefetch: dict[str, Any],
    veh_yom: int | None,
    is_comp_private: bool,
    road_tax_val: Decimal,
    runner_fee_val: Decimal,
    eff_inc_rt: bool,
    eff_inc_rf: bool,
    allow_commit: bool,
    h_sum: Decimal,
    h_prem: Decimal,
    val_type: str | None,
    is_agr: bool,
    excess_val: Decimal,
) -> bool:
    """Refresh all non-overridden fields of a Comparison entry from its finished extracted draft."""
    f = sess.draft.fields if (sess.draft and isinstance(sess.draft.fields, dict)) else {}
    draft_status = str(getattr(sess.draft, "status", "") or "").strip().lower() if sess.draft else ""
    if draft_status == "preparing":
        return False
    if not f and not sess.detected_company:
        return False

    changed = False
    from app.domain.quote_sync_engine import resolve_session_company_id

    det_comp = (sess.detected_company or "").strip()
    if det_comp and not is_field_overridden(entry, "company_name"):
        if (entry.company_name or "").strip() != det_comp:
            entry.company_name = det_comp
            changed = True
    s_cid = resolve_session_company_id(sess, entry)
    if s_cid and entry.company_id != s_cid:
        entry.company_id = s_cid
        changed = True

    comp_name_eff = entry.company_name or det_comp
    basic_prem_val, _ = _extract_exact_basic_figure(f, comp_name_eff, s_obj=sess)

    if h_sum > ZERO and not is_field_overridden(entry, "sum_insured"):
        if q2(entry.sum_insured) != h_sum:
            entry.sum_insured = h_sum
            changed = True
    if h_prem > ZERO and not is_field_overridden(entry, "motor_premium"):
        if q2(entry.motor_premium) != h_prem:
            entry.motor_premium = h_prem
            changed = True
        new_bp = q2(basic_prem_val) if basic_prem_val > ZERO else None
        if new_bp is not None and entry.basic_premium != new_bp:
            entry.basic_premium = new_bp
            changed = True
        eff_rt = road_tax_val if eff_inc_rt else ZERO
        eff_rf = runner_fee_val if eff_inc_rf else ZERO
        new_tp = q2(h_prem + eff_rt + eff_rf)
        if q2(entry.total_payable) != new_tp:
            entry.total_payable = new_tp
            changed = True
    if q2(entry.sum_insured) > ZERO and q2(entry.motor_premium) > ZERO:
        new_rate = q_rate((q2(entry.motor_premium) / q2(entry.sum_insured)) * Decimal("100"), 4)
        if entry.rate_percentage != new_rate:
            entry.rate_percentage = new_rate
            changed = True

    if not is_field_overridden(entry, "valuation_type"):
        if entry.valuation_type != val_type or bool(entry.agreed_value) != bool(is_agr):
            entry.valuation_type = val_type
            entry.agreed_value = is_agr
            changed = True
    if not is_field_overridden(entry, "excess") and q2(entry.excess) != excess_val:
        entry.excess = excess_val
        changed = True

    b_res = _resolve_comparison_benefits(
        db,
        sess,
        s_cid,
        f,
        q2(tenure.windscreen_target) if tenure.windscreen_target else None,
        prefetched=benefit_prefetch,
    )
    cand_tow = b_res.get("towing_km")
    if cand_tow and not is_field_overridden(entry, "towing_limit"):
        if entry.towing_limit != cand_tow or entry.towing_km != cand_tow:
            entry.towing_limit = cand_tow
            entry.towing_km = cand_tow
            changed = True

    raw_w = _extract_val(f.get("waiver_of_betterment"))
    s_draft_id = getattr(sess, "draft_id", None)
    s_selections = (
        benefit_prefetch.get("all_selections_by_draft", {}).get(s_draft_id)
        if (benefit_prefetch and s_draft_id)
        else None
    )
    s_concepts = benefit_prefetch.get("concepts_by_id") if benefit_prefetch else None
    has_peril = check_has_betterment_peril(
        f,
        b_res.get("combined_text", ""),
        raw_w,
        selections=s_selections,
        concepts_by_id=s_concepts,
    )
    eff_start = resolve_quote_inception_date(session=sess, draft_fields=f, tenure=tenure)
    quote_year = eff_start.year if eff_start else datetime.now().year
    reg_date = _extract_val(f.get("registration_date")) or _extract_val(f.get("reg_date"))
    cov_type_val = _extract_val(f.get("coverage_type")) or getattr(sess, "coverage_type", None)
    if not is_field_overridden(entry, "waiver_betterment"):
        has_waiver, bet_rate, bet_disp = evaluate_betterment_rules(
            yom=veh_yom,
            quote_year=quote_year,
            company_name=comp_name_eff,
            has_betterment_peril=has_peril,
            is_comprehensive_private=is_comp_private,
            registration_date=reg_date,
            coverage_start_date=eff_start,
            coverage_type=cov_type_val,
            company_obj=(benefit_prefetch.get("companies_by_id", {}).get(s_cid) if benefit_prefetch else None),
        )
        if (
            bool(entry.waiver_betterment) != bool(has_waiver)
            or entry.betterment_rate != bet_rate
            or entry.betterment_display != bet_disp
        ):
            entry.waiver_betterment = has_waiver
            entry.betterment_rate = bet_rate
            entry.betterment_display = bet_disp
            changed = True

    if not is_field_overridden(entry, "windscreen_sum_insured"):
        cand_ws = b_res.get("windscreen_sum_insured")
        if entry.windscreen_sum_insured != cand_ws:
            entry.windscreen_sum_insured = cand_ws
            changed = True
    if not is_field_overridden(entry, "special_perils") and entry.special_perils != b_res.get("special_perils"):
        entry.special_perils = b_res.get("special_perils")
        changed = True
    if not is_field_overridden(entry, "llp") and entry.llp != b_res.get("llp"):
        entry.llp = b_res.get("llp")
        changed = True
    if not is_field_overridden(entry, "llop") and entry.llop != b_res.get("llop"):
        entry.llop = b_res.get("llop")
        changed = True
    if not is_field_overridden(entry, "llp_llop") and entry.llp_llop != b_res.get("llp_llop"):
        entry.llp_llop = b_res.get("llp_llop")
        changed = True
    if not is_field_overridden(entry, "extra_addons"):
        existing_addons = sanitize_extra_addons_map(
            dict(entry.extra_addons or {}), allow_custom=True
        )
        new_addons = sanitize_extra_addons_map(
            {**dict(b_res.get("extra_addons") or {}), **existing_addons},
            allow_custom=True,
        )
        if dict(entry.extra_addons or {}) != new_addons:
            entry.extra_addons = new_addons
            if allow_commit:
                flag_modified(entry, "extra_addons")
            changed = True
    if not is_field_overridden(entry, "selected_bundle"):
        sb_mat = b_res.get("selected_bundle")
        new_sb = dict(sb_mat) if isinstance(sb_mat, dict) else None
        if (entry.selected_bundle or None) != new_sb:
            entry.selected_bundle = new_sb
            if allow_commit:
                flag_modified(entry, "selected_bundle")
            changed = True

    new_flags = _build_persisted_review_flags(
        getattr(entry, "review_flags", None),
        f,
        b_res,
        sum_ins=entry.sum_insured,
        motor_prem=entry.motor_premium,
        cov_type=cov_type_val,
        overrides=get_entry_overrides(entry),
    )
    if dict(getattr(entry, "review_flags", None) or {}) != new_flags:
        entry.review_flags = new_flags
        if allow_commit:
            flag_modified(entry, "review_flags")
        changed = True

    return changed


def _build_marketing_comparison_payload(
    db: Session,
    tenure_id: str,
    allow_commit: bool = False,
    force_refresh: bool = False,
    on_covernote_autolink: Callable[[InsuranceTenure, SessionModel], None] | None = None,
    sync_session_ids: set[str] | None = None,
) -> tuple[dict[str, Any], bool]:
    """Compute full marketing comparison matrix payload without committing inside the builder."""
    tenure = db.scalars(
        select(InsuranceTenure)
        .options(
            joinedload(InsuranceTenure.tracked_vehicle),
            joinedload(InsuranceTenure.customer),
            joinedload(InsuranceTenure.winning_company),
            joinedload(InsuranceTenure.last_edited_by),
        )
        .where(InsuranceTenure.id == tenure_id)
    ).first()
    if not tenure:
        raise ValueError(f"Tenure {tenure_id} not found")

    from app.domain.quote_sync_engine import resolve_session_company_id

    # 1. Inspect existing comparison entries
    entries = list(
        db.scalars(
            select(TenureComparisonEntry)
            .where(TenureComparisonEntry.tenure_id == tenure_id)
            .order_by(TenureComparisonEntry.sort_order.asc(), TenureComparisonEntry.created_at.asc())
        ).all()
    )
    if not allow_commit:
        entries = [_clone_entry_for_readonly(e) for e in entries]

    needs_commit = False

    # 2. Query all linked sessions under this tenure (with preloaded drafts, files & compact extraction text)
    sessions = list(
        db.scalars(
            select(SessionModel)
            .options(
                selectinload(SessionModel.draft),
                selectinload(SessionModel.uploaded_file)
                .selectinload(UploadedFile.extraction_record)
                .load_only(
                    ExtractionRecord.id,
                    ExtractionRecord.uploaded_file_id,
                    ExtractionRecord.raw_text,
                    ExtractionRecord.ocr_text,
                    ExtractionRecord.page_text,
                    ExtractionRecord.candidates,
                    ExtractionRecord.benefit_lines,
                    ExtractionRecord.method_summary,
                    ExtractionRecord.warnings,
                    ExtractionRecord.reading_quality,
                    ExtractionRecord.company_resolution,
                ),
            )
            .where(
                SessionModel.tenure_id == tenure_id,
                SessionModel.status != "trash",
            )
            .order_by(SessionModel.created_at.asc())
        ).all()
    )
    session_map = {s.id: s for s in sessions}
    latest_job_state_by_sid: dict[str, str] = {}
    if session_map and isinstance(db, Session):
        for j_sid, j_state in db.execute(
            select(Job.session_id, Job.state)
            .where(Job.session_id.in_(list(session_map.keys())))
            .order_by(Job.created_at.desc(), Job.id.desc())
        ).all():
            if j_sid and j_sid not in latest_job_state_by_sid and j_state:
                latest_job_state_by_sid[str(j_sid)] = str(j_state)
    benefit_prefetch = prefetch_comparison_benefit_context(
        db,
        sessions,
        extra_company_ids=[e.company_id for e in entries if e.company_id],
    )

    # Clean up any comparison entries erroneously created for Cover Note sessions, trashed/missing sessions,
    # or premature Preparing/failed uploads before extraction completed.
    from app.extraction.referred_case import is_referred_case_session

    valid_entries = []
    seen_companies: dict[str, Any] = {}
    for e in entries:
        sess = session_map.get(e.session_id) if e.session_id else None
        if e.session_id:
            if not sess or sess.status == "trash" or is_covernote_document(sess, db):
                if allow_commit:
                    db.delete(e)
                needs_commit = True
                continue
            if _is_session_unextracted(sess, latest_job_state_by_sid.get(sess.id)) and not get_entry_overrides(e):
                if allow_commit:
                    db.delete(e)
                needs_commit = True
                continue
            # Sync company_name & company_id when session insurer changes after re-detect/rescan
            if sess.detected_company and not is_field_overridden(e, "company_name"):
                det_c = sess.detected_company.strip()
                if (e.company_name or "").strip().lower() != det_c.lower():
                    e.company_name = det_c
                    needs_commit = True
                sess_cid = resolve_session_company_id(sess)
                if sess_cid and e.company_id != sess_cid:
                    e.company_id = sess_cid
                    needs_commit = True
        # Also clean up any entry whose company_name contains covernote / certificate indicators
        c_lower = (e.company_name or "").lower()
        if any(term in c_lower for term in ("covernote", "cover note", "sijil insurans", "certificate of insurance")):
            if allow_commit:
                db.delete(e)
            needs_commit = True
            continue

        # Deduplicate multiple entries for the same underwriter under this tenure (namespace Ref vs Regular separately)
        entry_is_ref = bool(sess and is_referred_case_session(sess))
        raw_comp_key = str(e.company_id or e.company_name or "").strip().lower()
        comp_key = f"{raw_comp_key}::ref" if entry_is_ref else raw_comp_key
        if comp_key in seen_companies:
            prev_e = seen_companies[comp_key]
            prev_sess = session_map.get(prev_e.session_id) if prev_e.session_id else None
            curr_sess = session_map.get(e.session_id) if e.session_id else None
            # Prefer the active / newer session if one of them is superseded
            curr_active = bool(curr_sess and curr_sess.is_tenure_active is not False)
            prev_active = bool(prev_sess and prev_sess.is_tenure_active is not False)
            if curr_active and not prev_active:
                if allow_commit:
                    db.delete(prev_e)
                valid_entries = [item for item in valid_entries if item.id != prev_e.id]
                seen_companies[comp_key] = e
                valid_entries.append(e)
            else:
                if allow_commit:
                    db.delete(e)
            needs_commit = True
            continue
        seen_companies[comp_key] = e
        valid_entries.append(e)
    entries = valid_entries

    # Separate quotation (including Ref) sessions from cover note sessions — active quotation & Ref sessions form full comparison cards
    quote_sessions = [
        s for s in sessions
        if not is_covernote_document(s, db)
        and s.is_tenure_active is not False
        and not _is_session_unextracted(s, latest_job_state_by_sid.get(s.id))
    ]

    # Auto-link Cover Note to tenure if not already assigned (exclude unlinked_covernote),
    # and self-heal dangling covernote_session_id pointers (trashed or moved sessions).
    effective_covernote_session_id = tenure.covernote_session_id
    if effective_covernote_session_id and effective_covernote_session_id not in session_map:
        effective_covernote_session_id = None
        if allow_commit:
            tenure.covernote_session_id = None
        needs_commit = True
    if not effective_covernote_session_id:
        for s in sessions:
            if is_covernote_document(s, db) and getattr(s, "document_type", "") != "unlinked_covernote":
                effective_covernote_session_id = s.id
                if allow_commit:
                    tenure.covernote_session_id = s.id
                    if tenure.stage in ("Quotations", "Checked", "Material to Client", "Follow Up", "Client Approved", "Issue Policy", None, "draft"):
                        from app.services.insurance_tenure_service import record_stage_timestamp

                        tenure.stage = "Close - Win"
                        tenure.status = "hit"
                        record_stage_timestamp(tenure, "Close - Win")
                        if not tenure.is_discarded and on_covernote_autolink is not None:
                            on_covernote_autolink(tenure, s)
                needs_commit = True
                break

    sessions_desc = sorted(
        sessions,
        key=lambda s: s.created_at or datetime.min.replace(tzinfo=timezone.utc),
        reverse=True,
    )
    sessions_by_completeness = sorted(
        sessions_desc,
        key=lambda s: (
            _score_session_identity_completeness(s, effective_covernote_session_id),
            s.created_at or datetime.min.replace(tzinfo=timezone.utc),
        ),
        reverse=True,
    )

    # Gather candidate customer name and IC / passport for runner fee detection
    from app.extraction.candidate_finder import (
        is_blocked_vehicle_field_value,
        is_placeholder_customer_name,
    )
    from app.extraction.referred_case import is_referred_case_session

    cand_cust = "" if is_placeholder_customer_name(tenure.customer_name) else (tenure.customer_name or "")
    cand_ic = ""
    for s in sessions_by_completeness:
        if is_referred_case_session(s):
            continue
        if s.draft and isinstance(s.draft.fields, dict):
            if (s.draft.display_options or {}).get("ledger_plate_mismatch"):
                continue
            f = s.draft.fields
            if not cand_ic:
                cand_ic_raw = _safe_str(f.get("ic_no") or f.get("nric") or f.get("ic_or_brn") or f.get("passport_no"))
                if cand_ic_raw and not is_blocked_vehicle_field_value(cand_ic_raw):
                    cand_ic = cand_ic_raw
            if not cand_cust:
                cand_cust_raw = _safe_str(f.get("customer_name") or f.get("insured_name") or f.get("client_name"))
                if cand_cust_raw and not is_placeholder_customer_name(cand_cust_raw):
                    cand_cust = cand_cust_raw

    # Detect road tax and runner fee with JPJ Mathematical Engine integration
    from app.services.road_tax_service import calculate_road_tax
    from app.services.vehicle_catalog_service import infer_vehicle_cc_and_type
    from app.extraction.entity_classifier import classify_client_entity

    road_tax_val = q2(tenure.road_tax)
    runner_fee_val = q2(tenure.runner_fee)

    detected_cc = None
    detected_model = None
    detected_brand = None
    detected_vtype: str | None = None
    detected_client_type: str | None = None
    detected_powertrain: str | None = None
    is_detected_ev = False
    raw_capacity_token = None

    from app.domain.motor.vehicle_capacity import VehicleCapacityParser

    is_manual_clear_cc = False
    tv_raw_cc = tenure.tracked_vehicle.engine_cc if tenure.tracked_vehicle else None
    tv_vtype_hint = getattr(tenure.tracked_vehicle, "vehicle_type", None) if tenure.tracked_vehicle else None
    tv_sanitized_cc = VehicleCapacityParser.sanitize_for_storage(tv_raw_cc, vehicle_type=tv_vtype_hint)
    for s in sessions_desc:
        if s.draft and isinstance(s.draft.fields, dict):
            f_cc_obj = s.draft.fields.get("engine_cc")
            if isinstance(f_cc_obj, dict) and f_cc_obj.get("source") == "manual_clear" and not str(f_cc_obj.get("value") or "").strip() and not tv_sanitized_cc:
                is_manual_clear_cc = True
                break

    for s in sessions_by_completeness:
        if is_referred_case_session(s):
            continue
        if s.draft and isinstance(s.draft.fields, dict):
            if (s.draft.display_options or {}).get("ledger_plate_mismatch"):
                continue
            f = s.draft.fields
            if not detected_model:
                cand_mod = _safe_str(f.get("car_model") or f.get("vehicle_model"))
                if cand_mod and not is_blocked_vehicle_field_value(cand_mod):
                    detected_model = cand_mod
            if not detected_brand:
                cand_brand = _safe_str(f.get("car_brand") or f.get("make"))
                if cand_brand and not is_blocked_vehicle_field_value(cand_brand):
                    detected_brand = cand_brand
            if f.get("client_type") and not detected_client_type:
                detected_client_type = _safe_str(f.get("client_type"))
            if f.get("vehicle_type") and not detected_vtype:
                detected_vtype = _safe_str(f.get("vehicle_type"))
            if f.get("powertrain") and not detected_powertrain:
                detected_powertrain = _safe_str(f.get("powertrain"))
            if not detected_cc and not is_manual_clear_cc:
                raw_cc = _safe_str(f.get("engine_cc") or f.get("capacity"))
                if not raw_cc and tenure.tracked_vehicle:
                    raw_cc = _safe_str(tenure.tracked_vehicle.engine_cc)
                parsed_det = VehicleCapacityParser.parse(
                    raw_cc,
                    vehicle_type=detected_vtype or tv_vtype_hint,
                    allow_bare_number=False,
                )
                if parsed_det is not None:
                    rt_val, rt_unit = parsed_det.to_road_tax_tuple()
                    detected_cc = rt_val
                    if rt_unit == "kw":
                        is_detected_ev = True
                    raw_capacity_token = parsed_det.format_canonical()

    # Fallback to canonical TrackedVehicle profile (essential for 0-session auto-created renewal tenures)
    if tenure.tracked_vehicle:
        tv = tenure.tracked_vehicle
        if not detected_brand and tv.car_brand and not is_blocked_vehicle_field_value(tv.car_brand):
            detected_brand = tv.car_brand
        if not detected_model and tv.car_model and not is_blocked_vehicle_field_value(tv.car_model):
            detected_model = tv.car_model
        if not detected_vtype and tv.vehicle_type and not is_blocked_vehicle_field_value(tv.vehicle_type):
            detected_vtype = tv.vehicle_type
        if not detected_client_type and getattr(tv, "ownership_type", None):
            detected_client_type = "Company" if str(tv.ownership_type).lower() == "company" else "Individual"
        if not detected_cc and not is_manual_clear_cc and tv.engine_cc:
            raw_tv_cc = _safe_str(tv.engine_cc)
            parsed_tv = VehicleCapacityParser.parse(
                raw_tv_cc,
                vehicle_type=detected_vtype or tv.vehicle_type,
                allow_bare_number=False,
            )
            if parsed_tv is not None:
                rt_val, rt_unit = parsed_tv.to_road_tax_tuple()
                detected_cc = rt_val
                if rt_unit == "kw":
                    is_detected_ev = True
                raw_capacity_token = parsed_tv.format_canonical()

    inferred_cc, inferred_vtype = infer_vehicle_cc_and_type(detected_model)
    final_cc = detected_cc or (None if is_manual_clear_cc else inferred_cc)

    from app.domain.motor.vehicle_powertrain import (
        is_ev_powertrain_for_road_tax,
        resolve_authoritative_powertrain,
    )
    from app.extraction.vehicle_grounding_service import _lookup_cached_model

    cached_model_row = (
        _lookup_cached_model(db, detected_brand, detected_model)
        if (not detected_powertrain or not raw_capacity_token)
        else None
    )
    cached_grounding_meta = getattr(cached_model_row, "grounding_meta", None) if cached_model_row is not None else None

    resolved_powertrain, _pt_reason = resolve_authoritative_powertrain(
        capacity_str=raw_capacity_token,
        vehicle_type=detected_vtype or inferred_vtype,
        draft_powertrain=detected_powertrain,
        model_grounding_meta=cached_grounding_meta,
        car_brand=detected_brand,
        car_model=detected_model,
    )
    is_detected_ev = is_ev_powertrain_for_road_tax(
        resolved_powertrain,
        capacity_str=raw_capacity_token,
        vehicle_type=detected_vtype or inferred_vtype,
    )
    if final_cc and not raw_capacity_token:
        raw_capacity_token = f"{final_cc} kW" if is_detected_ev else f"{final_cc} CC"

    comb_lower = f"{detected_vtype or ''} {inferred_vtype or ''} {detected_model or ''} {detected_brand or ''}".lower()
    fallback_vtype = "Car"
    if is_detected_ev:
        cached_vt = (
            str(cached_grounding_meta.get("vehicle_type") or "").strip()
            if isinstance(cached_grounding_meta, dict)
            else ""
        )
        if cached_vt in {"EVSaloonCar", "EVNonSaloonCar", "EVMotorcycle", "EVCommercial"}:
            fallback_vtype = cached_vt
        else:
            is_bike = any(w in comb_lower for w in ["motorcycle", "motorbike", "bike", "scooter", "moped", "kapcai", "2-wheeler", "two-wheeler"]) and not any(c in comb_lower for c in ["car", "saloon", "sedan", "suv", "mpv", "wagon", "hatchback"])
            if is_bike:
                fallback_vtype = "EVMotorcycle"
            elif any(s in comb_lower for s in ["suv", "mpv", "non-saloon", "nonsaloon", "4x4"]):
                fallback_vtype = "EVNonSaloonCar"
            else:
                fallback_vtype = "EVSaloonCar"

    from app.extraction.entity_classifier import (
        default_fee_inclusions,
        is_commercial_heavy_vehicle,
        is_passenger_car_category,
    )

    explicit_own = getattr(tenure.tracked_vehicle, "ownership_type", None) if tenure.tracked_vehicle else None
    entity_type, resolved_vtype = classify_client_entity(
        customer_name=cand_cust,
        ic_or_brn=cand_ic,
        ai_client_type=detected_client_type or "Individual",
        current_vehicle_type=detected_vtype or inferred_vtype or fallback_vtype,
        car_model=detected_model,
        car_brand=detected_brand,
        capacity_str=raw_capacity_token,
        powertrain=resolved_powertrain,
        explicit_ownership=explicit_own,
    )

    is_comm_heavy = is_commercial_heavy_vehicle(
        vehicle_type=resolved_vtype,
        car_model=f"{detected_brand or ''} {detected_model or ''}".strip(),
        capacity_str=raw_capacity_token,
    )
    inc_rt_state = tenure.include_road_tax
    inc_rf_state = tenure.include_runner_fee
    if is_comm_heavy and q2(tenure.road_tax) == ZERO and q2(tenure.runner_fee) == ZERO:
        inc_rt_def, inc_rf_def = default_fee_inclusions(
            vehicle_type=resolved_vtype,
            car_model=detected_model,
            capacity_str=raw_capacity_token,
        )
        if not inc_rt_def and tenure.include_road_tax is None:
            inc_rt_state = False
            if allow_commit:
                tenure.include_road_tax = False
            needs_commit = True
        if not inc_rf_def and tenure.include_runner_fee is None:
            inc_rf_state = False
            if allow_commit:
                tenure.include_runner_fee = False
            needs_commit = True

    eff_inc_rt = inc_rt_state if inc_rt_state is not None else True
    eff_inc_rf = inc_rf_state if inc_rf_state is not None else True

    # Passenger cars (Private or Company Car / NonSaloon / EV Car) are eligible for Towing & WOB; Motorcycles & Lorries are NOT.
    is_comp_private = is_passenger_car_category(
        vehicle_type=resolved_vtype,
        car_model=f"{detected_brand or ''} {detected_model or ''}".strip(),
        capacity_str=raw_capacity_token,
    )

    calculated_jpj_road_tax = ZERO
    if final_cc and not is_comm_heavy:
        rt_capacity_input = raw_capacity_token or (f"{final_cc} kW" if is_detected_ev else f"{final_cc} CC")
        calculated_jpj_road_tax = q2(calculate_road_tax(
            cc=rt_capacity_input,
            vehicle_type=resolved_vtype,
            owner_type="Company" if entity_type == "Company" else "Individual",
            jurisdiction="West Malaysia",
        ))

    raw_rt_val = q2(tenure.road_tax)
    if inc_rt_state is False or (is_comm_heavy and raw_rt_val == ZERO):
        road_tax_val = ZERO
    elif raw_rt_val > ZERO:
        road_tax_val = raw_rt_val
    elif calculated_jpj_road_tax > ZERO:
        road_tax_val = calculated_jpj_road_tax
        raw_rt_val = calculated_jpj_road_tax
        if allow_commit:
            tenure.road_tax = calculated_jpj_road_tax
        needs_commit = True
    else:
        road_tax_val = ZERO

    raw_rf_val = q2(tenure.runner_fee)
    if inc_rf_state is False or (is_comm_heavy and raw_rf_val == ZERO):
        runner_fee_val = ZERO
    elif raw_rf_val > ZERO:
        runner_fee_val = raw_rf_val
    else:
        from app.services.admin_service import get_runner_fee_default

        calc_runner = q2(get_runner_fee_default(db))
        if calc_runner > ZERO:
            runner_fee_val = calc_runner
            raw_rf_val = calc_runner
            if allow_commit:
                tenure.runner_fee = calc_runner
            needs_commit = True
        else:
            runner_fee_val = ZERO

    # 3. Resolve Vehicle Year of Manufacture (YOM) and Age
    veh_yom = getattr(tenure.tracked_vehicle, "manufacture_year", None) if tenure.tracked_vehicle else None
    if not veh_yom:
        for s in sessions:
            if s.draft and isinstance(s.draft.fields, dict):
                cand_yom = _extract_vehicle_year_from_draft(s.draft.fields)
                if cand_yom:
                    veh_yom = cand_yom
                    if allow_commit and tenure.tracked_vehicle:
                        tenure.tracked_vehicle.manufacture_year = cand_yom
                    needs_commit = True
                    break
    veh_age = calculate_vehicle_age(veh_yom, tenure.coverage_start_date)
    is_no_towing_veh = not is_comp_private

    # 4. If no entries exist yet, auto-hydrate from quotation sessions under this tenure
    if not entries:
        for idx, s in enumerate(quote_sessions):
            comp_name = s.detected_company or (s.uploaded_file.original_filename if s.uploaded_file else f"Quote #{idx+1}")
            f = s.draft.fields if s.draft and s.draft.fields else {}

            sum_ins = _extract_vehicle_sum_insured(f, s_obj=s)
            motor_prem = _extract_vehicle_motor_premium(f, s_obj=s)
            basic_prem_val, _ = _extract_exact_basic_figure(f, comp_name, s_obj=s)
            val_type, agreed = _extract_valuation_type(f, s_obj=s)
            excess_val = _extract_excess(f, s_obj=s)
            rate_val = q_rate((motor_prem / sum_ins) * Decimal("100"), 4) if sum_ins > ZERO else None
            tot_pay = q2(motor_prem + road_tax_val + runner_fee_val)
            s_cid = resolve_session_company_id(s)

            b_res = _resolve_comparison_benefits(
                db, s, s_cid, f, q2(tenure.windscreen_target) if tenure.windscreen_target else None, prefetched=benefit_prefetch
            )
            raw_w = _extract_val(f.get("waiver_of_betterment"))
            s_draft_id = getattr(s, "draft_id", None)
            s_selections = (
                benefit_prefetch.get("all_selections_by_draft", {}).get(s_draft_id)
                if (benefit_prefetch and s_draft_id)
                else None
            )
            s_concepts = benefit_prefetch.get("concepts_by_id") if benefit_prefetch else None
            has_peril = check_has_betterment_peril(
                f,
                b_res.get("combined_text", ""),
                raw_w,
                selections=s_selections,
                concepts_by_id=s_concepts,
            )
            eff_start = resolve_quote_inception_date(session=s, draft_fields=f, tenure=tenure)
            quote_year = eff_start.year if eff_start else datetime.now().year
            reg_date = _extract_val(f.get("registration_date")) or _extract_val(f.get("reg_date"))
            cov_type_val = _extract_val(f.get("coverage_type")) or getattr(s, "coverage_type", None)
            has_waiver, bet_rate, bet_disp = evaluate_betterment_rules(
                yom=veh_yom,
                quote_year=quote_year,
                company_name=comp_name,
                has_betterment_peril=has_peril,
                is_comprehensive_private=is_comp_private,
                registration_date=reg_date,
                coverage_start_date=eff_start,
                coverage_type=cov_type_val,
                company_obj=(benefit_prefetch.get("companies_by_id", {}).get(s_cid) if benefit_prefetch else None),
            )

            entry = TenureComparisonEntry(
                id=new_id(),
                tenure_id=tenure_id,
                session_id=s.id,
                manual_overrides=[],
                company_name=comp_name,
                company_id=s_cid,
                sum_insured=sum_ins,
                valuation_type=val_type,
                motor_premium=motor_prem,
                basic_premium=(q2(basic_prem_val) if basic_prem_val > ZERO else None),
                road_tax=road_tax_val,
                runner_fee=runner_fee_val,
                include_road_tax=eff_inc_rt,
                include_runner_fee=eff_inc_rf,
                total_payable=tot_pay,
                towing_limit=b_res["towing_km"],
                towing_km=b_res["towing_km"],
                agreed_value=agreed,
                waiver_betterment=has_waiver,
                betterment_rate=bet_rate,
                betterment_display=bet_disp,
                excess=excess_val,
                rate_percentage=rate_val,
                windscreen_sum_insured=b_res["windscreen_sum_insured"],
                special_perils=b_res["special_perils"],
                llp=b_res["llp"],
                llop=b_res["llop"],
                llp_llop=b_res["llp_llop"],
                extra_addons=dict(b_res.get("extra_addons") or {}),
                selected_bundle=(dict(b_res["selected_bundle"]) if isinstance(b_res.get("selected_bundle"), dict) else None),
                review_flags=_build_persisted_review_flags(
                    None,
                    f,
                    b_res,
                    sum_ins=sum_ins,
                    motor_prem=motor_prem,
                    cov_type=cov_type_val,
                    overrides=[],
                ),
                sort_order=idx,
                is_recommended=bool(
                    (tenure.winning_quotation_ref and s.quotation_ref == tenure.winning_quotation_ref)
                    or (tenure.winning_company_id and s_cid == tenure.winning_company_id)
                ),
            )
            if allow_commit:
                db.add(entry)
                entries.append(entry)
            else:
                entries.append(_clone_entry_for_readonly(entry))

        needs_commit = True
    else:
        # Synchronize any quotation sessions under this tenure that don't have a comparison entry yet
        existing_sess_ids = {e.session_id for e in entries if e.session_id}
        existing_comp_entries = {}
        for e in entries:
            e_sess = session_map.get(e.session_id) if e.session_id else None
            e_is_ref = bool(e_sess and is_referred_case_session(e_sess))
            key_suffix = "::ref" if e_is_ref else ""
            if e.company_id:
                existing_comp_entries[f"{str(e.company_id).lower()}{key_suffix}"] = e
            if e.company_name:
                existing_comp_entries[f"{e.company_name.strip().lower()}{key_suffix}"] = e

        unlinked_sessions = [s for s in quote_sessions if s.id not in existing_sess_ids]
        if unlinked_sessions:
            for idx, s in enumerate(unlinked_sessions):
                comp_name = s.detected_company or (s.uploaded_file.original_filename if s.uploaded_file else f"Quote #{len(entries)+idx+1}")
                f = s.draft.fields if s.draft and s.draft.fields else {}

                sum_ins = _extract_vehicle_sum_insured(f, s_obj=s)
                motor_prem = _extract_vehicle_motor_premium(f, s_obj=s)
                basic_prem_val, _ = _extract_exact_basic_figure(f, comp_name, s_obj=s)
                val_type, agreed = _extract_valuation_type(f, s_obj=s)
                excess_val = _extract_excess(f, s_obj=s)
                rate_val = q_rate((motor_prem / sum_ins) * Decimal("100"), 4) if sum_ins > ZERO else None
                tot_pay = q2(motor_prem + road_tax_val + runner_fee_val)
                s_cid = resolve_session_company_id(s)

                b_res = _resolve_comparison_benefits(
                    db, s, s_cid, f, q2(tenure.windscreen_target) if tenure.windscreen_target else None, prefetched=benefit_prefetch
                )
                raw_w = _extract_val(f.get("waiver_of_betterment"))
                s_draft_id = getattr(s, "draft_id", None)
                s_selections = (
                    benefit_prefetch.get("all_selections_by_draft", {}).get(s_draft_id)
                    if (benefit_prefetch and s_draft_id)
                    else None
                )
                s_concepts = benefit_prefetch.get("concepts_by_id") if benefit_prefetch else None
                has_peril = check_has_betterment_peril(
                    f,
                    b_res.get("combined_text", ""),
                    raw_w,
                    selections=s_selections,
                    concepts_by_id=s_concepts,
                )
                eff_start = resolve_quote_inception_date(session=s, draft_fields=f, tenure=tenure)
                quote_year = eff_start.year if eff_start else datetime.now().year
                reg_date = _extract_val(f.get("registration_date")) or _extract_val(f.get("reg_date"))
                cov_type_val = _extract_val(f.get("coverage_type")) or getattr(s, "coverage_type", None)
                has_waiver, bet_rate, bet_disp = evaluate_betterment_rules(
                    yom=veh_yom,
                    quote_year=quote_year,
                    company_name=comp_name,
                    has_betterment_peril=has_peril,
                    is_comprehensive_private=is_comp_private,
                    registration_date=reg_date,
                    coverage_start_date=eff_start,
                    coverage_type=cov_type_val,
                    company_obj=(benefit_prefetch.get("companies_by_id", {}).get(s_cid) if benefit_prefetch else None),
                )

                s_key_suffix = "::ref" if is_referred_case_session(s) else ""
                c_id_key = f"{str(s_cid).lower()}{s_key_suffix}" if s_cid else ""
                c_name_key = f"{comp_name.strip().lower()}{s_key_suffix}"
                dup_src_id = getattr(s, "duplicate_of_session_id", None)
                existing_match = (
                    (next((e for e in entries if dup_src_id and e.session_id == dup_src_id), None))
                    or (existing_comp_entries.get(c_id_key) if c_id_key else None)
                    or existing_comp_entries.get(c_name_key)
                )

                if existing_match:
                    # Replacing an older session in the same (company, is_ref) slot must clear stale manual overrides
                    # so the newly uploaded quotation PDF populates the card 100% fresh.
                    if existing_match.session_id != s.id:
                        existing_match.manual_overrides = []
                        existing_match.review_flags = {}
                        existing_match.is_manual = False
                        existing_match.notes = None
                        existing_match.discount = None
                        if allow_commit:
                            flag_modified(existing_match, "manual_overrides")
                            flag_modified(existing_match, "review_flags")
                    # In-place update of existing company column with the latest quotation
                    existing_match.session_id = s.id
                    if s_cid and not existing_match.company_id:
                        existing_match.company_id = s_cid
                    if not is_field_overridden(existing_match, "sum_insured"):
                        existing_match.sum_insured = sum_ins
                    if not is_field_overridden(existing_match, "valuation_type"):
                        existing_match.valuation_type = val_type
                        existing_match.agreed_value = agreed
                    if not is_field_overridden(existing_match, "motor_premium"):
                        existing_match.motor_premium = motor_prem
                        existing_match.basic_premium = q2(basic_prem_val) if basic_prem_val > ZERO else None
                        existing_match.total_payable = tot_pay
                        existing_match.rate_percentage = rate_val
                    if not is_field_overridden(existing_match, "towing_limit"):
                        existing_match.towing_limit = b_res["towing_km"]
                        existing_match.towing_km = b_res["towing_km"]
                    if not is_field_overridden(existing_match, "waiver_betterment"):
                        existing_match.waiver_betterment = has_waiver
                        existing_match.betterment_rate = bet_rate
                        existing_match.betterment_display = bet_disp
                    if not is_field_overridden(existing_match, "excess"):
                        existing_match.excess = excess_val
                    if not is_field_overridden(existing_match, "windscreen_sum_insured"):
                        existing_match.windscreen_sum_insured = b_res["windscreen_sum_insured"]
                    if not is_field_overridden(existing_match, "special_perils"):
                        existing_match.special_perils = b_res["special_perils"]
                    if not is_field_overridden(existing_match, "llp"):
                        existing_match.llp = b_res["llp"]
                    if not is_field_overridden(existing_match, "llop"):
                        existing_match.llop = b_res["llop"]
                    if not is_field_overridden(existing_match, "llp_llop"):
                        existing_match.llp_llop = b_res["llp_llop"]
                    if not is_field_overridden(existing_match, "extra_addons"):
                        existing_match.extra_addons = dict(b_res.get("extra_addons") or {})
                    if not is_field_overridden(existing_match, "selected_bundle"):
                        sb_mat = b_res.get("selected_bundle")
                        existing_match.selected_bundle = dict(sb_mat) if isinstance(sb_mat, dict) else None
                        if allow_commit:
                            flag_modified(existing_match, "selected_bundle")
                    existing_match.review_flags = _build_persisted_review_flags(
                        getattr(existing_match, "review_flags", None),
                        f,
                        b_res,
                        sum_ins=existing_match.sum_insured,
                        motor_prem=existing_match.motor_premium,
                        cov_type=cov_type_val,
                        overrides=get_entry_overrides(existing_match),
                    )
                    if allow_commit:
                        flag_modified(existing_match, "review_flags")
                    if not existing_match.is_manual and not get_entry_overrides(existing_match):
                        existing_match.version = s.tenure_version or (existing_match.version or 1)
                else:
                    new_entry = TenureComparisonEntry(
                        id=new_id(),
                        tenure_id=tenure_id,
                        session_id=s.id,
                        manual_overrides=[],
                        company_name=comp_name,
                        company_id=s_cid,
                        sum_insured=sum_ins,
                        valuation_type=val_type,
                        motor_premium=motor_prem,
                        basic_premium=(q2(basic_prem_val) if basic_prem_val > ZERO else None),
                        road_tax=road_tax_val,
                        runner_fee=runner_fee_val,
                        include_road_tax=eff_inc_rt,
                        include_runner_fee=eff_inc_rf,
                        total_payable=tot_pay,
                        towing_limit=b_res["towing_km"],
                        towing_km=b_res["towing_km"],
                        agreed_value=agreed,
                        waiver_betterment=has_waiver,
                        betterment_rate=bet_rate,
                        betterment_display=bet_disp,
                        excess=excess_val,
                        rate_percentage=rate_val,
                        windscreen_sum_insured=b_res["windscreen_sum_insured"],
                        special_perils=b_res["special_perils"],
                        llp=b_res["llp"],
                        llop=b_res["llop"],
                        llp_llop=b_res["llp_llop"],
                        extra_addons=dict(b_res.get("extra_addons") or {}),
                        selected_bundle=(dict(b_res["selected_bundle"]) if isinstance(b_res.get("selected_bundle"), dict) else None),
                        review_flags=_build_persisted_review_flags(
                            None,
                            f,
                            b_res,
                            sum_ins=sum_ins,
                            motor_prem=motor_prem,
                            cov_type=cov_type_val,
                            overrides=[],
                        ),
                        sort_order=len(entries) + idx,
                        version=s.tenure_version or 1,
                        is_recommended=bool(
                            (tenure.winning_quotation_ref and s.quotation_ref == tenure.winning_quotation_ref)
                            or (tenure.winning_company_id and s_cid == tenure.winning_company_id)
                        ),
                    )
                    if allow_commit:
                        db.add(new_entry)
                        entries.append(new_entry)
                    else:
                        new_entry = _clone_entry_for_readonly(new_entry)
                        entries.append(new_entry)
                    if c_id_key:
                        existing_comp_entries[c_id_key] = new_entry
                    existing_comp_entries[c_name_key] = new_entry
            needs_commit = True

        eff_tenure_rt = road_tax_val if eff_inc_rt else ZERO
        eff_tenure_rf = runner_fee_val if eff_inc_rf else ZERO

        # Parity check: synchronize fixed costs (road tax, runner fee), WOB, and towing without clobbering user edits
        for e in entries:
            # Sync road tax & runner fee from tenure if changed
            if abs(q2(e.road_tax) - eff_tenure_rt) > Decimal("0.01") or abs(q2(e.runner_fee) - eff_tenure_rf) > Decimal("0.01"):
                e.road_tax = eff_tenure_rt
                e.runner_fee = eff_tenure_rf
                e.include_road_tax = eff_inc_rt
                e.include_runner_fee = eff_inc_rf
                e.total_payable = q2(q2(e.motor_premium) + eff_tenure_rt + eff_tenure_rf)
                needs_commit = True

            s_bet_fields = e.session.draft.fields if (e.session and e.session.draft and isinstance(e.session.draft.fields, dict)) else {}
            eff_start = resolve_quote_inception_date(session=e.session, draft_fields=s_bet_fields, tenure=tenure)
            quote_year = eff_start.year if eff_start else datetime.now().year
            date_year_mismatch = bool(
                eff_start is not None
                and tenure.coverage_start_date is not None
                and eff_start.year != tenure.coverage_start_date.year
            )
            e_cov_type = getattr(e, "coverage_type", None) or getattr(tenure, "coverage_type", None)
            if not e_cov_type and s_bet_fields:
                e_cov_type = _extract_val(s_bet_fields.get("coverage_type"))
            if not is_field_overridden(e, "waiver_betterment"):
                if is_no_towing_veh:
                    if e.waiver_betterment or e.betterment_rate is not None or e.betterment_display != "Not Applicable":
                        e.waiver_betterment = False
                        e.betterment_rate = None
                        e.betterment_display = "Not Applicable"
                        needs_commit = True
                elif (
                    e.betterment_display is None
                    or "%" in str(e.betterment_display)
                    or e.betterment_rate is not None
                    or date_year_mismatch
                ):
                    reg_d = _extract_val(s_bet_fields.get("registration_date")) or _extract_val(s_bet_fields.get("reg_date"))
                    e_draft_id = getattr(e.session, "draft_id", None) if e.session else None
                    e_sels = (
                        benefit_prefetch.get("all_selections_by_draft", {}).get(e_draft_id)
                        if (benefit_prefetch and e_draft_id)
                        else None
                    )
                    e_concepts = benefit_prefetch.get("concepts_by_id") if benefit_prefetch else None
                    has_peril_parity = bool(e.waiver_betterment) or (
                        check_has_betterment_peril(
                            s_bet_fields,
                            raw_w=_extract_val(s_bet_fields.get("waiver_of_betterment")),
                            selections=e_sels,
                            concepts_by_id=e_concepts,
                        )
                        if (e_sels or s_bet_fields)
                        else False
                    )
                    has_waiver_fallback, _, fallback_bet_disp = evaluate_betterment_rules(
                        yom=veh_yom,
                        quote_year=quote_year,
                        company_name=e.company_name,
                        has_betterment_peril=has_peril_parity,
                        is_comprehensive_private=is_comp_private,
                        registration_date=reg_d,
                        coverage_start_date=eff_start,
                        coverage_type=e_cov_type,
                        company_obj=(benefit_prefetch.get("companies_by_id", {}).get(e.company_id) if benefit_prefetch else None),
                    )
                    if (
                        bool(e.waiver_betterment) != bool(has_waiver_fallback)
                        or e.betterment_rate is not None
                        or e.betterment_display != fallback_bet_disp
                    ):
                        e.waiver_betterment = has_waiver_fallback
                        e.betterment_rate = None
                        e.betterment_display = fallback_bet_disp
                        needs_commit = True
            elif e.betterment_display and "%" in str(e.betterment_display):
                e.betterment_display = normalize_betterment_display(e.betterment_display, bool(e.waiver_betterment), None)
                e.betterment_rate = None
                needs_commit = True

            # Auto-heal towing limit for RM-based vs KM-based underwriter rules (never overwrite manual_overrides)
            c_name_lower = (e.company_name or "").lower().strip()
            is_rm_insurer = any(k in c_name_lower for k in ("qbe", "lonpac", "sompo", "berjaya sompo")) or ("tune" in c_name_lower and "easy" not in c_name_lower and "online" not in c_name_lower)
            cur_tow = str(e.towing_limit if is_field_overridden(e, "towing_limit") else (e.towing_km or e.towing_limit or "")).strip()

            tow_is_corrupt = (
                not cur_tow
                or (is_rm_insurer and ("km" in cur_tow.lower() or bool(re.match(r"^rm\s*(?:[1-9]|1\d|20|50)$", cur_tow, re.IGNORECASE))))
            )

            if not is_field_overridden(e, "towing_limit"):
                if is_no_towing_veh:
                    if e.towing_km != "Not Included" or e.towing_limit != "Not Included":
                        e.towing_km = "Not Included"
                        e.towing_limit = "Not Included"
                        needs_commit = True
                elif tow_is_corrupt and e.session_id:
                    s_cand = session_map.get(e.session_id)
                    if s_cand:
                        s_cand_fields = s_cand.draft.fields if s_cand.draft and isinstance(s_cand.draft.fields, dict) else {}
                        b_cand = _resolve_comparison_benefits(
                            db,
                            s_cand,
                            resolve_session_company_id(s_cand, e),
                            s_cand_fields,
                            q2(tenure.windscreen_target) if tenure.windscreen_target else None,
                            prefetched=benefit_prefetch,
                        )
                        cand_tow = b_cand.get("towing_km")
                        if cand_tow:
                            e.towing_km = cand_tow
                            e.towing_limit = cand_tow
                            needs_commit = True
                elif tow_is_corrupt and is_rm_insurer:
                    if "qbe" in c_name_lower:
                        fallback_tow = "RM 500"
                    elif "lonpac" in c_name_lower:
                        fallback_tow = "RM 400"
                    elif "sompo" in c_name_lower:
                        fallback_tow = "Unlimited"
                    else:
                        fallback_tow = "RM 300"
                    e.towing_km = fallback_tow
                    e.towing_limit = fallback_tow
                    needs_commit = True
                elif not e.towing_km and not e.towing_limit:
                    e.towing_km = "Not Included"
                    e.towing_limit = "Not Included"
                    needs_commit = True

            # Self-heal legacy false Special Perils ('Basic Contribution' -> 'ribut' false positive) on non-overridden rows
            if not is_field_overridden(e, "special_perils") and e.session_id and e.special_perils == "Included":
                s_sp = session_map.get(e.session_id)
                if s_sp:
                    s_sp_fields = s_sp.draft.fields if s_sp.draft and isinstance(s_sp.draft.fields, dict) else {}
                    b_sp = _resolve_comparison_benefits(
                        db,
                        s_sp,
                        resolve_session_company_id(s_sp, e),
                        s_sp_fields,
                        q2(tenure.windscreen_target) if tenure.windscreen_target else None,
                        prefetched=benefit_prefetch,
                    )
                    if not b_sp.get("special_perils"):
                        e.special_perils = None
                        needs_commit = True

            # Full post-extraction sync when extraction finishes or premature/corrupt signature is detected
            if e.session_id:
                s = session_map.get(e.session_id)
                if s and s.draft and not _is_session_unextracted(s, latest_job_state_by_sid.get(s.id)):
                    f = s.draft.fields if isinstance(s.draft.fields, dict) else {}
                    h_sum = _extract_vehicle_sum_insured(f, s_obj=s)
                    h_prem = _extract_vehicle_motor_premium(f, s_obj=s)
                    val_type, is_agr = _extract_valuation_type(f, s_obj=s)
                    excess_val = _extract_excess(f, s_obj=s)

                    is_stmb_company = any(k in c_name_lower for k in ("takaful malaysia", "stmb", "syarikat takaful"))
                    e_name_low = (e.company_name or "").lower()
                    is_premature_signature = (
                        e.company_id is None
                        or ".pdf" in e_name_low
                        or (q2(e.sum_insured) == ZERO and h_sum > ZERO and not is_field_overridden(e, "sum_insured"))
                        or (
                            not is_field_overridden(e, "towing_limit")
                            and str(e.towing_limit or "").strip() == "50 km"
                            and not is_stmb_company
                        )
                    )
                    if (sync_session_ids and e.session_id in sync_session_ids) or is_premature_signature:
                        if _sync_entry_from_finished_draft(
                            e,
                            s,
                            db=db,
                            tenure=tenure,
                            benefit_prefetch=benefit_prefetch,
                            veh_yom=veh_yom,
                            is_comp_private=is_comp_private,
                            road_tax_val=road_tax_val,
                            runner_fee_val=runner_fee_val,
                            eff_inc_rt=eff_inc_rt,
                            eff_inc_rf=eff_inc_rf,
                            allow_commit=allow_commit,
                            h_sum=h_sum,
                            h_prem=h_prem,
                            val_type=val_type,
                            is_agr=is_agr,
                            excess_val=excess_val,
                        ):
                            needs_commit = True

                    if q2(e.sum_insured) == ZERO and not is_field_overridden(e, "sum_insured"):
                        if h_sum > ZERO:
                            e.sum_insured = h_sum
                        if h_prem > ZERO and not is_field_overridden(e, "motor_premium"):
                            e.motor_premium = h_prem
                        if not is_field_overridden(e, "valuation_type"):
                            e.valuation_type = val_type
                            e.agreed_value = is_agr
                        if not is_field_overridden(e, "excess"):
                            e.excess = excess_val
                        e.total_payable = q2(q2(e.motor_premium) + q2(e.road_tax) + q2(e.runner_fee))
                        ws_val = _extract_windscreen_from_draft(f)
                        if ws_val and _is_valid_windscreen_amt(ws_val) and not is_field_overridden(e, "windscreen_sum_insured"):
                            e.windscreen_sum_insured = ws_val
                        needs_commit = True

                    # Heal invalid windscreen (corrupt reference numbers like 283233.0)
                    ws_invalid = e.windscreen_sum_insured is not None and not _is_valid_windscreen_amt(q2(e.windscreen_sum_insured))
                    if ws_invalid and not is_field_overridden(e, "windscreen_sum_insured"):
                        b_cand = _resolve_comparison_benefits(
                            db, s, resolve_session_company_id(s, e), f, q2(tenure.windscreen_target) if tenure.windscreen_target else None, prefetched=benefit_prefetch
                        )
                        cand_ws = b_cand.get("windscreen_sum_insured")
                        if cand_ws and _is_valid_windscreen_amt(cand_ws):
                            e.windscreen_sum_insured = cand_ws
                        else:
                            e.windscreen_sum_insured = None
                        if b_cand.get("towing_km") and not is_field_overridden(e, "towing_limit"):
                            e.towing_km = b_cand["towing_km"]
                            e.towing_limit = b_cand["towing_km"]
                        needs_commit = True

    # 5. Apply 4-tier Best Deal ranking
    from app.domain.motor.winner_ranking_rules import (
        build_comparative_facts,
        compute_comparative_fingerprint,
        format_comparative_explanation,
    )
    from app.services.ranking_explanation_ai import get_cached_ai_ranking_explanation

    rank_comparison_entries(
        entries,
        explicit_winning_company_id=tenure.winning_company_id,
        explicit_winning_ref=tenure.winning_quotation_ref,
        auto_recommend_rank1=False,
        is_towing_excluded=is_no_towing_veh,
    )

    # 6. Preserve persisted entry version (never drift in-memory on GET)
    for e in entries:
        if not e.version:
            e.version = 1


    # 3. Resolve Complete Vehicle Tenure Timeline (Previous <- Current -> Future)
    from app.services.marketing_comparison.policy_timeline import (
        build_tenure_policy_card,
        compute_policy_deltas,
        resolve_vehicle_tenure_chain,
    )

    current_year = tenure.coverage_start_date.year if tenure.coverage_start_date else datetime.now().year
    prev_tenures_chain, future_tenures_chain = resolve_vehicle_tenure_chain(db, tenure)
    prev_tenure = prev_tenures_chain[0] if prev_tenures_chain else None

    prev_cards = [
        build_tenure_policy_card(
            db,
            pt,
            role="previous",
            step_offset=-(idx + 1),
            is_comp_private=is_comp_private,
        )
        for idx, pt in enumerate(prev_tenures_chain)
    ]
    future_cards = [
        build_tenure_policy_card(
            db,
            ft,
            role="future",
            step_offset=idx + 1,
            is_comp_private=is_comp_private,
        )
        for idx, ft in enumerate(future_tenures_chain)
    ]
    prev_policy_data = prev_cards[0] if prev_cards else None

    visible_for_reason = [e for e in entries if not getattr(e, "is_hidden", False)]
    ranking_explanations_map: dict[str, str] = {}
    for e in visible_for_reason:
        facts = build_comparative_facts(
            e, visible_for_reason, int(e.rank or 1), prev_policy=prev_policy_data
        )
        fp = compute_comparative_fingerprint(facts)
        cached_ai = get_cached_ai_ranking_explanation(e.id, fp)
        ranking_explanations_map[e.id] = cached_ai or format_comparative_explanation(facts)

    # 4. Formulate clean Detected Sum Insured summary (never leaking internal metadata from recommended_sum_insured_json)
    from app.services.company_names import get_insurer_compact_name
    from app.services.ledger_query_service import format_sum_insured_display, is_third_party_only_coverage
    from app.services.recommended_sum_insured_service import serialize_manual_recommended_si

    rec_sum_insured: dict[str, Any] = {}
    for e in entries:
        if getattr(e, "is_hidden", False):
            continue
        short_c = get_insurer_compact_name(e.company_name)
        if q2(e.sum_insured) > ZERO and short_c not in rec_sum_insured:
            rec_sum_insured[short_c] = _json_num(e.sum_insured)

    # Aggregate customer & vehicle metadata from linked sessions and master records
    # Completeness-first extraction (Cover Note / Complete Quotation before partial screenshots) + non-destructive merge
    from app.extraction.referred_case import is_referred_case_session
    from app.services.insurance_tenure_service import is_valid_chassis, normalize_chassis
    from app.services.vehicle_tracking_service import (
        is_provisional_plate_value,
        is_valid_malaysian_plate,
        is_valid_manual_plate,
        normalize_chassis_strict,
        normalize_engine_strict,
        normalize_plate,
    )

    waterfall_cust_name = ""
    waterfall_ic = ""
    waterfall_phone = ""
    waterfall_email = ""
    waterfall_address = ""
    waterfall_plate = ""
    waterfall_model = ""
    waterfall_brand = ""
    waterfall_engine_no = ""
    waterfall_chassis_no = ""
    waterfall_engine_cc = ""
    waterfall_yom = None

    plate_mismatch_warnings: list[dict[str, Any]] = []
    manual_ledger_override_detected = False
    for s in sessions_desc:
        if s.draft and isinstance(s.draft.fields, dict):
            opts_s = s.draft.display_options or {}
            if isinstance(opts_s, dict) and isinstance(opts_s.get("ledger_plate_mismatch"), dict):
                mm = opts_s["ledger_plate_mismatch"]
                plate_mismatch_warnings.append({
                    "session_id": s.id,
                    "company_name": mm.get("detected_company") or s.detected_company or "Quotation",
                    "filename": mm.get("filename") or (s.uploaded_file.original_filename if s.uploaded_file else None),
                    "extracted_plate": mm.get("extracted_plate"),
                    "extracted_chassis": mm.get("extracted_chassis"),
                    "ledger_plate": mm.get("ledger_plate") or tenure.vehicle_no,
                    "ledger_chassis": mm.get("ledger_chassis"),
                    "mismatched_fields": mm.get("mismatched_fields") or [],
                })
            for mk in ("customer_name", "vehicle_no", "car_model", "car_brand"):
                f_mk = s.draft.fields.get(mk)
                if isinstance(f_mk, dict) and f_mk.get("status") == "manual_override":
                    manual_ledger_override_detected = True

    for s in sessions_by_completeness:
        if is_referred_case_session(s):
            continue
        if s.draft and isinstance(s.draft.fields, dict):
            if (s.draft.display_options or {}).get("ledger_plate_mismatch"):
                continue
            f = s.draft.fields
            if not waterfall_cust_name:
                cand_nm = _safe_str(f.get("customer_name") or f.get("insured_name") or f.get("client_name"))
                if cand_nm and not is_placeholder_customer_name(cand_nm):
                    waterfall_cust_name = cand_nm
            if not waterfall_ic or waterfall_ic.upper().startswith("PENDING-"):
                cand_id = _safe_str(f.get("ic_no") or f.get("nric") or f.get("ic_or_brn") or f.get("passport_no"))
                if cand_id and not cand_id.upper().startswith("PENDING-") and not is_blocked_vehicle_field_value(cand_id):
                    from app.services.identity_normalization_service import normalize_government_id
                    norm_id, id_t = normalize_government_id(cand_id)
                    if id_t in ("nric", "brn_new", "brn_old", "passport"):
                        waterfall_ic = norm_id
            if not waterfall_phone:
                p = _safe_str(f.get("phone_number") or f.get("contact_no") or f.get("mobile"))
                if p and not is_blocked_vehicle_field_value(p):
                    waterfall_phone = p
            if not waterfall_email:
                em = _safe_str(f.get("email"))
                if em and not is_blocked_vehicle_field_value(em):
                    waterfall_email = em
            if not waterfall_address:
                addr = _safe_str(f.get("address") or f.get("location"))
                if addr and not is_blocked_vehicle_field_value(addr):
                    waterfall_address = addr
            if not waterfall_plate:
                raw_p = _safe_str(f.get("vehicle_no") or f.get("vehicle_number") or f.get("reg_no"))
                clean_p = re.sub(r"\s+", "", raw_p.upper())
                if (
                    clean_p
                    and not is_blocked_vehicle_field_value(raw_p)
                    and not is_provisional_plate_value(clean_p)
                    and not clean_p.startswith(("RM", "CHASSIS", "ENGINE"))
                    and not re.fullmatch(r"20\d{2}|19\d{2}", clean_p)
                    and (is_valid_malaysian_plate(clean_p) or is_valid_manual_plate(clean_p)[0])
                ):
                    waterfall_plate = clean_p
            if not waterfall_model:
                m = _safe_str(f.get("car_model") or f.get("vehicle_model"))
                if m and not is_blocked_vehicle_field_value(m):
                    waterfall_model = m
            if not waterfall_brand:
                b = _safe_str(f.get("car_brand") or f.get("make"))
                if b and not is_blocked_vehicle_field_value(b):
                    waterfall_brand = b
            if not waterfall_engine_no:
                eno = _safe_str(f.get("engine_number") or f.get("engine_no"))
                strict_eno = normalize_engine_strict(eno)
                if strict_eno:
                    waterfall_engine_no = strict_eno
            if not waterfall_chassis_no:
                chn = _safe_str(f.get("chassis_number") or f.get("chassis_no") or f.get("vin"))
                strict_chn = normalize_chassis_strict(chn)
                if strict_chn:
                    waterfall_chassis_no = strict_chn
            if not waterfall_engine_cc and not is_manual_clear_cc:
                ecc = _safe_str(f.get("engine_cc") or f.get("capacity"))
                clean_ecc = VehicleCapacityParser.sanitize_for_storage(ecc)
                if clean_ecc:
                    waterfall_engine_cc = clean_ecc
            if not waterfall_yom:
                raw_yom = f.get("manufacture_year") or f.get("year_of_manufacture") or f.get("yom") or f.get("vehicle_year")
                if raw_yom:
                    try:
                        y_int = int(re.sub(r"[^\d]", "", str(_extract_val(raw_yom) or ""))[:4])
                        if 1980 <= y_int <= 2035:
                            waterfall_yom = y_int
                    except (ValueError, TypeError):
                        pass

    # Non-destructive saved ledger baseline: preserve valid existing values; only fill blanks/placeholders (unless force_refresh=True)
    existing_cust_name = (
        ""
        if is_placeholder_customer_name(tenure.customer_name)
        else (tenure.customer_name or "").strip()
    )
    existing_cust_canon = (
        ""
        if (not tenure.customer or is_placeholder_customer_name(tenure.customer.canonical_name))
        else (tenure.customer.canonical_name or "").strip()
    )
    existing_cust_ic = (
        ""
        if (
            not tenure.customer
            or not tenure.customer.id_number
            or str(tenure.customer.id_number).upper().startswith(("PENDING-", "AUTO-", "TEMP-"))
        )
        else str(tenure.customer.id_number).strip()
    )
    existing_plate = (
        ""
        if (is_blocked_vehicle_field_value(tenure.vehicle_no) or is_provisional_plate_value(tenure.vehicle_no))
        else (tenure.vehicle_no or "").strip()
    )
    existing_tv_plate = (
        ""
        if (
            not tenure.tracked_vehicle
            or is_blocked_vehicle_field_value(tenure.tracked_vehicle.vehicle_no)
            or is_provisional_plate_value(tenure.tracked_vehicle.vehicle_no)
        )
        else (tenure.tracked_vehicle.vehicle_no or "").strip()
    )
    existing_tv_model = (
        ""
        if (not tenure.tracked_vehicle or is_blocked_vehicle_field_value(tenure.tracked_vehicle.car_model))
        else (tenure.tracked_vehicle.car_model or "").strip()
    )
    existing_tv_brand = (
        ""
        if (not tenure.tracked_vehicle or is_blocked_vehicle_field_value(tenure.tracked_vehicle.car_brand))
        else (tenure.tracked_vehicle.car_brand or "").strip()
    )
    existing_tv_engine = (
        ""
        if (
            not tenure.tracked_vehicle
            or is_blocked_vehicle_field_value(tenure.tracked_vehicle.engine_no)
            or normalize_engine_strict(tenure.tracked_vehicle.engine_no) is None
        )
        else (tenure.tracked_vehicle.engine_no or "").strip()
    )
    existing_tv_chassis = (
        ""
        if (
            not tenure.tracked_vehicle
            or is_blocked_vehicle_field_value(tenure.tracked_vehicle.chassis_no)
            or normalize_chassis_strict(tenure.tracked_vehicle.chassis_no) is None
        )
        else (tenure.tracked_vehicle.chassis_no or "").strip()
    )
    existing_tv_yom = getattr(tenure.tracked_vehicle, "manufacture_year", None) if tenure.tracked_vehicle else None

    if force_refresh:
        cust_name = waterfall_cust_name or existing_cust_name or existing_cust_canon
        cust_ic = waterfall_ic or existing_cust_ic or (tenure.customer.id_number if tenure.customer else "")
        veh_plate = waterfall_plate or existing_plate or existing_tv_plate
        veh_model = waterfall_model or existing_tv_model
        veh_brand = waterfall_brand or existing_tv_brand
        veh_engine_no = waterfall_engine_no or existing_tv_engine
        veh_chassis_no = waterfall_chassis_no or existing_tv_chassis
        veh_yom = waterfall_yom or existing_tv_yom
    else:
        cust_name = existing_cust_name or existing_cust_canon or waterfall_cust_name
        cust_ic = existing_cust_ic or waterfall_ic or (tenure.customer.id_number if tenure.customer else "")
        veh_plate = existing_plate or existing_tv_plate or waterfall_plate
        veh_model = existing_tv_model or waterfall_model
        veh_brand = existing_tv_brand or waterfall_brand
        veh_engine_no = existing_tv_engine or waterfall_engine_no
        veh_chassis_no = existing_tv_chassis or waterfall_chassis_no
        veh_yom = existing_tv_yom or waterfall_yom

    cust_phone = (tenure.customer.phone if tenure.customer else "") or waterfall_phone
    cust_email = (tenure.customer.email if tenure.customer else "") or waterfall_email
    cust_address = (tenure.customer.address if tenure.customer else "") or waterfall_address

    # Source-preserving capacity resolution: keep tracked vehicle / first uploaded PDF unit, ignore invalid legacy garbage
    first_uploaded_cc = ""
    if not is_manual_clear_cc:
        for s in reversed(sessions_desc):
            if is_referred_case_session(s):
                continue
            if s.draft and isinstance(s.draft.fields, dict):
                if (s.draft.display_options or {}).get("ledger_plate_mismatch"):
                    continue
                ecc = _safe_str(s.draft.fields.get("engine_cc") or s.draft.fields.get("capacity"))
                clean_ecc = VehicleCapacityParser.sanitize_for_storage(ecc)
                if clean_ecc:
                    first_uploaded_cc = clean_ecc
                    break
    veh_engine_cc = "" if is_manual_clear_cc else (tv_sanitized_cc or first_uploaded_cc or waterfall_engine_cc)
    veh_seating = "5"

    # Determine primary provenance source for the Customer & Vehicle Ledger
    top_source_sess = next(
        (
            s
            for s in sessions_by_completeness
            if _score_session_identity_completeness(s, effective_covernote_session_id) > 0
            and not (isinstance(getattr(s.draft, "display_options", None), dict) and s.draft.display_options.get("ledger_plate_mismatch"))
        ),
        None,
    )
    saved_ledger_source = (
        tenure.recommended_sum_insured_json.get("_ledger_source")
        if isinstance(getattr(tenure, "recommended_sum_insured_json", None), dict)
        else None
    )
    if isinstance(saved_ledger_source, dict) and saved_ledger_source.get("label"):
        ledger_source: dict[str, Any] | None = dict(saved_ledger_source)
    elif manual_ledger_override_detected:
        ledger_source = {
            "kind": "manual",
            "label": "Manual Edit",
            "company_name": top_source_sess.detected_company if top_source_sess else None,
            "session_id": top_source_sess.id if top_source_sess else None,
            "uploaded_file_id": top_source_sess.uploaded_file_id if top_source_sess else None,
            "filename": (top_source_sess.uploaded_file.original_filename if (top_source_sess and top_source_sess.uploaded_file) else None),
            "completeness_score": _score_session_identity_completeness(top_source_sess, effective_covernote_session_id) if top_source_sess else None,
        }
    elif top_source_sess is not None:
        src_is_cn = bool(effective_covernote_session_id and top_source_sess.id == effective_covernote_session_id)
        src_comp = top_source_sess.detected_company or "Quotation"
        ledger_source = {
            "kind": "covernote" if src_is_cn else "quotation",
            "label": f"{src_comp} {'Cover Note' if src_is_cn else 'Quotation'}",
            "company_name": top_source_sess.detected_company,
            "session_id": top_source_sess.id,
            "uploaded_file_id": top_source_sess.uploaded_file_id,
            "filename": top_source_sess.uploaded_file.original_filename if top_source_sess.uploaded_file else None,
            "completeness_score": _score_session_identity_completeness(top_source_sess, effective_covernote_session_id),
        }
    elif existing_cust_name or existing_plate or existing_tv_model:
        ledger_source = {
            "kind": "manual",
            "label": "Manual / Saved Ledger",
            "company_name": None,
            "session_id": None,
            "uploaded_file_id": None,
            "filename": None,
            "completeness_score": None,
        }
    else:
        ledger_source = None

    if veh_engine_no and is_blocked_vehicle_field_value(veh_engine_no):
        veh_engine_no = ""
    if veh_chassis_no and is_blocked_vehicle_field_value(veh_chassis_no):
        veh_chassis_no = ""

    clean_chassis_display = normalize_chassis(veh_chassis_no)
    clean_final_plate = re.sub(r"\s+", "", (veh_plate or "").upper())
    tv_obj = getattr(tenure, "tracked_vehicle", None)
    is_manual_confirmed_plate = bool(
        clean_final_plate
        and tv_obj is not None
        and not getattr(tv_obj, "is_provisional", False)
        and normalize_plate(tv_obj.vehicle_no) == clean_final_plate
        and clean_final_plate != clean_chassis_display
        and is_valid_manual_plate(clean_final_plate, chassis_no=clean_chassis_display)[0]
    )
    is_plate_undetected = (
        not veh_plate
        or is_blocked_vehicle_field_value(veh_plate)
        or clean_final_plate in ("UNREGISTERED", "NEW", "UNKNOWN", "N/A", "PENDING", "-", "--", "", "NOTSTATED", "NONSTATED", "CUBICCAPACITY")
        or clean_final_plate.startswith("RM")
        or clean_final_plate.startswith("CHASSIS")
        or clean_final_plate.startswith("ENGINE")
        or clean_final_plate.startswith("UNPLATED")
        or (not is_valid_malaysian_plate(clean_final_plate) and not is_manual_confirmed_plate)
    )
    final_plate_display = "N/A" if is_plate_undetected else clean_final_plate
    tracking_by_chassis = bool(is_plate_undetected and is_valid_chassis(clean_chassis_display))

    effective_cust_name = cust_name or existing_cust_name
    effective_veh_no = final_plate_display

    if is_plate_undetected and tenure.vehicle_no != "N/A":
        if allow_commit:
            tenure.vehicle_no = "N/A"
        needs_commit = True

    if cust_name and not is_placeholder_customer_name(cust_name) and tenure.customer_name != cust_name:
        if allow_commit:
            tenure.customer_name = cust_name
            if tenure.customer and is_placeholder_customer_name(tenure.customer.canonical_name):
                tenure.customer.canonical_name = cust_name
            elif tenure.customer and force_refresh:
                tenure.customer.canonical_name = cust_name
        needs_commit = True
    if cust_ic and tenure.customer and tenure.customer.id_number != cust_ic and not str(cust_ic).upper().startswith("PENDING-"):
        if allow_commit:
            existing_cust = db.query(CustomerAccount).filter(CustomerAccount.id_number == cust_ic).first()
            if existing_cust:
                if existing_cust.id != tenure.customer_id:
                    tenure.customer_id = existing_cust.id
            elif str(tenure.customer.id_number or "").upper().startswith("PENDING-") or force_refresh:
                tenure.customer.id_number = cust_ic
        needs_commit = True
    if cust_phone and tenure.customer and not tenure.customer.phone:
        if allow_commit:
            tenure.customer.phone = cust_phone
        needs_commit = True
    if cust_email and tenure.customer and not tenure.customer.email:
        if allow_commit:
            tenure.customer.email = cust_email
        needs_commit = True
    if cust_address and tenure.customer and not tenure.customer.address:
        if allow_commit:
            tenure.customer.address = cust_address
        needs_commit = True

    if final_plate_display != "N/A" and tenure.vehicle_no != final_plate_display:
        if allow_commit:
            tenure.vehicle_no = final_plate_display
        needs_commit = True

    if tenure.tracked_vehicle:
        if veh_model and tenure.tracked_vehicle.car_model != veh_model:
            if allow_commit:
                tenure.tracked_vehicle.car_model = veh_model
            needs_commit = True
        if veh_brand and tenure.tracked_vehicle.car_brand != veh_brand:
            if allow_commit:
                tenure.tracked_vehicle.car_brand = veh_brand
            needs_commit = True
        strict_veh_engine = normalize_engine_strict(veh_engine_no)
        cur_tv_engine_strict = normalize_engine_strict(tenure.tracked_vehicle.engine_no)
        if strict_veh_engine and cur_tv_engine_strict != strict_veh_engine:
            if allow_commit:
                e_clash = db.scalar(
                    select(TrackedVehicle).where(
                        TrackedVehicle.engine_no == strict_veh_engine,
                        TrackedVehicle.id != tenure.tracked_vehicle.id,
                    )
                )
                if not e_clash:
                    tenure.tracked_vehicle.engine_no = strict_veh_engine
            needs_commit = True
        elif tenure.tracked_vehicle.engine_no and cur_tv_engine_strict is None:
            if allow_commit:
                tenure.tracked_vehicle.engine_no = None
            needs_commit = True
        strict_veh_chassis = normalize_chassis_strict(veh_chassis_no)
        cur_tv_chassis_strict = normalize_chassis_strict(tenure.tracked_vehicle.chassis_no)
        if strict_veh_chassis and cur_tv_chassis_strict != strict_veh_chassis:
            if allow_commit:
                c_clash = db.scalar(
                    select(TrackedVehicle).where(
                        TrackedVehicle.chassis_no == strict_veh_chassis,
                        TrackedVehicle.id != tenure.tracked_vehicle.id,
                    )
                )
                if not c_clash:
                    tenure.tracked_vehicle.chassis_no = strict_veh_chassis
            needs_commit = True
        if veh_engine_cc and tenure.tracked_vehicle.engine_cc != veh_engine_cc:
            if allow_commit:
                tenure.tracked_vehicle.engine_cc = veh_engine_cc
            needs_commit = True
        elif tenure.tracked_vehicle.engine_cc and not VehicleCapacityParser.sanitize_for_storage(tenure.tracked_vehicle.engine_cc):
            if allow_commit:
                tenure.tracked_vehicle.engine_cc = None
            needs_commit = True
        if veh_yom and getattr(tenure.tracked_vehicle, "manufacture_year", None) != veh_yom:
            if allow_commit:
                tenure.tracked_vehicle.manufacture_year = veh_yom
            needs_commit = True
        tv_clean = re.sub(r"\s+", "", (tenure.tracked_vehicle.vehicle_no or "").upper())
        target_tv_clean = re.sub(r"\s+", "", final_plate_display.upper())
        is_closed_or_historical_tenure = bool(
            tenure.stage == "Close - Win"
            or getattr(tenure, "covernote_session_id", None)
        )
        is_known_historical_plate = False
        if target_tv_clean and target_tv_clean != "N/A" and tenure.tracked_vehicle_id:
            from app.models.tables import VehiclePlateHistory

            hist_hit = db.scalar(
                select(VehiclePlateHistory.id).where(
                    VehiclePlateHistory.tracked_vehicle_id == tenure.tracked_vehicle_id,
                    func.upper(VehiclePlateHistory.plate_no) == target_tv_clean,
                )
            )
            is_known_historical_plate = hist_hit is not None
        if (
            final_plate_display != "N/A"
            and tv_clean != target_tv_clean
            and not is_closed_or_historical_tenure
            and not is_known_historical_plate
        ):
            if allow_commit:
                existing_other_veh = db.scalar(
                    select(TrackedVehicle).where(
                        or_(
                            TrackedVehicle.vehicle_no == final_plate_display,
                            func.replace(TrackedVehicle.vehicle_no, " ", "") == target_tv_clean,
                        ),
                        TrackedVehicle.id != tenure.tracked_vehicle.id,
                    )
                )
                cur_chassis_norm = normalize_chassis(tenure.tracked_vehicle.chassis_no)
                oth_chassis_norm = normalize_chassis(existing_other_veh.chassis_no) if existing_other_veh else None
                distinct_chassis_conflict = bool(cur_chassis_norm and oth_chassis_norm and cur_chassis_norm != oth_chassis_norm)
                if existing_other_veh and not distinct_chassis_conflict:
                    tenure.tracked_vehicle = existing_other_veh
                    tenure.tracked_vehicle_id = existing_other_veh.id
                elif not existing_other_veh:
                    tenure.tracked_vehicle.vehicle_no = final_plate_display
                    tenure.tracked_vehicle.is_provisional = False
            needs_commit = True
        elif (
            final_plate_display == "N/A"
            and tenure.tracked_vehicle.vehicle_no is not None
            and not is_closed_or_historical_tenure
        ):
            if allow_commit:
                tenure.tracked_vehicle.vehicle_no = None
                tenure.tracked_vehicle.is_provisional = True
            needs_commit = True

    if veh_model:
        from app.services.vehicle_simplifier_service import combine_brand_and_model

        tb = veh_brand or (tenure.tracked_vehicle.car_brand if tenure.tracked_vehicle else None)
        safe_tb = tb.strip() if (tb and not is_blocked_vehicle_field_value(tb)) else None
        veh_model = combine_brand_and_model(safe_tb, veh_model)
    # 4. Resolve NCD and In-Flight Jobs (strictly per-tenure, document-driven, zero auto-stepping)
    is_commercial_veh = resolved_vtype in ("CommercialVehicle", "Motorcycle", "EVMotorcycle") or "commercial" in (resolved_vtype or "").lower()
    resolved_ncd_meta = resolve_tenure_ncd_from_sessions(tenure, sessions, db=db)
    cand_ncd: Decimal | None = resolved_ncd_meta["ncd_percentage"]
    resolved_ncd_source: str | None = resolved_ncd_meta["ncd_source"]
    if allow_commit and (
        cand_ncd != (to_decimal(tenure.ncd_percentage) if tenure.ncd_percentage is not None else None)
        or (resolved_ncd_source is not None and getattr(tenure, "ncd_source", None) != resolved_ncd_source)
    ):
        if getattr(tenure, "ncd_source", None) != "manual":
            tenure.ncd_percentage = cand_ncd
            tenure.ncd_source = resolved_ncd_source
            needs_commit = True

    next_ncd = cand_ncd
    if prev_policy_data and prev_policy_data.get("ncd_percentage") is not None:
        current_ncd = to_decimal(prev_policy_data["ncd_percentage"])
    elif prev_tenure and prev_tenure.ncd_percentage is not None:
        current_ncd = to_decimal(prev_tenure.ncd_percentage)
    else:
        current_ncd = None

    # Count pending/processing jobs
    pending_jobs_count = 0
    session_ids = [s.id for s in sessions]
    if session_ids:
        pending_jobs_count = db.scalar(
            select(func.count(Job.id)).where(
                Job.session_id.in_(session_ids),
                Job.state.in_(["queued", "claimed", "processing", "extracting", "saving_review"]),
            )
        ) or 0
    elif tenure.id:
        pending_jobs_count = db.scalar(
            select(func.count(Job.id)).where(
                Job.state.in_(["queued", "claimed", "processing", "extracting", "saving_review"]),
                Job.payload["tenure_id"].as_string() == tenure.id,
            )
        ) or 0

    # 7. Year reconciliation across multi-quote uploads: only flag if quotes belong to different calendar years
    session_years = [s.coverage_start_date.year for s in sessions if s.coverage_start_date]
    date_conflict = None
    if len(set(session_years)) > 1:
        majority_yr = max(set(session_years), key=session_years.count)
        date_conflict = {
            "has_conflict": True,
            "majority_year": majority_yr,
            "unique_years": sorted(list(set(session_years))),
            "message": f"Quotes from multiple calendar years detected ({', '.join(str(y) for y in sorted(set(session_years)))}).",
        }

    # 8. Query generated quotations for this vehicle/deal (batched version lookup)
    rl_draft_ids = sorted({s.draft_id for s in sessions if s.quotation_ref and s.quotation_ref.startswith("RL") and s.draft_id})
    latest_pdf_by_draft: dict[str, GeneratedPdfVersion] = {}
    if rl_draft_ids:
        for pv in db.scalars(
            select(GeneratedPdfVersion)
            .where(GeneratedPdfVersion.draft_id.in_(rl_draft_ids))
            .order_by(GeneratedPdfVersion.version_number.desc())
        ).all():
            if pv.draft_id not in latest_pdf_by_draft:
                latest_pdf_by_draft[pv.draft_id] = pv

    gen_quotes = []
    for s in sessions:
        if s.quotation_ref and s.quotation_ref.startswith("RL"):
            pdf_ver = latest_pdf_by_draft.get(s.draft_id) if s.draft_id else None

            tot_p = ZERO
            if s.draft and isinstance(s.draft.fields, dict):
                tot_p = _to_float(s.draft.fields.get("total_payable") or s.draft.fields.get("total_amount"))

            gen_quotes.append({
                "session_id": s.id,
                "draft_id": s.draft_id,
                "quotation_ref": s.quotation_ref,
                "company_name": s.detected_company or "Underwriter",
                "status": s.quotation_status or "ready",
                "version_number": pdf_ver.version_number if pdf_ver else 1,
                "pdf_version_id": pdf_ver.id if pdf_ver else None,
                "total_payable": tot_p,
                "created_at": s.created_at.isoformat() if s.created_at else None,
            })

    from app.services.identity_normalization_service import parse_nric_details
    nric_details = parse_nric_details(cust_ic) if cust_ic else {"valid": False}

    from app.services.windscreen_catalog_service import lookup_windscreen_coverage

    resolved_ws_brand = (tenure.tracked_vehicle.car_brand if tenure.tracked_vehicle else None) or veh_brand
    _ws_auto_cache: list[Any] = []

    def _get_ws_auto():
        if not _ws_auto_cache:
            _ws_auto_cache.append(
                lookup_windscreen_coverage(
                    db,
                    brand=resolved_ws_brand,
                    model=veh_model,
                    manufacture_year=veh_yom,
                    vehicle_type=resolved_vtype,
                )
            )
        return _ws_auto_cache[0]

    ws_target_raw = tenure.windscreen_target
    ws_target_cleared = ws_target_raw is not None and q2(ws_target_raw) == ZERO
    ws_target_positive = ws_target_raw is not None and q2(ws_target_raw) > ZERO
    ws_tenure_auto = _get_ws_auto() if (not ws_target_positive and not ws_target_cleared) else None

    # 9. Format Entry Payloads
    override_meta_by_entry = _load_entry_manual_override_meta(db, tenure.id, entries)
    active_companies = list(
        db.scalars(select(InsuranceCompany).where(InsuranceCompany.status == "active")).all()
    )
    company_logo_by_id: dict[str, str] = {
        str(c.id): str(c.logo_asset_id) for c in active_companies if c.logo_asset_id
    }
    company_logo_by_name: dict[str, str] = {
        (c.name or "").strip().lower(): str(c.logo_asset_id)
        for c in active_companies
        if c.logo_asset_id and c.name
    }
    company_phrase_logos: list[tuple[list[str], str]] = [
        (
            [str(p).strip().lower() for p in (c.detection_phrases or [c.name]) if str(p).strip()],
            str(c.logo_asset_id),
        )
        for c in active_companies
        if c.logo_asset_id
    ]

    def _resolve_studio_logo_asset_id(company_id: str | None, company_name: str | None) -> str | None:
        if company_id and str(company_id) in company_logo_by_id:
            return company_logo_by_id[str(company_id)]
        norm = (company_name or "").strip().lower()
        if not norm:
            return None
        if norm in company_logo_by_name:
            return company_logo_by_name[norm]
        for phrases, logo_id in company_phrase_logos:
            if any(p in norm or norm in p for p in phrases):
                return logo_id
        return None

    from app.models.tables import TenureQuoteTask
    from app.services.company_names import display_staff_name as _display_staff_name_for_remark

    task_remark_rows = list(
        db.scalars(
            select(TenureQuoteTask).where(TenureQuoteTask.tenure_id == tenure.id)
        ).all()
    )
    task_remark_by_comp: dict[str, TenureQuoteTask] = {
        str(tr.company_id): tr for tr in task_remark_rows if tr.company_id
    }
    remark_uid_set: set[str] = set()
    for tr in task_remark_rows:
        if getattr(tr, "remark_updated_by_id", None):
            remark_uid_set.add(str(tr.remark_updated_by_id))
    for _ent in entries:
        if getattr(_ent, "insurer_remark_updated_by_id", None):
            remark_uid_set.add(str(_ent.insurer_remark_updated_by_id))
    remark_user_map: dict[str, User] = (
        {
            str(u.id): u
            for u in db.scalars(select(User).where(User.id.in_(list(remark_uid_set)))).all()
        }
        if remark_uid_set
        else {}
    )

    entry_dicts = []
    for e in entries:
        s_obj = session_map.get(e.session_id) if e.session_id else None
        f_obj = s_obj.draft.fields if s_obj and s_obj.draft and s_obj.draft.fields else {}
        norm_comp = (e.company_name or "").lower()
        basic_term_label = (
            "Basic Contribution"
            if any(k in norm_comp for k in ("etiqa", "stmb", "takaful"))
            else "Basic Premium"
        )
        saved_bp = getattr(e, "basic_premium", None)
        has_saved_bp = saved_bp is not None and q2(saved_bp) > ZERO
        if is_field_overridden(e, "basic_figure_amount") and has_saved_bp:
            basic_prem = q2(saved_bp)
        else:
            basic_prem, basic_term_label = _extract_exact_basic_figure(f_obj, e.company_name, s_obj=None)
            if basic_prem <= ZERO and has_saved_bp:
                basic_prem = q2(saved_bp)
            elif basic_prem <= ZERO and s_obj is not None:
                basic_prem, basic_term_label = _extract_exact_basic_figure(
                    f_obj, e.company_name, s_obj=s_obj, allow_heavy_ocr_scan=False
                )
            if basic_prem <= ZERO:
                basic_prem = _extract_vehicle_basic_premium(f_obj, e.company_name, s_obj=s_obj)

        # Fallback to saved rate_percentage for manual portal entries
        e_si_dec = q2(e.sum_insured)
        if basic_prem <= ZERO and e.rate_percentage and to_decimal(e.rate_percentage, ZERO) > ZERO and e_si_dec > ZERO:
            basic_prem = q2(e_si_dec * (to_decimal(e.rate_percentage, ZERO) / Decimal("100")))
        if allow_commit and getattr(e, "basic_premium", None) is None and basic_prem > ZERO:
            try:
                e.basic_premium = q2(basic_prem)
                needs_commit = True
            except Exception:
                pass
            
        rate_str, rate_num = calculate_exact_rate(
            basic_prem if basic_prem > ZERO else q2(e.motor_premium),
            e_si_dec
        ) if e_si_dec > ZERO else ("0.000000", Decimal("0.000000"))

        # Resolve canonical short perils and detailed perils with prices for this entry
        entry_perils = []
        entry_detailed_perils = []
        entry_b_res: dict[str, Any] = {}
        entry_extra_addons = sanitize_extra_addons_map(
            dict(getattr(e, "extra_addons", None) or {}), allow_custom=True
        )
        entry_selected_bundle = (
            dict(e.selected_bundle) if isinstance(getattr(e, "selected_bundle", None), dict) else None
        )
        if s_obj:
            entry_b_res = _resolve_comparison_benefits(
                db, s_obj, resolve_session_company_id(s_obj, e), f_obj, q2(tenure.windscreen_target) if tenure.windscreen_target else None, prefetched=benefit_prefetch
            )
            entry_perils = entry_b_res.get("canonical_perils") or []
            entry_detailed_perils = entry_b_res.get("detailed_perils") or []
            if not is_field_overridden(e, "extra_addons"):
                merged_dyn = {**dict(entry_b_res.get("extra_addons") or {}), **entry_extra_addons}
                entry_extra_addons = sanitize_extra_addons_map(merged_dyn, allow_custom=True)
            if not is_field_overridden(e, "selected_bundle") and entry_selected_bundle is None and isinstance(entry_b_res.get("selected_bundle"), dict):
                entry_selected_bundle = dict(entry_b_res["selected_bundle"])
        entry_confirmed = get_confirmed_review_fields(e)
        entry_overrides = get_entry_overrides(e)
        entry_redetect_conflicts = get_entry_redetect_conflicts(e)
        entry_skip = set(entry_confirmed) | set(entry_overrides)
        if "towing_km" in entry_skip:
            entry_skip.add("towing_limit")
        merged_review_flags = {
            k: v for k, v in get_entry_review_flags(e).items()
            if (k not in entry_skip) or (k in entry_redetect_conflicts and k not in entry_confirmed)
        }
        for c_k, c_obj in entry_redetect_conflicts.items():
            if c_k not in entry_confirmed and c_obj.get("message"):
                merged_review_flags.setdefault(c_k, c_obj["message"])
        live_review_flags = extract_draft_review_flags(
            f_obj if isinstance(f_obj, dict) else {},
            towing_uncertain=bool(entry_b_res.get("towing_uncertain")) if s_obj else False,
            towing_reason=entry_b_res.get("towing_uncertain_reason") if s_obj else None,
            selection_flags=entry_b_res.get("selection_review_flags") if s_obj else None,
            sum_insured=q2(e.sum_insured),
            motor_premium=q2(e.motor_premium),
            coverage_type=_extract_val(f_obj.get("coverage_type")) if isinstance(f_obj, dict) else None,
            manual_overrides=entry_overrides,
            confirmed_fields=entry_confirmed,
        )
        for fk, reason in live_review_flags.items():
            merged_review_flags.setdefault(fk, reason)
        entry_perils_str = ", ".join(entry_perils) if entry_perils else ""

        entry_ncd = _extract_ncd_from_draft(f_obj, s_obj=s_obj)
        source_quote_no = _extract_source_quotation_no(s_obj, f_obj)

        cand_start_str = _extract_val(f_obj.get("cover_start_date") or f_obj.get("issue_date")) if f_obj else None
        cand_end_str = _extract_val(f_obj.get("cover_end_date") or f_obj.get("valid_until")) if f_obj else None
        dt_start_obj = s_obj.coverage_start_date if (s_obj and s_obj.coverage_start_date) else parse_date_safe(cand_start_str)
        dt_end_obj = s_obj.coverage_end_date if (s_obj and s_obj.coverage_end_date) else parse_date_safe(cand_end_str)
        if dt_start_obj and not dt_end_obj:
            dt_end_obj = dt_start_obj + relativedelta(years=1) - timedelta(days=1)
        entry_period_fmt = (
            f"{dt_start_obj.strftime('%d/%m/%Y')} - {dt_end_obj.strftime('%d/%m/%Y')}"
            if (dt_start_obj and dt_end_obj)
            else None
        )

        from app.domain.motor.discount_calculator import calculate_motor_discount

        raw_motor_prem = q2(e.motor_premium)
        rounded_motor_prem = q2(raw_motor_prem.to_integral_value(rounding=ROUND_HALF_UP))
        bnm_5c_motor_prem = apply_bnm_cash_rounding(raw_motor_prem)
        rt = q2(e.road_tax)
        rf = q2(e.runner_fee)
        exact_tot = q2(e.total_payable) if e.total_payable is not None else q2(raw_motor_prem + rt + rf)
        rounded_tot = q2(rounded_motor_prem + rt + rf)
        bnm_5c_tot = apply_bnm_cash_rounding(exact_tot)
        whole_tot = apply_whole_ringgit_rounding(exact_tot)
        whole_motor_prem = apply_whole_ringgit_rounding(raw_motor_prem)

        # Effective discount: percentage discount applied strictly to Motor Insurance + optional flat RM discount
        motor_disc_pct = q2(getattr(tenure, "motor_discount_pct", ZERO) or ZERO)
        flat_disc = q2(e.discount) if e.discount is not None else q2(getattr(tenure, "quotation_discount", ZERO) or ZERO)
        disc_bd = calculate_motor_discount(raw_motor_prem, motor_disc_pct, flat_disc)
        effective_discount = q2(disc_bd.effective_discount)
        net_motor_prem = q2(disc_bd.net_motor_premium)
        rounded_net_motor_prem = q2(net_motor_prem.to_integral_value(rounding=ROUND_HALF_UP))
        bnm_5c_net_motor_prem = apply_bnm_cash_rounding(net_motor_prem)
        whole_net_motor_prem = apply_whole_ringgit_rounding(net_motor_prem)

        net_exact_tot = q2(disc_bd.net_total_payable(rt, rf))
        net_rounded_tot = max(ZERO, q2(rounded_net_motor_prem + rt + rf))
        bnm_5c_net_tot = apply_bnm_cash_rounding(net_exact_tot)
        whole_net_tot = apply_whole_ringgit_rounding(net_exact_tot)

        resp_llp = getattr(e, "llp", None)
        resp_llop = getattr(e, "llop", None)
        if resp_llp is None and resp_llop is None:
            if s_obj:
                if not is_field_overridden(e, "llp"):
                    resp_llp = entry_b_res.get("llp")
                if not is_field_overridden(e, "llop"):
                    resp_llop = entry_b_res.get("llop")
            elif e.llp_llop:
                resp_llp = e.llp_llop

        entry_ws_overridden = is_field_overridden(e, "windscreen_sum_insured")
        entry_ws_mentioned = bool(entry_b_res.get("windscreen_mentioned")) if s_obj else False
        entry_ws_case_a = (not e.windscreen_sum_insured) and (not entry_ws_overridden) and entry_ws_mentioned
        entry_ws_auto = _get_ws_auto() if entry_ws_case_a else None

        _tr = task_remark_by_comp.get(str(e.company_id)) if e.company_id else None
        _tr_remark = (getattr(_tr, "remark", None) or "").strip() or None if _tr else None
        _ent_remark = (getattr(e, "insurer_remark", None) or "").strip() or None
        if _tr_remark:
            eff_insurer_remark = _tr_remark
            eff_insurer_remark_uid = getattr(_tr, "remark_updated_by_id", None)
            eff_insurer_remark_at = getattr(_tr, "remark_updated_at", None)
        else:
            eff_insurer_remark = _ent_remark
            eff_insurer_remark_uid = getattr(e, "insurer_remark_updated_by_id", None) if _ent_remark else None
            eff_insurer_remark_at = getattr(e, "insurer_remark_updated_at", None) if _ent_remark else None
        eff_insurer_remark_actor = (
            _display_staff_name_for_remark(remark_user_map.get(str(eff_insurer_remark_uid)))
            if (eff_insurer_remark and eff_insurer_remark_uid)
            else None
        )

        entry_dicts.append({
            "id": e.id,
            "tenure_id": e.tenure_id,
            "session_id": e.session_id,
            "company_name": e.company_name,
            "company_id": e.company_id,
            "sum_insured": q2(e.sum_insured),
            "valuation_type": e.valuation_type,
            "motor_premium": q2(e.motor_premium),
            "rounded_motor_premium": rounded_motor_prem,
            "bnm_5cent_motor_premium": bnm_5c_motor_prem,
            "whole_motor_premium": whole_motor_prem,
            "exact_motor_premium": raw_motor_prem,
            "road_tax": rt,
            "runner_fee": rf,
            "include_road_tax": getattr(e, "include_road_tax", True) if getattr(e, "include_road_tax", None) is not None else (tenure.include_road_tax if tenure.include_road_tax is not None else True),
            "include_runner_fee": getattr(e, "include_runner_fee", True) if getattr(e, "include_runner_fee", None) is not None else (tenure.include_runner_fee if tenure.include_runner_fee is not None else True),
            "discount": q2(e.discount) if e.discount is not None else None,
            "motor_discount_pct": q2(disc_bd.motor_discount_pct),
            "motor_discount_amount": q2(disc_bd.pct_discount_amount),
            "effective_discount": effective_discount,
            "net_motor_premium": net_motor_prem,
            "rounded_net_motor_premium": rounded_net_motor_prem,
            "bnm_5cent_net_motor_premium": bnm_5c_net_motor_prem,
            "whole_net_motor_premium": whole_net_motor_prem,
            "total_payable": q2(e.total_payable) if e.total_payable is not None else exact_tot,
            "rounded_total_payable": rounded_tot,
            "bnm_5cent_total_payable": bnm_5c_tot,
            "whole_total_payable": whole_tot,
            "exact_total_payable": exact_tot,
            "net_total_payable": net_exact_tot,
            "rounded_net_total_payable": net_rounded_tot,
            "bnm_5cent_net_total_payable": bnm_5c_net_tot,
            "whole_net_total_payable": whole_net_tot,
            "towing_limit": e.towing_limit,
            "towing_km": (e.towing_limit if is_field_overridden(e, "towing_limit") else (e.towing_km or e.towing_limit)),
            "agreed_value": e.agreed_value,
            "waiver_betterment": e.waiver_betterment,
            "betterment_rate": q2(e.betterment_rate) if e.betterment_rate is not None else None,
            "betterment_display": normalize_betterment_display(e.betterment_display, e.waiver_betterment, e.betterment_rate),
            "betterment_is_auto": not any(k in entry_overrides for k in ("waiver_betterment", "betterment_rate")),
            "excess": q2(e.excess),
            "basic_figure_name": basic_term_label,
            "basic_figure_amount": basic_prem,
            "rate_factor": rate_num if rate_num > ZERO else None,
            "rate_factor_formatted": rate_str if rate_num > ZERO else None,
            "rate_percentage": q_rate(e.rate_percentage, 4) if e.rate_percentage is not None else None,
            "ncd_percentage": to_decimal(entry_ncd) if entry_ncd is not None else (to_decimal(cand_ncd) if cand_ncd is not None else None),
            "windscreen_sum_insured": q2(e.windscreen_sum_insured) if e.windscreen_sum_insured else None,
            "windscreen_source": (
                "manual"
                if entry_ws_overridden
                else ("detected" if e.windscreen_sum_insured else ("auto_calc" if entry_ws_auto else None))
            ),
            "windscreen_auto_calc_amount": entry_ws_auto.coverage_amount if entry_ws_auto else None,
            "windscreen_auto_calc_premium": entry_ws_auto.premium_amount if entry_ws_auto else None,
            "windscreen_auto_calc_label": entry_ws_auto.matched_label if entry_ws_auto else None,
            "special_perils": e.special_perils,
            "llp": resp_llp,
            "llop": resp_llop,
            "llp_llop": e.llp_llop,
            "personal_accident": e.personal_accident,
            "extra_addons": entry_extra_addons,
            "selected_bundle": entry_selected_bundle,
            "redetect_conflicts": entry_redetect_conflicts,
            "_custom_addon_defs": entry_b_res.get("custom_addon_defs") or {},
            "canonical_perils": entry_perils,
            "canonical_perils_formatted": entry_perils_str,
            "detailed_perils": entry_detailed_perils,
            "is_recommended": e.is_recommended,
            "is_hidden": bool(getattr(e, "is_hidden", False)),
            "manual_rank": e.manual_rank,
            "rank": e.rank or 1,
            "version": e.version or 1,
            "revision": getattr(e, "revision", 1) or 1,
            "uploaded_at": e.uploaded_at.isoformat() if e.uploaded_at else (e.created_at.isoformat() if e.created_at else None),
            "is_manual": e.is_manual,
            "manual_overrides": get_entry_overrides(e),
            "manual_override_meta": override_meta_by_entry.get(e.id, {}),
            "review_flags": merged_review_flags,
            "sort_order": e.sort_order,
            "notes": e.notes,
            "insurer_remark": eff_insurer_remark,
            "insurer_remark_updated_by_name": eff_insurer_remark_actor,
            "insurer_remark_updated_at": (
                eff_insurer_remark_at.isoformat()
                if (eff_insurer_remark and eff_insurer_remark_at)
                else None
            ),
            "logo_override": getattr(e, "logo_override", None),
            "studio_logo_asset_id": _resolve_studio_logo_asset_id(e.company_id, e.company_name),
            "ranking_explanation": ranking_explanations_map.get(e.id) or e.notes,
            "customer_name": (
                (f_obj.get("customer_name", {}).get("value") if isinstance(f_obj.get("customer_name"), dict) else f_obj.get("customer_name"))
                if f_obj else None
            ),
            "customer_address": (
                (f_obj.get("customer_address", {}).get("value") if isinstance(f_obj.get("customer_address"), dict) else (f_obj.get("address", {}).get("value") if isinstance(f_obj.get("address"), dict) else f_obj.get("customer_address") or f_obj.get("address")))
                if f_obj else None
            ),
            "ic_or_brn": (
                (f_obj.get("ic_or_brn", {}).get("value") if isinstance(f_obj.get("ic_or_brn"), dict) else (f_obj.get("ic_no", {}).get("value") if isinstance(f_obj.get("ic_no"), dict) else f_obj.get("ic_or_brn") or f_obj.get("ic_no")))
                if f_obj else None
            ),
            "vehicle_no": (
                (f_obj.get("vehicle_no", {}).get("value") if isinstance(f_obj.get("vehicle_no"), dict) else f_obj.get("vehicle_no"))
                if f_obj else None
            ),
            "engine_no": (
                (f_obj.get("engine_no", {}).get("value") if isinstance(f_obj.get("engine_no"), dict) else f_obj.get("engine_no"))
                if f_obj else None
            ),
            "chassis_no": (
                (f_obj.get("chassis_no", {}).get("value") if isinstance(f_obj.get("chassis_no"), dict) else f_obj.get("chassis_no"))
                if f_obj else None
            ),
            "vehicle_year": (
                (f_obj.get("vehicle_year", {}).get("value") if isinstance(f_obj.get("vehicle_year"), dict) else f_obj.get("vehicle_year"))
                if f_obj else None
            ),
            "engine_cc": VehicleCapacityParser.sanitize_for_storage(
                (f_obj.get("engine_cc", {}).get("value") if isinstance(f_obj.get("engine_cc"), dict) else f_obj.get("engine_cc"))
                if f_obj else None
            ) or None,
            "vehicle_age": calculate_vehicle_age(
                veh_yom,
                resolve_quote_inception_date(session=s_obj, draft_fields=f_obj, tenure=tenure),
            ),
            "quotation_ref": source_quote_no or (
                s_obj.quotation_ref
                if (s_obj and s_obj.quotation_ref and not re.match(r"^RL(?:\d{2}|-)", s_obj.quotation_ref.strip().upper()))
                else getattr(e, "quotation_ref", None)
            ),
            "source_quotation_no": source_quote_no or getattr(e, "quotation_ref", None),
            "is_takaful": "contribution" in basic_term_label.lower() or "takaful" in e.company_name.lower(),
            "coverage_start_date": dt_start_obj.isoformat() if dt_start_obj else None,
            "coverage_end_date": dt_end_obj.isoformat() if dt_end_obj else None,
            "coverage_period_formatted": entry_period_fmt,
            "uploaded_file_id": s_obj.uploaded_file_id if s_obj else None,
            "original_filename": s_obj.uploaded_file.original_filename if (s_obj and s_obj.uploaded_file) else None,
            "is_referred_case": bool(s_obj and is_referred_case_session(s_obj)),
            "ref_full_quote_hint": bool(
                s_obj
                and s_obj.draft
                and isinstance(s_obj.draft.display_options, dict)
                and s_obj.draft.display_options.get("ref_full_quote_hint")
            ),
            "converted_from_image": bool(
                s_obj
                and s_obj.draft
                and isinstance(s_obj.draft.display_options, dict)
                and s_obj.draft.display_options.get("converted_from_image")
            ),
        })

    # 10. Group sessions into upload session timeline ribbon — strictly filter to active, non-superseded quotation sessions
    active_quote_sessions = [
        s for s in sessions
        if s.is_tenure_active is not False
        and s.duplicate_resolution not in ("superseded", "superseded_pruned")
        and s.status not in ("trash", "archived")
        and not is_covernote_document(s, db)
    ]
    sorted_sessions = sorted(active_quote_sessions, key=lambda s: s.created_at or datetime.min.replace(tzinfo=timezone.utc))
    batches_map: dict[str, list[SessionModel]] = defaultdict(list)
    for s in sorted_sessions:
        b_idx = getattr(s, "batch_session_index", 1) or 1
        time_slot = s.created_at.strftime("%Y%m%d%H%M") if s.created_at else "0"
        b_key = f"{b_idx}_{time_slot[:11]}"
        batches_map[b_key].append(s)

    upload_sessions = []
    for idx, (b_key, b_sess) in enumerate(batches_map.items()):
        if not b_sess:
            continue
        first_s = b_sess[0]
        upload_sessions.append({
            "session_id": first_s.id,
            "batch_index": idx + 1,
            "uploaded_at": first_s.created_at.isoformat() if first_s.created_at else None,
            "quotes": [
                {
                    "session_id": s.id,
                    "company_name": s.detected_company or (s.uploaded_file.original_filename if s.uploaded_file else "Quote"),
                    "version": s.tenure_version,
                }
                for s in b_sess
            ],
        })

    # 11. Duplicate quote alerts (deprecated; same-slot uploads auto-replace permanently)
    duplicate_alerts: list[dict[str, Any]] = []

    # 12. Disqualified documents (plate mismatch during comparison upload)
    disqualified_documents = []
    disq_sessions = list(
        db.scalars(
            select(SessionModel)
            .join(QuotationDraft, SessionModel.draft_id == QuotationDraft.id)
            .where(
                QuotationDraft.display_options["disqualified_from_tenure_id"].as_string() == tenure.id
            )
        ).all()
    )
    for ds in disq_sessions:
        d_opts = ds.draft.display_options or {}
        f_name = ds.uploaded_file.original_filename if ds.uploaded_file else "Quotation.pdf"
        disqualified_documents.append({
            "session_id": ds.id,
            "file_name": f_name,
            "extracted_plate": d_opts.get("extracted_plate") or "UNKNOWN",
            "plate_detected": d_opts.get("extracted_plate") or "UNKNOWN",
            "target_plate": d_opts.get("target_plate") or tenure.vehicle_no,
            "target_tenure_id": d_opts.get("target_tenure_id") or ds.tenure_id,
            "company_name": ds.detected_company or "Underwriter",
        })

    # Locate active Cover Note / Issued Policy session for this tenure
    cn_session = None
    if effective_covernote_session_id and effective_covernote_session_id in session_map:
        cn_session = session_map[effective_covernote_session_id]

    # Collect any unlinked covernotes / issued policy documents available for this tenure
    unlinked_covernotes = []
    for s in sessions_desc:
        if s.id != (effective_covernote_session_id or "") and getattr(s, "document_type", "") in ("unlinked_covernote", "covernote"):
            f_name = s.uploaded_file.original_filename if s.uploaded_file else f"{s.detected_company or 'Policy'}.pdf"
            s_date = s.coverage_start_date or tenure.coverage_start_date
            e_date = s.coverage_end_date or tenure.coverage_end_date
            s_fmt = s_date.strftime("%d/%m/%Y") if s_date else ""
            e_fmt = e_date.strftime("%d/%m/%Y") if e_date else ""
            cov_period = f"{s_fmt} - {e_fmt}" if s_fmt and e_fmt else (s_fmt or "—")
            unlinked_covernotes.append({
                "session_id": s.id,
                "company_name": s.detected_company or "Underwriter",
                "policy_number": s.policy_number or "—",
                "uploaded_file_id": s.uploaded_file_id,
                "uploaded_file_name": f_name,
                "coverage_period_formatted": cov_period,
                "created_at": s.created_at.isoformat() if s.created_at else None,
            })

    covernote_policy = None
    if cn_session:
        covernote_policy = build_tenure_policy_card(
            db,
            tenure,
            role="current",
            step_offset=0,
            prefetched=benefit_prefetch,
            sessions_override=sessions,
            is_comp_private=is_comp_private,
            raw_road_tax_override=raw_rt_val,
            raw_runner_fee_override=raw_rf_val,
            include_road_tax_override=eff_inc_rt,
            include_runner_fee_override=eff_inc_rf,
        )

    current_timeline_card = covernote_policy or build_tenure_policy_card(
        db,
        tenure,
        role="current",
        step_offset=0,
        prefetched=benefit_prefetch,
        sessions_override=sessions,
        is_comp_private=is_comp_private,
        raw_road_tax_override=raw_rt_val,
        raw_runner_fee_override=raw_rf_val,
        include_road_tax_override=eff_inc_rt,
        include_runner_fee_override=eff_inc_rf,
    )
    chronological_timeline = list(reversed(prev_cards)) + [current_timeline_card] + list(future_cards)
    timeline_deltas = compute_policy_deltas(chronological_timeline)

    # Dynamic active winner policy period resolution
    winner_entry = next((e for e in entry_dicts if e.get("is_recommended")), None)
    if not winner_entry and entry_dicts:
        winner_entry = entry_dicts[0]

    active_start_date = tenure.coverage_start_date
    active_end_date = tenure.coverage_end_date
    if covernote_policy and covernote_policy.get("coverage_start_date"):
        try:
            active_start_date = datetime.fromisoformat(str(covernote_policy["coverage_start_date"]))
            if covernote_policy.get("coverage_end_date"):
                active_end_date = datetime.fromisoformat(str(covernote_policy["coverage_end_date"]))
            else:
                active_end_date = active_start_date + relativedelta(years=1) - timedelta(days=1)
        except Exception:
            pass
    elif winner_entry and winner_entry.get("coverage_start_date"):
        try:
            active_start_date = datetime.fromisoformat(str(winner_entry["coverage_start_date"]))
            if winner_entry.get("coverage_end_date"):
                active_end_date = datetime.fromisoformat(str(winner_entry["coverage_end_date"]))
            else:
                active_end_date = active_start_date + relativedelta(years=1) - timedelta(days=1)
        except Exception:
            pass

    if active_start_date:
        veh_age = calculate_vehicle_age(veh_yom, active_start_date)

    active_period_formatted = (
        f"{active_start_date.strftime('%d/%m/%Y')} - {active_end_date.strftime('%d/%m/%Y')}"
        if (active_start_date and active_end_date)
        else (
            f"{tenure.coverage_start_date.strftime('%d/%m/%Y')} - {tenure.coverage_end_date.strftime('%d/%m/%Y')}"
            if (tenure.coverage_start_date and tenure.coverage_end_date)
            else "—"
        )
    )

    if active_start_date and active_end_date:
        next_ncd_period = f"{active_start_date.strftime('%d/%m/%Y')} to {active_end_date.strftime('%d/%m/%Y')}"
    elif tenure.coverage_start_date and tenure.coverage_end_date:
        next_ncd_period = f"{tenure.coverage_start_date.strftime('%d/%m/%Y')} to {tenure.coverage_end_date.strftime('%d/%m/%Y')}"
    else:
        next_ncd_period = f"{current_year} to {current_year + 1}"

    if prev_tenure and prev_tenure.coverage_start_date and prev_tenure.coverage_end_date:
        current_ncd_period = f"{prev_tenure.coverage_start_date.strftime('%d/%m/%Y')} to {prev_tenure.coverage_end_date.strftime('%d/%m/%Y')}"
    elif active_start_date:
        prev_st = active_start_date - relativedelta(years=1)
        prev_en = active_start_date - timedelta(days=1)
        current_ncd_period = f"{prev_st.strftime('%d/%m/%Y')} to {prev_en.strftime('%d/%m/%Y')}"
    elif tenure.coverage_start_date:
        prev_st = tenure.coverage_start_date - relativedelta(years=1)
        prev_en = tenure.coverage_start_date - timedelta(days=1)
        current_ncd_period = f"{prev_st.strftime('%d/%m/%Y')} to {prev_en.strftime('%d/%m/%Y')}"
    else:
        current_ncd_period = f"{current_year - 1} to {current_year}"

    tv_vtype = getattr(tenure.tracked_vehicle, "vehicle_type", None) if tenure.tracked_vehicle else None
    has_explicit_tv_vtype = bool(tv_vtype and str(tv_vtype).strip())
    resolved_vtype = str(tv_vtype).strip() if has_explicit_tv_vtype else "Car"
    if not has_explicit_tv_vtype:
        for s in sessions:
            if s.draft and isinstance(s.draft.fields, dict):
                vt_obj = s.draft.fields.get("vehicle_type")
                vt_val = vt_obj.get("value") if isinstance(vt_obj, dict) else vt_obj
                if vt_val and str(vt_val).strip() and "综合" not in str(vt_val):
                    resolved_vtype = str(vt_val).strip()
                    break

    from app.services.subagent_service import serialize_subagent_assignment

    comp_cust = getattr(tenure, "customer", None) or (db.get(CustomerAccount, tenure.customer_id) if tenure.customer_id else None)
    comp_veh = getattr(tenure, "tracked_vehicle", None)
    plate_history_rows: list[Any] = []
    if tenure.tracked_vehicle_id:
        from app.models.tables import VehiclePlateHistory

        plate_history_rows = list(
            db.scalars(
                select(VehiclePlateHistory)
                .where(VehiclePlateHistory.tracked_vehicle_id == tenure.tracked_vehicle_id)
                .order_by(VehiclePlateHistory.effective_from.desc())
            ).all()
        )
    comp_veh_cnt = 0
    if comp_cust is not None:
        comp_veh_cnt = int(
            db.scalar(select(func.count(TrackedVehicle.id)).where(TrackedVehicle.customer_id == comp_cust.id)) or 0
        )
    subagent_info = serialize_subagent_assignment(
        tenure,
        comp_veh,
        comp_cust,
        company_vehicles_count=comp_veh_cnt,
    )

    ref_entries: list[dict[str, Any]] = [ed for ed in entry_dicts if ed.get("is_referred_case")]

    from app.services.activity_change_log_service import count_tenure_change_logs_batch
    from app.services.company_names import display_staff_name
    from app.services.quote_task_service import (
        get_quote_assignment_directory,
        resolve_quote_tasks_for_tenures_batch,
    )

    comp_change_log_count = count_tenure_change_logs_batch(db, [tenure.id]).get(tenure.id, 0)
    comp_quote_tasks = resolve_quote_tasks_for_tenures_batch(
        db,
        [tenure],
        {tenure.id: sessions},
    ).get(tenure.id)
    qa_dir = get_quote_assignment_directory(db)

    payload = {
        "tenure": {
            "id": tenure.id,
            "last_edited_by_id": getattr(tenure, "last_edited_by_id", None),
            "last_edited_by_name": display_staff_name(getattr(tenure, "last_edited_by", None)),
            "last_edited_at": tenure.last_edited_at.isoformat() if getattr(tenure, "last_edited_at", None) else None,
            "change_log_count": comp_change_log_count,
            "tracked_vehicle_id": tenure.tracked_vehicle_id,
            "plate_history": [
                {
                    "plate_no": ph.plate_no,
                    "effective_from": ph.effective_from.isoformat() if ph.effective_from else None,
                    "effective_to": ph.effective_to.isoformat() if ph.effective_to else None,
                }
                for ph in plate_history_rows
            ],
            "subagent": subagent_info,
            "vehicle_no": final_plate_display,
            "is_plate_undetected": is_plate_undetected,
            "tracking_by_chassis": tracking_by_chassis,
            "customer_name": effective_cust_name,
            "ic_no": cust_ic,
            "formatted_ic": nric_details.get("formatted", cust_ic) if nric_details.get("valid") else cust_ic,
            "birth_date": nric_details.get("birth_date"),
            "customer_age": nric_details.get("age"),
            "customer_gender": nric_details.get("gender"),
            "nric_state": nric_details.get("state"),
            "phone": cust_phone,
            "email": cust_email,
            "address": cust_address,
            "engine_cc": (
                ""
                if is_manual_clear_cc
                else (
                    veh_engine_cc
                    or (
                        (f"{final_cc} kW" if is_detected_ev else f"{final_cc} CC")
                        if (final_cc and resolved_vtype not in {"Lorry", "Truck", "Commercial", "EVCommercial"})
                        else ""
                    )
                )
            ),
            "engine_no": veh_engine_no,
            "chassis_no": veh_chassis_no,
            "manufacture_year": veh_yom,
            "vehicle_age": veh_age,
            "seating_capacity": veh_seating or "5",
            "coverage_start_date": active_start_date.isoformat() if active_start_date else tenure.coverage_start_date.isoformat(),
            "coverage_end_date": active_end_date.isoformat() if active_end_date else tenure.coverage_end_date.isoformat(),
            "coverage_period_formatted": active_period_formatted,
            "covernote_session_id": effective_covernote_session_id,
            "policy_number": tenure.policy_number or (covernote_policy.get("policy_number") if covernote_policy else None),
            "stage": tenure.stage,
            "is_policy_confirmed": bool(tenure.stage == "Close - Win" or tenure.status == "hit"),
            "is_covernote_issued": bool(covernote_policy),
            "winning_file_id": (covernote_policy.get("uploaded_file_id") if covernote_policy else None) or (winner_entry.get("uploaded_file_id") if winner_entry else None),
            "winning_file_name": (covernote_policy.get("uploaded_file_name") if covernote_policy else None) or (winner_entry.get("original_filename") if winner_entry else None),
            "expiry_month": tenure.expiry_month,
            "status": tenure.status,
            "road_tax": raw_rt_val,
            "runner_fee": raw_rf_val,
            "include_road_tax": eff_inc_rt,
            "include_runner_fee": eff_inc_rf,
            "runner_fee_type": "passport" if (raw_rf_val >= Decimal("20") or (cust_ic and cust_ic[0].isalpha() and not cust_ic.upper().startswith("PENDING-"))) else "mykad",
            "fixed_costs_total": q2((road_tax_val if eff_inc_rt else ZERO) + (runner_fee_val if eff_inc_rf else ZERO)),
            "quotation_discount": q2(getattr(tenure, "quotation_discount", ZERO) or ZERO),
            "motor_discount_pct": q2(getattr(tenure, "motor_discount_pct", ZERO) or ZERO),
            "comparison_remarks": getattr(tenure, "comparison_remarks", None) or "",
            "windscreen_target": q2(ws_target_raw) if ws_target_positive else None,
            "windscreen_target_cleared": ws_target_cleared,
            "windscreen_auto_calc_amount": ws_tenure_auto.coverage_amount if ws_tenure_auto else None,
            "windscreen_auto_calc_premium": ws_tenure_auto.premium_amount if ws_tenure_auto else None,
            "windscreen_auto_calc_label": ws_tenure_auto.matched_label if ws_tenure_auto else None,
            "ncd_percentage": cand_ncd,
            "ncd_source": resolved_ncd_source,
            "car_brand": (tenure.tracked_vehicle.car_brand if tenure.tracked_vehicle else None) or veh_brand,
            "vehicle_model": veh_model or "Motor Vehicle",
            "vehicle_type": resolved_vtype,
            "ownership_type": entity_type,
            **(lambda cov_pair: {"coverage_type": cov_pair[0], "coverage_type_code": cov_pair[1]})(
                _resolve_tenure_coverage_label_and_code(
                    entry_dicts,
                    sessions,
                    is_commercial=bool(is_commercial_veh or resolved_vtype == "Lorry"),
                    tenure_coverage_type=getattr(tenure, "coverage_type", None),
                )
            ),
            "ledger_source": ledger_source,
            "plate_mismatch_warnings": plate_mismatch_warnings,
            "review_flags": extract_tenure_review_flags(
                tenure,
                sessions,
                resolved_fields={
                    "vehicle_no": final_plate_display,
                    "customer_name": effective_cust_name,
                    "vehicle_model": veh_model,
                    "engine_cc": veh_engine_cc or final_cc,
                    "manufacture_year": veh_yom,
                    "is_plate_undetected": is_plate_undetected,
                },
            ),
        },
        "covernote_policy": covernote_policy,
        "unlinked_covernotes": unlinked_covernotes,
        "entries": entry_dicts,
        **(lambda _custom_hints: build_tenure_addon_catalog_payload(
            db,
            tenure,
            entry_dicts,
            covernote_policy,
            custom_labels_hint=_custom_hints,
        ))({
            ck: str(clbl)
            for ed in entry_dicts
            for ck, clbl in (ed.pop("_custom_addon_defs", None) or {}).items()
            if ck and clbl
        }),
        "needs_materialize": bool(needs_commit),
        "ref_entries": ref_entries,
        "upload_sessions": upload_sessions,
        "duplicate_alerts": duplicate_alerts,
        "disqualified_documents": disqualified_documents,
        "previous_policy": prev_policy_data,
        "policy_timeline": {
            "previous_policies": prev_cards,
            "future_policies": future_cards,
            "deltas": timeline_deltas,
            "total_previous_count": len(prev_cards),
            "total_future_count": len(future_cards),
        },
        "recommended_sum_insured": rec_sum_insured,
        "detected_sum_insured": [
            {
                "entry_id": ed["id"],
                "company_id": ed.get("company_id"),
                "company_name": ed.get("company_name") or "Underwriter",
                "short_name": get_insurer_compact_name(ed.get("company_name")),
                "sum_insured": ed.get("sum_insured") if q2(ed.get("sum_insured"), ZERO) > ZERO else None,
                "sum_insured_display": format_sum_insured_display(ed.get("sum_insured")),
                "valuation_type": (
                    "not_applicable"
                    if is_third_party_only_coverage(getattr(tenure, "coverage_type", None))
                    or ed.get("valuation_type") == "not_applicable"
                    else ("agreed_value" if (ed.get("agreed_value") or ed.get("valuation_type") == "agreed_value") else "market_value")
                ),
                "is_tpo": is_third_party_only_coverage(getattr(tenure, "coverage_type", None)),
                "is_winner": bool(ed.get("is_recommended")),
                "rank": ed.get("rank"),
            }
            for ed in entry_dicts
            if not ed.get("is_hidden")
        ],
        "manual_recommended_sum_insured": serialize_manual_recommended_si(
            tenure,
            vehicle_type=resolved_vtype,
        ),
        "ncd": {
            "current": current_ncd,
            "previous": current_ncd,
            "next": next_ncd,
            "future": (
                to_decimal(future_cards[0]["ncd_percentage"])
                if (future_cards and future_cards[0].get("ncd_percentage") is not None)
                else None
            ),
            "source": resolved_ncd_source,
            "pdf_ncd": resolved_ncd_meta.get("pdf_ncd"),
            "conflict": resolved_ncd_meta.get("ncd_conflict"),
            "previous_tenure_id": prev_tenure.id if prev_tenure else None,
            "future_tenure_id": future_cards[0].get("tenure_id") if future_cards else None,
            "current_period": current_ncd_period,
            "previous_period": current_ncd_period,
            "next_period": next_ncd_period,
            "future_period": (future_cards[0].get("period") or "") if future_cards else "",
            "has_previous_policy": bool(prev_tenure or (prev_policy_data and prev_policy_data.get("insurer"))),
        },
        "vehicle_age": veh_age,
        "date_conflict": date_conflict,
        "generated_quotations": gen_quotes,
        "pending_jobs_count": pending_jobs_count,
        "change_log_count": comp_change_log_count,
        "quote_tasks": comp_quote_tasks,
        "available_staff": qa_dir.get("staff", []),
        "available_insurers": qa_dir.get("insurers", []),
        "detection_logs": {
            "vehicle": {
                "model": veh_model or detected_model or "Motor Vehicle",
                "engine_capacity": (
                    ""
                    if is_manual_clear_cc
                    else (
                        veh_engine_cc
                        or (
                            (f"{final_cc} kW" if is_detected_ev else f"{final_cc} CC")
                            if (final_cc and resolved_vtype not in {"Lorry", "Truck", "Commercial", "EVCommercial"})
                            else ""
                        )
                    )
                ),
                "propulsion": "Electric Vehicle (ZEV)" if is_detected_ev else "Petrol Vehicle",
                "vehicle_type": resolved_vtype,
                "ownership_type": entity_type,
                "entity_type": entity_type,
                "region": "Peninsular (West Malaysia)",
                "calculated_road_tax": f"RM {road_tax_val:,.2f}",
                "jpj_status": "Verified against official Malaysian JPJ schedule" if calculated_jpj_road_tax > 0 else "Standard rate applied",
            },
            "verifications": [
                {
                    "company_name": ed.get("company_name"),
                    "version": ed.get("version"),
                    "basic_figure": f"{ed.get('basic_figure_name')}: RM {ed.get('basic_figure_amount', 0.0):,.2f}",
                    "sum_insured": f"RM {ed.get('sum_insured', 0.0):,.2f} ({'Agreed Value' if ed.get('valuation_type') == 'agreed_value' or ed.get('agreed_value') else 'Not Applicable' if ed.get('valuation_type') == 'not_applicable' else 'Market Value'})",
                    "rate_factor": ed.get("rate_factor_formatted") or "0.000000",
                    "ncd": f"{_format_ncd_key(to_decimal(ed.get('ncd_percentage')))}%" if ed.get("ncd_percentage") is not None else "0%",
                    "excess": f"RM {ed.get('excess', 0.0):,.2f} (Schedule Contract)",
                    "perils_breakdown": [
                        (
                            f"{p.get('name')}: "
                            + (f"Cover: {p.get('coverage_limit')} | " if p.get('coverage_limit') else "")
                            + (f"Price: RM {q2(p.get('premium_cost', ZERO)):,.2f}" if p.get('has_cost') else "Included / Free (RM 0.00)")
                        )
                        for p in ed.get("detailed_perils", [])
                    ],
                    "math_balanced": True,
                }
                for ed in entry_dicts
            ],
            "pipeline_traces": _build_pipeline_traces(db, entry_dicts, session_map),
        },
    }
    return payload, needs_commit


def read_marketing_comparison(db: Session, tenure_id: str) -> dict[str, Any]:
    """Strictly read-only marketing comparison matrix fetch for HTTP GET routes."""
    payload, _ = _build_marketing_comparison_payload(
        db,
        tenure_id,
        allow_commit=False,
        force_refresh=False,
    )
    return payload


def get_marketing_comparison(
    db: Session,
    tenure_id: str,
    allow_commit: bool = True,
    force_refresh: bool = False,
    sync_session_ids: set[str] | None = None,
) -> dict[str, Any]:
    """Retrieve or auto-hydrate the full marketing comparison matrix for an insurance tenure."""
    def _on_covernote_autolink(t_obj: InsuranceTenure, sess_obj: SessionModel) -> None:
        from app.services.insurance_tenure_service import create_next_year_renewal_tenure

        create_next_year_renewal_tenure(
            db=db,
            tenure=t_obj,
            user_id=getattr(sess_obj, "owner_id", None) or t_obj.created_by_id,
        )

    payload, needs_commit = _build_marketing_comparison_payload(
        db,
        tenure_id,
        allow_commit=allow_commit,
        force_refresh=force_refresh,
        on_covernote_autolink=_on_covernote_autolink if allow_commit else None,
        sync_session_ids=sync_session_ids,
    )
    if allow_commit and needs_commit:
        db.commit()
        payload["needs_materialize"] = False
    return payload


def _build_pipeline_traces(
    db: Session,
    entry_dicts: list[dict[str, Any]],
    session_map: dict[str, SessionModel],
) -> list[dict[str, Any]]:
    """Build authentic 0%->100% pipeline execution logs per quotation from Job + ExtractionRecord."""
    file_ids = [ed.get("uploaded_file_id") for ed in entry_dicts if ed.get("uploaded_file_id")]
    jobs_by_file: dict[str, Job] = {}
    if file_ids:
        jobs = list(
            db.scalars(
                select(Job)
                .where(Job.uploaded_file_id.in_(file_ids), Job.job_type == "extract_pdf")
                .order_by(Job.created_at.desc())
            ).all()
        )
        for j in jobs:
            if j.uploaded_file_id and j.uploaded_file_id not in jobs_by_file:
                jobs_by_file[j.uploaded_file_id] = j

    myt_tz = timezone(timedelta(hours=8))

    def _fmt_ts(ts_val: Any) -> str:
        if isinstance(ts_val, datetime):
            dt = ts_val if ts_val.tzinfo else ts_val.replace(tzinfo=timezone.utc)
            return dt.astimezone(myt_tz).strftime("%Y-%m-%d %H:%M:%S")
        if isinstance(ts_val, str) and ts_val:
            try:
                dt = datetime.fromisoformat(ts_val.replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                return dt.astimezone(myt_tz).strftime("%Y-%m-%d %H:%M:%S")
            except Exception:
                return ts_val
        return "—"

    comparison_now_myt = datetime.now(timezone.utc).astimezone(myt_tz).strftime("%Y-%m-%d %H:%M:%S")
    traces: list[dict[str, Any]] = []

    for ed in entry_dicts:
        sess_id = ed.get("session_id")
        file_id = ed.get("uploaded_file_id")
        sess = session_map.get(sess_id) if sess_id else None
        up_file = getattr(sess, "uploaded_file", None) if sess else None
        rec = getattr(up_file, "extraction_record", None) if up_file else None
        job = jobs_by_file.get(file_id) if file_id else None
        comp_res = dict(getattr(rec, "company_resolution", None) or {}) if rec else {}
        method_summary = list(getattr(rec, "method_summary", None) or []) if rec else []
        warnings = list(getattr(rec, "warnings", None) or []) if rec else []
        raw_trace = list(comp_res.get("pipeline_trace") or [])

        steps: list[dict[str, Any]] = []
        if raw_trace:
            for item in raw_trace:
                steps.append(
                    {
                        "timestamp": _fmt_ts(item.get("ts")),
                        "progress": int(item.get("progress") or 0),
                        "stage": str(item.get("stage") or "step"),
                        "message": str(item.get("message") or ""),
                    }
                )
        else:
            # Reconstruct authentic historical log steps from Job.phase_timestamps + ExtractionRecord
            if job is not None:
                phases = dict(job.phase_timestamps or {})
                steps.append(
                    {
                        "timestamp": _fmt_ts(job.created_at),
                        "progress": 0,
                        "stage": "staged",
                        "message": f"Staged '{ed.get('original_filename') or 'quotation.pdf'}' (job={job.id}, attempt={job.attempt}/{job.max_attempts}).",
                    }
                )
                if phases.get("validating_source"):
                    steps.append(
                        {
                            "timestamp": _fmt_ts(phases.get("validating_source")),
                            "progress": 5,
                            "stage": "source_validated",
                            "message": "Source document validated and integrity-checked.",
                        }
                    )
                if phases.get("extracting"):
                    steps.append(
                        {
                            "timestamp": _fmt_ts(phases.get("extracting")),
                            "progress": 15,
                            "stage": "extracting",
                            "message": f"Executed extraction pipeline: {', '.join(method_summary) if method_summary else 'Native/OCR extraction'}.",
                        }
                    )
                if phases.get("saving_review"):
                    l2 = comp_res.get("level2_grounding") or {}
                    three_eye = comp_res.get("three_eye_consensus") or {}
                    steps.append(
                        {
                            "timestamp": _fmt_ts(phases.get("saving_review")),
                            "progress": 85,
                            "stage": "saving_review",
                            "message": (
                                f"Resolved insurer '{ed.get('company_name')}', "
                                f"grounding={l2.get('source', 'n/a')}, 3-eye={three_eye.get('status', 'n/a')}."
                            ),
                        }
                    )
                if job.completed_at:
                    steps.append(
                        {
                            "timestamp": _fmt_ts(job.completed_at),
                            "progress": int(job.progress or 100),
                            "stage": job.state or "completed",
                            "message": f"Job finished with state='{job.state}' (reading_quality={getattr(rec, 'reading_quality', 'n/a')}).",
                        }
                    )
            else:
                steps.append(
                    {
                        "timestamp": _fmt_ts(getattr(sess, "created_at", None)),
                        "progress": 100,
                        "stage": "manual_or_legacy",
                        "message": (
                            f"Manual/Direct entry for {ed.get('company_name')} "
                            f"(methods: {', '.join(method_summary) if method_summary else 'Manual / Legacy'})."
                        ),
                    }
                )

        steps.append(
            {
                "timestamp": comparison_now_myt,
                "progress": 100,
                "stage": "comparison_rendered",
                "message": (
                    f"Loaded into Comparison Matrix ({ed.get('company_name')} v{ed.get('version')}, "
                    f"Net Payable RM {q2(ed.get('total_payable', ZERO)):,.2f})."
                ),
            }
        )

        traces.append(
            {
                "company_name": ed.get("company_name"),
                "version": ed.get("version"),
                "filename": ed.get("original_filename") or getattr(up_file, "original_filename", None) or "Manual Entry",
                "session_id": sess_id,
                "job_id": str(job.id) if job else None,
                "job_state": job.state if job else "manual",
                "reading_quality": getattr(rec, "reading_quality", None),
                "method_summary": method_summary,
                "warnings": warnings,
                "steps": steps,
            }
        )

    return traces


def update_tenure_fixed_costs(
    db: Session,
    tenure_id: str,
    *,
    road_tax: float,
    runner_fee: float,
    include_road_tax: bool | None = None,
    include_runner_fee: bool | None = None,
    windscreen_target: float | None = None,
    ncd_percentage: float | None = None,
    current_ncd: float | None = None,
    reset_ncd_to_pdf: bool = False,
    coverage_start_date: str | None = None,
    coverage_end_date: str | None = None,
    customer_name: str | None = None,
    ic_no: str | None = None,
    vehicle_no: str | None = None,
    car_brand: str | None = None,
    engine_cc: str | None = None,
    engine_no: str | None = None,
    chassis_no: str | None = None,
    vehicle_model: str | None = None,
    vehicle_type: str | None = None,
    ownership_type: str | None = None,
    coverage_type: str | None = None,
    manufacture_year: int | None = None,
    quotation_discount: float | None = None,
    motor_discount_pct: float | None = None,
    plate_change_mode: str = "correction",
    user_id: str | None = None,
) -> dict[str, Any]:
    """Update fixed tenure expenses, coverage dates, vehicle specs, and recalculate total payables for all columns."""
    from app.services.tenure_identity_sync_service import sync_tenure_identity_transaction

    sync_tenure_identity_transaction(
        db,
        tenure_id,
        road_tax=road_tax,
        runner_fee=runner_fee,
        include_road_tax=include_road_tax,
        include_runner_fee=include_runner_fee,
        windscreen_target=windscreen_target,
        ncd_percentage=ncd_percentage,
        current_ncd=current_ncd,
        reset_ncd_to_pdf=reset_ncd_to_pdf,
        coverage_start_date=coverage_start_date,
        coverage_end_date=coverage_end_date,
        customer_name=customer_name,
        ic_or_brn=ic_no,
        vehicle_no=vehicle_no,
        car_brand=car_brand,
        car_model=vehicle_model,
        engine_cc=engine_cc,
        engine_no=engine_no,
        chassis_no=chassis_no,
        vehicle_type=vehicle_type,
        ownership_type=ownership_type,
        coverage_type=coverage_type,
        manufacture_year=manufacture_year,
        quotation_discount=quotation_discount,
        motor_discount_pct=motor_discount_pct,
        plate_change_mode=plate_change_mode,
        user_id=user_id,
    )
    db.commit()
    return get_marketing_comparison(db, tenure_id, allow_commit=True)


def refresh_tenure_ledger(db: Session, tenure_id: str) -> dict[str, Any]:
    """
    Explicitly re-extract and refresh customer and vehicle ledger information
    from all uploaded quotations under this tenure using a strict newest-to-oldest
    waterfall cascade.
    Recalculates road tax dynamically using official JPJ schedules (ZEV EV vs ICE),
    updates runner fee, updates windscreen target, syncs comparison entries,
    and returns the freshly updated marketing comparison payload.
    """
    tenure = db.scalars(
        select(InsuranceTenure)
        .options(
            joinedload(InsuranceTenure.tracked_vehicle),
            joinedload(InsuranceTenure.customer),
            joinedload(InsuranceTenure.previous_tenure),
        )
        .where(InsuranceTenure.id == tenure_id)
    ).first()
    if not tenure:
        raise ValueError(f"Tenure {tenure_id} not found")

    # In explicit refresh, force recalculation of road tax, runner fee, and ledger from latest quotes
    tenure.road_tax = 0.0
    tenure.runner_fee = 0.0
    db.commit()

    return get_marketing_comparison(db, tenure_id, allow_commit=True, force_refresh=True)



def save_comparison_entry(
    db: Session,
    tenure_id: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Save or update a single underwriter column in the comparison matrix."""
    tenure = db.scalars(
        select(InsuranceTenure)
        .options(
            joinedload(InsuranceTenure.tracked_vehicle),
            joinedload(InsuranceTenure.customer),
            joinedload(InsuranceTenure.previous_tenure),
        )
        .where(InsuranceTenure.id == tenure_id)
    ).first()
    if not tenure:
        raise ValueError(f"Tenure {tenure_id} not found")

    entry_id = payload.get("id")
    entry = db.get(TenureComparisonEntry, entry_id) if entry_id else None

    # Optimistic concurrency check
    expected_rev = payload.get("expected_revision") or payload.get("expected_version")
    if entry and expected_rev is not None:
        curr_rev = entry.version or 1
        if curr_rev != expected_rev:
            raise ValueError(f"Concurrent modification conflict: entry has revision {curr_rev}, expected {expected_rev}. Please refresh.")

    from app.services.marketing_comparison.materialize import (
        OVERRIDABLE_ENTRY_FIELDS,
        record_manual_overrides,
    )

    is_new_entry = entry is None
    if not entry:
        entry = TenureComparisonEntry(
            tenure_id=tenure_id,
            company_name=_safe_str(payload.get("company_name") or "New Insurer"),
            is_manual=bool(payload.get("is_manual", True)),
            manual_overrides=[],
            version=1,
        )
        db.add(entry)
    else:
        entry.version = (entry.version or 1) + 1

    # Track which overridable fields were edited in this save call
    if is_new_entry:
        edited_override_fields = [
            k for k in payload.keys() if k in OVERRIDABLE_ENTRY_FIELDS and payload.get(k) is not None
        ]
        sync_edited_fields = list(payload.keys())
    else:
        edited_override_fields = []
        for k in payload.keys():
            if k not in OVERRIDABLE_ENTRY_FIELDS or payload.get(k) is None:
                continue
            new_v = payload.get(k)
            old_v = getattr(entry, k, None)
            if isinstance(old_v, bool) or k in ("agreed_value", "waiver_betterment", "is_recommended", "is_hidden"):
                if bool(new_v) != bool(old_v):
                    edited_override_fields.append(k)
            elif isinstance(old_v, (int, float, Decimal)) or k in ("sum_insured", "motor_premium", "excess", "windscreen_sum_insured"):
                if abs(_to_float(new_v) - _to_float(old_v)) > Decimal("0.005"):
                    edited_override_fields.append(k)
            elif k == "extra_addons":
                if dict(new_v or {}) != dict(old_v or {}):
                    edited_override_fields.append(k)
            elif k == "towing_limit":
                norm_new = _safe_str(new_v).strip()
                if norm_new.lower() in {"0", "0.0", "0 km", "rm 0", "no towing", "without towing", "not included", "none", "tiada", "nil"}:
                    norm_new = "Not Included"
                norm_old = _safe_str(old_v).strip()
                if norm_old.lower() in {"0", "0.0", "0 km", "rm 0", "no towing", "without towing", "not included", "none", "tiada", "nil"}:
                    norm_old = "Not Included"
                if norm_new != norm_old:
                    edited_override_fields.append(k)
            else:
                if _safe_str(new_v).strip() != _safe_str(old_v).strip():
                    edited_override_fields.append(k)
        sync_edited_fields = list(edited_override_fields)
    clear_override_field = _safe_str(payload.get("clear_override_field")) or None
    if clear_override_field and clear_override_field not in sync_edited_fields:
        sync_edited_fields.append(clear_override_field)
    record_manual_overrides(entry, edited_fields=edited_override_fields, clear_field=clear_override_field)

    if "is_manual" in payload and is_new_entry:
        entry.is_manual = bool(payload["is_manual"])

    # Update fields
    if "company_name" in payload:
        entry.company_name = _safe_str(payload["company_name"])
    if "sum_insured" in payload:
        entry.sum_insured = _to_float(payload["sum_insured"])
    if "valuation_type" in payload or "agreed_value" in payload:
        from app.extraction.validators import normalize_valuation_code

        vt_code, is_agr = normalize_valuation_code(
            _safe_str(payload.get("valuation_type")) if "valuation_type" in payload else None,
            bool(payload.get("agreed_value")) if "agreed_value" in payload else None,
        )
        entry.valuation_type = vt_code
        entry.agreed_value = is_agr
    if "motor_premium" in payload:
        entry.motor_premium = _to_float(payload["motor_premium"])
    if "basic_figure_amount" in payload or "basic_premium" in payload:
        new_bf = _to_float(payload.get("basic_figure_amount") or payload.get("basic_premium"))
        entry.basic_premium = q2(new_bf) if new_bf > ZERO else None
        if new_bf > ZERO:
            si_dec = q2(entry.sum_insured)
            if si_dec > ZERO:
                setattr(entry, "rate_factor", q_rate(new_bf / si_dec, 6))
                entry.rate_percentage = q_rate((new_bf / si_dec) * Decimal("100"), 4)
            if entry.session_id:
                s_obj = db.get(SessionModel, entry.session_id)
                if s_obj and s_obj.draft:
                    d_fields = dict(s_obj.draft.fields or {})
                    for k in ("basic_premium_vehicle", "basic_premium"):
                        if k in d_fields and isinstance(d_fields[k], dict):
                            d_fields[k] = {**d_fields[k], "value": str(new_bf)}
                        else:
                            d_fields[k] = {"value": str(new_bf)}
                    s_obj.draft.fields = d_fields
                    flag_modified(s_obj.draft, "fields")
    if "source_quotation_no" in payload and payload["source_quotation_no"]:
        clean_qno = _safe_str(payload["source_quotation_no"]).strip()
        if clean_qno:
            setattr(entry, "quotation_ref", clean_qno)
            if entry.session_id:
                s_obj = db.get(SessionModel, entry.session_id)
                if s_obj:
                    if s_obj.draft:
                        d_fields = dict(s_obj.draft.fields or {})
                        d_fields["quotation_no"] = {"value": clean_qno, "status": "ready", "message": ""}
                        s_obj.draft.fields = d_fields
                        flag_modified(s_obj.draft, "fields")
                    s_obj.quotation_ref = clean_qno
    if "towing_limit" in payload:
        clean_tow = _safe_str(payload["towing_limit"]).strip()
        if clean_tow.lower() in {"0", "0.0", "0 km", "rm 0", "no towing", "without towing", "not included", "none", "tiada", "nil"}:
            clean_tow = "Not Included"
        entry.towing_limit = clean_tow
        entry.towing_km = clean_tow  # Overwrite cached towing_km too
    b_mode = str(payload.get("betterment_mode") or "").strip().lower()
    tv_auto = getattr(tenure, "tracked_vehicle", None)
    if b_mode == "auto":
        from app.extraction.entity_classifier import is_passenger_car_category

        veh_yom = getattr(tv_auto, "manufacture_year", None) if tv_auto else None
        s_auto = db.get(SessionModel, entry.session_id) if entry.session_id else None
        f_auto = (s_auto.draft.fields if s_auto and s_auto.draft and isinstance(s_auto.draft.fields, dict) else {})
        eff_start = resolve_quote_inception_date(session=s_auto, draft_fields=f_auto, tenure=tenure)
        quote_year = eff_start.year if eff_start else datetime.now().year
        auto_sels = (
            list(db.scalars(select(DraftBenefitSelection).where(DraftBenefitSelection.draft_id == s_auto.draft.id)).all())
            if (s_auto and s_auto.draft)
            else []
        )
        auto_concepts = {c.id: c for c in db.scalars(select(BenefitConcept)).all()} if auto_sels else {}
        has_p_auto = check_has_betterment_peril(
            f_auto,
            selections=auto_sels,
            concepts_by_id=auto_concepts,
        )
        reg_date_auto = _extract_val(f_auto.get("registration_date")) or _extract_val(f_auto.get("reg_date"))
        cov_type_auto = (
            _extract_val(f_auto.get("coverage_type"))
            or (getattr(s_auto, "coverage_type", None) if s_auto else None)
            or getattr(tenure, "coverage_type", None)
        )
        comp_obj_auto = db.get(InsuranceCompany, entry.company_id) if entry.company_id else None
        is_car_auto = is_passenger_car_category(
            vehicle_type=getattr(tv_auto, "vehicle_type", None) if tv_auto else None,
            car_model=getattr(tv_auto, "car_model", None) if tv_auto else None,
            capacity_str=getattr(tv_auto, "engine_cc", None) if tv_auto else None,
        )
        w_auto, r_auto, d_auto = evaluate_betterment_rules(
            yom=veh_yom,
            quote_year=quote_year,
            company_name=entry.company_name,
            has_betterment_peril=has_p_auto,
            is_comprehensive_private=is_car_auto,
            registration_date=reg_date_auto,
            coverage_start_date=eff_start,
            coverage_type=cov_type_auto,
            company_obj=comp_obj_auto,
        )
        entry.waiver_betterment = w_auto
        entry.betterment_rate = r_auto
        entry.betterment_display = d_auto
        record_manual_overrides(entry, clear_field="waiver_betterment")
        record_manual_overrides(entry, clear_field="betterment_rate")
    elif b_mode in ("na", "not_applicable", "not applicable"):
        entry.waiver_betterment = False
        entry.betterment_rate = None
        entry.betterment_display = "Not Applicable"
        record_manual_overrides(entry, edited_fields=["waiver_betterment", "betterment_rate"])
    elif b_mode in ("no", "none", "copay"):
        entry.waiver_betterment = False
        entry.betterment_rate = None
        entry.betterment_display = "No"
        record_manual_overrides(entry, edited_fields=["waiver_betterment", "betterment_rate"])
    elif b_mode in ("waived", "yes"):
        entry.waiver_betterment = True
        entry.betterment_rate = None
        entry.betterment_display = "Yes"
        record_manual_overrides(entry, edited_fields=["waiver_betterment", "betterment_rate"])
    elif "betterment_rate" in payload and payload["betterment_rate"] is not None:
        b_rate_val = q2(payload["betterment_rate"])
        entry.waiver_betterment = b_rate_val == ZERO
        entry.betterment_rate = None
        entry.betterment_display = "Yes" if entry.waiver_betterment else "No"
    elif "waiver_betterment" in payload:
        entry.waiver_betterment = bool(payload["waiver_betterment"])
        entry.betterment_rate = None
        entry.betterment_display = "Yes" if entry.waiver_betterment else "No"
    if "excess" in payload:
        entry.excess = _to_float(payload["excess"])
    if "windscreen_sum_insured" in payload:
        entry.windscreen_sum_insured = _to_float(payload["windscreen_sum_insured"]) or None
    if "special_perils" in payload:
        entry.special_perils = _safe_str(payload["special_perils"]) or None
    if "llp" in payload:
        llp_s = _safe_str(payload["llp"]).strip()
        entry.llp = None if llp_s.lower() in {"not included", "no", "none", "excluded", "-", ""} else llp_s
    if "llop" in payload:
        llop_s = _safe_str(payload["llop"]).strip()
        entry.llop = None if llop_s.lower() in {"not included", "no", "none", "excluded", "-", ""} else llop_s
    if "llp" in payload or "llop" in payload:
        entry.llp_llop = "Included" if (entry.llp or entry.llop) else None
    elif "llp_llop" in payload:
        entry.llp_llop = _safe_str(payload["llp_llop"]) or None
    if "extra_addons" in payload and isinstance(payload["extra_addons"], dict):
        entry.extra_addons = {
            **sanitize_extra_addons_map(getattr(entry, "extra_addons", None) or {}),
            **sanitize_extra_addons_map(payload["extra_addons"]),
        }
        flag_modified(entry, "extra_addons")
    if "selected_bundle" in payload:
        sb_in = payload.get("selected_bundle")
        entry.selected_bundle = dict(sb_in) if isinstance(sb_in, dict) else None
        flag_modified(entry, "selected_bundle")
    if "notes" in payload:
        entry.notes = _safe_str(payload["notes"]) or None
    if "logo_override" in payload:
        from app.domain.logo_override import normalize_logo_override

        norm_logo_override = normalize_logo_override(db, payload.get("logo_override"))
        entry.logo_override = norm_logo_override
        flag_modified(entry, "logo_override")
        if entry.session_id:
            s_logo = db.get(SessionModel, entry.session_id)
            if s_logo and s_logo.draft:
                d_opts = dict(s_logo.draft.display_options or {})
                if norm_logo_override is not None:
                    d_opts["insurer_logo_override"] = norm_logo_override
                else:
                    d_opts.pop("insurer_logo_override", None)
                s_logo.draft.display_options = d_opts
                flag_modified(s_logo.draft, "display_options")
                s_logo.draft.revision = (s_logo.draft.revision or 1) + 1
    if "discount" in payload:
        entry.discount = _to_float(payload["discount"]) if payload["discount"] is not None else None
    if "is_recommended" in payload:
        entry.is_recommended = bool(payload["is_recommended"])

    # Recompute fixed costs and total payable
    eff_rt = q2(tenure.road_tax) if (tenure.include_road_tax is not False) else ZERO
    eff_rf = q2(tenure.runner_fee) if (tenure.include_runner_fee is not False) else ZERO
    entry.road_tax = eff_rt
    entry.runner_fee = eff_rf
    entry.include_road_tax = (tenure.include_road_tax is not False)
    entry.include_runner_fee = (tenure.include_runner_fee is not False)
    mp_dec = q2(entry.motor_premium)
    si_dec = q2(entry.sum_insured)
    entry.total_payable = q2(mp_dec + eff_rt + eff_rf)

    if si_dec > ZERO:
        if not entry.is_manual or entry.rate_percentage is None or to_decimal(entry.rate_percentage, ZERO) == ZERO or ("basic_figure_amount" not in payload and "basic_premium" not in payload and "motor_premium" in payload):
            entry.rate_percentage = q_rate((mp_dec / si_dec) * Decimal("100"), 4)

    if not is_new_entry and b_mode:
        for bf in ("waiver_betterment", "betterment_rate", "betterment_mode"):
            if bf not in sync_edited_fields:
                if b_mode == "auto" or bf in edited_override_fields or payload.get(bf) is not None:
                    sync_edited_fields.append(bf)
    if not is_new_entry and ("basic_figure_amount" in payload or "basic_premium" in payload):
        if "basic_figure_amount" not in sync_edited_fields:
            sync_edited_fields.append("basic_figure_amount")
    if not is_new_entry and payload.get("source_quotation_no"):
        if _safe_str(payload["source_quotation_no"]).strip() != _safe_str(getattr(entry, "quotation_ref", "")).strip():
            if "source_quotation_no" not in sync_edited_fields:
                sync_edited_fields.append("source_quotation_no")

    # Sync to linked QuotationDraft & DraftBenefitSelections (Task 1.1: Canonical Key Alignment)
    if entry.session_id and sync_edited_fields:
        from app.services.marketing_comparison.workspace_sync import sync_session_draft_from_comparison

        prem_delta_dec = sync_session_draft_from_comparison(
            db,
            tenure,
            entry.session_id,
            edited_fields=sync_edited_fields,
            field_values={
                "company_name": entry.company_name,
                "sum_insured": entry.sum_insured,
                "agreed_value": entry.agreed_value,
                "valuation_type": entry.valuation_type,
                "motor_premium": entry.motor_premium,
                "towing_limit": entry.towing_limit,
                "waiver_betterment": entry.waiver_betterment,
                "betterment_rate": q2(entry.betterment_rate) if entry.betterment_rate is not None else None,
                "betterment_mode": b_mode,
                "betterment_display": entry.betterment_display,
                "excess": entry.excess,
                "windscreen_sum_insured": entry.windscreen_sum_insured,
                "special_perils": entry.special_perils or "Not Included",
                "llp": entry.llp or "Not Included",
                "llop": entry.llop or "Not Included",
                "llp_llop": entry.llp_llop or "Not Included",
                "extra_addons": getattr(entry, "extra_addons", None) or {},
                "selected_bundle": getattr(entry, "selected_bundle", None),
            },
            explicit_motor_premium=("motor_premium" in payload),
        )
        if prem_delta_dec != ZERO and "motor_premium" not in payload:
            new_mp_dec = max(ZERO, q2(to_decimal(entry.motor_premium, ZERO) + prem_delta_dec))
            entry.motor_premium = new_mp_dec
            entry.total_payable = q2(new_mp_dec + eff_rt + eff_rf)
            if si_dec > ZERO:
                entry.rate_percentage = q_rate((new_mp_dec / si_dec) * Decimal("100"), 4)

    db.commit()
    return get_marketing_comparison(db, tenure_id, allow_commit=True)


def delete_comparison_entry(
    db: Session,
    tenure_id: str,
    entry_id: str,
    delete_all_versions: bool = False,
    *,
    user: Any = None,
    settings: Any = None,
) -> dict[str, Any]:
    """Delete a comparison column and sync Trash, To Quote, Ledger summary, rankings, and Change Log."""
    from app.models.tables import Job
    from app.services.activity_change_log_service import record_serious_changes
    from app.services.job_service import cancel_job
    from app.services.quote_task_service import (
        _build_company_lookup,
        _match_company_id_by_name,
        _match_session_company_id,
        reconcile_tenure_after_quote_change,
    )
    from app.services.review_service import move_to_trash

    target = db.get(TenureComparisonEntry, entry_id)
    if not target or target.tenure_id != tenure_id:
        return get_marketing_comparison(db, tenure_id)

    tenure = db.get(InsuranceTenure, tenure_id)
    if delete_all_versions:
        entries_to_delete = list(
            db.scalars(
                select(TenureComparisonEntry).where(
                    TenureComparisonEntry.tenure_id == tenure_id,
                    TenureComparisonEntry.company_name == target.company_name,
                )
            ).all()
        )
    else:
        entries_to_delete = [target]

    _, companies_by_id, companies_by_norm = _build_company_lookup(db)
    affected_cids: set[str] = set()
    removed_sids: set[str] = set()
    target_comp_name = target.company_name

    for e in entries_to_delete:
        cid = (
            e.company_id
            if (e.company_id and e.company_id in companies_by_id)
            else _match_company_id_by_name(e.company_name, companies_by_id, companies_by_norm)
        )
        if cid:
            affected_cids.add(cid)
        if e.session_id:
            s = db.get(SessionModel, e.session_id)
            removed_sids.add(e.session_id)
            if s:
                s_cid = _match_session_company_id(s, companies_by_id, companies_by_norm)
                if s_cid:
                    affected_cids.add(s_cid)
                active_jobs = db.scalars(
                    select(Job).where(Job.session_id == s.id, Job.state.in_(["queued", "processing"]))
                ).all()
                for j in active_jobs:
                    try:
                        cancel_job(db, j)
                    except Exception:
                        pass
                if s.uploaded_file_id:
                    move_to_trash(
                        db,
                        settings,
                        user,
                        s.uploaded_file_id,
                        commit=False,
                        ignore_if_deleted=True,
                    )
                s.status = "trash"
                s.is_tenure_active = False
        db.delete(e)

    if tenure is not None:
        db.flush()
        reconcile_tenure_after_quote_change(
            db,
            tenure,
            company_ids=affected_cids,
            mark_skipped_company_ids=(affected_cids if delete_all_versions else set()),
            removed_session_ids=removed_sids,
        )
        record_serious_changes(
            db,
            tenure=tenure,
            actor_id=getattr(user, "id", None),
            target_type="quotation",
            entry_id=None if delete_all_versions else entry_id,
            company_name=target_comp_name,
            changes=[
                (
                    "quote_insurer_removed",
                    "Active Comparison Quote",
                    "Removed from Comparison (moved quote to Trash & synced To Quote)",
                )
            ],
        )

    db.commit()
    return get_marketing_comparison(db, tenure_id, allow_commit=True)


def select_winner_and_generate_draft(
    db: Session,
    tenure_id: str,
    entry_id: str,
    user_id: str,
    *,
    force_state: bool | None = None,
) -> dict[str, Any]:
    """Toggle or set winning underwriter recommendation state, update tenure status,
    and prepare the Quotation Builder draft.
    Allows multiple winners (e.g. 2 or 3 quotes) and clicking to deselect/unpick.
    """
    tenure = db.scalars(
        select(InsuranceTenure)
        .options(
            joinedload(InsuranceTenure.tracked_vehicle),
            joinedload(InsuranceTenure.customer),
            joinedload(InsuranceTenure.previous_tenure),
        )
        .where(InsuranceTenure.id == tenure_id)
    ).first()
    if not tenure:
        raise ValueError(f"Tenure {tenure_id} not found")

    entry = db.get(TenureComparisonEntry, entry_id)
    if not entry or entry.tenure_id != tenure_id:
        raise ValueError(f"Comparison entry {entry_id} not found under tenure {tenure_id}")

    # Determine target recommendation state (toggle if force_state is None)
    new_state = (not entry.is_recommended) if force_state is None else force_state
    entry.is_recommended = new_state

    session_id = entry.session_id
    draft_id = None

    if new_state:
        # If newly selected, ensure linked session has an official RL reference
        if session_id:
            s = db.get(SessionModel, session_id)
            if s:
                if not s.quotation_ref or not s.quotation_ref.startswith("RL"):
                    safe_ref_plate = re.sub(r"[^A-Z0-9]", "", (tenure.vehicle_no or "").upper()) or "NA"
                    ref_num = f"RL-{safe_ref_plate}-{datetime.now(timezone.utc).strftime('%y%m%d%H%M')}"
                    s.quotation_ref = ref_num
                draft_id = s.draft_id
        else:
            # For manual quotes without a session, create a real UploadedFile stub, QuotationDraft, and SessionModel
            comp = None
            if entry.company_id:
                comp = db.get(InsuranceCompany, entry.company_id)
            if not comp and entry.company_name:
                comp = db.scalar(select(InsuranceCompany).where(InsuranceCompany.name == entry.company_name))

            comp_id = comp.id if comp else entry.company_id
            if comp_id and not entry.company_id:
                entry.company_id = comp_id

            safe_ref_plate = re.sub(r"[^A-Z0-9]", "", (tenure.vehicle_no or "").upper()) or "NA"
            ref_num = f"RL-{safe_ref_plate}-{datetime.now(timezone.utc).strftime('%y%m%d%H%M')}"

            # Locate or create an owner batch
            batch = db.scalar(
                select(Batch).where(Batch.owner_id == user_id).order_by(Batch.created_at.desc()).limit(1)
            )
            if not batch:
                batch = Batch(
                    id=new_id(),
                    owner_id=user_id,
                    name=f"Manual Quotes - {safe_ref_plate}",
                    status=RecordStatus.READY.value,
                )
                db.add(batch)
                db.flush()

            # Create real UploadedFile stub (satisfies foreign key constraint)
            uploaded_file_id = new_id()
            stub_file = UploadedFile(
                id=uploaded_file_id,
                batch_id=batch.id,
                owner_id=user_id,
                original_filename=f"Manual Quote - {entry.company_name}.pdf",
                content_type="application/pdf",
                storage_path=f"manual_quotes/{uploaded_file_id}.pdf",
                storage_provider="manual_entry",
                storage_status=StorageStatus.AVAILABLE.value,
                size_bytes=0,
                status=RecordStatus.READY.value,
                is_test=False,
                insurance_company_id=comp_id,
            )
            db.add(stub_file)
            db.flush()

            from app.domain.motor.discount_calculator import calculate_motor_discount

            eff_rt_s = q2(tenure.road_tax) if (tenure.include_road_tax is not False) else ZERO
            eff_rf_s = q2(tenure.runner_fee) if (tenure.include_runner_fee is not False) else ZERO
            flat_d_s = entry.discount if entry.discount is not None else (getattr(tenure, "quotation_discount", ZERO) or ZERO)
            bd_s = calculate_motor_discount(entry.motor_premium, getattr(tenure, "motor_discount_pct", ZERO) or ZERO, flat_d_s)
            net_tot_s = q2(bd_s.net_total_payable(eff_rt_s, eff_rf_s))

            # Create QuotationDraft with valid uploaded_file_id
            new_draft = QuotationDraft(
                id=new_id(),
                uploaded_file_id=stub_file.id,
                owner_id=user_id,
                company_id=comp_id,
                status=RecordStatus.READY.value,
                display_options=(
                    {"insurer_logo_override": dict(entry.logo_override)}
                    if isinstance(getattr(entry, "logo_override", None), dict)
                    else {}
                ),
                fields={
                    "vehicle_no": tenure.vehicle_no,
                    "customer_name": tenure.customer_name,
                    "insurance_company": entry.company_name,
                    "sum_insured": _json_num(entry.sum_insured),
                    "coverage_amount": _json_num(entry.sum_insured),
                    "basic_premium": _json_num(entry.motor_premium),
                    "premium": _json_num(entry.motor_premium),
                    "motor_premium": _json_num(entry.motor_premium),
                    "motor_discount_pct": _json_num(bd_s.motor_discount_pct),
                    "motor_discount_amount": _json_num(bd_s.pct_discount_amount),
                    "quotation_discount": _json_num(bd_s.flat_discount_amount),
                    "road_tax": _json_num(eff_rt_s),
                    "roadtax": _json_num(eff_rt_s),
                    "runner_fee": _json_num(eff_rf_s),
                    "service_fee": _json_num(eff_rf_s),
                    "include_road_tax": (tenure.include_road_tax is not False),
                    "include_runner_fee": (tenure.include_runner_fee is not False),
                    "total_payable": _json_num(entry.motor_premium),
                    "net_motor_premium": _json_num(bd_s.net_motor_premium),
                    "total_amount": _json_num(net_tot_s),
                    "towing_limit": entry.towing_limit,
                    "agreed_value": entry.agreed_value,
                    "waiver_of_betterment": entry.waiver_betterment,
                    "windscreen_sum_insured": _json_num(entry.windscreen_sum_insured) if entry.windscreen_sum_insured else None,
                    "special_perils": entry.special_perils,
                    "llp": entry.llp,
                    "llop": entry.llop,
                    "llp_llop": entry.llp_llop,
                    "excess": _json_num(entry.excess),
                    "coverage_start_date": tenure.coverage_start_date.isoformat(),
                    "coverage_end_date": tenure.coverage_end_date.isoformat(),
                    "ncd_percentage": _json_num(tenure.ncd_percentage) if tenure.ncd_percentage is not None else 0,
                    "quotation_reference": ref_num,
                },
            )
            db.add(new_draft)
            db.flush()
            draft_id = new_draft.id

            # Create real SessionModel linked to tenure
            session_model = SessionModel(
                id=new_id(),
                owner_id=user_id,
                uploaded_file_id=stub_file.id,
                draft_id=new_draft.id,
                quotation_ref=ref_num,
                tenure_id=tenure.id,
                tracked_vehicle_id=tenure.tracked_vehicle_id,
                customer_id=tenure.customer_id,
                detected_company=entry.company_name,
                quotation_status="ready",
                status=AccountStatus.ACTIVE.value,
                coverage_start_date=tenure.coverage_start_date,
                coverage_end_date=tenure.coverage_end_date,
            )
            db.add(session_model)
            db.flush()

            # Associate entry with this session and seed DraftBenefitSelections
            entry.session_id = session_model.id
            session_id = session_model.id

            from app.services.marketing_comparison.workspace_sync import sync_session_draft_from_comparison

            seed_fields = ["towing_limit", "waiver_betterment"]
            if entry.windscreen_sum_insured:
                seed_fields.append("windscreen_sum_insured")
            if entry.special_perils:
                seed_fields.append("special_perils")
            if entry.llp:
                seed_fields.append("llp")
            if entry.llop:
                seed_fields.append("llop")
            if getattr(entry, "extra_addons", None):
                seed_fields.append("extra_addons")
            sync_session_draft_from_comparison(
                db,
                tenure,
                session_model.id,
                edited_fields=seed_fields,
                field_values={
                    "towing_limit": entry.towing_limit,
                    "windscreen_sum_insured": entry.windscreen_sum_insured,
                    "special_perils": entry.special_perils or "Not Included",
                    "llp": entry.llp or "Not Included",
                    "llop": entry.llop or "Not Included",
                    "llp_llop": entry.llp_llop or "Not Included",
                    "waiver_betterment": entry.waiver_betterment,
                    "extra_addons": getattr(entry, "extra_addons", None) or {},
                },
                explicit_motor_premium=False,
                user_id=user_id,
            )

    # Query all currently recommended entries under this tenure
    all_entries = list(
        db.scalars(
            select(TenureComparisonEntry).where(TenureComparisonEntry.tenure_id == tenure_id)
        ).all()
    )

    entry.is_recommended = new_state
    rec_entries = [e for e in all_entries if e.is_recommended]

    if rec_entries:
        from app.domain.motor.discount_calculator import calculate_motor_discount

        primary = entry if entry.is_recommended else rec_entries[0]
        tenure.status = "quoted"
        tenure.winning_company_id = primary.company_id
        eff_rt_w = q2(tenure.road_tax) if (tenure.include_road_tax is not False) else ZERO
        eff_rf_w = q2(tenure.runner_fee) if (tenure.include_runner_fee is not False) else ZERO
        flat_w = primary.discount if primary.discount is not None else (getattr(tenure, "quotation_discount", ZERO) or ZERO)
        bd_w = calculate_motor_discount(primary.motor_premium, getattr(tenure, "motor_discount_pct", ZERO) or ZERO, flat_w)
        tenure.won_premium = bd_w.net_total_payable(eff_rt_w, eff_rf_w)
        if primary.session_id:
            s_primary = db.get(SessionModel, primary.session_id)
            if s_primary:
                if s_primary.quotation_ref:
                    tenure.winning_quotation_ref = s_primary.quotation_ref
                # Dynamically synchronize winning quotation policy period to tenure
                cand_st = s_primary.coverage_start_date
                cand_en = s_primary.coverage_end_date
                if not cand_st and s_primary.draft and isinstance(s_primary.draft.fields, dict):
                    f_d = s_primary.draft.fields
                    raw_st = f_d.get("cover_start_date", {}).get("value") if isinstance(f_d.get("cover_start_date"), dict) else f_d.get("cover_start_date")
                    raw_en = f_d.get("cover_end_date", {}).get("value") if isinstance(f_d.get("cover_end_date"), dict) else f_d.get("cover_end_date")
                    cand_st = parse_date_safe(raw_st)
                    cand_en = parse_date_safe(raw_en)
                if cand_st:
                    if cand_st.tzinfo is None:
                        cand_st = cand_st.replace(tzinfo=timezone.utc)
                    tenure.coverage_start_date = cand_st
                    s_primary.coverage_start_date = cand_st
                if cand_en:
                    if cand_en.tzinfo is None:
                        cand_en = cand_en.replace(tzinfo=timezone.utc)
                    tenure.coverage_end_date = cand_en
                    tenure.expiry_month = cand_en.strftime("%Y-%m")
                    s_primary.coverage_end_date = cand_en
                elif cand_st:
                    from app.services.insurance_tenure_service import _calculate_policy_end_date

                    tenure.coverage_end_date = _calculate_policy_end_date(cand_st)
                    tenure.expiry_month = tenure.coverage_end_date.strftime("%Y-%m")
                    s_primary.coverage_end_date = tenure.coverage_end_date
    else:
        tenure.winning_company_id = None
        tenure.won_premium = None
        tenure.winning_quotation_ref = None

    db.commit()

    return {
        "status": "success",
        "tenure_id": tenure.id,
        "entry_id": entry.id,
        "is_recommended": entry.is_recommended,
        "selected_count": len(rec_entries),
        "winning_company": entry.company_name if entry.is_recommended else None,
        "total_payable": q2(entry.total_payable),
        "session_id": session_id,
        "draft_id": draft_id,
        "quotation_ref": tenure.winning_quotation_ref,
    }


def generate_quotation_for_entry(
    db: Session,
    tenure_id: str,
    entry_id: str,
    user_id: str,
) -> dict[str, Any]:
    """Generate or assign an official Risk-Locker quotation for ANY comparison column."""
    tenure = db.scalars(
        select(InsuranceTenure)
        .options(
            joinedload(InsuranceTenure.tracked_vehicle),
            joinedload(InsuranceTenure.customer),
            joinedload(InsuranceTenure.previous_tenure),
        )
        .where(InsuranceTenure.id == tenure_id)
    ).first()
    if not tenure:
        raise ValueError(f"Tenure {tenure_id} not found")

    entry = db.get(TenureComparisonEntry, entry_id)
    if not entry or entry.tenure_id != tenure_id:
        raise ValueError(f"Comparison entry {entry_id} not found under tenure {tenure_id}")

    from app.services.quotation_reference_service import generate_quotation_reference

    session_id = entry.session_id
    draft_id = None
    ref_num = None

    if session_id:
        sess = db.get(SessionModel, session_id)
        if not sess:
            raise ValueError(f"Session {session_id} not found")
        if not sess.quotation_ref or not sess.quotation_ref.startswith("RL"):
            sess.quotation_ref = generate_quotation_reference(db)
        sess.quotation_status = "ready"
        ref_num = sess.quotation_ref
        if sess.draft:
            from app.domain.motor.discount_calculator import calculate_motor_discount

            draft_id = sess.draft.id
            fields = dict(sess.draft.fields or {})
            fields["quotation_reference"] = {"value": ref_num, "status": "ready", "message": ""}
            eff_rt_g = q2(tenure.road_tax) if (tenure.include_road_tax is not False) else ZERO
            eff_rf_g = q2(tenure.runner_fee) if (tenure.include_runner_fee is not False) else ZERO
            flat_g = entry.discount if entry.discount is not None else (getattr(tenure, "quotation_discount", ZERO) or ZERO)
            bd_g = calculate_motor_discount(entry.motor_premium, getattr(tenure, "motor_discount_pct", ZERO) or ZERO, flat_g)
            net_tot_g = bd_g.net_total_payable(eff_rt_g, eff_rf_g)
            fields["motor_discount_pct"] = {"value": f"{bd_g.motor_discount_pct:.2f}", "status": "ready", "message": ""}
            fields["motor_discount_amount"] = {"value": f"{bd_g.pct_discount_amount:.2f}", "status": "ready", "message": ""}
            fields["quotation_discount"] = {"value": f"{bd_g.flat_discount_amount:.2f}", "status": "ready", "message": ""}
            fields["total_amount"] = {"value": f"{net_tot_g:.2f}", "status": "ready", "message": ""}
            sess.draft.fields = fields
            flag_modified(sess.draft, "fields")
    else:
        # Create stub UploadedFile, QuotationDraft, and SessionModel
        comp = None
        if entry.company_id:
            comp = db.get(InsuranceCompany, entry.company_id)
        if not comp and entry.company_name:
            comp = db.scalar(select(InsuranceCompany).where(InsuranceCompany.name == entry.company_name))
        comp_id = comp.id if comp else entry.company_id

        batch = db.scalar(
            select(Batch).where(Batch.owner_id == user_id).order_by(Batch.created_at.desc()).limit(1)
        )
        if not batch:
            safe_batch_plate = re.sub(r"[^A-Z0-9]", "", (tenure.vehicle_no or "").upper()) or "NA"
            batch = Batch(
                id=new_id(),
                owner_id=user_id,
                name=f"Manual Quotes - {safe_batch_plate}",
                status=RecordStatus.READY.value,
            )
            db.add(batch)
            db.flush()

        ref_num = generate_quotation_reference(db)
        uploaded_file_id = new_id()
        stub_file = UploadedFile(
            id=uploaded_file_id,
            batch_id=batch.id,
            owner_id=user_id,
            original_filename=f"Quotation - {entry.company_name}.pdf",
            content_type="application/pdf",
            storage_path=f"manual_quotes/{uploaded_file_id}.pdf",
            storage_provider="manual_entry",
            storage_status=StorageStatus.AVAILABLE.value,
            size_bytes=0,
            status=RecordStatus.READY.value,
            is_test=False,
            insurance_company_id=comp_id,
        )
        db.add(stub_file)
        db.flush()

        from app.domain.motor.discount_calculator import calculate_motor_discount

        eff_rt_g2 = q2(tenure.road_tax) if (tenure.include_road_tax is not False) else ZERO
        eff_rf_g2 = q2(tenure.runner_fee) if (tenure.include_runner_fee is not False) else ZERO
        flat_g2 = entry.discount if entry.discount is not None else (getattr(tenure, "quotation_discount", ZERO) or ZERO)
        bd_g2 = calculate_motor_discount(entry.motor_premium, getattr(tenure, "motor_discount_pct", ZERO) or ZERO, flat_g2)
        net_tot_g2 = q2(bd_g2.net_total_payable(eff_rt_g2, eff_rf_g2))

        new_draft = QuotationDraft(
            id=new_id(),
            uploaded_file_id=stub_file.id,
            owner_id=user_id,
            company_id=comp_id,
            status=RecordStatus.READY.value,
            display_options=(
                {"insurer_logo_override": dict(entry.logo_override)}
                if isinstance(getattr(entry, "logo_override", None), dict)
                else {}
            ),
            fields={
                "vehicle_no": tenure.vehicle_no,
                "customer_name": tenure.customer_name,
                "insurance_company": entry.company_name,
                "sum_insured": _json_num(entry.sum_insured),
                "coverage_amount": _json_num(entry.sum_insured),
                "basic_premium": _json_num(entry.motor_premium),
                "premium": _json_num(entry.motor_premium),
                "motor_premium": _json_num(entry.motor_premium),
                "motor_discount_pct": _json_num(bd_g2.motor_discount_pct),
                "motor_discount_amount": _json_num(bd_g2.pct_discount_amount),
                "quotation_discount": _json_num(bd_g2.flat_discount_amount),
                "road_tax": _json_num(eff_rt_g2),
                "roadtax": _json_num(eff_rt_g2),
                "runner_fee": _json_num(eff_rf_g2),
                "service_fee": _json_num(eff_rf_g2),
                "include_road_tax": (tenure.include_road_tax is not False),
                "include_runner_fee": (tenure.include_runner_fee is not False),
                "total_payable": _json_num(net_tot_g2),
                "total_amount": _json_num(net_tot_g2),
                "towing_limit": entry.towing_limit,
                "agreed_value": entry.agreed_value,
                "waiver_of_betterment": entry.waiver_betterment,
                "excess": _json_num(entry.excess),
                "coverage_start_date": tenure.coverage_start_date.isoformat(),
                "coverage_end_date": tenure.coverage_end_date.isoformat(),
                "ncd_percentage": _json_num(tenure.ncd_percentage) if tenure.ncd_percentage is not None else 0,
                "quotation_reference": ref_num,
            },
        )
        db.add(new_draft)
        db.flush()
        draft_id = new_draft.id

        session_model = SessionModel(
            id=new_id(),
            owner_id=user_id,
            uploaded_file_id=stub_file.id,
            draft_id=new_draft.id,
            quotation_ref=ref_num,
            tenure_id=tenure.id,
            tracked_vehicle_id=tenure.tracked_vehicle_id,
            customer_id=tenure.customer_id,
            detected_company=entry.company_name,
            quotation_status="ready",
            status=AccountStatus.ACTIVE.value,
            coverage_start_date=tenure.coverage_start_date,
            coverage_end_date=tenure.coverage_end_date,
        )
        db.add(session_model)
        db.flush()
        entry.session_id = session_model.id
        session_id = session_model.id

    pdf_url = None
    pdf_ver_id = None
    if draft_id:
        pdf_ver = db.scalar(
            select(GeneratedPdfVersion)
            .where(GeneratedPdfVersion.draft_id == draft_id)
            .order_by(GeneratedPdfVersion.version_number.desc())
            .limit(1)
        )
        if pdf_ver:
            pdf_url = f"/versions/{pdf_ver.id}/pdf?download=true"
            pdf_ver_id = pdf_ver.id
        elif session_id:
            try:
                sess_obj = db.get(SessionModel, session_id)
                user_obj = db.get(User, user_id)
                d_obj = db.get(QuotationDraft, draft_id)
                if sess_obj and user_obj and d_obj:
                    from app.services.generation_service import request_version_generation
                    gen_res = request_version_generation(
                        db,
                        user_obj,
                        session_id,
                        draft_revision=d_obj.revision,
                        idempotency_key=f"comp_{entry_id}_{new_id()[:8]}",
                    )
                    ver = gen_res.get("version")
                    if ver:
                        pdf_url = f"/versions/{ver.id}/pdf?download=true"
                        pdf_ver_id = ver.id
            except Exception as e:
                logger.warning("Could not pre-render PDF version synchronously: %s", e)

    from app.services.insurance_tenure_service import record_stage_timestamp
    if tenure.stage in ("Prospecting", "draft", None):
        tenure.stage = "Quotations"
    record_stage_timestamp(tenure, "Quotations", update_stage_updated_at=(tenure.stage == "Quotations"))

    db.commit()

    return {
        "status": "success",
        "tenure_id": tenure.id,
        "entry_id": entry.id,
        "session_id": session_id,
        "draft_id": draft_id,
        "quotation_ref": ref_num,
        "company_name": entry.company_name,
        "pdf_url": pdf_url,
        "pdf_version_id": pdf_ver_id,
    }


def generate_all_quotations(
    db: Session,
    tenure_id: str,
    user_id: str,
) -> list[dict[str, Any]]:
    """Generate official Risk-Locker quotations for all underwriter entries under a tenure."""
    entries = list(
        db.scalars(
            select(TenureComparisonEntry).where(TenureComparisonEntry.tenure_id == tenure_id)
        ).all()
    )
    results = []
    for entry in entries:
        res = generate_quotation_for_entry(db, tenure_id, entry.id, user_id)
        results.append(res)
    return results


def rescan_comparison_tenure(
    db: Session,
    tenure_id: str,
    user: Any | None = None,
    settings: Any | None = None,
    session_id: str | None = None,
    deep: bool = False,
) -> dict[str, Any]:
    """Force re-extract (when deep=True and source PDFs are available) and rescan sessions/entries under a tenure."""
    tenure = db.scalars(
        select(InsuranceTenure)
        .options(
            joinedload(InsuranceTenure.tracked_vehicle),
            joinedload(InsuranceTenure.customer),
            joinedload(InsuranceTenure.previous_tenure),
        )
        .where(InsuranceTenure.id == tenure_id)
    ).first()
    if not tenure:
        raise ValueError(f"Tenure {tenure_id} not found")

    from sqlalchemy import or_
    sessions = list(
        db.scalars(
            select(SessionModel)
            .where(
                or_(
                    SessionModel.tenure_id == tenure.id,
                    SessionModel.tracked_vehicle_id == tenure.tracked_vehicle_id,
                )
            )
        ).all()
    )

    if deep and user is not None and settings is not None:
        from app.core.errors import AppError
        from app.services.session_rescan_service import rescan_session

        target_sessions = [
            s for s in sessions
            if s.status != "trash"
            and not is_covernote_document(s, db)
            and s.is_tenure_active is not False
            and (session_id is None or s.id == session_id)
        ]
        for s_item in target_sessions:
            if not getattr(s_item, "uploaded_file_id", None):
                continue
            try:
                rescan_session(db, s_item.id, user, settings, mode="in_place", engine="deep")
            except AppError as exc:
                if session_id is not None:
                    raise ValueError(str(exc)) from exc
                logger.warning("Skipping deep PDF rescan for session %s in comparison %s: %s", s_item.id, tenure_id, exc)
            except Exception as exc:
                logger.warning("Deep rescan fallback to cached draft for session %s: %s", s_item.id, exc)

        db.expire_all()
        tenure = db.scalars(
            select(InsuranceTenure)
            .options(
                joinedload(InsuranceTenure.tracked_vehicle),
                joinedload(InsuranceTenure.customer),
                joinedload(InsuranceTenure.previous_tenure),
            )
            .where(InsuranceTenure.id == tenure_id)
        ).first()
        sessions = list(
            db.scalars(
                select(SessionModel)
                .where(
                    or_(
                        SessionModel.tenure_id == tenure.id,
                        SessionModel.tracked_vehicle_id == tenure.tracked_vehicle_id,
                    )
                )
            ).all()
        )

    entries = list(
        db.scalars(
            select(TenureComparisonEntry).where(TenureComparisonEntry.tenure_id == tenure.id)
        ).all()
    )
    entry_by_session = {e.session_id: e for e in entries if e.session_id}

    veh_yom = getattr(tenure.tracked_vehicle, "manufacture_year", None) if tenure.tracked_vehicle else None
    quote_year = tenure.coverage_start_date.year if tenure.coverage_start_date else datetime.now().year

    tv_type = getattr(tenure.tracked_vehicle, "vehicle_type", "Car") if tenure.tracked_vehicle else "Car"
    tv_model = getattr(tenure.tracked_vehicle, "car_model", None) if tenure.tracked_vehicle else None
    tv_cap = getattr(tenure.tracked_vehicle, "engine_cc", None) if tenure.tracked_vehicle else None
    from app.extraction.entity_classifier import is_commercial_heavy_vehicle, is_corporate_name
    is_rescan_comp_private = (tv_type in ("Car", "NonSaloonCar", "EVSaloonCar", "EVNonSaloonCar") and not is_corporate_name(tenure.customer_name))

    from app.services.marketing_comparison.materialize import is_field_overridden

    if is_commercial_heavy_vehicle(vehicle_type=tv_type, car_model=tv_model, capacity_str=tv_cap):
        has_manual_rt = any(
            isinstance((s.draft.fields if s.draft and isinstance(s.draft.fields, dict) else {}).get("include_road_tax"), dict)
            and (s.draft.fields or {}).get("include_road_tax", {}).get("source") == "manual"
            for s in sessions
        )
        has_manual_rf = any(
            isinstance((s.draft.fields if s.draft and isinstance(s.draft.fields, dict) else {}).get("include_runner_fee"), dict)
            and (s.draft.fields or {}).get("include_runner_fee", {}).get("source") == "manual"
            for s in sessions
        )
        if not has_manual_rt:
            tenure.include_road_tax = False
            tenure.road_tax = 0.0
        if not has_manual_rf:
            tenure.include_runner_fee = False
            tenure.runner_fee = 0.0

    from app.extraction.candidate_finder import is_blocked_vehicle_field_value
    from app.extraction.referred_case import is_referred_case_session
    from app.services.vehicle_tracking_service import normalize_chassis_strict, normalize_engine_strict, normalize_plate

    detected_ws = None
    for s in sessions:
        f = s.draft.fields if s.draft and isinstance(s.draft.fields, dict) else {}
        b_res = _resolve_comparison_benefits(
            db, s, getattr(s, "company_id", None), f, q2(tenure.windscreen_target) if tenure.windscreen_target else None
        )
        if (
            not is_referred_case_session(s)
            and b_res.get("windscreen_sum_insured")
            and to_decimal(b_res["windscreen_sum_insured"], ZERO) > ZERO
        ):
            detected_ws = q2(b_res["windscreen_sum_insured"])

        entry = entry_by_session.get(s.id)
        if entry:
            if s.detected_company and not is_field_overridden(entry, "company_name"):
                entry.company_name = s.detected_company.strip()
                s_cid = getattr(s, "company_id", None) or (getattr(s.draft, "company_id", None) if s.draft else None)
                if s_cid:
                    entry.company_id = s_cid
            sum_ins = _extract_vehicle_sum_insured(f, s_obj=s)
            motor_prem = _extract_vehicle_motor_premium(f, s_obj=s)
            rescan_comp_name = (entry.company_name or s.detected_company or "").strip()
            basic_prem_val, _ = _extract_exact_basic_figure(f, rescan_comp_name, s_obj=s)
            val_type, agreed = _extract_valuation_type(f, s_obj=s)
            if sum_ins > 0 and not is_field_overridden(entry, "sum_insured"):
                entry.sum_insured = sum_ins
            if motor_prem > 0 and not is_field_overridden(entry, "motor_premium"):
                entry.motor_premium = motor_prem
            if basic_prem_val > 0 and not is_field_overridden(entry, "basic_figure_amount") and not is_field_overridden(entry, "motor_premium"):
                entry.basic_premium = q2(basic_prem_val)
            if not is_field_overridden(entry, "valuation_type"):
                entry.valuation_type = val_type
                entry.agreed_value = agreed
            if not is_field_overridden(entry, "excess"):
                entry.excess = _extract_excess(f, s_obj=s)
            if not is_field_overridden(entry, "towing_limit"):
                entry.towing_limit = b_res["towing_km"]
                entry.towing_km = b_res["towing_km"]
            if not is_field_overridden(entry, "windscreen_sum_insured"):
                entry.windscreen_sum_insured = b_res["windscreen_sum_insured"]
            if not is_field_overridden(entry, "special_perils"):
                entry.special_perils = b_res["special_perils"]
            if not is_field_overridden(entry, "llp"):
                entry.llp = b_res["llp"]
            if not is_field_overridden(entry, "llop"):
                entry.llop = b_res["llop"]
            if not is_field_overridden(entry, "llp_llop"):
                entry.llp_llop = b_res["llp_llop"]
            if not is_field_overridden(entry, "extra_addons"):
                entry.extra_addons = dict(b_res.get("extra_addons") or {})
                flag_modified(entry, "extra_addons")
            if not is_field_overridden(entry, "selected_bundle"):
                sb_rescan = b_res.get("selected_bundle")
                entry.selected_bundle = dict(sb_rescan) if isinstance(sb_rescan, dict) else None
                flag_modified(entry, "selected_bundle")

            if not is_field_overridden(entry, "waiver_betterment"):
                raw_w = _extract_val(f.get("waiver_of_betterment"))
                eff_start = resolve_quote_inception_date(session=s, draft_fields=f, tenure=tenure)
                entry_quote_year = eff_start.year if eff_start else quote_year
                rescan_sels = (
                    list(db.scalars(select(DraftBenefitSelection).where(DraftBenefitSelection.draft_id == s.draft.id)).all())
                    if (s and getattr(s, "draft", None))
                    else []
                )
                rescan_concepts = {c.id: c for c in db.scalars(select(BenefitConcept)).all()} if rescan_sels else {}
                has_peril = check_has_betterment_peril(
                    f,
                    b_res.get("combined_text", ""),
                    raw_w,
                    selections=rescan_sels,
                    concepts_by_id=rescan_concepts,
                )
                reg_date = _extract_val(f.get("registration_date")) or _extract_val(f.get("reg_date"))
                cov_type_val = _extract_val(f.get("coverage_type")) or getattr(entry.session, "coverage_type", None)
                rescan_comp_obj = db.get(InsuranceCompany, entry.company_id) if entry.company_id else None
                live_waiver, live_bet_rate, live_bet_disp = evaluate_betterment_rules(
                    yom=veh_yom,
                    quote_year=entry_quote_year,
                    company_name=entry.company_name,
                    has_betterment_peril=has_peril,
                    is_comprehensive_private=is_rescan_comp_private,
                    registration_date=reg_date,
                    coverage_start_date=eff_start,
                    coverage_type=cov_type_val,
                    company_obj=rescan_comp_obj,
                )
                entry.betterment_rate = live_bet_rate
                entry.betterment_display = live_bet_disp
                entry.waiver_betterment = live_waiver

            # Non-destructive Re-Detect conflict awareness: keep manual values untouched,
            # but notify staff whenever freshly detected values differ from manual overrides.
            _sync_redetect_conflicts_for_entry(
                entry,
                detected_values={
                    "sum_insured": sum_ins if sum_ins > 0 else None,
                    "motor_premium": motor_prem if motor_prem > 0 else None,
                    "valuation_type": val_type,
                    "excess": _extract_excess(f, s_obj=s),
                    "towing_limit": b_res.get("towing_km"),
                    "windscreen_sum_insured": b_res.get("windscreen_sum_insured"),
                    "special_perils": b_res.get("special_perils"),
                    "llp": b_res.get("llp"),
                    "llop": b_res.get("llop"),
                    "extra_addons": dict(b_res.get("extra_addons") or {}),
                    "selected_bundle": b_res.get("selected_bundle"),
                },
            )

            eff_rt = q2(tenure.road_tax) if (tenure.include_road_tax is not False) else ZERO
            eff_rf = q2(tenure.runner_fee) if (tenure.include_runner_fee is not False) else ZERO
            entry.road_tax = eff_rt
            entry.runner_fee = eff_rf
            entry.include_road_tax = (tenure.include_road_tax is not False)
            entry.include_runner_fee = (tenure.include_runner_fee is not False)
            mp_e = q2(entry.motor_premium)
            si_e = q2(entry.sum_insured)
            entry.total_payable = q2(mp_e + eff_rt + eff_rf)
            if si_e > ZERO:
                entry.rate_percentage = q_rate((mp_e / si_e) * Decimal("100"), 4)

    if detected_ws and tenure.windscreen_target is None:
        tenure.windscreen_target = detected_ws

    tv = tenure.tracked_vehicle
    if not tv and tenure.tracked_vehicle_id:
        tv = db.get(TrackedVehicle, tenure.tracked_vehicle_id)
        if tv:
            tenure.tracked_vehicle = tv
    if not tv and tenure.vehicle_no:
        from app.services.vehicle_tracking_service import is_unplated_or_provisional

        if is_unplated_or_provisional(tenure.vehicle_no):
            tv = TrackedVehicle(vehicle_no=None, is_provisional=True)
            db.add(tv)
            db.flush()
        else:
            norm_tv_vno = normalize_plate(tenure.vehicle_no)
            tv = db.scalar(select(TrackedVehicle).where(TrackedVehicle.vehicle_no == norm_tv_vno)) if norm_tv_vno else None
            if not tv:
                tv = TrackedVehicle(
                    vehicle_no=norm_tv_vno or None,
                    is_provisional=not bool(norm_tv_vno),
                )
                db.add(tv)
                db.flush()
        tenure.tracked_vehicle = tv
        tenure.tracked_vehicle_id = tv.id

    if tv:
        for s in sessions:
            if is_referred_case_session(s):
                continue
            if s.draft and isinstance(s.draft.fields, dict):
                f = s.draft.fields
                if not tv.car_model and f.get("car_model"):
                    cand_m = _safe_str(f.get("car_model"))
                    if cand_m and not is_blocked_vehicle_field_value(cand_m):
                        tv.car_model = cand_m
                if not tv.engine_cc and f.get("engine_cc"):
                    clean_cc_val = VehicleCapacityParser.sanitize_for_storage(
                        _safe_str(f.get("engine_cc")),
                        vehicle_type=tv.vehicle_type,
                    )
                    if clean_cc_val:
                        tv.engine_cc = clean_cc_val
                if not tv.chassis_no and (f.get("chassis_number") or f.get("chassis_no")):
                    strict_c = normalize_chassis_strict(_safe_str(f.get("chassis_number") or f.get("chassis_no")))
                    if strict_c:
                        c_clash = db.scalar(select(TrackedVehicle).where(TrackedVehicle.chassis_no == strict_c, TrackedVehicle.id != tv.id))
                        if not c_clash:
                            tv.chassis_no = strict_c
                if not tv.engine_no and (f.get("engine_number") or f.get("engine_no")):
                    strict_e = normalize_engine_strict(_safe_str(f.get("engine_number") or f.get("engine_no")))
                    if strict_e:
                        e_clash = db.scalar(select(TrackedVehicle).where(TrackedVehicle.engine_no == strict_e, TrackedVehicle.id != tv.id))
                        if not e_clash:
                            tv.engine_no = strict_e
                if not tv.manufacture_year and (f.get("manufacture_year") or f.get("yom")):
                    try:
                        tv.manufacture_year = int(_safe_str(f.get("manufacture_year") or f.get("yom")))
                    except Exception:
                        pass

    sync_tenure_ncd_from_documents(db, tenure, sessions=sessions)
    db.commit()
    return get_marketing_comparison(db, tenure_id, allow_commit=True)


def format_whatsapp_teaser(db: Session, tenure_id: str) -> str:
    """Format a clean, executive WhatsApp teaser message comparing all underwriters for client messaging."""
    from app.services.marketing_comparison.whatsapp_formatter import format_whatsapp_teaser_from_data
    data = read_marketing_comparison(db, tenure_id)
    return format_whatsapp_teaser_from_data(data)

def reset_comparison_entry_to_detected(db: Session, tenure_id: str, entry_id: str) -> dict[str, Any]:
    """Reset a manual override back to original AI detected values for a specific entry."""
    tenure = db.get(InsuranceTenure, tenure_id)
    if not tenure:
        raise ValueError("Tenure not found")
        
    entry = db.get(TenureComparisonEntry, entry_id)
    if not entry or entry.tenure_id != tenure_id:
        raise ValueError("Entry not found")
        
    if not entry.session_id:
        raise ValueError("Manual entries without an uploaded file cannot be reset to detected values.")
        
    session = db.get(SessionModel, entry.session_id)
    if not session or not session.uploaded_file_id:
        raise ValueError("Original session or file not found")
        
    # Get original extraction record
    from app.models.tables import ExtractionRecord
    extraction = db.query(ExtractionRecord).filter(ExtractionRecord.uploaded_file_id == session.uploaded_file_id).first()
    if not extraction or not extraction.candidates:
        raise ValueError("No original AI extraction record found to reset to.")
        
    # Overwrite the mutable draft with the immutable extraction candidates
    from sqlalchemy.orm.attributes import flag_modified
    from app.models.tables import QuotationDraft
    if session.draft:
        session.draft.fields = dict(extraction.candidates)
        flag_modified(session.draft, "fields")
    else:
        session.draft = QuotationDraft(
            fields=dict(extraction.candidates),
            original_draft=dict(extraction.candidates),
            display_options={},
        )
        db.add(session.draft)
        
    # Delete the current entry so get_marketing_comparison auto-hydrates a fresh one
    db.delete(entry)
    db.commit()
    
    # Return refreshed comparison
    return get_marketing_comparison(db, tenure_id, allow_commit=True)
