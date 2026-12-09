"""Referred Case ('Ref' / 'ref') PDF detection, ledger isolation, and read-only hydration."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import re
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session as DbSession
from sqlalchemy.orm.attributes import flag_modified

_REF_TOKEN_RE = re.compile(
    r"(?:^|[\s_\-.,()\[\]/\\]|\d)(?:ref(?:erred)?(?:\s*case)?\d*)(?:$|[\s_\-.,()\[\]/\\])",
    re.IGNORECASE,
)

# Valid Malaysian plate starting with REF (e.g. REF1234, REF 88, REF12A) must not trigger Ref mode.
_REF_PLATE_RE = re.compile(
    r"(?:^|[\s_\-.,()\[\]/\\])REF\s*(?:\d{2,4}[A-Z]?|\d{1,4}[A-Z])(?=$|[\s_\-.,()\[\]/\\])",
    re.IGNORECASE,
)

REFERRED_CASE_ALLOWED_FIELDS: frozenset[str] = frozenset({
    "insurance_company",
    "coverage_type",
    "valuation_type",
    "coverage_amount",
    "sum_insured",
    "market_value",
    "agreed_value",
    "basic_premium",
    "basic_premium_vehicle",
    "basic_premium_trailer",
    "loading_amount",
    "ncd_amount",
    "ncd_percent",
    "optional_cover_amount",
    "total_optional_cover_amount",
    "all_riders_amount",
    "gross_premium",
    "service_tax",
    "stamp_duty",
    "insurer_rebate",
    "premium",
    "motor_premium",
    "total_payable",
    "premium_due",
    "total_amount",
    "excess_amount",
    "compulsory_excess",
    "windscreen_sum_insured",
    "windscreen_premium",
    "windscreen",
    "special_perils",
    "special_perils_premium",
    "waiver_of_betterment",
    "betterment_rate",
    "llp",
    "llop",
    "llp_llop",
    "towing",
    "towing_limit",
    "optional_covers",
    "benefits_selected",
    "add_ons_selected",
    "extra_addons",
    "notes",
    "detected_benefits",
    "detected_package_name",
    "detected_packs",
    "issue_date",
    "_accounting_verdict",
})

REFERRED_CASE_PROTECTED_FIELDS: frozenset[str] = frozenset({
    "customer_name",
    "insured_name",
    "client_name",
    "client_type",
    "ic_or_brn",
    "customer_ic_no",
    "ic_no",
    "nric",
    "passport_no",
    "phone_number",
    "contact_no",
    "mobile",
    "email",
    "address",
    "location",
    "representative_name",
    "vehicle_no",
    "vehicle_number",
    "reg_no",
    "car_brand",
    "make",
    "car_model",
    "vehicle_model",
    "clean_vehicle_name",
    "vehicle_type",
    "vehicle_class",
    "powertrain",
    "vehicle_year",
    "manufacture_year",
    "year_of_manufacture",
    "yom",
    "engine_cc",
    "capacity",
    "capacity_unit",
    "engine_no",
    "engine_number",
    "chassis_no",
    "chassis_number",
    "vin",
    "seating_capacity",
    "authorized_driver",
    "cover_start_date",
    "cover_end_date",
    "cover_period",
    "policy_number",
    "quotation_no",
    "registration_date",
    "reg_date",
})

REFERRED_CASE_AUDIT_FIELDS: tuple[str, ...] = (
    "insurance_company",
    "valuation_type",
    "coverage_amount",
    "ncd_percent",
    "excess_amount",
    "premium",
    "total_amount",
    "detected_package_name",
)

REFERRED_CASE_PROMPT_GUIDANCE = (
    "REFERRED CASE ('Ref') PORTAL SUMMARY MODE:\n"
    "This PDF is a Referred Case portal summary screenshot containing pricing, coverage summary, and optional add-on details.\n"
    "- Output empty string \"\" for ALL customer, vehicle identity/spec, and cover-period fields "
    "(customer_name, ic_or_brn, vehicle_no, car_brand, car_model, vehicle_year, engine_cc, engine_no, "
    "chassis_no, cover_start_date, cover_end_date).\n"
    "- NEVER copy pricing row labels such as 'Gross Premium', 'Total Basic', 'Sum Insured', 'Loading', "
    "'Service Tax', 'Compulsory Excess', or 'SUMMARY' into engine_no, chassis_no, car_model, or customer_name.\n"
    "- Extract the pricing summary numbers (Sum Insured / coverage_amount, Basic Premium, Loading, "
    "NCD Amount / ncd_percent, Optional Cover Amt, Gross Premium, Service Tax, Stamp Duty, Total Payable / "
    "total_amount, Compulsory Excess, Excess Amount, coverage_type, valuation_type, insurance_company if visible) "
    "AND any visible optional covers / add-ons / benefits (Windscreen sum insured, Special Perils, Waiver of Betterment, "
    "LLP, LLOP, Towing, and detected_benefits / detected_package_name if shown)."
)


def is_referred_case_filename(filename: str | None) -> bool:
    """Return True when the PDF filename contains a standalone 'Ref' / 'ref' / 'referred' token."""
    if not filename or not str(filename).strip():
        return False
    stem = str(filename).strip().rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
    stem = re.sub(r"\.pdf$", "", stem, flags=re.IGNORECASE)
    scrubbed = _REF_PLATE_RE.sub(" ", stem)
    return bool(_REF_TOKEN_RE.search(scrubbed))


def detect_referred_case_full_quote_hint(
    raw_text: str = "",
    native_fields: dict[str, Any] | None = None,
) -> bool:
    """Return True when a Ref-named document contains full quotation schedule details."""
    text_low = (raw_text or "").lower()
    cue_hits = sum(
        1
        for cue in (
            "chassis",
            "engine no",
            "engine/motor",
            "period of insurance",
            "period of cover",
            "insured name",
            "the insured",
            "quotation no",
            "sebutharga",
            "registration no",
        )
        if cue in text_low
    )
    if cue_hits >= 3 and len(text_low.strip()) >= 300:
        return True
    if isinstance(native_fields, dict):
        from app.extraction.candidate_finder import is_blocked_vehicle_field_value, is_placeholder_customer_name

        cust_v = str((native_fields.get("customer_name") or {}).get("value") or "").strip()
        plate_v = str((native_fields.get("vehicle_no") or {}).get("value") or "").strip()
        model_v = str((native_fields.get("car_model") or {}).get("value") or "").strip()
        if (
            cust_v
            and not is_placeholder_customer_name(cust_v)
            and plate_v
            and not is_blocked_vehicle_field_value(plate_v)
            and model_v
            and not is_blocked_vehicle_field_value(model_v)
        ):
            return True
    return False


def is_referred_case_session(
    session: Any,
    *,
    uploaded: Any = None,
    draft: Any = None,
) -> bool:
    """Return True when a session/draft represents a Referred Case ('Ref') PDF."""
    target_draft = draft if draft is not None else getattr(session, "draft", None)
    opts = getattr(target_draft, "display_options", None) if target_draft is not None else None
    if isinstance(opts, dict) and isinstance(opts.get("is_referred_case"), bool):
        return bool(opts["is_referred_case"])
    target_uploaded = uploaded if uploaded is not None else getattr(session, "uploaded_file", None)
    fname = getattr(target_uploaded, "original_filename", None) if target_uploaded is not None else None
    return is_referred_case_filename(fname)


def sanitize_referred_case_gemini_result(gemini_res: dict[str, Any] | None) -> dict[str, Any]:
    """Strip all protected customer/vehicle/period fields from a Ref-case AI extraction payload."""
    if not gemini_res or not isinstance(gemini_res, dict):
        return {}
    return {
        k: v
        for k, v in gemini_res.items()
        if k not in REFERRED_CASE_PROTECTED_FIELDS
    }


def _to_utc_date(dt_val: datetime | date | None) -> date | None:
    if dt_val is None:
        return None
    if isinstance(dt_val, datetime):
        return dt_val.date()
    return dt_val


def _is_open_tenure(tenure: Any) -> bool:
    return (
        getattr(tenure, "covernote_session_id", None) is None
        and getattr(tenure, "stage", None) != "Close - Win"
        and getattr(tenure, "status", None) not in {"hit", "bound", "miss", "lapsed"}
    )


def resolve_referred_case_tenure_match(
    db: DbSession,
    *,
    tracked_vehicle_id: str | None = None,
    vehicle_no: str | None = None,
    filename_date: date | None = None,
) -> dict[str, Any]:
    """Resolve matching InsuranceTenure for a standalone Ref PDF without mutating any ledger.

    Returns:
        {
            "matched_tenure": InsuranceTenure | None,
            "candidate_tenure_ids": list[str],
            "reason": "matched" | "ref_no_matching_ledger" | "ref_multiple_tenures",
        }
    """
    from app.models.tables import InsuranceTenure
    from app.services.vehicle_tracking_service import is_valid_malaysian_plate, normalize_plate

    clauses = []
    if tracked_vehicle_id:
        clauses.append(InsuranceTenure.tracked_vehicle_id == tracked_vehicle_id)
    norm_plate = normalize_plate(vehicle_no) if vehicle_no else ""
    if norm_plate and is_valid_malaysian_plate(norm_plate):
        clauses.append(func.upper(func.replace(InsuranceTenure.vehicle_no, " ", "")) == norm_plate)
    if not clauses:
        return {"matched_tenure": None, "candidate_tenure_ids": [], "reason": "ref_no_matching_ledger"}

    candidates = list(
        db.scalars(
            select(InsuranceTenure)
            .where(
                or_(*clauses),
                InsuranceTenure.deleted_at.is_(None),
                InsuranceTenure.is_discarded == False,  # noqa: E712
            )
            .order_by(InsuranceTenure.coverage_start_date.desc(), InsuranceTenure.created_at.desc())
        ).all()
    )
    if not candidates:
        return {"matched_tenure": None, "candidate_tenure_ids": [], "reason": "ref_no_matching_ledger"}

    all_ids = [str(t.id) for t in candidates]
    open_tenures = [t for t in candidates if _is_open_tenure(t)]

    # Referred Case ('Ref') strictly requires BOTH a valid plate and an explicit date (filename or schedule)
    # so it never blindly attaches to an arbitrary open ledger when date is missing.
    if filename_date is None:
        if len(open_tenures) >= 2:
            return {
                "matched_tenure": None,
                "candidate_tenure_ids": all_ids,
                "reason": "ref_multiple_tenures",
            }
        return {
            "matched_tenure": None,
            "candidate_tenure_ids": all_ids,
            "reason": "ref_missing_date",
        }

    if len(open_tenures) == 1:
        only_open = open_tenures[0]
        s_dt = _to_utc_date(only_open.coverage_start_date) or filename_date
        e_dt = _to_utc_date(only_open.coverage_end_date) or s_dt
        if s_dt - timedelta(days=300) <= filename_date <= e_dt + timedelta(days=90):
            return {"matched_tenure": only_open, "candidate_tenure_ids": all_ids, "reason": "matched"}
        if len(candidates) == 1:
            return {"matched_tenure": only_open, "candidate_tenure_ids": all_ids, "reason": "matched"}

    if len(open_tenures) >= 2:
        windowed_open = [
            t for t in open_tenures
            if (
                (_to_utc_date(t.coverage_start_date) or filename_date) - timedelta(days=300)
                <= filename_date
                <= (_to_utc_date(t.coverage_end_date) or filename_date) + timedelta(days=90)
            )
        ]
        if len(windowed_open) == 1:
            return {"matched_tenure": windowed_open[0], "candidate_tenure_ids": all_ids, "reason": "matched"}

    return {
        "matched_tenure": None,
        "candidate_tenure_ids": all_ids,
        "reason": "ref_multiple_tenures",
    }


def match_referred_case_tenure(
    db: DbSession,
    *,
    tracked_vehicle_id: str | None = None,
    vehicle_no: str | None = None,
    filename_date: date | None = None,
) -> Any | None:
    """Find an unambiguous matching InsuranceTenure for a Ref PDF without mutating any ledger."""
    res = resolve_referred_case_tenure_match(
        db,
        tracked_vehicle_id=tracked_vehicle_id,
        vehicle_no=vehicle_no,
        filename_date=filename_date,
    )
    return res["matched_tenure"]


def _set_draft_field(fields: dict[str, Any], key: str, value: str, source: str = "ledger_sync") -> bool:
    cur = fields.get(key)
    cur_val = str(cur.get("value") or "").strip() if isinstance(cur, dict) else str(cur or "").strip()
    if cur_val == value and isinstance(cur, dict) and cur.get("status") == "ready":
        return False
    fields[key] = {"value": value, "status": "ready", "message": "", "source": source}
    return True


def _scrub_invalid_protected_fields(fields: dict[str, Any]) -> bool:
    from app.extraction.candidate_finder import is_blocked_vehicle_field_value, is_placeholder_customer_name
    from app.services.vehicle_tracking_service import normalize_chassis_strict, normalize_engine_strict

    mutated = False
    for key in ("customer_name", "insured_name", "client_name"):
        cur = fields.get(key)
        val = str(cur.get("value") or "").strip() if isinstance(cur, dict) else str(cur or "").strip()
        if val and is_placeholder_customer_name(val):
            fields[key] = {"value": "", "status": "ready", "message": ""}
            mutated = True

    for key in ("vehicle_no", "car_brand", "car_model", "chassis_no", "engine_no", "vehicle_year", "manufacture_year", "ic_or_brn"):
        cur = fields.get(key)
        val = str(cur.get("value") or "").strip() if isinstance(cur, dict) else str(cur or "").strip()
        if not val:
            continue
        bad = is_blocked_vehicle_field_value(val)
        if key == "engine_no" and normalize_engine_strict(val) is None:
            bad = True
        if key == "chassis_no" and normalize_chassis_strict(val) is None:
            bad = True
        if bad:
            fields[key] = {"value": "", "status": "ready", "message": ""}
            mutated = True
    return mutated


def _collect_ledger_identity_values(
    tenure: Any | None,
    veh: Any | None,
    cust_account: Any | None,
) -> dict[str, str]:
    from app.extraction.candidate_finder import is_blocked_vehicle_field_value, is_placeholder_customer_name
    from app.services.vehicle_tracking_service import (
        is_provisional_plate_value,
        normalize_chassis_strict,
        normalize_engine_strict,
    )

    out: dict[str, str] = {}
    cust_name = (
        (getattr(cust_account, "canonical_name", None) if cust_account else None)
        or (getattr(tenure, "customer_name", None) if tenure else None)
        or ""
    ).strip()
    if cust_name and not is_placeholder_customer_name(cust_name):
        out["customer_name"] = cust_name

    cust_ic = str(getattr(cust_account, "id_number", None) or "").strip() if cust_account else ""
    if cust_ic and not cust_ic.upper().startswith(("AUTO-", "TEMP-", "PENDING-")) and not is_blocked_vehicle_field_value(cust_ic):
        out["ic_or_brn"] = cust_ic

    plate = str((getattr(veh, "vehicle_no", None) if veh else None) or (getattr(tenure, "vehicle_no", None) if tenure else None) or "").strip()
    if plate and not is_blocked_vehicle_field_value(plate) and not is_provisional_plate_value(plate):
        out["vehicle_no"] = plate

    if veh:
        for attr, fkey in (("car_brand", "car_brand"), ("car_model", "car_model"), ("vehicle_type", "vehicle_type"), ("engine_cc", "engine_cc")):
            v = str(getattr(veh, attr, None) or "").strip()
            if v and not is_blocked_vehicle_field_value(v):
                out[fkey] = v
        yom = getattr(veh, "manufacture_year", None)
        if yom:
            out["vehicle_year"] = str(yom)
        strict_c = normalize_chassis_strict(getattr(veh, "chassis_no", None))
        if strict_c:
            out["chassis_no"] = strict_c
        strict_e = normalize_engine_strict(getattr(veh, "engine_no", None))
        if strict_e:
            out["engine_no"] = strict_e

    if tenure:
        s_dt = _to_utc_date(getattr(tenure, "coverage_start_date", None))
        e_dt = _to_utc_date(getattr(tenure, "coverage_end_date", None))
        if s_dt:
            out["cover_start_date"] = s_dt.strftime("%d/%m/%Y")
        if e_dt:
            out["cover_end_date"] = e_dt.strftime("%d/%m/%Y")
        if s_dt and e_dt:
            out["cover_period"] = f"{s_dt.strftime('%d/%m/%Y')} to {e_dt.strftime('%d/%m/%Y')}"

    return out


def hydrate_referred_case_draft_from_ledger(
    draft: Any,
    *,
    tenure: Any | None = None,
    veh: Any | None = None,
    cust_account: Any | None = None,
) -> bool:
    """Hydrate read-only ledger metadata into a Ref draft without mutating any ledger record."""
    if draft is None or not isinstance(getattr(draft, "fields", None), dict):
        return False

    fields = dict(draft.fields)
    mutated = _scrub_invalid_protected_fields(fields)

    ledger_vals = _collect_ledger_identity_values(tenure, veh, cust_account)
    for key, val in ledger_vals.items():
        if _set_draft_field(fields, key, val):
            mutated = True
    if "vehicle_year" in ledger_vals and "manufacture_year" in fields:
        if _set_draft_field(fields, "manufacture_year", ledger_vals["vehicle_year"]):
            mutated = True

    opts = dict(getattr(draft, "display_options", None) or {})
    opts_mutated = opts.get("is_referred_case") is not True
    opts["is_referred_case"] = True

    if tenure is not None:
        inc_rt = getattr(tenure, "include_road_tax", True) is not False
        inc_rf = getattr(tenure, "include_runner_fee", True) is not False
        rt_val = f"{float(getattr(tenure, 'road_tax', 0.0) or 0.0):.2f}" if inc_rt else "0.00"
        rf_val = f"{float(getattr(tenure, 'runner_fee', 0.0) or 0.0):.2f}" if inc_rf else "0.00"
        mutated |= _set_draft_field(fields, "include_road_tax", "true" if inc_rt else "false")
        mutated |= _set_draft_field(fields, "include_runner_fee", "true" if inc_rf else "false")
        mutated |= _set_draft_field(fields, "roadtax", rt_val)
        mutated |= _set_draft_field(fields, "service_fee", rf_val)
        if opts.get("include_road_tax") != inc_rt or opts.get("include_runner_fee") != inc_rf:
            opts["include_road_tax"] = inc_rt
            opts["include_runner_fee"] = inc_rf
            opts_mutated = True

    if mutated:
        draft.fields = fields
        flag_modified(draft, "fields")
    if opts_mutated:
        draft.display_options = opts
        flag_modified(draft, "display_options")
    return mutated or opts_mutated
