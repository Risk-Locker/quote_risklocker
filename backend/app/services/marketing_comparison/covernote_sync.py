"""Cover Note atomic update and bidirectional synchronization helper.

Updates issued Cover Note fields across `InsuranceTenure`, Cover Note `Session`,
`QuotationDraft`, `DraftBenefitSelection`s, auto-created renewal windows, and
any mirroring `TenureComparisonEntry` using pure Decimal precision.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.domain.benefit_pricing import parse_money_decimal
from app.domain.betterment_engine import resolve_quote_inception_date
from app.models.tables import (
    InsuranceCompany,
    InsuranceTenure,
    Session as SessionModel,
    TenureComparisonEntry,
)
from app.services.marketing_comparison.dynamic_addons import sanitize_extra_addons_map
from app.services.marketing_comparison.ncd_evaluator import (
    check_has_betterment_peril,
    evaluate_betterment_rules,
    format_betterment_waiver_display,
    get_standard_betterment_rate,
)
from app.services.marketing_comparison.workspace_sync import sync_session_draft_from_comparison

_ZERO = Decimal("0.00")
_CENT = Decimal("0.01")
_RATE_QUANT = Decimal("0.0001")
_HUNDRED = Decimal("100")


def _parse_covernote_date(raw: Any) -> datetime | None:
    if isinstance(raw, datetime):
        return raw if raw.tzinfo else raw.replace(tzinfo=timezone.utc)
    txt = str(raw or "").strip()
    if not txt:
        return None
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            dt = datetime.strptime(txt[:10], fmt)
            return dt.replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    try:
        dt = datetime.fromisoformat(txt.replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _q2(value: Any) -> Decimal:
    return parse_money_decimal(value).quantize(_CENT, rounding=ROUND_HALF_UP)


def sync_and_update_covernote(
    db: Session,
    tenure_id: str,
    payload: dict[str, Any],
    *,
    user_id: str | None = None,
) -> dict[str, Any]:
    """Update Cover Note details atomically across InsuranceTenure, Session, Draft, Benefits, and won_premium."""
    from app.services.insurance_tenure_service import _calculate_policy_end_date
    from app.services.marketing_comparison_service import get_marketing_comparison

    tenure = db.get(InsuranceTenure, tenure_id)
    if not tenure:
        raise ValueError("Tenure not found")

    cn_session = (
        db.get(SessionModel, tenure.covernote_session_id)
        if tenure.covernote_session_id
        else db.scalar(
            select(SessionModel).where(
                SessionModel.tenure_id == tenure.id,
                SessionModel.document_type == "covernote",
            )
        )
    )
    has_bound_meta = bool(
        tenure.policy_number
        or tenure.won_premium is not None
        or tenure.winning_company_id
        or tenure.stage in ("Issue Policy", "Close - Win")
    )
    if not cn_session and not has_bound_meta:
        raise ValueError("No active Cover Note is attached to this tenure.")

    if cn_session and tenure.covernote_session_id != cn_session.id:
        tenure.covernote_session_id = cn_session.id

    draft_mutated_directly = False

    # 1. Policy Number
    if payload.get("policy_number") is not None:
        clean_pno = str(payload["policy_number"]).strip()
        tenure.policy_number = clean_pno or None
        if cn_session:
            cn_session.policy_number = clean_pno or None
            if cn_session.draft:
                d_f = dict(cn_session.draft.fields or {})
                d_f["policy_number"] = {"value": clean_pno, "status": "manual_override"}
                d_f["covernote_no"] = {"value": clean_pno, "status": "manual_override"}
                cn_session.draft.fields = d_f
                flag_modified(cn_session.draft, "fields")
                draft_mutated_directly = True

    # 2. Insurer / Winning Company resolution
    comp_id = str(payload.get("company_id") or "").strip() or None
    comp_name = str(payload.get("company_name") or "").strip() or None
    if comp_id or comp_name:
        matched_comp = db.get(InsuranceCompany, comp_id) if comp_id else None
        if not matched_comp and comp_name:
            all_comps = list(db.scalars(select(InsuranceCompany)).all())
            low = comp_name.lower()
            matched_comp = next(
                (c for c in all_comps if (c.name or "").lower() == low or (c.slug or "").lower() == low),
                None,
            ) or next(
                (c for c in all_comps if low in (c.name or "").lower() or (c.name or "").lower() in low),
                None,
            )
        if matched_comp:
            tenure.winning_company_id = matched_comp.id
            comp_name = comp_name or matched_comp.name
            if cn_session and cn_session.draft:
                cn_session.draft.company_id = matched_comp.id
                draft_mutated_directly = True
        if cn_session and comp_name:
            cn_session.detected_company = comp_name

    # 3. Coverage Dates (leap-safe) & Child Renewal Window Sync
    dt_start = _parse_covernote_date(payload.get("coverage_start_date")) if payload.get("coverage_start_date") else None
    dt_end = _parse_covernote_date(payload.get("coverage_end_date")) if payload.get("coverage_end_date") else None
    if payload.get("coverage_start_date") and not dt_start:
        raise ValueError("Invalid coverage_start_date format")
    if payload.get("coverage_end_date") and not dt_end:
        raise ValueError("Invalid coverage_end_date format")

    eff_start = dt_start or (cn_session.coverage_start_date if cn_session else None) or tenure.coverage_start_date
    eff_end = dt_end or (cn_session.coverage_end_date if cn_session else None) or tenure.coverage_end_date
    if dt_start and not dt_end and eff_end and dt_start > eff_end:
        eff_end = _calculate_policy_end_date(dt_start)
        dt_end = eff_end
    if eff_start and eff_end and eff_end < eff_start:
        raise ValueError("Cover end date cannot be earlier than cover start date")

    if dt_start:
        tenure.coverage_start_date = dt_start
        if cn_session:
            cn_session.coverage_start_date = dt_start
    if dt_end:
        tenure.coverage_end_date = dt_end
        tenure.expiry_month = dt_end.strftime("%Y-%m")
        if cn_session:
            cn_session.coverage_end_date = dt_end

    if (dt_start or dt_end) and cn_session and cn_session.draft:
        d_f = dict(cn_session.draft.fields or {})
        if dt_start:
            d_f["cover_start_date"] = {"value": dt_start.strftime("%d-%m-%Y"), "status": "manual_override"}
        if dt_end:
            d_f["cover_end_date"] = {"value": dt_end.strftime("%d-%m-%Y"), "status": "manual_override"}
        s_eff = dt_start or cn_session.coverage_start_date or tenure.coverage_start_date
        e_eff = dt_end or cn_session.coverage_end_date or tenure.coverage_end_date
        if s_eff and e_eff:
            d_f["cover_period"] = {
                "value": f"{s_eff.strftime('%d-%m-%Y')} TO {e_eff.strftime('%d-%m-%Y')}",
                "status": "manual_override",
            }
        cn_session.draft.fields = d_f
        flag_modified(cn_session.draft, "fields")
        draft_mutated_directly = True

    if dt_end:
        child_tenures = list(
            db.scalars(
                select(InsuranceTenure).where(
                    InsuranceTenure.previous_tenure_id == tenure.id,
                    InsuranceTenure.is_discarded.is_(False),
                )
            ).all()
        )
        for child in child_tenures:
            if not child.covernote_session_id and child.stage in ("Prospecting", "Quotations", None):
                next_s = dt_end + timedelta(days=1)
                if next_s.tzinfo is None:
                    next_s = next_s.replace(tzinfo=timezone.utc)
                next_e = _calculate_policy_end_date(next_s)
                if next_e.tzinfo is None:
                    next_e = next_e.replace(tzinfo=timezone.utc)
                child.coverage_start_date = next_s
                child.coverage_end_date = next_e
                child.expiry_month = next_e.strftime("%Y-%m")

    # 3b. Vehicle Model & YOM Updates on TrackedVehicle
    tv = getattr(tenure, "tracked_vehicle", None)
    if payload.get("vehicle_model") is not None and tv is not None:
        clean_vm = str(payload["vehicle_model"]).strip()
        if clean_vm:
            tv.car_model = clean_vm
    if payload.get("manufacture_year") is not None and tv is not None:
        yom_int = int(payload["manufacture_year"])
        if yom_int > 1900:
            tv.manufacture_year = yom_int

    sync_payload = dict(payload)

    # 3b-bis. Per-Tenure Manual NCD Override (strictly isolated to this tenure & covernote draft)
    if payload.get("ncd_percentage") is not None:
        ncd_dec = _q2(payload["ncd_percentage"])
        if ncd_dec < _ZERO or ncd_dec > Decimal("100.00"):
            raise ValueError("NCD percentage must be between 0 and 100%.")
        tenure.ncd_percentage = ncd_dec
        tenure.ncd_source = "manual"
        ncd_str = f"{ncd_dec.normalize():f}" if ncd_dec != _ZERO else "0"
        sync_payload["ncd_percent"] = ncd_str
        if isinstance(tenure.recommended_sum_insured_json, dict) and "current_ncd" in tenure.recommended_sum_insured_json:
            cur_json = dict(tenure.recommended_sum_insured_json)
            cur_json.pop("current_ncd", None)
            tenure.recommended_sum_insured_json = cur_json
            flag_modified(tenure, "recommended_sum_insured_json")

    # 3c. Fixed Costs (Road Tax & Runner Fee + Toggles)
    if payload.get("road_tax") is not None:
        tenure.road_tax = _q2(payload["road_tax"])
    if payload.get("runner_fee") is not None:
        tenure.runner_fee = _q2(payload["runner_fee"])
    if payload.get("include_road_tax") is not None:
        tenure.include_road_tax = bool(payload["include_road_tax"])
    if payload.get("include_runner_fee") is not None:
        tenure.include_runner_fee = bool(payload["include_runner_fee"])

    eff_rt = _q2(tenure.road_tax) if (tenure.include_road_tax is not False) else _ZERO
    eff_rf = _q2(tenure.runner_fee) if (tenure.include_runner_fee is not False) else _ZERO

    # 3d. Bidirectional Total Payable <-> Motor Premium sync (single-discount invariant)
    from app.domain.motor.discount_calculator import calculate_motor_discount
    from app.domain.quote_sync_engine import resolve_canonical_motor_premium_decimal

    pct_dec = _q2(getattr(tenure, "motor_discount_pct", _ZERO) or _ZERO)
    flat_dec = _q2(getattr(tenure, "quotation_discount", _ZERO) or _ZERO)
    raw_is_net = sync_payload.get("is_net_total_payable")
    is_net_tot = True if raw_is_net is None else bool(raw_is_net)
    if sync_payload.get("total_payable") is not None:
        tot_dec = _q2(sync_payload["total_payable"])
        if sync_payload.get("motor_premium") is None:
            if is_net_tot:
                net_motor = max(_ZERO, (tot_dec - eff_rt - eff_rf).quantize(_CENT, rounding=ROUND_HALF_UP))
                cur_mp = (
                    resolve_canonical_motor_premium_decimal(cn_session.draft.fields)
                    if (cn_session and cn_session.draft and isinstance(cn_session.draft.fields, dict))
                    else _ZERO
                )
                if cur_mp > _ZERO and calculate_motor_discount(cur_mp, pct_dec, flat_dec).net_total_payable(eff_rt, eff_rf) == tot_dec:
                    gross_mp = cur_mp
                elif pct_dec > _ZERO and pct_dec < _HUNDRED:
                    gross_mp = ((net_motor + flat_dec) / (Decimal("1") - (pct_dec / _HUNDRED))).quantize(_CENT, rounding=ROUND_HALF_UP)
                else:
                    gross_mp = (net_motor + flat_dec).quantize(_CENT, rounding=ROUND_HALF_UP)
                sync_payload["motor_premium"] = gross_mp
                tenure.won_premium = tot_dec
            else:
                gross_mp = max(_ZERO, (tot_dec - eff_rt - eff_rf).quantize(_CENT, rounding=ROUND_HALF_UP))
                sync_payload["motor_premium"] = gross_mp
                tenure.won_premium = calculate_motor_discount(gross_mp, pct_dec, flat_dec).net_total_payable(eff_rt, eff_rf)

    # Normalize Betterment mode ('auto' | 'waived' | 'yes' | 'no' | 'not_applicable') — zero percentages
    b_mode = str(sync_payload.get("betterment_mode") or "").strip().lower()
    if b_mode == "auto":
        sync_payload.pop("waiver_betterment", None)
        sync_payload.pop("betterment_rate", None)
        if cn_session and cn_session.draft and isinstance(cn_session.draft.fields, dict):
            df_auto = dict(cn_session.draft.fields)
            df_auto.pop("waiver_of_betterment", None)
            df_auto.pop("betterment_rate", None)
            cn_session.draft.fields = df_auto
            flag_modified(cn_session.draft, "fields")
            if isinstance(cn_session.draft.scalar_decisions, dict):
                sd_auto = dict(cn_session.draft.scalar_decisions)
                sd_auto.pop("waiver_of_betterment", None)
                sd_auto.pop("betterment_rate", None)
                cn_session.draft.scalar_decisions = sd_auto
                flag_modified(cn_session.draft, "scalar_decisions")
            draft_mutated_directly = True
    elif b_mode in ("na", "not_applicable", "not applicable"):
        sync_payload["waiver_betterment"] = False
        sync_payload["betterment_rate"] = None
        sync_payload["betterment_mode"] = "not_applicable"
        sync_payload["betterment_display"] = "Not Applicable"
    elif b_mode in ("no", "none", "copay"):
        sync_payload["waiver_betterment"] = False
        sync_payload["betterment_rate"] = None
        sync_payload["betterment_mode"] = "no"
        sync_payload["betterment_display"] = "No"
    elif b_mode in ("waived", "yes"):
        sync_payload["waiver_betterment"] = True
        sync_payload["betterment_rate"] = None
        sync_payload["betterment_mode"] = "waived"
        sync_payload["betterment_display"] = "Yes"
    elif sync_payload.get("betterment_rate") is not None:
        br_val = _q2(sync_payload["betterment_rate"])
        sync_payload["waiver_betterment"] = br_val == _ZERO
        sync_payload["betterment_rate"] = None
        sync_payload["betterment_display"] = "Yes" if sync_payload["waiver_betterment"] else "No"

    # Normalize dynamic add-on map & optional selected_bundle if passed
    if isinstance(sync_payload.get("extra_addons"), dict):
        sync_payload["extra_addons"] = sanitize_extra_addons_map(sync_payload["extra_addons"])

    sb_explicit_cleared = bool(sync_payload.pop("clear_selected_bundle", False))
    if sb_explicit_cleared:
        sync_payload["selected_bundle"] = None
    elif isinstance(sync_payload.get("selected_bundle"), dict):
        sb_in = sync_payload["selected_bundle"]
        b_id = str(sb_in.get("bundle_id") or "").strip()
        t_id = str(sb_in.get("tier_id") or "").strip()
        from app.domain.quote_sync_engine import _bundle_towing_effect_value
        from app.models.tables import BenefitConcept, CompanyBenefitBundle, CompanyBenefitBundleTier

        bundle_row = db.get(CompanyBenefitBundle, b_id) if b_id else None
        tier_row = db.get(CompanyBenefitBundleTier, t_id) if t_id else None
        if bundle_row is None or tier_row is None or str(tier_row.bundle_id) != str(bundle_row.id):
            raise ValueError("Selected bundle or plan tier not found.")
        cn_comp_id = tenure.winning_company_id or (cn_session.company_id if cn_session else None)
        if cn_comp_id and str(bundle_row.company_id) != str(cn_comp_id):
            raise ValueError("Selected bundle belongs to a different insurance company.")
        eff_cids = {
            str(getattr(eff, "target_concept_id", "") or "")
            for eff in getattr(tier_row, "effects", None) or []
            if getattr(eff, "target_concept_id", None)
        }
        eff_concepts = (
            {c.id: c for c in db.scalars(select(BenefitConcept).where(BenefitConcept.id.in_(list(eff_cids)))).all()}
            if eff_cids
            else {}
        )
        tow_eff = _bundle_towing_effect_value(tier_row, eff_concepts)
        sync_payload["selected_bundle"] = {
            "bundle_id": str(bundle_row.id),
            "bundle_key": str(bundle_row.bundle_key),
            "bundle_name": str(bundle_row.name),
            "tier_id": str(tier_row.id),
            "tier_key": str(tier_row.tier_key),
            "tier_label": str(tier_row.label),
            "towing_effect": tow_eff,
        }
        if tow_eff and "towing_limit" not in sync_payload:
            sync_payload["towing_limit"] = tow_eff

    # Sync scalar peril states when Included Perils checklist is explicitly saved,
    # OR keep an existing manual included_perils list synced on inline scalar/add-on edits.
    from app.services.marketing_comparison.dynamic_addons import (
        DYNAMIC_ADDON_DEFINITIONS,
        addon_peril_tag_for_key,
    )
    from app.services.marketing_comparison.special_perils import is_special_perils_value_included

    if isinstance(sync_payload.get("included_perils"), list):
        peril_set = {str(p).strip().upper() for p in sync_payload["included_perils"] if str(p).strip()}
        if "special_perils" not in sync_payload:
            sync_payload["special_perils"] = "Included" if ("FLOOD" in peril_set or "SPECIAL PERILS" in peril_set) else "Not Included"
        if "llp" not in sync_payload:
            sync_payload["llp"] = "Included" if "LLP" in peril_set else "Not Included"
        if "llop" not in sync_payload:
            sync_payload["llop"] = "Included" if "LLOP" in peril_set else "Not Included"
        if "llp_llop" not in sync_payload:
            sync_payload["llp_llop"] = "Included" if ("LLP" in peril_set or "LLOP" in peril_set) else "Not Included"
        if "towing_limit" not in sync_payload and "TOWING" not in peril_set:
            sync_payload["towing_limit"] = "Not Included"
        if "windscreen_sum_insured" not in sync_payload and "WINDSCREEN" not in peril_set:
            sync_payload["windscreen_sum_insured"] = _ZERO
        if "waiver_betterment" not in sync_payload and "betterment_rate" not in sync_payload and "betterment_mode" not in sync_payload:
            if "BETTERMENT" in peril_set:
                sync_payload["waiver_betterment"] = True
                sync_payload["betterment_rate"] = _ZERO
            else:
                sync_payload["waiver_betterment"] = False
        ea_cur = dict(sync_payload.get("extra_addons") or {})
        for defn in DYNAMIC_ADDON_DEFINITIONS:
            if defn["key"] not in ea_cur:
                ea_cur[defn["key"]] = "Yes" if defn["peril_tag"] in peril_set else "No"
            elif ea_cur[defn["key"]] == "Yes":
                peril_set.add(defn["peril_tag"])
            else:
                peril_set.discard(defn["peril_tag"])
        sync_payload["extra_addons"] = ea_cur
        sync_payload["included_perils"] = sorted(peril_set)
    elif cn_session and cn_session.draft and isinstance(cn_session.draft.fields, dict):
        cur_ip = cn_session.draft.fields.get("included_perils")
        if isinstance(cur_ip, dict) and cur_ip.get("status") == "manual_override" and isinstance(cur_ip.get("value"), list):
            next_perils = list(dict.fromkeys(str(p).strip().upper() for p in cur_ip["value"] if str(p).strip()))
            def _sync_tag(tag: str, active: bool) -> None:
                if active and tag not in next_perils:
                    next_perils.append(tag)
                elif not active and tag in next_perils:
                    next_perils[:] = [p for p in next_perils if p != tag]

            changed_ip = False
            if "special_perils" in sync_payload:
                _sync_tag("FLOOD", is_special_perils_value_included(sync_payload["special_perils"]))
                changed_ip = True
            if "llp" in sync_payload:
                _sync_tag("LLP", is_special_perils_value_included(sync_payload["llp"]))
                changed_ip = True
            if "llop" in sync_payload:
                _sync_tag("LLOP", is_special_perils_value_included(sync_payload["llop"]))
                changed_ip = True
            if "windscreen_sum_insured" in sync_payload:
                _sync_tag("WINDSCREEN", _q2(sync_payload["windscreen_sum_insured"]) > _ZERO)
                changed_ip = True
            if "towing_limit" in sync_payload:
                tl_low = str(sync_payload["towing_limit"] or "").strip().lower()
                _sync_tag("TOWING", bool(tl_low) and tl_low not in {"no towing", "without towing", "not included", "none", "tiada", "nil", "-", "0", "0.0", "0 km", "rm 0"})
                changed_ip = True
            if "waiver_betterment" in sync_payload:
                _sync_tag("BETTERMENT", bool(sync_payload["waiver_betterment"]))
                changed_ip = True
            if isinstance(sync_payload.get("extra_addons"), dict):
                ea_in = sync_payload["extra_addons"]
                for ak, av in ea_in.items():
                    _sync_tag(addon_peril_tag_for_key(ak), av == "Yes")
                    changed_ip = True
            if changed_ip:
                sync_payload["included_perils"] = next_perils

    # 4. Sync financial, vehicle & benefit fields ONLY into cn_session.draft + its DraftBenefitSelections
    sync_keys = [
        k for k in (
            "company_name",
            "sum_insured",
            "motor_premium",
            "agreed_value",
            "valuation_type",
            "windscreen_sum_insured",
            "towing_limit",
            "special_perils",
            "llp",
            "llop",
            "llp_llop",
            "excess",
            "waiver_betterment",
            "betterment_rate",
            "betterment_mode",
            "betterment_display",
            "extra_addons",
            "selected_bundle",
            "included_perils",
            "vehicle_model",
            "manufacture_year",
            "ncd_percent",
        )
        if k in sync_payload and sync_payload[k] is not None
    ]
    if b_mode in ("auto", "no", "none", "na", "not_applicable") and "betterment_rate" not in sync_keys:
        sync_keys.append("betterment_rate")
        sync_payload["betterment_rate"] = None
    if sb_explicit_cleared and "selected_bundle" not in sync_keys:
        sync_keys.append("selected_bundle")
        sync_payload["selected_bundle"] = None

    if cn_session and sync_keys:
        sync_session_draft_from_comparison(
            db,
            tenure,
            cn_session.id,
            edited_fields=sync_keys,
            field_values=sync_payload,
            explicit_motor_premium=(sync_payload.get("motor_premium") is not None),
            user_id=user_id,
        )
    elif cn_session and cn_session.draft and draft_mutated_directly:
        cn_session.draft.revision = (cn_session.draft.revision or 1) + 1
        cn_session.draft.reviewed_at = datetime.now(timezone.utc)
        if user_id:
            cn_session.draft.reviewed_by = user_id

    # 5. Recompute tenure.won_premium = discounted motor_premium + eff_rt + eff_rf (unless explicit total_payable took precedence cleanly)
    from app.domain.motor.discount_calculator import calculate_motor_discount

    pct_val = getattr(tenure, "motor_discount_pct", 0.0) or 0.0
    flat_val = getattr(tenure, "quotation_discount", 0.0) or 0.0
    if sync_payload.get("total_payable") is not None and is_net_tot:
        tenure.won_premium = _q2(sync_payload["total_payable"])
    elif sync_payload.get("motor_premium") is not None:
        new_mp = _q2(sync_payload["motor_premium"])
        disc_bd = calculate_motor_discount(new_mp, pct_val, flat_val)
        tenure.won_premium = disc_bd.net_total_payable(eff_rt, eff_rf)
    elif any(k in payload for k in ("road_tax", "runner_fee", "include_road_tax", "include_runner_fee")) and cn_session and cn_session.draft and isinstance(cn_session.draft.fields, dict):
        prem_dec = _q2(cn_session.draft.fields.get("premium"))
        if prem_dec > _ZERO:
            disc_bd = calculate_motor_discount(prem_dec, pct_val, flat_val)
            tenure.won_premium = disc_bd.net_total_payable(eff_rt, eff_rf)
    elif cn_session and cn_session.draft and isinstance(cn_session.draft.fields, dict) and tenure.won_premium is None:
        prem_dec = _q2(cn_session.draft.fields.get("premium"))
        if prem_dec > _ZERO:
            disc_bd = calculate_motor_discount(prem_dec, pct_val, flat_val)
            tenure.won_premium = disc_bd.net_total_payable(eff_rt, eff_rf)

    # 6. Mirror edits strictly if cn_session itself owns a TenureComparisonEntry row (never alter other underwriters!)
    if cn_session:
        cn_entries = list(
            db.scalars(
                select(TenureComparisonEntry).where(
                    TenureComparisonEntry.tenure_id == tenure.id,
                    TenureComparisonEntry.session_id == cn_session.id,
                )
            ).all()
        )
        for ce in cn_entries:
            if comp_name:
                ce.company_name = comp_name
            if tenure.winning_company_id:
                ce.company_id = tenure.winning_company_id
            if sync_payload.get("sum_insured") is not None:
                ce.sum_insured = _q2(sync_payload["sum_insured"])
            if sync_payload.get("motor_premium") is not None:
                ce.motor_premium = _q2(sync_payload["motor_premium"])
            elif tenure.won_premium is not None:
                ce.motor_premium = max(_ZERO, (_q2(tenure.won_premium) - eff_rt - eff_rf).quantize(_CENT, rounding=ROUND_HALF_UP))
            if sync_payload.get("agreed_value") is not None or sync_payload.get("valuation_type") is not None:
                from app.extraction.validators import normalize_valuation_code

                vt_code, is_ag = normalize_valuation_code(
                    str(sync_payload.get("valuation_type")) if sync_payload.get("valuation_type") is not None else None,
                    bool(sync_payload.get("agreed_value")) if sync_payload.get("agreed_value") is not None else None,
                )
                ce.agreed_value = is_ag
                ce.valuation_type = vt_code
            if sync_payload.get("excess") is not None:
                ce.excess = _q2(sync_payload["excess"])
            if sync_payload.get("towing_limit") is not None:
                from app.extraction.entity_classifier import is_motorcycle_or_lorry

                is_no_tow_cn = is_motorcycle_or_lorry(
                    vehicle_type=getattr(tv, "vehicle_type", None) if tv else None,
                    car_model=getattr(tv, "car_model", None) if tv else None,
                    capacity_str=getattr(tv, "engine_cc", None) if tv else None,
                )
                raw_tow_cn = str(sync_payload["towing_limit"]).strip()
                if raw_tow_cn.lower() in {"", "0", "0.0", "0 km", "rm 0", "no towing", "without towing", "not included", "none", "tiada", "nil"}:
                    ce.towing_limit = "Not Included"
                elif raw_tow_cn:
                    ce.towing_limit = raw_tow_cn
                else:
                    ce.towing_limit = "Not Included" if is_no_tow_cn else "Not Included"
                ce.towing_km = ce.towing_limit
            if sync_payload.get("windscreen_sum_insured") is not None:
                ws_dec = _q2(sync_payload["windscreen_sum_insured"])
                ce.windscreen_sum_insured = ws_dec if ws_dec > _ZERO else None
            if sync_payload.get("special_perils") is not None:
                sp_s = str(sync_payload["special_perils"]).strip()
                ce.special_perils = None if sp_s.lower() in {"not included", "no", "none", "excluded", "-", ""} else sp_s
            if sync_payload.get("llp") is not None:
                llp_only_s = str(sync_payload["llp"]).strip()
                ce.llp = None if llp_only_s.lower() in {"not included", "no", "none", "excluded", "-", ""} else llp_only_s
            if sync_payload.get("llop") is not None:
                llop_only_s = str(sync_payload["llop"]).strip()
                ce.llop = None if llop_only_s.lower() in {"not included", "no", "none", "excluded", "-", ""} else llop_only_s
            if sync_payload.get("llp") is not None or sync_payload.get("llop") is not None:
                ce.llp_llop = "Included" if (ce.llp or ce.llop) else None
            elif sync_payload.get("llp_llop") is not None:
                llp_s = str(sync_payload["llp_llop"]).strip()
                ce.llp_llop = None if llp_s.lower() in {"not included", "no", "none", "excluded", "-", ""} else llp_s
            if isinstance(sync_payload.get("extra_addons"), dict):
                ce.extra_addons = {**dict(getattr(ce, "extra_addons", None) or {}), **sync_payload["extra_addons"]}
                flag_modified(ce, "extra_addons")
            if "selected_bundle" in sync_payload:
                sb_cn = sync_payload.get("selected_bundle")
                ce.selected_bundle = dict(sb_cn) if isinstance(sb_cn, dict) else None
                flag_modified(ce, "selected_bundle")
            from app.extraction.entity_classifier import is_passenger_car_category

            is_car_bet_cn = is_passenger_car_category(
                vehicle_type=getattr(tv, "vehicle_type", None) if tv else None,
                car_model=getattr(tv, "car_model", None) if tv else None,
                capacity_str=getattr(tv, "engine_cc", None) if tv else None,
            )
            if b_mode == "auto":
                from app.models.tables import BenefitConcept, DraftBenefitSelection

                veh_yom = getattr(tv, "manufacture_year", None) if tv else None
                cn_f_now = cn_session.draft.fields if cn_session.draft and isinstance(cn_session.draft.fields, dict) else {}
                eff_start_cn = resolve_quote_inception_date(session=cn_session, draft_fields=cn_f_now, tenure=tenure)
                q_year = eff_start_cn.year if eff_start_cn else datetime.now(timezone.utc).year
                cn_sels = (
                    list(db.scalars(select(DraftBenefitSelection).where(DraftBenefitSelection.draft_id == cn_session.draft.id)).all())
                    if cn_session.draft
                    else []
                )
                cn_concepts = {c.id: c for c in db.scalars(select(BenefitConcept)).all()}
                has_p = check_has_betterment_peril(cn_f_now, selections=cn_sels, concepts_by_id=cn_concepts)
                comp_obj_cn = db.get(InsuranceCompany, tenure.winning_company_id) if tenure.winning_company_id else None
                reg_raw_auto = cn_f_now.get("registration_date") or cn_f_now.get("date_of_registration")
                reg_dt_auto = reg_raw_auto.get("value") if isinstance(reg_raw_auto, dict) else reg_raw_auto
                cov_cn_auto = (
                    (cn_f_now.get("coverage_type").get("value") if isinstance(cn_f_now.get("coverage_type"), dict) else cn_f_now.get("coverage_type"))
                    or getattr(tenure, "coverage_type", None)
                )
                w_auto, r_auto, d_auto = evaluate_betterment_rules(
                    yom=veh_yom,
                    quote_year=q_year,
                    company_name=ce.company_name,
                    has_betterment_peril=has_p,
                    is_comprehensive_private=is_car_bet_cn,
                    registration_date=reg_dt_auto,
                    coverage_start_date=eff_start_cn,
                    coverage_type=cov_cn_auto,
                    company_obj=comp_obj_cn,
                )
                ce.waiver_betterment = w_auto
                ce.betterment_rate = r_auto
                ce.betterment_display = d_auto
            elif b_mode in ("na", "not_applicable", "not applicable"):
                ce.waiver_betterment = False
                ce.betterment_rate = None
                ce.betterment_display = "Not Applicable"
            elif b_mode in ("no", "none", "copay"):
                ce.waiver_betterment = False
                ce.betterment_rate = None
                ce.betterment_display = "No"
            elif b_mode in ("waived", "yes"):
                ce.waiver_betterment = True
                ce.betterment_rate = None
                ce.betterment_display = "Yes"
            elif sync_payload.get("betterment_rate") is not None:
                b_r = _q2(sync_payload["betterment_rate"])
                ce.waiver_betterment = b_r == _ZERO
                ce.betterment_rate = None
                ce.betterment_display = "Yes" if ce.waiver_betterment else "No"
            elif sync_payload.get("waiver_betterment") is not None:
                ce.waiver_betterment = bool(sync_payload["waiver_betterment"])
                ce.betterment_rate = None
                if ce.waiver_betterment:
                    ce.betterment_display = "Yes"
                else:
                    ce.betterment_display = "Not Applicable" if not is_car_bet_cn else "No"
            mp_dec = _q2(ce.motor_premium)
            si_dec = _q2(ce.sum_insured)
            ce.road_tax = eff_rt
            ce.runner_fee = eff_rf
            ce.include_road_tax = (tenure.include_road_tax is not False)
            ce.include_runner_fee = (tenure.include_runner_fee is not False)
            ce_flat = ce.discount if ce.discount is not None else flat_val
            ce.total_payable = calculate_motor_discount(mp_dec, pct_val, ce_flat).net_total_payable(eff_rt, eff_rf)
            if si_dec > _ZERO and mp_dec > _ZERO:
                ce.rate_percentage = ((mp_dec / si_dec) * _HUNDRED).quantize(_RATE_QUANT, rounding=ROUND_HALF_UP)

    db.commit()
    return get_marketing_comparison(db, tenure_id, allow_commit=True)
