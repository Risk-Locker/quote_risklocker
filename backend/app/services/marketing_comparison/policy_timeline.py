"""Unified Multi-Year Policy Timeline & YoY Delta Engine.

Resolves the complete active vehicle tenure chain (Previous <- Current -> Future),
constructs canonical Policy Card payloads using strict Cover-Note-over-Quotation
priority, and computes adjacent year-over-year financial and coverage deltas.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Literal

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.domain.motor.currency_rounding import (
    apply_bnm_cash_rounding,
    apply_whole_ringgit_rounding,
)
from app.domain.motor.discount_calculator import calculate_motor_discount
from app.domain.quote_sync_engine import resolve_session_company_id
from app.models.tables import (
    DraftBenefitSelection,
    InsuranceCompany,
    InsuranceTenure,
    Session as SessionModel,
    TenureComparisonEntry,
    TrackedVehicle,
)
from app.services.marketing_comparison.benefits_extractor import (
    _extract_excess,
    _extract_ncd_from_draft,
    _extract_val,
    _extract_valuation_type,
    _extract_vehicle_motor_premium,
    _extract_vehicle_sum_insured,
    _extract_vehicle_year_from_draft,
    _resolve_comparison_benefits,
    _safe_str,
)
from app.services.marketing_comparison.covernote_classifier import is_covernote_document
from app.services.marketing_comparison.dynamic_addons import DYNAMIC_ADDON_DEFINITIONS
from app.services.marketing_comparison.ncd_evaluator import (
    check_has_betterment_peril,
    evaluate_betterment_rules,
    format_betterment_waiver_display,
    normalize_betterment_display,
)
from app.services.marketing_comparison.special_perils import is_special_perils_value_included

_ADDON_LABELS: dict[str, str] = {d["key"]: d["label"] for d in DYNAMIC_ADDON_DEFINITIONS}
_CORE_PERIL_LABELS: dict[str, str] = {
    "WINDSCREEN": "Windscreen",
    "FLOOD": "Special Perils",
    "LLP": "LLP",
    "LLOP": "LLOP",
    "BETTERMENT": "Betterment Waiver",
    "TOWING": "Towing",
    "PA": "Personal Accident",
    "CART": "CART",
    "KEY CARE": "Key Care",
    "NCD RELIEF": "NCD Relief",
    "ALL DRIVERS": "All Drivers",
}


def _dt_utc(dt: datetime | None) -> datetime:
    if dt is None:
        return datetime.min.replace(tzinfo=timezone.utc)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _format_period(start_dt: datetime | None, end_dt: datetime | None, fallback_year: int) -> str:
    if start_dt and end_dt:
        return f"{start_dt.strftime('%d/%m/%Y')} - {end_dt.strftime('%d/%m/%Y')}"
    if start_dt:
        return start_dt.strftime("%d/%m/%Y")
    return str(fallback_year)


def resolve_vehicle_tenure_chain(
    db: Session,
    current_tenure: InsuranceTenure,
) -> tuple[list[InsuranceTenure], list[InsuranceTenure]]:
    """Resolve all active tenures for the same vehicle split into (previous_closest_first, future_closest_first)."""
    match_clauses: list[Any] = []
    if getattr(current_tenure, "tenure_chain_id", None):
        match_clauses.append(InsuranceTenure.tenure_chain_id == current_tenure.tenure_chain_id)
    if getattr(current_tenure, "tracked_vehicle_id", None):
        match_clauses.append(InsuranceTenure.tracked_vehicle_id == current_tenure.tracked_vehicle_id)
    veh_no = str(getattr(current_tenure, "vehicle_no", "") or "").strip()
    if veh_no and veh_no.upper() != "N/A":
        match_clauses.append(InsuranceTenure.vehicle_no == veh_no)

    tv = getattr(current_tenure, "tracked_vehicle", None)
    curr_chassis = getattr(tv, "chassis_no", None) if tv else None
    if curr_chassis:
        matching_veh_ids = list(
            db.scalars(select(TrackedVehicle.id).where(TrackedVehicle.chassis_no == curr_chassis)).all()
        )
        if matching_veh_ids:
            match_clauses.append(InsuranceTenure.tracked_vehicle_id.in_(matching_veh_ids))

    candidates: dict[str, InsuranceTenure] = {current_tenure.id: current_tenure}
    if match_clauses:
        rows = list(
            db.scalars(
                select(InsuranceTenure)
                .options(
                    joinedload(InsuranceTenure.tracked_vehicle),
                    joinedload(InsuranceTenure.winning_company),
                )
                .where(
                    or_(*match_clauses),
                    InsuranceTenure.is_discarded.is_(False),
                    InsuranceTenure.deleted_at.is_(None),
                )
            ).all()
        )
        for row in rows:
            candidates[row.id] = row

    # Walk direct previous_tenure_id links upward & downward to catch plate renames without chain IDs
    ancestor_ids: set[str] = set()
    cursor = current_tenure
    seen_walk: set[str] = {current_tenure.id}
    while getattr(cursor, "previous_tenure_id", None):
        pid = cursor.previous_tenure_id
        if not pid or pid in seen_walk:
            break
        seen_walk.add(pid)
        parent = candidates.get(pid) or db.scalars(
            select(InsuranceTenure)
            .options(joinedload(InsuranceTenure.tracked_vehicle), joinedload(InsuranceTenure.winning_company))
            .where(
                InsuranceTenure.id == pid,
                InsuranceTenure.is_discarded.is_(False),
                InsuranceTenure.deleted_at.is_(None),
            )
        ).first()
        if not parent:
            break
        candidates[parent.id] = parent
        ancestor_ids.add(parent.id)
        cursor = parent

    descendant_ids: set[str] = set()
    frontier = [current_tenure.id]
    while frontier:
        children = list(
            db.scalars(
                select(InsuranceTenure)
                .options(joinedload(InsuranceTenure.tracked_vehicle), joinedload(InsuranceTenure.winning_company))
                .where(
                    InsuranceTenure.previous_tenure_id.in_(frontier),
                    InsuranceTenure.is_discarded.is_(False),
                    InsuranceTenure.deleted_at.is_(None),
                )
            ).all()
        )
        next_frontier: list[str] = []
        for ch in children:
            if ch.id not in seen_walk:
                seen_walk.add(ch.id)
                candidates[ch.id] = ch
                descendant_ids.add(ch.id)
                next_frontier.append(ch.id)
        frontier = next_frontier

    curr_start = _dt_utc(current_tenure.coverage_start_date)
    curr_end = _dt_utc(current_tenure.coverage_end_date) if current_tenure.coverage_end_date else None
    curr_year = current_tenure.coverage_start_date.year if current_tenure.coverage_start_date else None
    curr_created = _dt_utc(getattr(current_tenure, "created_at", None))
    previous_list: list[InsuranceTenure] = []
    future_list: list[InsuranceTenure] = []

    for tid, t in candidates.items():
        if tid == current_tenure.id:
            continue
        t_start = _dt_utc(t.coverage_start_date)
        t_end = _dt_utc(t.coverage_end_date) if t.coverage_end_date else None
        t_year = t.coverage_start_date.year if t.coverage_start_date else None
        if tid in ancestor_ids:
            previous_list.append(t)
        elif tid in descendant_ids:
            future_list.append(t)
        elif t_start < curr_start:
            # Exclude unlinked overlapping same-year abandoned quotes (only keep prior calendar years or non-overlapping ended terms)
            if curr_year is not None and t_year == curr_year and (t_end is None or t_end > curr_start):
                continue
            previous_list.append(t)
        elif t_start > curr_start:
            if curr_year is not None and t_year == curr_year and (curr_end is None or t_start < curr_end):
                continue
            future_list.append(t)
        else:
            continue

    previous_list.sort(key=lambda t: (_dt_utc(t.coverage_start_date), _dt_utc(getattr(t, "created_at", None))), reverse=True)
    future_list.sort(key=lambda t: (_dt_utc(t.coverage_start_date), _dt_utc(getattr(t, "created_at", None))))
    return previous_list, future_list


def _evaluate_session_betterment(
    db: Session,
    *,
    target_tenure: InsuranceTenure,
    sess: SessionModel | None,
    f: dict[str, Any],
    company_name: str,
    company_id: str | None,
    combined_text: str,
    is_comp_private: bool,
    prefetched: dict[str, Any] | None = None,
) -> tuple[bool, float | None, str, bool]:
    all_sels: list[DraftBenefitSelection] = []
    concepts: dict[str, Any] = {}
    comp_obj = None
    if sess and sess.draft_id:
        if prefetched is not None:
            all_sels = list(prefetched.get("all_selections_by_draft", {}).get(sess.draft_id, ()))
            concepts = prefetched.get("concepts_by_id", {})
            comp_obj = prefetched.get("companies_by_id", {}).get(company_id) if company_id else None
        else:
            all_sels = list(db.scalars(select(DraftBenefitSelection).where(DraftBenefitSelection.draft_id == sess.draft_id)).all())
    if comp_obj is None and company_id:
        comp_obj = db.get(InsuranceCompany, company_id)

    bet_active = any(
        getattr(sel, "state", None) == "current"
        and "betterment"
        in f"{getattr(sel, 'selection_key', '') or ''} {getattr(sel, 'label_override', '') or ''} {getattr(concepts.get(getattr(sel, 'concept_id', None)), 'concept_key', '') or ''} {getattr(concepts.get(getattr(sel, 'concept_id', None)), 'label', '') or ''}".lower()
        for sel in all_sels
    )
    bet_inactive = any(
        getattr(sel, "state", None) in ("removed", "available_addon")
        and "betterment"
        in f"{getattr(sel, 'selection_key', '') or ''} {getattr(sel, 'label_override', '') or ''} {getattr(concepts.get(getattr(sel, 'concept_id', None)), 'concept_key', '') or ''} {getattr(concepts.get(getattr(sel, 'concept_id', None)), 'label', '') or ''}".lower()
        for sel in all_sels
    )

    raw_rate = _extract_val(f.get("betterment_rate"))
    rate_manual = isinstance(f.get("betterment_rate"), dict) and f["betterment_rate"].get("status") == "manual_override" and raw_rate not in (None, "")
    raw_w = _extract_val(f.get("waiver_of_betterment"))
    w_manual = isinstance(f.get("waiver_of_betterment"), dict) and f["waiver_of_betterment"].get("status") == "manual_override"

    tv = getattr(target_tenure, "tracked_vehicle", None)
    yom = getattr(tv, "manufacture_year", None) if tv else None
    if not yom:
        yom = _extract_vehicle_year_from_draft(f)
    q_yr = (
        (sess.coverage_start_date if sess and sess.coverage_start_date else None)
        or target_tenure.coverage_start_date
        or datetime.now(timezone.utc)
    ).year
    reg_date = _extract_val(f.get("registration_date")) or _extract_val(f.get("reg_date"))
    cov_type = _extract_val(f.get("coverage_type")) or (getattr(sess, "coverage_type", None) if sess else None)

    waiver_bet = False
    bet_rate: float | None = None
    bet_disp = "No"
    if rate_manual:
        try:
            bet_rate = round(float(str(raw_rate).strip()), 2)
            waiver_bet = bet_rate == 0.0
            bet_disp = format_betterment_waiver_display(waiver_bet, bet_rate)
        except (TypeError, ValueError):
            rate_manual = False

    if not rate_manual:
        if w_manual:
            raw_w_l = str(raw_w or "").strip().lower()
            if raw_w_l == "included":
                waiver_bet = True
                bet_rate = 0.0
                bet_disp = "Yes (0%)"
            elif raw_w_l == "no":
                waiver_bet = False
                bet_rate = None
                bet_disp = "No"
            else:
                _, bet_rate, bet_disp = evaluate_betterment_rules(
                    yom=yom,
                    quote_year=q_yr,
                    company_name=company_name,
                    has_betterment_peril=False,
                    is_comprehensive_private=is_comp_private,
                    registration_date=reg_date,
                    coverage_start_date=(sess.coverage_start_date if sess else None) or target_tenure.coverage_start_date,
                    coverage_type=cov_type,
                    company_obj=comp_obj,
                )
        else:
            has_peril = True if bet_active else (False if bet_inactive else check_has_betterment_peril(f, combined_text, raw_w))
            waiver_bet, bet_rate, bet_disp = evaluate_betterment_rules(
                yom=yom,
                quote_year=q_yr,
                company_name=company_name,
                has_betterment_peril=has_peril,
                is_comprehensive_private=is_comp_private,
                registration_date=reg_date,
                coverage_start_date=(sess.coverage_start_date if sess else None) or target_tenure.coverage_start_date,
                coverage_type=cov_type,
                company_obj=comp_obj,
            )

    bet_disp = normalize_betterment_display(bet_disp, waiver_bet, bet_rate)
    return waiver_bet, bet_rate, bet_disp, not (rate_manual or w_manual)


def build_tenure_policy_card(
    db: Session,
    target_tenure: InsuranceTenure,
    *,
    role: Literal["previous", "current", "future"],
    step_offset: int,
    prefetched: dict[str, Any] | None = None,
    sessions_override: list[SessionModel] | None = None,
    is_comp_private: bool = True,
    raw_road_tax_override: float | None = None,
    raw_runner_fee_override: float | None = None,
    include_road_tax_override: bool | None = None,
    include_runner_fee_override: bool | None = None,
) -> dict[str, Any]:
    """Build a canonical Policy Card dict using strict Cover Note > Quotation > Ledger priority."""
    if sessions_override is not None:
        tenure_sessions = list(sessions_override)
    else:
        tenure_sessions = list(
            db.scalars(
                select(SessionModel)
                .options(selectinload(SessionModel.draft), selectinload(SessionModel.uploaded_file))
                .where(SessionModel.tenure_id == target_tenure.id, SessionModel.status != "trash")
                .order_by(SessionModel.created_at.desc())
            ).all()
        )
    sess_map = {s.id: s for s in tenure_sessions}

    # 1. Self-heal Cover Note session lookup
    cn_sess: SessionModel | None = None
    if target_tenure.covernote_session_id:
        cand = sess_map.get(target_tenure.covernote_session_id) or db.get(SessionModel, target_tenure.covernote_session_id)
        if cand and cand.status != "trash" and cand.tenure_id == target_tenure.id and getattr(cand, "document_type", "") != "unlinked_covernote":
            cn_sess = cand
    if cn_sess is None:
        for s in tenure_sessions:
            if is_covernote_document(s, db) and getattr(s, "document_type", "") != "unlinked_covernote":
                cn_sess = s
                break

    # 2. Load comparison entries & active quotation count
    entries = list(
        db.scalars(
            select(TenureComparisonEntry)
            .where(TenureComparisonEntry.tenure_id == target_tenure.id)
            .order_by(TenureComparisonEntry.is_recommended.desc(), TenureComparisonEntry.total_payable.asc())
        ).all()
    )
    best_entry = entries[0] if entries else None
    quote_sessions = [
        s for s in tenure_sessions
        if not is_covernote_document(s, db) and getattr(s, "is_tenure_active", True) is not False
    ]
    quote_count = max(len([e for e in entries if not getattr(e, "is_hidden", False)]), len(quote_sessions))

    active_sess: SessionModel | None = cn_sess
    source_kind: str = "empty_shell"
    if cn_sess is not None:
        source_kind = "covernote"
    elif best_entry is not None:
        source_kind = "quotation"
        if best_entry.session_id:
            active_sess = sess_map.get(best_entry.session_id) or db.get(SessionModel, best_entry.session_id)
    elif quote_sessions:
        source_kind = "quotation"
        active_sess = quote_sessions[0]
    elif (
        target_tenure.won_premium is not None
        or target_tenure.winning_company_id is not None
        or bool(target_tenure.policy_number)
    ):
        source_kind = "manual_ledger"

    f = active_sess.draft.fields if (active_sess and active_sess.draft and isinstance(active_sess.draft.fields, dict)) else {}
    company_id = (
        (resolve_session_company_id(active_sess, best_entry if source_kind == "quotation" else None) if active_sess else None)
        or (best_entry.company_id if (source_kind == "quotation" and best_entry) else None)
        or target_tenure.winning_company_id
    )
    company_name = (
        (active_sess.detected_company if active_sess and active_sess.detected_company else None)
        or (best_entry.company_name if (source_kind == "quotation" and best_entry and best_entry.company_name) else None)
        or (target_tenure.winning_company.name if target_tenure.winning_company else None)
    )
    if not company_name and source_kind == "covernote" and active_sess and active_sess.uploaded_file:
        company_name = active_sess.uploaded_file.original_filename or "Issued Policy"

    raw_rt = float(raw_road_tax_override if raw_road_tax_override is not None else (best_entry.road_tax if (source_kind == "quotation" and best_entry and best_entry.road_tax is not None) else (target_tenure.road_tax or 0.0)))
    raw_rf = float(raw_runner_fee_override if raw_runner_fee_override is not None else (best_entry.runner_fee if (source_kind == "quotation" and best_entry and best_entry.runner_fee is not None) else (target_tenure.runner_fee or 0.0)))
    inc_rt = include_road_tax_override if include_road_tax_override is not None else (target_tenure.include_road_tax is not False)
    inc_rf = include_runner_fee_override if include_runner_fee_override is not None else (target_tenure.include_runner_fee is not False)
    eff_rt = raw_rt if inc_rt else 0.0
    eff_rf = raw_rf if inc_rf else 0.0

    # Resolve Sum Insured, Valuation Type, Motor Premium, Excess
    if source_kind == "covernote":
        sum_insured = _extract_vehicle_sum_insured(f, s_obj=active_sess)
        motor_prem = _extract_vehicle_motor_premium(f)
        val_type, agreed_val = _extract_valuation_type(f, s_obj=active_sess)
        excess = _extract_excess(f, s_obj=active_sess)
    elif source_kind == "quotation" and best_entry is not None:
        sum_insured = float(best_entry.sum_insured or 0.0) or _extract_vehicle_sum_insured(f, s_obj=active_sess)
        motor_prem = float(best_entry.motor_premium or 0.0) or _extract_vehicle_motor_premium(f)
        val_type = best_entry.valuation_type or "market_value"
        agreed_val = bool(best_entry.agreed_value)
        excess = float(best_entry.excess) if best_entry.excess is not None else _extract_excess(f, s_obj=active_sess)
    else:
        sum_insured = _extract_vehicle_sum_insured(f, s_obj=active_sess) if f else 0.0
        motor_prem = _extract_vehicle_motor_premium(f) if f else 0.0
        val_type, agreed_val = _extract_valuation_type(f, s_obj=active_sess) if f else ("market_value", False)
        excess = _extract_excess(f, s_obj=active_sess) if f else None

    manual_ledger_only = False
    if motor_prem <= 0.0 and target_tenure.won_premium is not None and float(target_tenure.won_premium) > 0.0:
        if source_kind == "manual_ledger":
            motor_prem = float(target_tenure.won_premium)
            manual_ledger_only = True
        else:
            motor_prem = max(0.0, round(float(target_tenure.won_premium) - eff_rt - eff_rf, 2))

    disc_bd = calculate_motor_discount(
        motor_prem,
        getattr(target_tenure, "motor_discount_pct", 0.0) or 0.0,
        getattr(target_tenure, "quotation_discount", 0.0) or 0.0,
    )
    net_motor_prem = float(disc_bd.net_motor_premium)
    if manual_ledger_only and target_tenure.won_premium is not None:
        gross_tot = float(target_tenure.won_premium)
        net_tot = gross_tot
    else:
        gross_tot = round(motor_prem + eff_rt + eff_rf, 2)
        net_tot = float(disc_bd.net_total_payable(eff_rt, eff_rf))

    bnm_motor = float(apply_bnm_cash_rounding(motor_prem))
    whole_motor = float(apply_whole_ringgit_rounding(motor_prem))
    bnm_net_motor = float(apply_bnm_cash_rounding(net_motor_prem))
    whole_net_motor = float(apply_whole_ringgit_rounding(net_motor_prem))
    bnm_tot = float(apply_bnm_cash_rounding(gross_tot))
    whole_tot = float(apply_whole_ringgit_rounding(gross_tot))
    bnm_net_tot = float(apply_bnm_cash_rounding(net_tot))
    whole_net_tot = float(apply_whole_ringgit_rounding(net_tot))

    # Resolve Benefits, Perils, Add-ons & Betterment
    b_res: dict[str, Any] = {}
    if active_sess is not None:
        b_res = _resolve_comparison_benefits(
            db,
            active_sess,
            company_id,
            f,
            float(target_tenure.windscreen_target) if target_tenure.windscreen_target else None,
            prefetched=prefetched,
        )

    if source_kind == "quotation" and best_entry is not None:
        windscreen = float(best_entry.windscreen_sum_insured) if best_entry.windscreen_sum_insured else b_res.get("windscreen_sum_insured")
        towing = (best_entry.towing_km or best_entry.towing_limit) or b_res.get("towing_km")
        special_perils = best_entry.special_perils if best_entry.special_perils is not None else b_res.get("special_perils")
        llp = best_entry.llp if best_entry.llp is not None else b_res.get("llp")
        llop = best_entry.llop if best_entry.llop is not None else b_res.get("llop")
        llp_llop = best_entry.llp_llop if best_entry.llp_llop is not None else b_res.get("llp_llop")
        extra_addons = dict(best_entry.extra_addons or {}) or dict(b_res.get("extra_addons") or {})
        waiver_bet = bool(best_entry.waiver_betterment)
        bet_rate = float(best_entry.betterment_rate) if best_entry.betterment_rate is not None else None
        bet_disp = normalize_betterment_display(best_entry.betterment_display, waiver_bet, bet_rate)
        bet_is_auto = True
        rate_pct = float(best_entry.rate_percentage) if best_entry.rate_percentage is not None else None
    else:
        windscreen = b_res.get("windscreen_sum_insured")
        towing = b_res.get("towing_km")
        special_perils = b_res.get("special_perils")
        llp = b_res.get("llp")
        llop = b_res.get("llop")
        llp_llop = b_res.get("llp_llop")
        extra_addons = dict(b_res.get("extra_addons") or {})
        if active_sess is not None:
            waiver_bet, bet_rate, bet_disp, bet_is_auto = _evaluate_session_betterment(
                db,
                target_tenure=target_tenure,
                sess=active_sess,
                f=f,
                company_name=company_name or "",
                company_id=company_id,
                combined_text=b_res.get("combined_text", ""),
                is_comp_private=is_comp_private,
                prefetched=prefetched,
            )
        else:
            waiver_bet, bet_rate, bet_disp, bet_is_auto = (False, None, "", True)
        rate_pct = round((motor_prem / sum_insured) * 100, 4) if (sum_insured > 0 and motor_prem > 0) else None

    canonical_perils = list(b_res.get("canonical_perils") or [])
    raw_perils_fmt = b_res.get("canonical_perils_formatted") or ", ".join(canonical_perils)
    cov_type_str = str(_extract_val(f.get("coverage_type")) or (getattr(active_sess, "coverage_type", None) if active_sess else "") or "").lower()
    is_non_comp_cov = any(k in cov_type_str for k in ("third party", "tpo", "tpft"))
    if source_kind == "covernote":
        if not raw_perils_fmt:
            canonical_perils_fmt = "Standard Comprehensive Policy"
        elif "comprehensive" not in raw_perils_fmt.lower() and not is_non_comp_cov:
            canonical_perils_fmt = f"Comprehensive · {raw_perils_fmt}"
        else:
            canonical_perils_fmt = raw_perils_fmt
    else:
        canonical_perils_fmt = raw_perils_fmt
    ncd_pct = (
        float(target_tenure.ncd_percentage)
        if target_tenure.ncd_percentage is not None
        else (_extract_ncd_from_draft(f, s_obj=active_sess) if f else None)
    )

    s_date = (active_sess.coverage_start_date if active_sess and active_sess.coverage_start_date else None) or target_tenure.coverage_start_date
    e_date = (active_sess.coverage_end_date if active_sess and active_sess.coverage_end_date else None) or target_tenure.coverage_end_date
    fallback_yr = s_date.year if s_date else datetime.now(timezone.utc).year
    period_str = _format_period(s_date, e_date, fallback_yr)
    tv = getattr(target_tenure, "tracked_vehicle", None)
    veh_model = (getattr(tv, "car_model", None) if tv else None) or _extract_val(f.get("car_model") or f.get("vehicle_model"))
    veh_yom = (getattr(tv, "manufacture_year", None) if tv else None) or _extract_vehicle_year_from_draft(f)
    policy_no = target_tenure.policy_number or (active_sess.policy_number if active_sess else None) or (active_sess.quotation_ref if active_sess else None)
    has_policy_data = source_kind != "empty_shell" and (
        bool(company_name) or sum_insured > 0 or motor_prem > 0 or gross_tot > 0 or bool(policy_no) or cn_sess is not None
    )

    return {
        "id": target_tenure.id,
        "tenure_id": target_tenure.id,
        "role": role,
        "step_offset": step_offset,
        "source_kind": source_kind,
        "has_policy_data": has_policy_data,
        "quote_count": quote_count,
        "stage": target_tenure.stage or "Quotations",
        "status": target_tenure.status,
        "year": fallback_yr,
        "period": period_str,
        "coverage_start_date": s_date.isoformat() if s_date else None,
        "coverage_end_date": e_date.isoformat() if e_date else None,
        "coverage_period_formatted": period_str,
        "insurer": company_name,
        "company_name": company_name,
        "company_id": company_id,
        "policy_number": policy_no,
        "document_type": (active_sess.document_type if active_sess else None) or ("covernote" if cn_sess else ("quotation" if best_entry else None)),
        "ncd_percentage": ncd_pct,
        "sum_insured": sum_insured,
        "valuation_type": val_type,
        "agreed_value": agreed_val,
        "insurance_premium": motor_prem,
        "motor_premium": motor_prem,
        "exact_motor_premium": motor_prem,
        "rounded_motor_premium": float(round(motor_prem)),
        "bnm_5cent_motor_premium": bnm_motor,
        "whole_motor_premium": whole_motor,
        "motor_discount_pct": float(disc_bd.motor_discount_pct),
        "motor_discount_amount": float(disc_bd.pct_discount_amount),
        "effective_discount": float(disc_bd.effective_discount),
        "net_motor_premium": net_motor_prem,
        "rounded_net_motor_premium": float(round(net_motor_prem)),
        "bnm_5cent_net_motor_premium": bnm_net_motor,
        "whole_net_motor_premium": whole_net_motor,
        "road_tax": raw_rt,
        "runner_fee": raw_rf,
        "include_road_tax": inc_rt,
        "include_runner_fee": inc_rf,
        "total_payable": gross_tot,
        "exact_total_payable": gross_tot,
        "rounded_total_payable": float(round(motor_prem)) + eff_rt + eff_rf,
        "bnm_5cent_total_payable": bnm_tot,
        "whole_total_payable": whole_tot,
        "net_total_payable": net_tot,
        "rounded_net_total_payable": float(round(net_motor_prem)) + eff_rt + eff_rf,
        "bnm_5cent_net_total_payable": bnm_net_tot,
        "whole_net_total_payable": whole_net_tot,
        "excess": excess,
        "rate_percentage": rate_pct,
        "waiver_betterment": waiver_bet,
        "betterment_rate": bet_rate,
        "betterment_display": bet_disp,
        "betterment_is_auto": bet_is_auto,
        "windscreen": windscreen,
        "windscreen_sum_insured": windscreen,
        "towing": towing,
        "towing_limit": towing,
        "towing_km": towing,
        "special_perils": special_perils,
        "llp": llp,
        "llop": llop,
        "llp_llop": llp_llop,
        "extra_addons": extra_addons,
        "canonical_perils": canonical_perils,
        "canonical_perils_formatted": canonical_perils_fmt,
        "perils": canonical_perils_fmt or "Standard Policy Coverage",
        "model": veh_model or "Motor Vehicle",
        "vehicle_model": veh_model,
        "yom": veh_yom,
        "manufacture_year": veh_yom,
        "sub_agent": target_tenure.sub_agent_name or "",
        "session_id": active_sess.id if active_sess else None,
        "uploaded_file_id": active_sess.uploaded_file_id if active_sess else None,
        "uploaded_file_name": (
            active_sess.uploaded_file.original_filename
            if (active_sess and active_sess.uploaded_file)
            else (f"{company_name}.pdf" if company_name else None)
        ),
    }


def _collect_addon_labels(card: dict[str, Any]) -> set[str]:
    labels: set[str] = set()
    if is_special_perils_value_included(card.get("special_perils")):
        labels.add("Special Perils")
    if is_special_perils_value_included(card.get("llp")):
        labels.add("LLP")
    if is_special_perils_value_included(card.get("llop")):
        labels.add("LLOP")
    if card.get("windscreen_sum_insured"):
        labels.add("Windscreen")
    if card.get("waiver_betterment"):
        labels.add("Betterment Waiver")
    for k, v in (card.get("extra_addons") or {}).items():
        if str(v).strip().lower() == "yes":
            labels.add(_ADDON_LABELS.get(k, k))
    for tag in card.get("canonical_perils") or []:
        t_up = str(tag).strip().upper()
        if t_up in _CORE_PERIL_LABELS:
            labels.add(_CORE_PERIL_LABELS[t_up])
    return labels


def compute_policy_deltas(chronological_cards: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Compute adjacent YoY deltas across chronological policy cards that contain real data."""
    populated = [c for c in chronological_cards if c.get("has_policy_data")]
    deltas: list[dict[str, Any]] = []
    for idx in range(len(populated) - 1):
        older = populated[idx]
        newer = populated[idx + 1]
        old_si = float(older.get("sum_insured") or 0.0)
        new_si = float(newer.get("sum_insured") or 0.0)
        si_diff = round(new_si - old_si, 2) if (old_si > 0 and new_si > 0) else None
        si_pct = round((si_diff / old_si) * 100, 1) if (si_diff is not None and old_si > 0) else None

        old_mp = float(older.get("motor_premium") or 0.0)
        new_mp = float(newer.get("motor_premium") or 0.0)
        mp_diff = round(new_mp - old_mp, 2) if (old_mp > 0 and new_mp > 0) else None
        mp_pct = round((mp_diff / old_mp) * 100, 1) if (mp_diff is not None and old_mp > 0) else None

        old_tot = float(older.get("total_payable") or 0.0)
        new_tot = float(newer.get("total_payable") or 0.0)
        tot_diff = round(new_tot - old_tot, 2) if (old_tot > 0 and new_tot > 0) else None
        tot_pct = round((tot_diff / old_tot) * 100, 1) if (tot_diff is not None and old_tot > 0) else None

        old_ncd = older.get("ncd_percentage")
        new_ncd = newer.get("ncd_percentage")
        ncd_diff = round(float(new_ncd) - float(old_ncd), 2) if (old_ncd is not None and new_ncd is not None) else None

        old_ins = (older.get("insurer") or "").strip()
        new_ins = (newer.get("insurer") or "").strip()
        insurer_changed = bool(old_ins and new_ins and old_ins.lower() != new_ins.lower())

        old_addons = _collect_addon_labels(older)
        new_addons = _collect_addon_labels(newer)
        old_ws = float(older.get("windscreen_sum_insured") or 0.0)
        new_ws = float(newer.get("windscreen_sum_insured") or 0.0)
        ws_diff = round(new_ws - old_ws, 2) if (old_ws > 0 or new_ws > 0) and old_ws != new_ws else None

        old_tow = (older.get("towing") or "").strip()
        new_tow = (newer.get("towing") or "").strip()
        towing_changed = bool(old_tow and new_tow and old_tow.lower() != new_tow.lower())

        deltas.append({
            "from_tenure_id": older["tenure_id"],
            "to_tenure_id": newer["tenure_id"],
            "from_label": older.get("period") or str(older.get("year") or ""),
            "to_label": newer.get("period") or str(newer.get("year") or ""),
            "sum_insured_diff": si_diff,
            "sum_insured_pct": si_pct,
            "motor_premium_diff": mp_diff,
            "motor_premium_pct": mp_pct,
            "total_payable_diff": tot_diff,
            "total_payable_pct": tot_pct,
            "ncd_from": old_ncd,
            "ncd_to": new_ncd,
            "ncd_diff": ncd_diff,
            "insurer_from": old_ins or None,
            "insurer_to": new_ins or None,
            "insurer_changed": insurer_changed,
            "addons_added": sorted(new_addons - old_addons),
            "addons_removed": sorted(old_addons - new_addons),
            "windscreen_diff": ws_diff,
            "towing_changed": towing_changed,
        })
    return deltas
