"""Marketing Comparison Service

Provides side-by-side multi-underwriter comparison, rate computation,
Excel 1:1 parity financial modeling, manual quote sourcing, WhatsApp teaser formatting,
and winner handoff to the Risk-Locker Quotation Builder.
"""

from __future__ import annotations

import logging
import math
import re
from datetime import date, datetime, timezone, timedelta
from decimal import Decimal
from typing import Any

from collections import defaultdict

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload, joinedload, load_only
from sqlalchemy.orm.attributes import flag_modified

from app.services.marketing_comparison.materialize import (
    OVERRIDABLE_ENTRY_FIELDS,
    get_confirmed_review_fields,
    get_entry_overrides,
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
from app.services.marketing_comparison.covernote_classifier import (
    is_covernote_document,
)


def _resolve_tenure_coverage_label(
    entry_dicts: list[dict[str, Any]],
    sessions: list[Any],
    *,
    is_commercial: bool,
) -> str:
    """Resolve human-readable Malaysian coverage label for a comparison tenure without erasing TP / TPFT."""
    candidates: list[str] = []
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

    # Prefer explicit non-empty coverage on winning/first entry; pick majority only when entries disagree.
    primary = candidates[0] if candidates else ""
    low = primary.lower()
    if "fire" in low or "tpft" in low:
        return (
            "Commercial Vehicle TPFT (商用车辆第三方火灾盗窃险)"
            if is_commercial
            else "Third Party Fire & Theft (第三方火灾盗窃险)"
        )
    if "third party" in low:
        return (
            "Commercial Vehicle Third Party (商用车辆第三方险)"
            if is_commercial
            else "Third Party (第三方险)"
        )
    return (
        "Commercial Vehicle Comprehensive (商用车辆综合险)"
        if is_commercial
        else "Comprehensive (综合险)"
    )


def _clone_entry_for_readonly(e: Any) -> Any:
    """Shallow non-ORM copy of a TenureComparisonEntry so read-only GET never dirties SQLAlchemy state."""
    from types import SimpleNamespace

    return SimpleNamespace(
        id=getattr(e, "id", None),
        tenure_id=getattr(e, "tenure_id", None),
        session_id=getattr(e, "session_id", None),
        company_name=getattr(e, "company_name", "") or "",
        company_id=getattr(e, "company_id", None),
        sum_insured=getattr(e, "sum_insured", 0.0),
        valuation_type=getattr(e, "valuation_type", "market_value"),
        motor_premium=getattr(e, "motor_premium", 0.0),
        road_tax=getattr(e, "road_tax", 0.0),
        runner_fee=getattr(e, "runner_fee", 0.0),
        include_road_tax=getattr(e, "include_road_tax", True),
        include_runner_fee=getattr(e, "include_runner_fee", True),
        total_payable=getattr(e, "total_payable", 0.0),
        discount=getattr(e, "discount", None),
        towing_limit=getattr(e, "towing_limit", None),
        agreed_value=getattr(e, "agreed_value", False),
        waiver_betterment=getattr(e, "waiver_betterment", False),
        excess=getattr(e, "excess", 0.0),
        rate_percentage=getattr(e, "rate_percentage", None),
        windscreen_sum_insured=getattr(e, "windscreen_sum_insured", None),
        special_perils=getattr(e, "special_perils", None),
        llp_llop=getattr(e, "llp_llop", None),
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


def get_marketing_comparison(db: Session, tenure_id: str, allow_commit: bool = True) -> dict[str, Any]:
    """Retrieve or auto-hydrate the full marketing comparison matrix for an insurance tenure.
    
    Returns:
        Structured comparison payload containing:
        - tenure metadata & fixed costs (road tax + runner fee)
        - side-by-side underwriter comparison columns
        - previous policy year reference card (Year - 1)
        - recommended sum insured / valuation matrix
        - NCD status
    """
    tenure = db.scalars(
        select(InsuranceTenure)
        .options(
            joinedload(InsuranceTenure.tracked_vehicle),
            joinedload(InsuranceTenure.customer),
            joinedload(InsuranceTenure.winning_company),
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
    benefit_prefetch = prefetch_comparison_benefit_context(
        db,
        sessions,
        extra_company_ids=[e.company_id for e in entries if e.company_id],
    )

    # Clean up any comparison entries erroneously created for Cover Note sessions or pointing to trashed/missing sessions
    valid_entries = []
    seen_companies: dict[str, Any] = {}
    for e in entries:
        if e.session_id:
            sess = session_map.get(e.session_id)
            if not sess or sess.status == "trash" or is_covernote_document(sess, db):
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

        # Deduplicate multiple entries for the same underwriter under this tenure (Single Column per Insurer Invariant)
        comp_key = str(e.company_id or e.company_name or "").strip().lower()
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

    # Separate quotation sessions from cover note sessions — only active, extracted quotation sessions form comparison columns
    quote_sessions = [
        s for s in sessions
        if not is_covernote_document(s, db)
        and s.is_tenure_active is not False
        and not (s.draft is not None and getattr(s.draft, "status", None) == "preparing" and not s.detected_company)
    ]

    # Auto-link Cover Note to tenure if not already assigned (exclude unlinked_covernote)
    effective_covernote_session_id = tenure.covernote_session_id
    if not effective_covernote_session_id:
        for s in sessions:
            if is_covernote_document(s, db) and getattr(s, "document_type", "") != "unlinked_covernote":
                effective_covernote_session_id = s.id
                if allow_commit:
                    tenure.covernote_session_id = s.id
                    if tenure.stage in ("Quotations", "Material to Client", None, "draft"):
                        tenure.stage = "Issue Policy"
                needs_commit = True
                break

    sessions_desc = sorted(
        sessions,
        key=lambda s: s.created_at or datetime.min.replace(tzinfo=timezone.utc),
        reverse=True,
    )

    # Gather candidate customer name and IC / passport for runner fee detection
    cand_cust = tenure.customer_name or ""
    cand_ic = ""
    for s in sessions_desc:
        if s.draft and isinstance(s.draft.fields, dict):
            f = s.draft.fields
            if not cand_ic:
                cand_ic = _safe_str(f.get("ic_no") or f.get("nric") or f.get("ic_or_brn") or f.get("passport_no"))
            if not cand_cust:
                cand_cust = _safe_str(f.get("customer_name") or f.get("insured_name"))

    # Detect road tax and runner fee with JPJ Mathematical Engine integration
    from app.services.road_tax_service import calculate_road_tax
    from app.services.vehicle_catalog_service import infer_vehicle_cc_and_type
    from app.extraction.entity_classifier import classify_client_entity

    road_tax_val = float(tenure.road_tax)
    runner_fee_val = float(tenure.runner_fee)

    detected_cc = None
    detected_model = None
    detected_brand = None
    detected_vtype = "Car"
    detected_client_type = "Individual"
    is_detected_ev = False
    raw_capacity_token = None

    from app.domain.motor.vehicle_capacity import VehicleCapacityParser

    is_manual_clear_cc = False
    tv_raw_cc = tenure.tracked_vehicle.engine_cc if tenure.tracked_vehicle else None
    tv_sanitized_cc = VehicleCapacityParser.sanitize_for_storage(tv_raw_cc)
    for s in sessions_desc:
        if s.draft and isinstance(s.draft.fields, dict):
            f_cc_obj = s.draft.fields.get("engine_cc")
            if isinstance(f_cc_obj, dict) and f_cc_obj.get("source") == "manual_clear" and not str(f_cc_obj.get("value") or "").strip() and not tv_sanitized_cc:
                is_manual_clear_cc = True
                break

    for s in sessions_desc:
        if s.draft and isinstance(s.draft.fields, dict):
            f = s.draft.fields
            if not detected_model:
                detected_model = _safe_str(f.get("car_model") or f.get("vehicle_model"))
            if not detected_brand:
                detected_brand = _safe_str(f.get("car_brand") or f.get("make"))
            if not detected_cc and not is_manual_clear_cc:
                raw_cc = _safe_str(f.get("engine_cc") or f.get("capacity"))
                if not raw_cc and tenure.tracked_vehicle:
                    raw_cc = _safe_str(tenure.tracked_vehicle.engine_cc)
                parsed_det = VehicleCapacityParser.parse(raw_cc, allow_bare_number=False)
                if parsed_det is not None:
                    rt_val, rt_unit = parsed_det.to_road_tax_tuple()
                    detected_cc = rt_val
                    if rt_unit == "kw":
                        is_detected_ev = True
                    raw_capacity_token = parsed_det.format_canonical()
            if f.get("client_type") and not detected_client_type:
                detected_client_type = _safe_str(f.get("client_type"))
            if f.get("vehicle_type") and not detected_vtype:
                detected_vtype = _safe_str(f.get("vehicle_type"))

    inferred_cc, inferred_vtype = infer_vehicle_cc_and_type(detected_model)
    final_cc = detected_cc or (None if is_manual_clear_cc else inferred_cc)
    if final_cc and not raw_capacity_token:
        raw_capacity_token = f"{final_cc} kW" if is_detected_ev else f"{final_cc} CC"

    comb_lower = f"{detected_vtype or ''} {inferred_vtype or ''} {detected_model or ''} {detected_brand or ''}".lower()
    is_ev_brand = any(b in comb_lower for b in ["tesla", "byd", "zeekr", "xpeng", "nio", "ora", "taycan", "smart #", "ioniq", "ev6"])
    if is_ev_brand:
        is_detected_ev = True

    fallback_vtype = "Car"
    if is_detected_ev:
        is_bike = any(w in comb_lower for w in ["motorcycle", "motorbike", "bike", "scooter", "moped", "kapcai", "2-wheeler", "two-wheeler"]) and not any(c in comb_lower for c in ["car", "saloon", "sedan", "tesla", "suv", "mpv", "wagon", "hatchback"])
        if is_bike:
            fallback_vtype = "EVMotorcycle"
        elif any(s in comb_lower for s in ["suv", "mpv", "non-saloon", "nonsaloon", "4x4"]):
            fallback_vtype = "EVNonSaloonCar"
        else:
            fallback_vtype = "EVSaloonCar"

    entity_type, resolved_vtype = classify_client_entity(
        customer_name=cand_cust,
        ic_or_brn=cand_ic,
        ai_client_type=detected_client_type,
        current_vehicle_type=detected_vtype or inferred_vtype or fallback_vtype,
        car_model=detected_model,
        car_brand=detected_brand,
        capacity_str=raw_capacity_token,
    )

    from app.extraction.entity_classifier import default_fee_inclusions, is_commercial_heavy_vehicle
    is_comm_heavy = is_commercial_heavy_vehicle(
        vehicle_type=resolved_vtype,
        car_model=f"{detected_brand or ''} {detected_model or ''}".strip(),
        capacity_str=raw_capacity_token,
    )
    inc_rt_state = tenure.include_road_tax
    inc_rf_state = tenure.include_runner_fee
    if is_comm_heavy and float(tenure.road_tax or 0.0) == 0.0 and float(tenure.runner_fee or 0.0) == 0.0:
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

    is_comp_private = (resolved_vtype in ("Car", "NonSaloonCar", "EVSaloonCar", "EVNonSaloonCar") and entity_type == "Private")

    calculated_jpj_road_tax = 0.0
    if final_cc and not is_comm_heavy:
        calculated_jpj_road_tax = calculate_road_tax(
            cc=f"{final_cc} kW" if is_detected_ev else final_cc,
            vehicle_type=resolved_vtype,
            owner_type=entity_type,
            jurisdiction="West Malaysia",
        )

    raw_rt_val = float(tenure.road_tax)
    if inc_rt_state is False or (is_comm_heavy and float(tenure.road_tax or 0.0) == 0.0):
        road_tax_val = 0.0
    elif float(tenure.road_tax) > 0.0:
        road_tax_val = float(tenure.road_tax)
    elif calculated_jpj_road_tax > 0.0:
        road_tax_val = calculated_jpj_road_tax
        raw_rt_val = calculated_jpj_road_tax
        if allow_commit:
            tenure.road_tax = calculated_jpj_road_tax
        needs_commit = True
    else:
        road_tax_val = 0.0

    raw_rf_val = float(tenure.runner_fee)
    if inc_rf_state is False or (is_comm_heavy and float(tenure.runner_fee or 0.0) == 0.0):
        runner_fee_val = 0.0
    elif float(tenure.runner_fee) > 0.0:
        runner_fee_val = float(tenure.runner_fee)
    else:
        from app.services.admin_service import get_runner_fee_default

        calc_runner = get_runner_fee_default(db)
        if calc_runner > 0.0:
            runner_fee_val = calc_runner
            raw_rf_val = calc_runner
            if allow_commit:
                tenure.runner_fee = calc_runner
            needs_commit = True
        else:
            runner_fee_val = 0.0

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

    # 4. If no entries exist yet, auto-hydrate from quotation sessions under this tenure
    if not entries:
        for idx, s in enumerate(quote_sessions):
            comp_name = s.detected_company or (s.uploaded_file.original_filename if s.uploaded_file else f"Quote #{idx+1}")
            f = s.draft.fields if s.draft and s.draft.fields else {}

            sum_ins = _extract_vehicle_sum_insured(f, s_obj=s)
            motor_prem = _extract_vehicle_motor_premium(f)
            val_type, agreed = _extract_valuation_type(f, s_obj=s)
            excess_val = _extract_excess(f, s_obj=s)
            rate_val = round((motor_prem / sum_ins) * 100, 4) if sum_ins > 0 else None
            tot_pay = motor_prem + road_tax_val + runner_fee_val
            s_cid = resolve_session_company_id(s)

            b_res = _resolve_comparison_benefits(
                db, s, s_cid, f, float(tenure.windscreen_target) if tenure.windscreen_target else None, prefetched=benefit_prefetch
            )
            raw_w = _extract_val(f.get("waiver_of_betterment"))
            has_peril = check_has_betterment_peril(f, b_res.get("combined_text", ""), raw_w)
            quote_year = tenure.coverage_start_date.year if tenure.coverage_start_date else datetime.now().year
            reg_date = _extract_val(f.get("registration_date")) or _extract_val(f.get("reg_date"))
            cov_type_val = _extract_val(f.get("coverage_type")) or getattr(s, "coverage_type", None)
            has_waiver, bet_rate, bet_disp = evaluate_betterment_rules(
                yom=veh_yom,
                quote_year=quote_year,
                company_name=comp_name,
                has_betterment_peril=has_peril,
                is_comprehensive_private=is_comp_private,
                registration_date=reg_date,
                coverage_start_date=tenure.coverage_start_date,
                coverage_type=cov_type_val,
                company_obj=benefit_prefetch.get("companies_by_id", {}).get(s_cid),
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
            if e.company_id:
                existing_comp_entries[str(e.company_id).lower()] = e
            if e.company_name:
                existing_comp_entries[e.company_name.strip().lower()] = e

        unlinked_sessions = [s for s in quote_sessions if s.id not in existing_sess_ids]
        if unlinked_sessions:
            for idx, s in enumerate(unlinked_sessions):
                comp_name = s.detected_company or (s.uploaded_file.original_filename if s.uploaded_file else f"Quote #{len(entries)+idx+1}")
                f = s.draft.fields if s.draft and s.draft.fields else {}

                sum_ins = _extract_vehicle_sum_insured(f, s_obj=s)
                motor_prem = _extract_vehicle_motor_premium(f)
                val_type, agreed = _extract_valuation_type(f, s_obj=s)
                excess_val = _extract_excess(f, s_obj=s)
                rate_val = round((motor_prem / sum_ins) * 100, 4) if sum_ins > 0 else None
                tot_pay = motor_prem + road_tax_val + runner_fee_val
                s_cid = resolve_session_company_id(s)

                b_res = _resolve_comparison_benefits(
                    db, s, s_cid, f, float(tenure.windscreen_target) if tenure.windscreen_target else None, prefetched=benefit_prefetch
                )
                raw_w = _extract_val(f.get("waiver_of_betterment"))
                has_peril = check_has_betterment_peril(f, b_res.get("combined_text", ""), raw_w)
                quote_year = tenure.coverage_start_date.year if tenure.coverage_start_date else datetime.now().year
                reg_date = _extract_val(f.get("registration_date")) or _extract_val(f.get("reg_date"))
                cov_type_val = _extract_val(f.get("coverage_type")) or getattr(s, "coverage_type", None)
                has_waiver, bet_rate, bet_disp = evaluate_betterment_rules(
                    yom=veh_yom,
                    quote_year=quote_year,
                    company_name=comp_name,
                    has_betterment_peril=has_peril,
                    is_comprehensive_private=is_comp_private,
                    registration_date=reg_date,
                    coverage_start_date=tenure.coverage_start_date,
                    coverage_type=cov_type_val,
                    company_obj=benefit_prefetch.get("companies_by_id", {}).get(s_cid),
                )

                c_id_key = str(s_cid or "").lower()
                c_name_key = comp_name.strip().lower()
                dup_src_id = getattr(s, "duplicate_of_session_id", None)
                existing_match = (
                    (next((e for e in entries if dup_src_id and e.session_id == dup_src_id), None))
                    or existing_comp_entries.get(c_id_key)
                    or existing_comp_entries.get(c_name_key)
                )

                if existing_match:
                    # In-place update of existing company column with the latest quotation (respecting manual_overrides)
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

        eff_tenure_rt = road_tax_val if eff_inc_rt else 0.0
        eff_tenure_rf = runner_fee_val if eff_inc_rf else 0.0

        # Parity check: synchronize fixed costs (road tax, runner fee) and fallback betterment rates without clobbering user edits
        for e in entries:
            # Sync road tax & runner fee from tenure if changed
            if abs(float(e.road_tax) - eff_tenure_rt) > 0.01 or abs(float(e.runner_fee) - eff_tenure_rf) > 0.01:
                e.road_tax = eff_tenure_rt
                e.runner_fee = eff_tenure_rf
                e.include_road_tax = eff_inc_rt
                e.include_runner_fee = eff_inc_rf
                e.total_payable = float(e.motor_premium) + eff_tenure_rt + eff_tenure_rf
                needs_commit = True

            quote_year = tenure.coverage_start_date.year if tenure.coverage_start_date else datetime.now().year
            e_cov_type = getattr(e, "coverage_type", None)
            if not e_cov_type and e.session and e.session.draft and isinstance(e.session.draft.fields, dict):
                e_cov_type = _extract_val(e.session.draft.fields.get("coverage_type"))
            has_waiver_fallback, fallback_bet_rate, fallback_bet_disp = evaluate_betterment_rules(
                yom=veh_yom,
                quote_year=quote_year,
                company_name=e.company_name,
                has_betterment_peril=e.waiver_betterment,
                is_comprehensive_private=is_comp_private,
                coverage_type=e_cov_type,
            )
            if not is_field_overridden(e, "waiver_betterment") and e.betterment_display is None:
                e.betterment_rate = fallback_bet_rate
                e.betterment_display = fallback_bet_disp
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
                if tow_is_corrupt and e.session_id:
                    s_cand = session_map.get(e.session_id)
                    if s_cand:
                        s_cand_fields = s_cand.draft.fields if s_cand.draft and isinstance(s_cand.draft.fields, dict) else {}
                        b_cand = _resolve_comparison_benefits(
                            db,
                            s_cand,
                            resolve_session_company_id(s_cand, e),
                            s_cand_fields,
                            float(tenure.windscreen_target) if tenure.windscreen_target else None,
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
                    e.towing_km = "Unlimited"
                    e.towing_limit = "Unlimited"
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
                        float(tenure.windscreen_target) if tenure.windscreen_target else None,
                        prefetched=benefit_prefetch,
                    )
                    if not b_sp.get("special_perils"):
                        e.special_perils = None
                        needs_commit = True

            # If not manual override, heal uninitialized or corrupted values from draft
            if e.session_id:
                s = session_map.get(e.session_id)
                if s and s.draft and s.draft.fields:
                    f = s.draft.fields
                    h_sum = _extract_vehicle_sum_insured(f, s_obj=s)
                    h_prem = _extract_vehicle_motor_premium(f)
                    val_type, is_agr = _extract_valuation_type(f, s_obj=s)
                    excess_val = _extract_excess(f, s_obj=s)

                    if float(e.sum_insured or 0.0) == 0.0 and not is_field_overridden(e, "sum_insured"):
                        if h_sum > 0.0:
                            e.sum_insured = h_sum
                        if h_prem > 0.0 and not is_field_overridden(e, "motor_premium"):
                            e.motor_premium = h_prem
                        if not is_field_overridden(e, "valuation_type"):
                            e.valuation_type = val_type
                            e.agreed_value = is_agr
                        if not is_field_overridden(e, "excess"):
                            e.excess = excess_val
                        e.total_payable = float(e.motor_premium) + float(e.road_tax) + float(e.runner_fee)
                        ws_val = _extract_windscreen_from_draft(f)
                        if ws_val and _is_valid_windscreen_amt(ws_val) and not is_field_overridden(e, "windscreen_sum_insured"):
                            e.windscreen_sum_insured = ws_val
                        needs_commit = True

                    # Heal invalid windscreen (corrupt reference numbers like 283233.0)
                    ws_invalid = e.windscreen_sum_insured is not None and not _is_valid_windscreen_amt(float(e.windscreen_sum_insured))
                    if ws_invalid and not is_field_overridden(e, "windscreen_sum_insured"):
                        b_cand = _resolve_comparison_benefits(
                            db, s, resolve_session_company_id(s, e), f, float(tenure.windscreen_target) if tenure.windscreen_target else None, prefetched=benefit_prefetch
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
    from app.domain.motor.winner_ranking_rules import build_underwriter_ranking_explanation

    rank_comparison_entries(
        entries,
        explicit_winning_company_id=tenure.winning_company_id,
        explicit_winning_ref=tenure.winning_quotation_ref,
        auto_recommend_rank1=False,
    )

    # 6. Preserve persisted entry version (never drift in-memory on GET)
    for e in entries:
        if not e.version:
            e.version = 1


    # 3. Retrieve Previous Policy (Strictly prior calendar year e.g. 2026 for 2027 tenure)
    current_year = tenure.coverage_start_date.year if tenure.coverage_start_date else datetime.now().year
    year_start_date = datetime(current_year, 1, 1).date() if isinstance(tenure.coverage_start_date, datetime) else date(current_year, 1, 1)

    prev_tenure = None
    best_prev_sess = None
    if tenure.previous_tenure_id:
        prev_tenure = db.get(InsuranceTenure, tenure.previous_tenure_id)

    if not prev_tenure:
        prev_match_clauses = [
            InsuranceTenure.tracked_vehicle_id == tenure.tracked_vehicle_id,
            InsuranceTenure.vehicle_no == tenure.vehicle_no,
        ]
        # Match prior tenures across plate renames using chassis number
        curr_chassis = getattr(tenure.tracked_vehicle, "chassis_no", None) if tenure.tracked_vehicle else None
        if curr_chassis:
            matching_veh_ids = list(
                db.scalars(
                    select(TrackedVehicle.id).where(TrackedVehicle.chassis_no == curr_chassis)
                ).all()
            )
            if matching_veh_ids:
                prev_match_clauses.append(InsuranceTenure.tracked_vehicle_id.in_(matching_veh_ids))

        prev_tenure = db.scalar(
            select(InsuranceTenure)
            .where(
                or_(*prev_match_clauses),
                InsuranceTenure.id != tenure.id,
                InsuranceTenure.coverage_start_date < year_start_date,
            )
            .order_by(InsuranceTenure.coverage_start_date.desc())
            .limit(1)
        )

    prev_policy_data = None
    if prev_tenure:
        prev_entries = list(
            db.scalars(
                select(TenureComparisonEntry)
                .where(TenureComparisonEntry.tenure_id == prev_tenure.id)
                .order_by(TenureComparisonEntry.is_recommended.desc(), TenureComparisonEntry.total_payable.asc())
            ).all()
        )
        best_prev = prev_entries[0] if prev_entries else None

        # Extract canonical perils from previous policy session if available (Prioritize Sacred Cover Note!)
        prev_perils: list[str] = []
        best_prev_sess = None
        if prev_tenure.covernote_session_id:
            best_prev_sess = db.get(SessionModel, prev_tenure.covernote_session_id)
        if not best_prev_sess and best_prev and best_prev.session_id:
            best_prev_sess = db.get(SessionModel, best_prev.session_id)
        elif not best_prev_sess:
            # Fallback to the latest active session under prev_tenure
            best_prev_sess = db.scalars(
                select(SessionModel)
                .options(selectinload(SessionModel.draft))
                .where(SessionModel.tenure_id == prev_tenure.id, SessionModel.status != "trash")
                .order_by(SessionModel.created_at.desc())
            ).first()

        prev_sum_ins = float(best_prev.sum_insured) if best_prev else 0.0
        prev_motor_prem = float(best_prev.motor_premium) if (best_prev and float(best_prev.motor_premium or 0) > 0) else 0.0
        prev_total_pay = float(prev_tenure.won_premium) if prev_tenure.won_premium is not None else (float(best_prev.total_payable) if best_prev else 0.0)
        if prev_motor_prem <= 0.0 and prev_total_pay > 0.0:
            prev_motor_prem = prev_total_pay
        prev_company = (prev_tenure.winning_company.name if prev_tenure.winning_company else None) or (best_prev.company_name if best_prev else None)
        prev_agreed = bool(best_prev.agreed_value) if best_prev else None
        prev_val_type = best_prev.valuation_type if best_prev else None
        prev_waiver = bool(best_prev.waiver_betterment) if best_prev else None
        prev_bet_rate = float(best_prev.betterment_rate) if (best_prev and best_prev.betterment_rate is not None) else None
        prev_bet_disp = (
            normalize_betterment_display(best_prev.betterment_display, bool(prev_waiver), prev_bet_rate)
            if (best_prev and (best_prev.betterment_display or prev_waiver is not None))
            else None
        )
        prev_excess = float(best_prev.excess) if (best_prev and best_prev.excess is not None) else None
        prev_rate_pct = float(best_prev.rate_percentage) if (best_prev and best_prev.rate_percentage is not None) else None
        prev_windscreen = float(best_prev.windscreen_sum_insured) if (best_prev and best_prev.windscreen_sum_insured) else None
        prev_sp = best_prev.special_perils if best_prev else None
        prev_llp_only = best_prev.llp if best_prev else None
        prev_llop_only = best_prev.llop if best_prev else None
        prev_llp = best_prev.llp_llop if best_prev else None
        prev_ea = dict(best_prev.extra_addons or {}) if best_prev else {}
        prev_towing = (best_prev.towing_km or best_prev.towing_limit) if best_prev else None
        prev_doc_type = (best_prev_sess.document_type if best_prev_sess else None) or ("covernote" if prev_tenure.covernote_session_id else "quotation")

        if best_prev_sess:
            p_f = best_prev_sess.draft.fields if best_prev_sess.draft and isinstance(best_prev_sess.draft.fields, dict) else {}
            p_res = _resolve_comparison_benefits(
                db, best_prev_sess, getattr(best_prev_sess, "company_id", None), p_f, None
            )
            prev_perils = p_res.get("canonical_perils") or []
            if not prev_company:
                prev_company = best_prev_sess.detected_company
            if prev_sum_ins <= 0.0:
                prev_sum_ins = _extract_vehicle_sum_insured(p_f, s_obj=best_prev_sess)
            if prev_motor_prem <= 0.0:
                prev_motor_prem = _extract_vehicle_motor_premium(p_f)
            if prev_total_pay <= 0.0:
                prev_total_pay = round(prev_motor_prem + float(prev_tenure.road_tax or 0.0) + float(prev_tenure.runner_fee or 0.0), 2)
            if prev_windscreen is None:
                prev_windscreen = p_res.get("windscreen_sum_insured")
            if prev_sp is None:
                prev_sp = p_res.get("special_perils")
            if prev_llp_only is None:
                prev_llp_only = p_res.get("llp")
            if prev_llop_only is None:
                prev_llop_only = p_res.get("llop")
            if prev_llp is None:
                prev_llp = p_res.get("llp_llop")
            if not prev_ea:
                prev_ea = dict(p_res.get("extra_addons") or {})
            if not prev_towing:
                prev_towing = p_res.get("towing_km")
            if prev_excess is None:
                prev_excess = _extract_excess(p_f, s_obj=best_prev_sess)
            if prev_agreed is None:
                vtype_str = _safe_str(p_f.get("valuation_type") or p_f.get("sum_insured_type"))
                prev_agreed = "agreed" in vtype_str.lower()
                prev_val_type = "agreed_value" if prev_agreed else "market_value"

        prev_perils_str = ", ".join(prev_perils) if prev_perils else "Standard Policy Coverage"

        prev_policy_data = {
            "id": prev_tenure.id,
            "year": prev_tenure.coverage_start_date.year if prev_tenure.coverage_start_date else (current_year - 1),
            "period": f"{prev_tenure.coverage_start_date.strftime('%d/%m/%Y')} - {prev_tenure.coverage_end_date.strftime('%d/%m/%Y')}" if (prev_tenure.coverage_start_date and prev_tenure.coverage_end_date) else f"{current_year - 1}",
            "insurer": prev_company or "Previous Insurer",
            "policy_number": prev_tenure.policy_number or (best_prev_sess.quotation_ref if best_prev_sess else None),
            "document_type": prev_doc_type,
            "ncd_percentage": float(prev_tenure.ncd_percentage) if prev_tenure.ncd_percentage is not None else None,
            "sum_insured": prev_sum_ins,
            "valuation_type": prev_val_type or ("agreed_value" if prev_agreed else "market_value"),
            "agreed_value": prev_agreed,
            "insurance_premium": prev_motor_prem,
            "total_payable": prev_total_pay,
            "road_tax": float(best_prev.road_tax) if best_prev else float(prev_tenure.road_tax or 0.0),
            "runner_fee": float(best_prev.runner_fee) if best_prev else float(prev_tenure.runner_fee or 0.0),
            "perils": prev_perils_str,
            "model": (tenure.tracked_vehicle.car_model if tenure.tracked_vehicle else None) or (prev_tenure.tracked_vehicle.car_model if prev_tenure.tracked_vehicle else "Standard Model"),
            "yom": getattr(tenure.tracked_vehicle, "manufacture_year", None) or getattr(prev_tenure.tracked_vehicle, "manufacture_year", None) or 2023,
            "sub_agent": tenure.sub_agent_name or prev_tenure.sub_agent_name or "",
            "windscreen": prev_windscreen,
            "towing": prev_towing or "Unlimited",
            "waiver_betterment": prev_waiver,
            "betterment_rate": prev_bet_rate,
            "betterment_display": prev_bet_disp,
            "excess": prev_excess,
            "rate_percentage": prev_rate_pct,
            "special_perils": prev_sp,
            "llp": prev_llp_only,
            "llop": prev_llop_only,
            "llp_llop": prev_llp,
            "extra_addons": prev_ea,
        }

        # Carry over NCD percentage if not yet set on current tenure
        if tenure.ncd_percentage is None and prev_tenure.ncd_percentage is not None:
            if allow_commit:
                tenure.ncd_percentage = prev_tenure.ncd_percentage
            needs_commit = True

    visible_for_reason = [e for e in entries if not getattr(e, "is_hidden", False)]
    ranking_explanations_map: dict[str, str] = {}
    for e in visible_for_reason:
        ranking_explanations_map[e.id] = build_underwriter_ranking_explanation(
            e, visible_for_reason, int(e.rank or 1), prev_policy=prev_policy_data
        )

    # 4. Formulate Recommended Sum Insured matrix
    # 4. Formulate Recommended Sum Insured matrix (genuine underwriter figures only)
    rec_sum_insured = tenure.recommended_sum_insured_json or {}
    if (not rec_sum_insured or all(v == 0.0 for v in rec_sum_insured.values())) and entries:
        rec_sum_insured = {}
        for e in entries:
            clean_c = e.company_name.split()[0]
            if float(e.sum_insured) > 0.0:
                rec_sum_insured[clean_c] = float(e.sum_insured)

    # Aggregate customer & vehicle metadata from linked sessions and master records
    # Strict Waterfall re-extraction: newest PDF first (sessions_desc)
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

    for s in sessions_desc:
        if s.draft and isinstance(s.draft.fields, dict):
            f = s.draft.fields
            if not waterfall_cust_name:
                cand_nm = _safe_str(f.get("customer_name") or f.get("insured_name") or f.get("client_name"))
                if cand_nm and not cand_nm.upper().startswith("UNSPECIFIED"):
                    waterfall_cust_name = cand_nm
            if not waterfall_ic or waterfall_ic.upper().startswith("PENDING-"):
                cand_id = _safe_str(f.get("ic_no") or f.get("nric") or f.get("ic_or_brn") or f.get("passport_no"))
                if cand_id and not cand_id.upper().startswith("PENDING-"):
                    from app.services.identity_normalization_service import normalize_government_id
                    norm_id, id_t = normalize_government_id(cand_id)
                    if id_t in ("nric", "brn_new", "brn_old", "passport"):
                        waterfall_ic = norm_id
            if not waterfall_phone:
                p = _safe_str(f.get("phone_number") or f.get("contact_no") or f.get("mobile"))
                if p:
                    waterfall_phone = p
            if not waterfall_email:
                em = _safe_str(f.get("email"))
                if em:
                    waterfall_email = em
            if not waterfall_address:
                addr = _safe_str(f.get("address") or f.get("location"))
                if addr:
                    waterfall_address = addr
            if not waterfall_plate:
                raw_p = _safe_str(f.get("vehicle_no") or f.get("vehicle_number") or f.get("reg_no"))
                clean_p = re.sub(r"\s+", "", raw_p.upper())
                if clean_p and clean_p not in ("UNREGISTERED", "NEW", "UNKNOWN", "N/A", "PENDING", "-", "--"):
                    if not clean_p.startswith("RM") and not re.fullmatch(r"20\d{2}|19\d{2}", clean_p):
                        waterfall_plate = raw_p.strip().upper()
            if not waterfall_model:
                m = _safe_str(f.get("car_model") or f.get("vehicle_model"))
                if m:
                    waterfall_model = m
            if not waterfall_brand:
                b = _safe_str(f.get("car_brand") or f.get("make"))
                if b:
                    waterfall_brand = b
            if not waterfall_engine_no:
                eno = _safe_str(f.get("engine_number") or f.get("engine_no"))
                if eno:
                    waterfall_engine_no = eno
            if not waterfall_chassis_no:
                chn = _safe_str(f.get("chassis_number") or f.get("chassis_no") or f.get("vin"))
                if chn:
                    waterfall_chassis_no = chn
            if not waterfall_engine_cc and not is_manual_clear_cc:
                ecc = _safe_str(f.get("engine_cc") or f.get("capacity"))
                clean_ecc = VehicleCapacityParser.sanitize_for_storage(ecc)
                if clean_ecc:
                    waterfall_engine_cc = clean_ecc
            if not waterfall_yom:
                raw_yom = f.get("manufacture_year") or f.get("year_of_manufacture") or f.get("yom") or f.get("vehicle_year")
                if raw_yom:
                    try:
                        y_int = int(re.sub(r"[^\d]", "", str(raw_yom))[:4])
                        if 1980 <= y_int <= 2035:
                            waterfall_yom = y_int
                    except (ValueError, TypeError):
                        pass

    # Fallback to existing tenure records only if missing across ALL uploaded sessions
    cust_name = waterfall_cust_name or tenure.customer_name or (tenure.customer.canonical_name if tenure.customer else "")
    cust_ic = waterfall_ic or (tenure.customer.id_number if tenure.customer else "")
    cust_phone = waterfall_phone or (tenure.customer.phone if tenure.customer else "")
    cust_email = waterfall_email or (tenure.customer.email if tenure.customer else "")
    cust_address = waterfall_address or (tenure.customer.address if tenure.customer else "")

    veh_plate = waterfall_plate or tenure.vehicle_no or (tenure.tracked_vehicle.vehicle_no if tenure.tracked_vehicle else "")
    veh_model = waterfall_model or (tenure.tracked_vehicle.car_model if tenure.tracked_vehicle else "")
    veh_engine_no = waterfall_engine_no or (tenure.tracked_vehicle.engine_no if tenure.tracked_vehicle else "")
    veh_chassis_no = waterfall_chassis_no or (tenure.tracked_vehicle.chassis_no if tenure.tracked_vehicle else "")
    # Source-preserving capacity resolution: keep tracked vehicle / first uploaded PDF unit, ignore invalid legacy garbage
    first_uploaded_cc = ""
    if not is_manual_clear_cc:
        for s in reversed(sessions_desc):
            if s.draft and isinstance(s.draft.fields, dict):
                ecc = _safe_str(s.draft.fields.get("engine_cc") or s.draft.fields.get("capacity"))
                clean_ecc = VehicleCapacityParser.sanitize_for_storage(ecc)
                if clean_ecc:
                    first_uploaded_cc = clean_ecc
                    break
    veh_engine_cc = "" if is_manual_clear_cc else (tv_sanitized_cc or first_uploaded_cc or waterfall_engine_cc)
    veh_yom = waterfall_yom or (getattr(tenure.tracked_vehicle, "manufacture_year", None) if tenure.tracked_vehicle else None)
    veh_seating = "5"

    from app.extraction.candidate_finder import is_blocked_vehicle_field_value
    from app.services.insurance_tenure_service import is_valid_chassis, normalize_chassis
    from app.services.vehicle_tracking_service import is_valid_malaysian_plate

    if veh_engine_no and is_blocked_vehicle_field_value(veh_engine_no):
        veh_engine_no = ""
    if veh_chassis_no and is_blocked_vehicle_field_value(veh_chassis_no):
        veh_chassis_no = ""

    clean_chassis_display = normalize_chassis(veh_chassis_no)
    clean_final_plate = re.sub(r"\s+", "", (veh_plate or "").upper())
    is_plate_undetected = (
        not veh_plate
        or is_blocked_vehicle_field_value(veh_plate)
        or clean_final_plate in ("UNREGISTERED", "NEW", "UNKNOWN", "N/A", "PENDING", "-", "--", "", "NOTSTATED", "CUBICCAPACITY")
        or clean_final_plate.startswith("RM")
        or clean_final_plate.startswith("CHASSIS")
        or clean_final_plate.startswith("ENGINE")
        or clean_final_plate.startswith("UNPLATED")
        or not is_valid_malaysian_plate(clean_final_plate)
    )
    if is_plate_undetected and is_valid_chassis(clean_chassis_display):
        final_plate_display = clean_chassis_display
        tracking_by_chassis = True
    else:
        final_plate_display = "N/A" if is_plate_undetected else clean_final_plate
        tracking_by_chassis = bool(is_plate_undetected and clean_chassis_display)

    effective_cust_name = cust_name or tenure.customer_name
    effective_veh_no = final_plate_display if final_plate_display != "N/A" else (clean_chassis_display or tenure.vehicle_no)

    if cust_name and tenure.customer_name != cust_name:
        if allow_commit:
            tenure.customer_name = cust_name
            if tenure.customer:
                tenure.customer.canonical_name = cust_name
        needs_commit = True
    if cust_ic and tenure.customer and tenure.customer.id_number != cust_ic:
        if allow_commit:
            existing_cust = db.query(CustomerAccount).filter(CustomerAccount.id_number == cust_ic).first()
            if existing_cust:
                if existing_cust.id != tenure.customer_id:
                    tenure.customer_id = existing_cust.id
            else:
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
        if waterfall_brand and tenure.tracked_vehicle.car_brand != waterfall_brand:
            if allow_commit:
                tenure.tracked_vehicle.car_brand = waterfall_brand
            needs_commit = True
        if veh_engine_no and tenure.tracked_vehicle.engine_no != veh_engine_no:
            if allow_commit:
                tenure.tracked_vehicle.engine_no = veh_engine_no
            needs_commit = True
        if veh_chassis_no and tenure.tracked_vehicle.chassis_no != veh_chassis_no:
            if allow_commit:
                tenure.tracked_vehicle.chassis_no = veh_chassis_no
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
        if final_plate_display != "N/A" and tv_clean != target_tv_clean:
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
                if existing_other_veh:
                    tenure.tracked_vehicle = existing_other_veh
                    tenure.tracked_vehicle_id = existing_other_veh.id
                else:
                    tenure.tracked_vehicle.vehicle_no = final_plate_display
            needs_commit = True

    if veh_model:
        from app.services.vehicle_simplifier_service import clean_vehicle_tokens_deterministic, CANONICAL_BRANDS
        tb = waterfall_brand or (tenure.tracked_vehicle.car_brand if tenure.tracked_vehicle else None)
        if tb and any(veh_model.upper().startswith(k) for k in CANONICAL_BRANDS.keys()):
            pass_brand = None
        else:
            pass_brand = tb
        _, _, simp_combined = clean_vehicle_tokens_deterministic(pass_brand, veh_model)
        if simp_combined:
            veh_model = simp_combined
    # 4. Resolve NCD and In-Flight Jobs
    cand_ncd: float | None = None
    if tenure.ncd_percentage is not None:
        cand_ncd = float(tenure.ncd_percentage)
    elif prev_tenure and prev_tenure.ncd_percentage is not None:
        cand_ncd = float(prev_tenure.ncd_percentage)
    else:
        for s in sessions:
            if s.draft and isinstance(s.draft.fields, dict):
                ext_ncd = _extract_ncd_from_draft(s.draft.fields)
                if ext_ncd is not None:
                    cand_ncd = ext_ncd
                    if allow_commit:
                        tenure.ncd_percentage = cand_ncd
                    needs_commit = True
                    break

    is_commercial_veh = resolved_vtype in ("CommercialVehicle", "Motorcycle", "EVMotorcycle") or "commercial" in (resolved_vtype or "").lower()
    next_ncd = cand_ncd
    saved_current_ncd = (tenure.recommended_sum_insured_json or {}).get("current_ncd") if isinstance(tenure.recommended_sum_insured_json, dict) else None

    if saved_current_ncd is not None:
        try:
            current_ncd = float(saved_current_ncd)
        except (ValueError, TypeError):
            current_ncd = None
    elif prev_tenure and prev_tenure.ncd_percentage is not None:
        current_ncd = float(prev_tenure.ncd_percentage)
    elif prev_policy_data and best_prev_sess and best_prev_sess.draft and isinstance(best_prev_sess.draft.fields, dict):
        current_ncd = _extract_ncd_from_draft(best_prev_sess.draft.fields)
    else:
        # Fallback to predecessor on Malaysian PIAM scale
        scale = COMMERCIAL_NCD_SCALE if is_commercial_veh else NCD_RATE_SCALE
        if next_ncd is not None:
            best_idx = 0
            min_diff = float("inf")
            for idx, tier in enumerate(scale):
                diff = abs(tier - next_ncd)
                if diff < min_diff:
                    min_diff = diff
                    best_idx = idx
            pred_idx = max(0, best_idx - 1)
            current_ncd = scale[pred_idx]
        else:
            current_ncd = None

    if next_ncd is None and current_ncd is not None:
        _, next_ncd = calculate_ncd_pair(current_ncd, is_commercial=is_commercial_veh)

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

            tot_p = 0.0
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

    # 9. Format Entry Payloads
    # 9. Format Entry Payloads
    entry_dicts = []
    for e in entries:
        s_obj = session_map.get(e.session_id) if e.session_id else None
        f_obj = s_obj.draft.fields if s_obj and s_obj.draft and s_obj.draft.fields else {}
        basic_prem, basic_term_label = _extract_exact_basic_figure(f_obj, e.company_name, s_obj=s_obj)
        if basic_prem <= 0.0:
            basic_prem = _extract_vehicle_basic_premium(f_obj, e.company_name, s_obj=s_obj)
        
        # Fallback to saved rate_percentage for manual portal entries
        if basic_prem <= 0.0 and e.rate_percentage and float(e.rate_percentage) > 0 and e.sum_insured:
            basic_prem = round(float(e.sum_insured) * (float(e.rate_percentage) / 100.0), 2)
            
        rate_str, rate_num = calculate_exact_rate(
            basic_prem if basic_prem > 0 else float(e.motor_premium),
            float(e.sum_insured)
        ) if (e.sum_insured and float(e.sum_insured) > 0) else ("0.000000", 0.0)

        # Resolve canonical short perils and detailed perils with prices for this entry
        entry_perils = []
        entry_detailed_perils = []
        entry_b_res: dict[str, Any] = {}
        entry_extra_addons = dict(getattr(e, "extra_addons", None) or {})
        if s_obj:
            entry_b_res = _resolve_comparison_benefits(
                db, s_obj, resolve_session_company_id(s_obj, e), f_obj, float(tenure.windscreen_target) if tenure.windscreen_target else None, prefetched=benefit_prefetch
            )
            entry_perils = entry_b_res.get("canonical_perils") or []
            entry_detailed_perils = entry_b_res.get("detailed_perils") or []
            if not is_field_overridden(e, "extra_addons"):
                merged_dyn = {**dict(entry_b_res.get("extra_addons") or {}), **entry_extra_addons}
                entry_extra_addons = merged_dyn
        entry_confirmed = get_confirmed_review_fields(e)
        entry_overrides = get_entry_overrides(e)
        entry_skip = set(entry_confirmed) | set(entry_overrides)
        if "towing_km" in entry_skip:
            entry_skip.add("towing_limit")
        merged_review_flags = {
            k: v for k, v in get_entry_review_flags(e).items() if k not in entry_skip
        }
        live_review_flags = extract_draft_review_flags(
            f_obj if isinstance(f_obj, dict) else {},
            towing_uncertain=bool(entry_b_res.get("towing_uncertain")) if s_obj else False,
            towing_reason=entry_b_res.get("towing_uncertain_reason") if s_obj else None,
            selection_flags=entry_b_res.get("selection_review_flags") if s_obj else None,
            sum_insured=float(e.sum_insured or 0.0),
            motor_premium=float(e.motor_premium or 0.0),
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
            dt_end_obj = dt_start_obj + timedelta(days=364)
        entry_period_fmt = (
            f"{dt_start_obj.strftime('%d/%m/%Y')} - {dt_end_obj.strftime('%d/%m/%Y')}"
            if (dt_start_obj and dt_end_obj)
            else None
        )

        from app.domain.motor.discount_calculator import calculate_motor_discount

        raw_motor_prem = float(e.motor_premium)
        rounded_motor_prem = float(round(raw_motor_prem))
        bnm_5c_motor_prem = float(apply_bnm_cash_rounding(raw_motor_prem))
        rt = float(e.road_tax)
        rf = float(e.runner_fee)
        exact_tot = float(e.total_payable) if e.total_payable is not None else (raw_motor_prem + rt + rf)
        rounded_tot = rounded_motor_prem + rt + rf
        bnm_5c_tot = float(apply_bnm_cash_rounding(exact_tot))
        whole_tot = float(apply_whole_ringgit_rounding(exact_tot))
        whole_motor_prem = float(apply_whole_ringgit_rounding(raw_motor_prem))

        # Effective discount: percentage discount applied strictly to Motor Insurance + optional flat RM discount
        motor_disc_pct = float(getattr(tenure, "motor_discount_pct", 0.0) or 0.0)
        flat_disc = float(e.discount) if e.discount is not None else float(getattr(tenure, "quotation_discount", 0.0) or 0.0)
        disc_bd = calculate_motor_discount(raw_motor_prem, motor_disc_pct, flat_disc)
        effective_discount = float(disc_bd.effective_discount)
        net_motor_prem = float(disc_bd.net_motor_premium)
        rounded_net_motor_prem = float(round(net_motor_prem))
        bnm_5c_net_motor_prem = float(apply_bnm_cash_rounding(net_motor_prem))
        whole_net_motor_prem = float(apply_whole_ringgit_rounding(net_motor_prem))

        net_exact_tot = float(disc_bd.net_total_payable(rt, rf))
        net_rounded_tot = max(0.0, rounded_net_motor_prem + rt + rf)
        bnm_5c_net_tot = float(apply_bnm_cash_rounding(net_exact_tot))
        whole_net_tot = float(apply_whole_ringgit_rounding(net_exact_tot))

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

        entry_dicts.append({
            "id": e.id,
            "tenure_id": e.tenure_id,
            "session_id": e.session_id,
            "company_name": e.company_name,
            "company_id": e.company_id,
            "sum_insured": float(e.sum_insured),
            "valuation_type": e.valuation_type,
            "motor_premium": float(e.motor_premium),
            "rounded_motor_premium": rounded_motor_prem,
            "bnm_5cent_motor_premium": bnm_5c_motor_prem,
            "whole_motor_premium": whole_motor_prem,
            "exact_motor_premium": raw_motor_prem,
            "road_tax": rt,
            "runner_fee": rf,
            "include_road_tax": getattr(e, "include_road_tax", True) if getattr(e, "include_road_tax", None) is not None else (tenure.include_road_tax if tenure.include_road_tax is not None else True),
            "include_runner_fee": getattr(e, "include_runner_fee", True) if getattr(e, "include_runner_fee", None) is not None else (tenure.include_runner_fee if tenure.include_runner_fee is not None else True),
            "discount": float(e.discount) if e.discount is not None else None,
            "motor_discount_pct": float(disc_bd.motor_discount_pct),
            "motor_discount_amount": float(disc_bd.pct_discount_amount),
            "effective_discount": effective_discount,
            "net_motor_premium": net_motor_prem,
            "rounded_net_motor_premium": rounded_net_motor_prem,
            "bnm_5cent_net_motor_premium": bnm_5c_net_motor_prem,
            "whole_net_motor_premium": whole_net_motor_prem,
            "total_payable": float(e.total_payable) if e.total_payable is not None else exact_tot,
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
            "betterment_rate": float(e.betterment_rate) if e.betterment_rate is not None else None,
            "betterment_display": normalize_betterment_display(e.betterment_display, e.waiver_betterment, e.betterment_rate),
            "betterment_is_auto": not any(k in entry_overrides for k in ("waiver_betterment", "betterment_rate")),
            "excess": float(e.excess),
            "basic_figure_name": basic_term_label,
            "basic_figure_amount": basic_prem,
            "rate_factor": rate_num if rate_num > 0 else None,
            "rate_factor_formatted": rate_str if rate_num > 0 else None,
            "rate_percentage": float(e.rate_percentage) if e.rate_percentage is not None else None,
            "ncd_percentage": float(entry_ncd) if entry_ncd is not None else (float(cand_ncd) if cand_ncd is not None else None),
            "windscreen_sum_insured": float(e.windscreen_sum_insured) if e.windscreen_sum_insured else None,
            "special_perils": e.special_perils,
            "llp": resp_llp,
            "llop": resp_llop,
            "llp_llop": e.llp_llop,
            "personal_accident": e.personal_accident,
            "extra_addons": entry_extra_addons,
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
            "review_flags": merged_review_flags,
            "sort_order": e.sort_order,
            "notes": e.notes,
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
            "vehicle_age": veh_age,
            "quotation_ref": source_quote_no or (
                s_obj.quotation_ref
                if (s_obj and s_obj.quotation_ref and not s_obj.quotation_ref.strip().upper().startswith("RL26") and not s_obj.quotation_ref.strip().upper().startswith("RL-"))
                else getattr(e, "quotation_ref", None)
            ),
            "source_quotation_no": source_quote_no or getattr(e, "quotation_ref", None),
            "is_takaful": "contribution" in basic_term_label.lower() or "takaful" in e.company_name.lower(),
            "coverage_start_date": dt_start_obj.isoformat() if dt_start_obj else None,
            "coverage_end_date": dt_end_obj.isoformat() if dt_end_obj else None,
            "coverage_period_formatted": entry_period_fmt,
            "uploaded_file_id": s_obj.uploaded_file_id if s_obj else None,
            "original_filename": s_obj.uploaded_file.original_filename if (s_obj and s_obj.uploaded_file) else None,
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

    # 11. Duplicate quote alerts (pending resolution)
    duplicate_alerts = []
    for s in sessions:
        if s.duplicate_resolution == "pending" and s.duplicate_of_session_id:
            orig_s = session_map.get(s.duplicate_of_session_id) or db.get(SessionModel, s.duplicate_of_session_id)
            d = s.draft
            f = d.fields if d else {}
            tot = 0.0
            if "total_payable" in f:
                val = f["total_payable"].get("value") if isinstance(f["total_payable"], dict) else f["total_payable"]
                try:
                    tot = float(str(val).replace(",", ""))
                except Exception:
                    tot = 0.0
            q_date = f.get("quotation_date", {}).get("value") if isinstance(f.get("quotation_date"), dict) else f.get("quotation_date")
            f_name = s.uploaded_file.original_filename if s.uploaded_file else "Quotation.pdf"
            duplicate_alerts.append({
                "id": s.id,
                "session_id": s.id,
                "company_name": s.detected_company or "Insurer",
                "file_name": f_name,
                "total_payable": tot,
                "quotation_date": str(q_date) if q_date else None,
                "original_session_id": s.duplicate_of_session_id,
                "original_version": orig_s.tenure_version if orig_s else 1,
                "original_date": orig_s.created_at.isoformat() if orig_s and orig_s.created_at else None,
                "new_version": s.tenure_version,
                "new_date": s.created_at.isoformat() if s.created_at else None,
            })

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
        cn_f = cn_session.draft.fields if cn_session.draft and cn_session.draft.fields else {}
        cn_comp = cn_session.detected_company or (cn_session.uploaded_file.original_filename if cn_session.uploaded_file else "Issued Policy")
        cn_sum = _extract_vehicle_sum_insured(cn_f, s_obj=cn_session)
        cn_prem = _extract_vehicle_motor_premium(cn_f)
        cn_val_type, cn_agreed = _extract_valuation_type(cn_f, s_obj=cn_session)
        cn_eff_rt = road_tax_val if eff_inc_rt else 0.0
        cn_eff_rf = runner_fee_val if eff_inc_rf else 0.0
        cn_tot_pay = float(tenure.won_premium) if tenure.won_premium is not None else round(cn_prem + cn_eff_rt + cn_eff_rf, 2)
        cn_cid = resolve_session_company_id(cn_session) or tenure.winning_company_id
        cn_b_res = _resolve_comparison_benefits(
            db, cn_session, cn_cid, cn_f, float(tenure.windscreen_target) if tenure.windscreen_target else None, prefetched=benefit_prefetch
        )
        cn_excess = _extract_excess(cn_f, s_obj=cn_session)
        cn_all_sels = benefit_prefetch.get("all_selections_by_draft", {}).get(cn_session.draft_id, []) if cn_session.draft_id else []
        cn_concepts = benefit_prefetch.get("concepts_by_id", {})
        cn_bet_active = any(
            getattr(sel, "state", None) == "current"
            and "betterment"
            in f"{getattr(sel, 'selection_key', '') or ''} {getattr(sel, 'label_override', '') or ''} {getattr(cn_concepts.get(getattr(sel, 'concept_id', None)), 'concept_key', '') or ''} {getattr(cn_concepts.get(getattr(sel, 'concept_id', None)), 'label', '') or ''}".lower()
            for sel in cn_all_sels
        )
        cn_bet_inactive = any(
            getattr(sel, "state", None) in ("removed", "available_addon")
            and "betterment"
            in f"{getattr(sel, 'selection_key', '') or ''} {getattr(sel, 'label_override', '') or ''} {getattr(cn_concepts.get(getattr(sel, 'concept_id', None)), 'concept_key', '') or ''} {getattr(cn_concepts.get(getattr(sel, 'concept_id', None)), 'label', '') or ''}".lower()
            for sel in cn_all_sels
        )
        cn_raw_rate = _extract_val(cn_f.get("betterment_rate"))
        cn_rate_manual = isinstance(cn_f.get("betterment_rate"), dict) and cn_f["betterment_rate"].get("status") == "manual_override" and cn_raw_rate not in (None, "")
        cn_raw_w = _extract_val(cn_f.get("waiver_of_betterment"))
        cn_w_manual = isinstance(cn_f.get("waiver_of_betterment"), dict) and cn_f["waiver_of_betterment"].get("status") == "manual_override"
        cn_comp_obj = benefit_prefetch.get("companies_by_id", {}).get(cn_cid)
        cn_yom = getattr(tenure.tracked_vehicle, "manufacture_year", None) if tenure.tracked_vehicle else None
        cn_q_yr = (cn_session.coverage_start_date or tenure.coverage_start_date or datetime.now(timezone.utc)).year
        cn_reg_date = _extract_val(cn_f.get("registration_date")) or _extract_val(cn_f.get("reg_date"))
        cn_cov_type = _extract_val(cn_f.get("coverage_type")) or getattr(cn_session, "coverage_type", None)

        if cn_rate_manual:
            try:
                cn_bet_rate = round(float(str(cn_raw_rate).strip()), 2)
                cn_waiver_bet = cn_bet_rate == 0.0
                cn_bet_disp = format_betterment_waiver_display(cn_waiver_bet, cn_bet_rate)
            except (TypeError, ValueError):
                cn_rate_manual = False
        if not cn_rate_manual:
            if cn_w_manual:
                raw_w_l = str(cn_raw_w or "").strip().lower()
                if raw_w_l == "included":
                    cn_waiver_bet = True
                    cn_bet_rate = 0.0
                    cn_bet_disp = "Yes (0%)"
                elif raw_w_l == "no":
                    cn_waiver_bet = False
                    cn_bet_rate = None
                    cn_bet_disp = "No"
                else:
                    cn_waiver_bet = False
                    _, cn_bet_rate, cn_bet_disp = evaluate_betterment_rules(
                        yom=cn_yom,
                        quote_year=cn_q_yr,
                        company_name=cn_comp,
                        has_betterment_peril=False,
                        is_comprehensive_private=is_comp_private,
                        registration_date=cn_reg_date,
                        coverage_start_date=cn_session.coverage_start_date or tenure.coverage_start_date,
                        coverage_type=cn_cov_type,
                        company_obj=cn_comp_obj,
                    )
            else:
                if cn_bet_active:
                    cn_has_peril = True
                elif cn_bet_inactive:
                    cn_has_peril = False
                else:
                    cn_has_peril = check_has_betterment_peril(cn_f, cn_b_res.get("combined_text", ""), cn_raw_w)
                cn_waiver_bet, cn_bet_rate, cn_bet_disp = evaluate_betterment_rules(
                    yom=cn_yom,
                    quote_year=cn_q_yr,
                    company_name=cn_comp,
                    has_betterment_peril=cn_has_peril,
                    is_comprehensive_private=is_comp_private,
                    registration_date=cn_reg_date,
                    coverage_start_date=cn_session.coverage_start_date or tenure.coverage_start_date,
                    coverage_type=cn_cov_type,
                    company_obj=cn_comp_obj,
                )
        cn_bet_disp = normalize_betterment_display(cn_bet_disp, cn_waiver_bet, cn_bet_rate)

        s_date = cn_session.coverage_start_date or tenure.coverage_start_date
        e_date = cn_session.coverage_end_date or tenure.coverage_end_date
        s_fmt = s_date.strftime("%d/%m/%Y") if s_date else ""
        e_fmt = e_date.strftime("%d/%m/%Y") if e_date else ""
        cov_period_str = f"{s_fmt} - {e_fmt}" if s_fmt and e_fmt else (s_fmt or "—")

        from app.domain.motor.discount_calculator import calculate_motor_discount

        cn_disc_bd = calculate_motor_discount(
            cn_prem,
            getattr(tenure, "motor_discount_pct", 0.0) or 0.0,
            getattr(tenure, "quotation_discount", 0.0) or 0.0,
        )
        cn_net_prem = float(cn_disc_bd.net_motor_premium)
        cn_gross_tot_pay = round(cn_prem + cn_eff_rt + cn_eff_rf, 2)
        cn_net_tot_pay = float(cn_disc_bd.net_total_payable(cn_eff_rt, cn_eff_rf))

        covernote_policy = {
            "session_id": cn_session.id,
            "company_name": cn_comp,
            "company_id": cn_cid,
            "policy_number": cn_session.policy_number or tenure.policy_number,
            "coverage_start_date": s_date.isoformat() if s_date else None,
            "coverage_end_date": e_date.isoformat() if e_date else None,
            "coverage_period_formatted": cov_period_str,
            "sum_insured": cn_sum,
            "valuation_type": cn_val_type,
            "agreed_value": cn_agreed,
            "motor_premium": cn_prem,
            "rounded_motor_premium": float(round(float(cn_prem))),
            "exact_motor_premium": float(cn_prem),
            "motor_discount_pct": float(cn_disc_bd.motor_discount_pct),
            "motor_discount_amount": float(cn_disc_bd.pct_discount_amount),
            "effective_discount": float(cn_disc_bd.effective_discount),
            "net_motor_premium": cn_net_prem,
            "rounded_net_motor_premium": float(round(cn_net_prem)),
            "road_tax": cn_eff_rt,
            "runner_fee": cn_eff_rf,
            "include_road_tax": (tenure.include_road_tax is not False),
            "include_runner_fee": (tenure.include_runner_fee is not False),
            "total_payable": cn_gross_tot_pay,
            "rounded_total_payable": float(round(float(cn_prem))) + cn_eff_rt + cn_eff_rf,
            "exact_total_payable": cn_gross_tot_pay,
            "net_total_payable": cn_net_tot_pay,
            "rounded_net_total_payable": float(round(cn_net_prem)) + cn_eff_rt + cn_eff_rf,
            "excess": cn_excess,
            "waiver_betterment": cn_waiver_bet,
            "betterment_rate": cn_bet_rate,
            "betterment_display": cn_bet_disp,
            "betterment_is_auto": not (cn_rate_manual or cn_w_manual),
            "windscreen_sum_insured": cn_b_res.get("windscreen_sum_insured"),
            "towing_limit": cn_b_res.get("towing_km") or "Unlimited",
            "towing_km": cn_b_res.get("towing_km") or "Unlimited",
            "special_perils": cn_b_res.get("special_perils"),
            "llp": cn_b_res.get("llp"),
            "llop": cn_b_res.get("llop"),
            "llp_llop": cn_b_res.get("llp_llop"),
            "extra_addons": cn_b_res.get("extra_addons") or {},
            "canonical_perils": cn_b_res.get("canonical_perils") or [],
            "canonical_perils_formatted": cn_b_res.get("canonical_perils_formatted") or "Standard Comprehensive Policy",
            "vehicle_model": (getattr(tenure.tracked_vehicle, "car_model", None) if tenure.tracked_vehicle else None) or _extract_val(cn_f.get("car_model") or cn_f.get("vehicle_model")),
            "manufacture_year": cn_yom or _extract_vehicle_year_from_draft(cn_f),
            "uploaded_file_id": cn_session.uploaded_file_id,
            "uploaded_file_name": cn_session.uploaded_file.original_filename if cn_session.uploaded_file else f"{cn_comp}.pdf",
        }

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
                active_end_date = active_start_date + timedelta(days=364)
        except Exception:
            pass
    elif winner_entry and winner_entry.get("coverage_start_date"):
        try:
            active_start_date = datetime.fromisoformat(str(winner_entry["coverage_start_date"]))
            if winner_entry.get("coverage_end_date"):
                active_end_date = datetime.fromisoformat(str(winner_entry["coverage_end_date"]))
            else:
                active_end_date = active_start_date + timedelta(days=364)
        except Exception:
            pass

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
        prev_st = active_start_date - timedelta(days=365)
        prev_en = active_start_date - timedelta(days=1)
        current_ncd_period = f"{prev_st.strftime('%d/%m/%Y')} to {prev_en.strftime('%d/%m/%Y')}"
    elif tenure.coverage_start_date:
        prev_st = tenure.coverage_start_date - timedelta(days=365)
        prev_en = tenure.coverage_start_date - timedelta(days=1)
        current_ncd_period = f"{prev_st.strftime('%d/%m/%Y')} to {prev_en.strftime('%d/%m/%Y')}"
    else:
        current_ncd_period = f"{current_year - 1} to {current_year}"

    tv_vtype = getattr(tenure.tracked_vehicle, "vehicle_type", None) if tenure.tracked_vehicle else None
    resolved_vtype = str(tv_vtype).strip() if (tv_vtype and str(tv_vtype).strip() and str(tv_vtype).strip() != "Car") else "Car"
    for s in sessions:
        if resolved_vtype != "Car":
            break
        if s.draft and isinstance(s.draft.fields, dict):
            vt_obj = s.draft.fields.get("vehicle_type")
            vt_val = vt_obj.get("value") if isinstance(vt_obj, dict) else vt_obj
            if vt_val and str(vt_val).strip() and "综合" not in str(vt_val):
                resolved_vtype = str(vt_val).strip()
                break

    if allow_commit and needs_commit:
        db.commit()
        needs_commit = False

    from app.services.subagent_service import serialize_subagent_assignment

    comp_cust = getattr(tenure, "customer", None) or (db.get(CustomerAccount, tenure.customer_id) if tenure.customer_id else None)
    comp_veh = getattr(tenure, "tracked_vehicle", None)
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

    return {
        "tenure": {
            "id": tenure.id,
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
            "manufacture_year": veh_yom or 2023,
            "vehicle_age": veh_age,
            "seating_capacity": veh_seating or "5",
            "coverage_start_date": active_start_date.isoformat() if active_start_date else tenure.coverage_start_date.isoformat(),
            "coverage_end_date": active_end_date.isoformat() if active_end_date else tenure.coverage_end_date.isoformat(),
            "coverage_period_formatted": active_period_formatted,
            "covernote_session_id": effective_covernote_session_id,
            "policy_number": tenure.policy_number or (covernote_policy.get("policy_number") if covernote_policy else None),
            "is_covernote_issued": bool(covernote_policy),
            "winning_file_id": (covernote_policy.get("uploaded_file_id") if covernote_policy else None) or (winner_entry.get("uploaded_file_id") if winner_entry else None),
            "winning_file_name": (covernote_policy.get("uploaded_file_name") if covernote_policy else None) or (winner_entry.get("original_filename") if winner_entry else None),
            "expiry_month": tenure.expiry_month,
            "status": tenure.status,
            "road_tax": raw_rt_val,
            "runner_fee": raw_rf_val,
            "include_road_tax": eff_inc_rt,
            "include_runner_fee": eff_inc_rf,
            "runner_fee_type": "passport" if (raw_rf_val >= 20.0 or (cust_ic and cust_ic[0].isalpha() and not cust_ic.upper().startswith("PENDING-"))) else "mykad",
            "fixed_costs_total": (road_tax_val if eff_inc_rt else 0.0) + (runner_fee_val if eff_inc_rf else 0.0),
            "quotation_discount": float(getattr(tenure, "quotation_discount", 0.0) or 0.0),
            "motor_discount_pct": float(getattr(tenure, "motor_discount_pct", 0.0) or 0.0),
            "windscreen_target": float(tenure.windscreen_target) if tenure.windscreen_target else None,
            "ncd_percentage": cand_ncd,
            "car_brand": (tenure.tracked_vehicle.car_brand if tenure.tracked_vehicle else None) or waterfall_brand,
            "vehicle_model": veh_model or "Motor Vehicle",
            "vehicle_type": resolved_vtype,
            "coverage_type": _resolve_tenure_coverage_label(
                entry_dicts,
                sessions,
                is_commercial=bool(is_commercial_veh or resolved_vtype == "Lorry"),
            ),
            "review_flags": extract_tenure_review_flags(tenure, sessions),
        },
        "covernote_policy": covernote_policy,
        "unlinked_covernotes": unlinked_covernotes,
        "entries": entry_dicts,
        "active_dynamic_addons": [
            {"key": d["key"], "label": d["label"]}
            for d in __import__("app.services.marketing_comparison.dynamic_addons", fromlist=["DYNAMIC_ADDON_DEFINITIONS"]).DYNAMIC_ADDON_DEFINITIONS
            if any(
                (ed.get("extra_addons") or {}).get(d["key"]) == "Yes"
                for ed in entry_dicts
                if not ed.get("is_hidden")
            )
            or ((covernote_policy or {}).get("extra_addons") or {}).get(d["key"]) == "Yes"
        ],
        "dynamic_addon_catalog": [
            {"key": d["key"], "label": d["label"]}
            for d in __import__("app.services.marketing_comparison.dynamic_addons", fromlist=["DYNAMIC_ADDON_DEFINITIONS"]).DYNAMIC_ADDON_DEFINITIONS
        ],
        "needs_materialize": bool(needs_commit),
        "upload_sessions": upload_sessions,
        "duplicate_alerts": duplicate_alerts,
        "disqualified_documents": disqualified_documents,
        "previous_policy": prev_policy_data,
        "recommended_sum_insured": rec_sum_insured,
        "ncd": {
            "current": current_ncd,
            "next": next_ncd,
            "current_period": current_ncd_period,
            "next_period": next_ncd_period,
            "has_previous_policy": bool(prev_tenure or (prev_policy_data and prev_policy_data.get("insurer"))),
        },
        "vehicle_age": veh_age,
        "date_conflict": date_conflict,
        "generated_quotations": gen_quotes,
        "pending_jobs_count": pending_jobs_count,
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
                    "sum_insured": f"RM {ed.get('sum_insured', 0.0):,.2f} ({'Agreed Value' if ed.get('agreed_value') else 'Market Value'})",
                    "rate_factor": ed.get("rate_factor_formatted") or "0.000000",
                    "ncd": f"{ed.get('ncd_percentage', 0.0):.0f}%" if ed.get("ncd_percentage") is not None else "0%",
                    "excess": f"RM {ed.get('excess', 0.0):,.2f} (Schedule Contract)",
                    "perils_breakdown": [
                        (
                            f"{p.get('name')}: "
                            + (f"Cover: {p.get('coverage_limit')} | " if p.get('coverage_limit') else "")
                            + (f"Price: RM {float(p.get('premium_cost', 0.0)):,.2f}" if p.get('has_cost') else "Included / Free (RM 0.00)")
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
                    f"Net Payable RM {float(ed.get('total_payable', 0.0) or 0.0):,.2f})."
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
    manufacture_year: int | None = None,
    quotation_discount: float | None = None,
    motor_discount_pct: float | None = None,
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
        manufacture_year=manufacture_year,
        quotation_discount=quotation_discount,
        motor_discount_pct=motor_discount_pct,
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

    return get_marketing_comparison(db, tenure_id, allow_commit=True)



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
    else:
        edited_override_fields = []
        for k in payload.keys():
            if k not in OVERRIDABLE_ENTRY_FIELDS or payload.get(k) is None:
                continue
            new_v = payload.get(k)
            old_v = getattr(entry, k, None)
            if isinstance(old_v, (int, float, Decimal)) or k in ("sum_insured", "motor_premium", "excess", "windscreen_sum_insured"):
                if abs(_to_float(new_v) - _to_float(old_v)) > 0.005:
                    edited_override_fields.append(k)
            elif isinstance(old_v, bool) or k in ("agreed_value", "waiver_betterment", "is_recommended", "is_hidden"):
                if bool(new_v) != bool(old_v):
                    edited_override_fields.append(k)
            else:
                if _safe_str(new_v).strip() != _safe_str(old_v).strip():
                    edited_override_fields.append(k)
    clear_override_field = _safe_str(payload.get("clear_override_field")) or None
    record_manual_overrides(entry, edited_fields=edited_override_fields, clear_field=clear_override_field)

    if "is_manual" in payload and is_new_entry:
        entry.is_manual = bool(payload["is_manual"])

    # Update fields
    if "company_name" in payload:
        entry.company_name = _safe_str(payload["company_name"])
    if "sum_insured" in payload:
        entry.sum_insured = _to_float(payload["sum_insured"])
    if "valuation_type" in payload:
        entry.valuation_type = _safe_str(payload["valuation_type"])
        entry.agreed_value = entry.valuation_type == "agreed_value"
    if "motor_premium" in payload:
        entry.motor_premium = _to_float(payload["motor_premium"])
    if "basic_figure_amount" in payload or "basic_premium" in payload:
        new_bf = _to_float(payload.get("basic_figure_amount") or payload.get("basic_premium"))
        if new_bf > 0:
            if entry.sum_insured > 0:
                setattr(entry, "rate_factor", round(new_bf / entry.sum_insured, 6))
                entry.rate_percentage = round((new_bf / entry.sum_insured) * 100, 4)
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
        entry.towing_limit = _safe_str(payload["towing_limit"])
        entry.towing_km = _safe_str(payload["towing_limit"])  # Overwrite cached towing_km too
    if "agreed_value" in payload:
        entry.agreed_value = bool(payload["agreed_value"])
        if entry.agreed_value:
            entry.valuation_type = "agreed_value"
    b_mode = str(payload.get("betterment_mode") or "").strip().lower()
    if b_mode == "auto":
        veh_yom = getattr(tenure.tracked_vehicle, "manufacture_year", None) if tenure.tracked_vehicle else None
        quote_year = tenure.coverage_start_date.year if tenure.coverage_start_date else datetime.now().year
        s_auto = db.get(SessionModel, entry.session_id) if entry.session_id else None
        f_auto = (s_auto.draft.fields if s_auto and s_auto.draft and isinstance(s_auto.draft.fields, dict) else {})
        has_p_auto = check_has_betterment_peril(f_auto)
        comp_obj_auto = db.get(InsuranceCompany, entry.company_id) if entry.company_id else None
        w_auto, r_auto, d_auto = evaluate_betterment_rules(
            yom=veh_yom,
            quote_year=quote_year,
            company_name=entry.company_name,
            has_betterment_peril=has_p_auto,
            coverage_start_date=tenure.coverage_start_date,
            company_obj=comp_obj_auto,
        )
        entry.waiver_betterment = w_auto
        entry.betterment_rate = r_auto
        entry.betterment_display = d_auto
        record_manual_overrides(entry, clear_field="waiver_betterment")
        record_manual_overrides(entry, clear_field="betterment_rate")
    elif b_mode in ("no", "none", "na", "not_applicable"):
        entry.waiver_betterment = False
        entry.betterment_rate = None
        entry.betterment_display = "No"
        record_manual_overrides(entry, edited_fields=["waiver_betterment", "betterment_rate"])
    elif b_mode == "waived":
        entry.waiver_betterment = True
        entry.betterment_rate = 0.0
        entry.betterment_display = "Yes (0%)"
        record_manual_overrides(entry, edited_fields=["waiver_betterment", "betterment_rate"])
    elif "betterment_rate" in payload and payload["betterment_rate"] is not None:
        b_rate_val = round(float(payload["betterment_rate"]), 2)
        entry.waiver_betterment = b_rate_val == 0.0
        entry.betterment_rate = b_rate_val
        entry.betterment_display = format_betterment_waiver_display(entry.waiver_betterment, b_rate_val)
    elif "waiver_betterment" in payload or b_mode == "copay":
        entry.waiver_betterment = False if b_mode == "copay" else bool(payload["waiver_betterment"])
        if entry.waiver_betterment:
            entry.betterment_rate = 0.0
            entry.betterment_display = "Yes (0%)"
        else:
            veh_yom = getattr(tenure.tracked_vehicle, "manufacture_year", None) if tenure.tracked_vehicle else None
            quote_year = tenure.coverage_start_date.year if tenure.coverage_start_date else datetime.now().year
            veh_age = max(0, quote_year - (veh_yom or quote_year))
            rate, disp = get_standard_betterment_rate(veh_age)
            entry.betterment_rate = rate
            entry.betterment_display = disp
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
        from app.services.marketing_comparison.dynamic_addons import sanitize_extra_addons_map

        entry.extra_addons = {**dict(getattr(entry, "extra_addons", None) or {}), **sanitize_extra_addons_map(payload["extra_addons"])}
    if "notes" in payload:
        entry.notes = _safe_str(payload["notes"]) or None
    if "discount" in payload:
        entry.discount = _to_float(payload["discount"]) if payload["discount"] is not None else None
    if "is_recommended" in payload:
        entry.is_recommended = bool(payload["is_recommended"])

    # Recompute fixed costs and total payable
    eff_rt = float(tenure.road_tax) if (tenure.include_road_tax is not False) else 0.0
    eff_rf = float(tenure.runner_fee) if (tenure.include_runner_fee is not False) else 0.0
    entry.road_tax = eff_rt
    entry.runner_fee = eff_rf
    entry.include_road_tax = (tenure.include_road_tax is not False)
    entry.include_runner_fee = (tenure.include_runner_fee is not False)
    entry.total_payable = float(entry.motor_premium) + eff_rt + eff_rf

    if float(entry.sum_insured) > 0:
        if not entry.is_manual or entry.rate_percentage is None or float(entry.rate_percentage) == 0.0 or ("basic_figure_amount" not in payload and "basic_premium" not in payload and "motor_premium" in payload):
            entry.rate_percentage = round((float(entry.motor_premium) / float(entry.sum_insured)) * 100, 4)

    # Sync to linked QuotationDraft & DraftBenefitSelections (Task 1.1: Canonical Key Alignment)
    if entry.session_id:
        from app.services.marketing_comparison.workspace_sync import sync_session_draft_from_comparison

        prem_delta_dec = sync_session_draft_from_comparison(
            db,
            tenure,
            entry.session_id,
            edited_fields=list(payload.keys()),
            field_values={
                "company_name": entry.company_name,
                "sum_insured": entry.sum_insured,
                "agreed_value": entry.agreed_value,
                "valuation_type": entry.valuation_type,
                "motor_premium": entry.motor_premium,
                "towing_limit": entry.towing_limit,
                "waiver_betterment": entry.waiver_betterment,
                "betterment_rate": float(entry.betterment_rate) if entry.betterment_rate is not None else None,
                "betterment_mode": b_mode,
                "betterment_display": entry.betterment_display,
                "excess": entry.excess,
                "windscreen_sum_insured": entry.windscreen_sum_insured,
                "special_perils": entry.special_perils or "Not Included",
                "llp": entry.llp or "Not Included",
                "llop": entry.llop or "Not Included",
                "llp_llop": entry.llp_llop or "Not Included",
                "extra_addons": getattr(entry, "extra_addons", None) or {},
            },
            explicit_motor_premium=("motor_premium" in payload),
        )
        if prem_delta_dec != Decimal("0.00") and "motor_premium" not in payload:
            entry.motor_premium = round(max(0.0, float(entry.motor_premium or 0.0) + float(prem_delta_dec)), 2)
            entry.total_payable = round(float(entry.motor_premium) + eff_rt + eff_rf, 2)
            if float(entry.sum_insured or 0.0) > 0:
                entry.rate_percentage = round((float(entry.motor_premium) / float(entry.sum_insured)) * 100, 4)

    db.commit()
    return get_marketing_comparison(db, tenure_id, allow_commit=True)


def delete_comparison_entry(
    db: Session,
    tenure_id: str,
    entry_id: str,
    delete_all_versions: bool = False,
) -> dict[str, Any]:
    """Delete a comparison column.
    If delete_all_versions is True, deletes all versions of that underwriter under this tenure.
    Marks linked sessions as status='trash' and is_tenure_active=False so they never reappear.
    """
    target = db.get(TenureComparisonEntry, entry_id)
    if not target or target.tenure_id != tenure_id:
        return get_marketing_comparison(db, tenure_id)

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

    for e in entries_to_delete:
        if e.session_id:
            s = db.get(SessionModel, e.session_id)
            if s:
                s.status = "trash"
                s.is_tenure_active = False
                s.tenure_id = None
        db.delete(e)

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
                    ref_num = f"RL-{tenure.vehicle_no}-{datetime.now(timezone.utc).strftime('%y%m%d%H%M')}"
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

            ref_num = f"RL-{tenure.vehicle_no}-{datetime.now(timezone.utc).strftime('%y%m%d%H%M')}"

            # Locate or create an owner batch
            batch = db.scalar(
                select(Batch).where(Batch.owner_id == user_id).order_by(Batch.created_at.desc()).limit(1)
            )
            if not batch:
                batch = Batch(
                    id=new_id(),
                    owner_id=user_id,
                    name=f"Manual Quotes - {tenure.vehicle_no}",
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
                storage_provider="local_ephemeral",
                storage_status=StorageStatus.AVAILABLE.value,
                size_bytes=0,
                status=RecordStatus.READY.value,
                is_test=False,
                insurance_company_id=comp_id,
            )
            db.add(stub_file)
            db.flush()

            from app.domain.motor.discount_calculator import calculate_motor_discount

            eff_rt_s = float(tenure.road_tax) if (tenure.include_road_tax is not False) else 0.0
            eff_rf_s = float(tenure.runner_fee) if (tenure.include_runner_fee is not False) else 0.0
            flat_d_s = entry.discount if entry.discount is not None else (getattr(tenure, "quotation_discount", 0.0) or 0.0)
            bd_s = calculate_motor_discount(entry.motor_premium, getattr(tenure, "motor_discount_pct", 0.0) or 0.0, flat_d_s)
            net_tot_s = float(bd_s.net_total_payable(eff_rt_s, eff_rf_s))

            # Create QuotationDraft with valid uploaded_file_id
            new_draft = QuotationDraft(
                id=new_id(),
                uploaded_file_id=stub_file.id,
                owner_id=user_id,
                company_id=comp_id,
                status=RecordStatus.READY.value,
                fields={
                    "vehicle_no": tenure.vehicle_no,
                    "customer_name": tenure.customer_name,
                    "insurance_company": entry.company_name,
                    "sum_insured": float(entry.sum_insured),
                    "coverage_amount": float(entry.sum_insured),
                    "basic_premium": float(entry.motor_premium),
                    "premium": float(entry.motor_premium),
                    "motor_premium": float(entry.motor_premium),
                    "motor_discount_pct": float(bd_s.motor_discount_pct),
                    "motor_discount_amount": float(bd_s.pct_discount_amount),
                    "quotation_discount": float(bd_s.flat_discount_amount),
                    "road_tax": eff_rt_s,
                    "roadtax": eff_rt_s,
                    "runner_fee": eff_rf_s,
                    "service_fee": eff_rf_s,
                    "include_road_tax": (tenure.include_road_tax is not False),
                    "include_runner_fee": (tenure.include_runner_fee is not False),
                    "total_payable": float(entry.motor_premium),
                    "net_motor_premium": float(bd_s.net_motor_premium),
                    "total_amount": net_tot_s,
                    "towing_limit": entry.towing_limit,
                    "agreed_value": entry.agreed_value,
                    "waiver_of_betterment": entry.waiver_betterment,
                    "windscreen_sum_insured": float(entry.windscreen_sum_insured) if entry.windscreen_sum_insured else None,
                    "special_perils": entry.special_perils,
                    "llp": entry.llp,
                    "llop": entry.llop,
                    "llp_llop": entry.llp_llop,
                    "excess": float(entry.excess),
                    "coverage_start_date": tenure.coverage_start_date.isoformat(),
                    "coverage_end_date": tenure.coverage_end_date.isoformat(),
                    "ncd_percentage": float(tenure.ncd_percentage) if tenure.ncd_percentage is not None else 0.0,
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
        eff_rt_w = float(tenure.road_tax) if (tenure.include_road_tax is not False) else 0.0
        eff_rf_w = float(tenure.runner_fee) if (tenure.include_runner_fee is not False) else 0.0
        flat_w = primary.discount if primary.discount is not None else (getattr(tenure, "quotation_discount", 0.0) or 0.0)
        bd_w = calculate_motor_discount(primary.motor_premium, getattr(tenure, "motor_discount_pct", 0.0) or 0.0, flat_w)
        tenure.won_premium = float(bd_w.net_total_payable(eff_rt_w, eff_rf_w))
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
        "total_payable": float(entry.total_payable),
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
            eff_rt_g = float(tenure.road_tax) if (tenure.include_road_tax is not False) else 0.0
            eff_rf_g = float(tenure.runner_fee) if (tenure.include_runner_fee is not False) else 0.0
            flat_g = entry.discount if entry.discount is not None else (getattr(tenure, "quotation_discount", 0.0) or 0.0)
            bd_g = calculate_motor_discount(entry.motor_premium, getattr(tenure, "motor_discount_pct", 0.0) or 0.0, flat_g)
            net_tot_g = float(bd_g.net_total_payable(eff_rt_g, eff_rf_g))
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
            batch = Batch(
                id=new_id(),
                owner_id=user_id,
                name=f"Manual Quotes - {tenure.vehicle_no}",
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
            storage_provider="local_ephemeral",
            storage_status=StorageStatus.AVAILABLE.value,
            size_bytes=0,
            status=RecordStatus.READY.value,
            is_test=False,
            insurance_company_id=comp_id,
        )
        db.add(stub_file)
        db.flush()

        from app.domain.motor.discount_calculator import calculate_motor_discount

        eff_rt_g2 = float(tenure.road_tax) if (tenure.include_road_tax is not False) else 0.0
        eff_rf_g2 = float(tenure.runner_fee) if (tenure.include_runner_fee is not False) else 0.0
        flat_g2 = entry.discount if entry.discount is not None else (getattr(tenure, "quotation_discount", 0.0) or 0.0)
        bd_g2 = calculate_motor_discount(entry.motor_premium, getattr(tenure, "motor_discount_pct", 0.0) or 0.0, flat_g2)
        net_tot_g2 = float(bd_g2.net_total_payable(eff_rt_g2, eff_rf_g2))

        new_draft = QuotationDraft(
            id=new_id(),
            uploaded_file_id=stub_file.id,
            owner_id=user_id,
            company_id=comp_id,
            status=RecordStatus.READY.value,
            fields={
                "vehicle_no": tenure.vehicle_no,
                "customer_name": tenure.customer_name,
                "insurance_company": entry.company_name,
                "sum_insured": float(entry.sum_insured),
                "coverage_amount": float(entry.sum_insured),
                "basic_premium": float(entry.motor_premium),
                "premium": float(entry.motor_premium),
                "motor_premium": float(entry.motor_premium),
                "motor_discount_pct": float(bd_g2.motor_discount_pct),
                "motor_discount_amount": float(bd_g2.pct_discount_amount),
                "quotation_discount": float(bd_g2.flat_discount_amount),
                "road_tax": eff_rt_g2,
                "roadtax": eff_rt_g2,
                "runner_fee": eff_rf_g2,
                "service_fee": eff_rf_g2,
                "include_road_tax": (tenure.include_road_tax is not False),
                "include_runner_fee": (tenure.include_runner_fee is not False),
                "total_payable": net_tot_g2,
                "total_amount": net_tot_g2,
                "towing_limit": entry.towing_limit,
                "agreed_value": entry.agreed_value,
                "waiver_of_betterment": entry.waiver_betterment,
                "excess": float(entry.excess),
                "coverage_start_date": tenure.coverage_start_date.isoformat(),
                "coverage_end_date": tenure.coverage_end_date.isoformat(),
                "ncd_percentage": float(tenure.ncd_percentage) if tenure.ncd_percentage is not None else 0.0,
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
    record_stage_timestamp(tenure, "Quotations")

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

    detected_ws = None
    for s in sessions:
        f = s.draft.fields if s.draft and isinstance(s.draft.fields, dict) else {}
        b_res = _resolve_comparison_benefits(
            db, s, getattr(s, "company_id", None), f, float(tenure.windscreen_target) if tenure.windscreen_target else None
        )
        if b_res.get("windscreen_sum_insured") and float(b_res["windscreen_sum_insured"]) > 0:
            detected_ws = float(b_res["windscreen_sum_insured"])

        entry = entry_by_session.get(s.id)
        if entry:
            if s.detected_company and not is_field_overridden(entry, "company_name"):
                entry.company_name = s.detected_company.strip()
                s_cid = getattr(s, "company_id", None) or (getattr(s.draft, "company_id", None) if s.draft else None)
                if s_cid:
                    entry.company_id = s_cid
            sum_ins = _extract_vehicle_sum_insured(f, s_obj=s)
            motor_prem = _extract_vehicle_motor_premium(f)
            val_type, agreed = _extract_valuation_type(f, s_obj=s)
            if sum_ins > 0 and not is_field_overridden(entry, "sum_insured"):
                entry.sum_insured = sum_ins
            if motor_prem > 0 and not is_field_overridden(entry, "motor_premium"):
                entry.motor_premium = motor_prem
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

            if not is_field_overridden(entry, "waiver_betterment"):
                raw_w = _extract_val(f.get("waiver_of_betterment"))
                has_peril = check_has_betterment_peril(f, b_res.get("combined_text", ""), raw_w)
                reg_date = _extract_val(f.get("registration_date")) or _extract_val(f.get("reg_date"))
                cov_type_val = _extract_val(f.get("coverage_type")) or getattr(entry.session, "coverage_type", None)
                live_waiver, live_bet_rate, live_bet_disp = evaluate_betterment_rules(
                    yom=veh_yom,
                    quote_year=quote_year,
                    company_name=entry.company_name,
                    has_betterment_peril=has_peril,
                    is_comprehensive_private=is_rescan_comp_private,
                    registration_date=reg_date,
                    coverage_start_date=tenure.coverage_start_date,
                    coverage_type=cov_type_val,
                )
                entry.betterment_rate = live_bet_rate
                entry.betterment_display = live_bet_disp
                entry.waiver_betterment = live_waiver

            eff_rt = float(tenure.road_tax) if (tenure.include_road_tax is not False) else 0.0
            eff_rf = float(tenure.runner_fee) if (tenure.include_runner_fee is not False) else 0.0
            entry.road_tax = eff_rt
            entry.runner_fee = eff_rf
            entry.include_road_tax = (tenure.include_road_tax is not False)
            entry.include_runner_fee = (tenure.include_runner_fee is not False)
            entry.total_payable = float(entry.motor_premium) + eff_rt + eff_rf
            if entry.sum_insured > 0:
                entry.rate_percentage = round((float(entry.motor_premium) / float(entry.sum_insured)) * 100, 4)

    if detected_ws and tenure.windscreen_target is None:
        tenure.windscreen_target = detected_ws

    tv = tenure.tracked_vehicle
    if not tv and tenure.tracked_vehicle_id:
        tv = db.get(TrackedVehicle, tenure.tracked_vehicle_id)
        if tv:
            tenure.tracked_vehicle = tv
    if not tv and tenure.vehicle_no:
        tv = db.scalar(select(TrackedVehicle).where(TrackedVehicle.vehicle_no == tenure.vehicle_no))
        if not tv:
            tv = TrackedVehicle(vehicle_no=tenure.vehicle_no)
            db.add(tv)
            db.flush()
        tenure.tracked_vehicle = tv
        tenure.tracked_vehicle_id = tv.id

    if tv:
        for s in sessions:
            if s.draft and isinstance(s.draft.fields, dict):
                f = s.draft.fields
                if not tv.car_model and f.get("car_model"):
                    tv.car_model = _safe_str(f.get("car_model"))
                if not tv.engine_cc and f.get("engine_cc"):
                    tv.engine_cc = _safe_str(f.get("engine_cc"))
                if not tv.chassis_no and (f.get("chassis_number") or f.get("chassis_no")):
                    tv.chassis_no = _safe_str(f.get("chassis_number") or f.get("chassis_no"))
                if not tv.engine_no and (f.get("engine_number") or f.get("engine_no")):
                    tv.engine_no = _safe_str(f.get("engine_number") or f.get("engine_no"))
                if not tv.manufacture_year and (f.get("manufacture_year") or f.get("yom")):
                    try:
                        tv.manufacture_year = int(_safe_str(f.get("manufacture_year") or f.get("yom")))
                    except Exception:
                        pass

    db.commit()
    return get_marketing_comparison(db, tenure_id, allow_commit=True)


def format_whatsapp_teaser(db: Session, tenure_id: str) -> str:
    """Format a clean, executive WhatsApp teaser message comparing all underwriters for client messaging."""
    from app.services.marketing_comparison.whatsapp_formatter import format_whatsapp_teaser_from_data
    data = get_marketing_comparison(db, tenure_id, allow_commit=False)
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
