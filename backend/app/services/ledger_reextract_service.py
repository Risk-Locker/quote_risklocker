"""3-mode Customer & Vehicle Ledger Re-extraction & AI side-by-side comparison service."""

from __future__ import annotations

import contextlib
import json
import logging
import re
from datetime import datetime, timezone
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload
from sqlalchemy.orm.attributes import flag_modified

from app.extraction.candidate_finder import (
    is_blocked_vehicle_field_value,
    is_placeholder_customer_name,
)
from app.extraction.referred_case import is_referred_case_session
from app.models.tables import (
    CustomerAccount,
    InsuranceTenure,
    QuotationDraft,
    Session as SessionModel,
    TrackedVehicle,
    User,
)
from app.services.realtime_hub import build_tenure_sync_targets, publish_realtime_update
from app.services.tenure_identity_sync_service import sync_tenure_identity_transaction
from app.services.vehicle_simplifier_service import combine_brand_and_model
from app.services.insurance_tenure_service import (
    is_valid_chassis,
    normalize_chassis,
)
from app.services.vehicle_tracking_service import (
    is_provisional_plate_value,
    is_valid_malaysian_plate,
    normalize_plate,
)

logger = logging.getLogger(__name__)

LEDGER_REEXTRACT_FIELDS: tuple[str, ...] = (
    "customer_name",
    "ic_or_brn",
    "vehicle_no",
    "car_model",
    "engine_cc",
    "manufacture_year",
    "vehicle_type",
    "powertrain",
    "chassis_no",
    "engine_no",
)


def _field_val(fields: dict[str, Any], *keys: str) -> str:
    for key in keys:
        raw = fields.get(key)
        val = raw.get("value") if isinstance(raw, dict) else raw
        if val is not None and str(val).strip():
            return str(val).strip()
    return ""


def _clean_field_val(field_key: str, raw_val: str) -> str:
    val = (raw_val or "").strip()
    if not val:
        return ""
    if field_key == "customer_name":
        return "" if is_placeholder_customer_name(val) else val
    if field_key == "ic_or_brn":
        if val.upper().startswith(("PENDING-", "AUTO-", "TEMP-")):
            return ""
        return val
    if is_blocked_vehicle_field_value(val):
        return ""
    if field_key == "vehicle_no" and is_provisional_plate_value(val):
        return ""
    return val


def _extract_session_core_values(sess: SessionModel) -> dict[str, str]:
    draft = getattr(sess, "draft", None)
    fields = dict(draft.fields or {}) if draft and isinstance(draft.fields, dict) else {}

    cust_name = _clean_field_val(
        "customer_name",
        _field_val(fields, "customer_name", "insured_name", "client_name", "policyholder_name"),
    )
    ic_or_brn = _clean_field_val(
        "ic_or_brn",
        _field_val(fields, "ic_or_brn", "ic_no", "nric_no", "id_number", "customer_ic_no", "brn"),
    )
    chassis_no = _clean_field_val(
        "chassis_no",
        _field_val(fields, "chassis_no", "chassis_number"),
    )
    engine_no = _clean_field_val(
        "engine_no",
        _field_val(fields, "engine_no", "engine_number"),
    )
    raw_plate = _clean_field_val(
        "vehicle_no",
        _field_val(fields, "vehicle_no", "registration_no", "veh_reg_no", "vehicle_number"),
    )
    # Apply automatic plate -> chassis -> engine fallback
    clean_plate = normalize_plate(raw_plate) if raw_plate else ""
    clean_chassis = normalize_chassis(chassis_no) if chassis_no else ""
    clean_engine = re.sub(r"[^A-Z0-9]", "", engine_no.upper()) if engine_no else ""
    if is_valid_malaysian_plate(clean_plate):
        vehicle_no = clean_plate
    elif raw_plate and not is_provisional_plate_value(raw_plate):
        vehicle_no = raw_plate
    elif is_valid_chassis(clean_chassis):
        vehicle_no = clean_chassis
    elif len(clean_engine) >= 5:
        vehicle_no = clean_engine
    else:
        vehicle_no = ""

    raw_brand = _clean_field_val("car_model", _field_val(fields, "car_brand", "make"))
    raw_model = _clean_field_val("car_model", _field_val(fields, "car_model", "vehicle_model", "model"))
    car_model = combine_brand_and_model(raw_brand, raw_model)

    engine_cc = _clean_field_val("engine_cc", _field_val(fields, "engine_cc", "capacity"))
    manufacture_year = _clean_field_val(
        "manufacture_year",
        _field_val(fields, "vehicle_year", "manufacture_year", "year_of_make"),
    )
    vehicle_type = _clean_field_val("vehicle_type", _field_val(fields, "vehicle_type"))
    powertrain = _clean_field_val("powertrain", _field_val(fields, "powertrain"))

    return {
        "customer_name": cust_name,
        "ic_or_brn": ic_or_brn,
        "vehicle_no": vehicle_no,
        "car_model": car_model,
        "engine_cc": engine_cc,
        "manufacture_year": manufacture_year,
        "vehicle_type": vehicle_type,
        "powertrain": powertrain,
        "chassis_no": clean_chassis or chassis_no,
        "engine_no": clean_engine or engine_no,
    }


def _current_ledger_values(db: Session, tenure: InsuranceTenure) -> dict[str, str]:
    tv = db.get(TrackedVehicle, tenure.tracked_vehicle_id) if tenure.tracked_vehicle_id else None
    cust = db.get(CustomerAccount, tenure.customer_id) if tenure.customer_id else None
    cust_name = _clean_field_val(
        "customer_name",
        (tenure.customer_name or (cust.canonical_name if cust else "") or ""),
    )
    ic_or_brn = _clean_field_val(
        "ic_or_brn",
        (cust.id_number if cust else "") or "",
    )
    vehicle_no = _clean_field_val(
        "vehicle_no",
        (tenure.vehicle_no or (tv.vehicle_no if tv else "") or ""),
    )
    car_model = combine_brand_and_model(
        tv.car_brand if tv else "",
        tv.car_model if tv else "",
    )
    return {
        "customer_name": cust_name,
        "ic_or_brn": ic_or_brn,
        "vehicle_no": vehicle_no,
        "car_model": _clean_field_val("car_model", car_model),
        "engine_cc": _clean_field_val("engine_cc", (tv.engine_cc if tv else "") or ""),
        "manufacture_year": str(tv.manufacture_year) if (tv and tv.manufacture_year) else "",
        "vehicle_type": _clean_field_val("vehicle_type", (tv.vehicle_type if tv else "") or ""),
        "powertrain": _clean_field_val("powertrain", (getattr(tv, "powertrain", None) if tv else "") or ""),
        "chassis_no": _clean_field_val("chassis_no", (tv.chassis_no if tv else "") or ""),
        "engine_no": _clean_field_val("engine_no", (tv.engine_no if tv else "") or ""),
    }


def _score_candidate(field_key: str, val: str, *, is_ref: bool) -> tuple[int, str]:
    if not val:
        return (-1, "Empty")
    score = 10
    reason = "Captured from PDF"
    if not is_ref:
        score += 2
    if field_key == "vehicle_no":
        if is_valid_malaysian_plate(val):
            score += 50
            reason = "Valid Malaysian registration plate"
        elif is_valid_chassis(val):
            score += 25
            reason = "Chassis number used for unregistered vehicle"
        elif len(val) >= 5:
            score += 10
            reason = "Engine number fallback"
    elif field_key == "ic_or_brn":
        digits = re.sub(r"\D", "", val)
        if len(digits) == 12:
            score += 30
            reason = "Complete 12-digit NRIC"
        elif len(digits) >= 6:
            score += 15
            reason = "Valid ID / BRN format"
    elif field_key == "manufacture_year":
        if re.fullmatch(r"(19|20)\d{2}", val):
            score += 25
            reason = "Valid 4-digit year"
    elif field_key == "engine_cc":
        if re.search(r"\d+(?:\.\d+)?\s*(?:kW|CC)?", val, re.IGNORECASE):
            score += 20
            if "kw" in val.lower() or "cc" in val.lower():
                score += 5
            reason = "Explicit capacity unit detected"
    elif field_key in ("car_model", "customer_name"):
        score += min(len(val), 40)
        reason = "Most complete & descriptive value"
    elif field_key in ("chassis_no", "engine_no"):
        score += min(len(val), 25)
        reason = "Longest valid serial number"
    return (score, reason)


def _deterministic_compare(
    candidates: list[dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    proposed: dict[str, dict[str, Any]] = {}
    for fk in LEDGER_REEXTRACT_FIELDS:
        best_score = -1
        best_cand: dict[str, Any] | None = None
        best_val = ""
        best_reason = "No value detected in selected quotations"
        for c in candidates:
            val = (c["values"].get(fk) or "").strip()
            sc, rsn = _score_candidate(fk, val, is_ref=bool(c["is_ref"]))
            if sc > best_score:
                best_score = sc
                best_cand = c
                best_val = val
                best_reason = rsn
        proposed[fk] = {
            "value": best_val,
            "source_session_id": best_cand["session_id"] if (best_cand and best_val) else None,
            "source_label": best_cand["label"] if (best_cand and best_val) else None,
            "reason": best_reason if best_val else "Empty across selected quotations",
        }
    return proposed


def _ai_compare_candidates(
    candidates: list[dict[str, Any]],
    fallback: dict[str, dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    if len(candidates) <= 1:
        return fallback

    compact_sources = [
        {
            "session_id": c["session_id"],
            "label": c["label"],
            "is_ref": c["is_ref"],
            "fields": c["values"],
        }
        for c in candidates
    ]
    prompt = (
        "You are verifying a Malaysian motor insurance Customer & Vehicle Ledger across multiple extracted quotations.\n"
        "Compare the sources side-by-side and choose the single most accurate, non-irrelevant, complete value for each core field.\n"
        "Rules:\n"
        "- Prefer complete real customer names over truncated or placeholder strings.\n"
        "- For `vehicle_no`, prefer a real Malaysian plate over a chassis/engine number; if unregistered, keep the valid chassis/engine fallback.\n"
        "- Ignore irrelevant OCR artifacts, noise tokens (e.g. CT9, N/A, TBD, MISSING), or truncated text.\n"
        "- Keep `car_model` concise with Brand + Model.\n"
        "- Return strictly valid JSON object mapping each field key to "
        '{"value": "...", "source_session_id": "...", "reason": "short explanation"}.\n'
        f"Fields: {json.dumps(list(LEDGER_REEXTRACT_FIELDS))}\n"
        f"Sources:\n{json.dumps(compact_sources, ensure_ascii=False)}"
    )
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.0,
            "maxOutputTokens": 900,
            "responseMimeType": "application/json",
        },
    }

    by_id = {c["session_id"]: c for c in candidates}

    def _parse(data: dict[str, Any]) -> dict[str, dict[str, Any]] | None:
        text_part = (data.get("candidates") or [{}])[0].get("content", {}).get("parts", [{}])[0].get("text", "")
        clean_json = re.sub(r"^```json\s*|\s*```$", "", text_part.strip(), flags=re.MULTILINE)
        parsed = json.loads(clean_json)
        if not isinstance(parsed, dict):
            return None
        merged = dict(fallback)
        for fk in LEDGER_REEXTRACT_FIELDS:
            item = parsed.get(fk)
            if not isinstance(item, dict):
                continue
            val = _clean_field_val(fk, str(item.get("value") or ""))
            if not val:
                continue
            sid = str(item.get("source_session_id") or "")
            cand = by_id.get(sid)
            if not cand:
                # Match value back to contributing candidate
                cand = next((c for c in candidates if (c["values"].get(fk) or "").strip() == val), None)
            merged[fk] = {
                "value": val,
                "source_session_id": cand["session_id"] if cand else fallback[fk]["source_session_id"],
                "source_label": cand["label"] if cand else fallback[fk]["source_label"],
                "reason": str(item.get("reason") or "AI side-by-side verified")[:140],
            }
        return merged

    try:
        from app.services.ai_fleet_gateway import get_fleet_gateway

        ai_result = get_fleet_gateway().execute_gemini_request(
            payload=payload,
            timeout_seconds=15.0,
            max_attempts=1,
            max_wait_seconds=10.0,
            purpose="ledger_reextract",
            priority=20,
            allow_quota_raise=False,
            parse_fn=_parse,
        )
        if isinstance(ai_result, dict):
            return ai_result
    except Exception as exc:
        logger.info("Ledger re-extract falling back to deterministic comparison: %s", exc)
    return fallback


def _build_top_source(
    candidates: list[dict[str, Any]],
    proposed: dict[str, dict[str, Any]],
) -> dict[str, Any] | None:
    if not candidates:
        return None
    counts: dict[str, int] = {}
    for fk in LEDGER_REEXTRACT_FIELDS:
        sid = (proposed.get(fk) or {}).get("source_session_id")
        if sid:
            counts[sid] = counts.get(sid, 0) + 1
    by_id = {c["session_id"]: c for c in candidates}
    chosen_id: str | None = None
    if counts:
        chosen_id = max(
            counts.keys(),
            key=lambda sid: (
                counts[sid],
                0 if by_id.get(sid, {}).get("is_ref") else 1,
            ),
        )
    top = by_id.get(chosen_id) if chosen_id else candidates[0]
    if not top:
        return None
    is_ref = bool(top.get("is_ref"))
    comp = top.get("company_name") or "Quotation"
    return {
        "kind": "ref" if is_ref else "quotation",
        "label": f"{comp} Ref" if is_ref else f"{comp} Quotation",
        "company_name": comp,
        "session_id": top["session_id"],
        "uploaded_file_id": top.get("uploaded_file_id"),
        "filename": top.get("filename"),
        "is_ref": is_ref,
        "completeness_score": counts.get(top["session_id"], 0),
    }


def _load_tenure_candidate_sessions(db: Session, tenure: InsuranceTenure) -> list[SessionModel]:
    sessions = list(
        db.scalars(
            select(SessionModel)
            .where(
                SessionModel.tenure_id == tenure.id,
                SessionModel.status != "trash",
            )
            .options(joinedload(SessionModel.draft), joinedload(SessionModel.uploaded_file))
            .order_by(SessionModel.created_at.asc())
        )
        .unique()
        .all()
    )
    covernote_sid = getattr(tenure, "covernote_session_id", None)
    return [
        s for s in sessions
        if s.id != covernote_sid and getattr(s, "document_type", "quotation") != "covernote"
    ]


def preview_ledger_reextract(
    db: Session,
    tenure_id: str,
    *,
    mode: Literal["single", "selected", "all"],
    session_ids: list[str] | None = None,
) -> dict[str, Any]:
    """Compare selected quotations/refs side-by-side and propose updated Customer & Vehicle Ledger values."""
    tenure = db.get(InsuranceTenure, tenure_id)
    if not tenure:
        raise ValueError("Tenure not found")

    all_sessions = _load_tenure_candidate_sessions(db, tenure)
    if not all_sessions:
        raise ValueError("No quotations or ref cases found in this ledger.")

    req_ids = [sid for sid in (session_ids or []) if sid]
    if mode == "single":
        if len(req_ids) != 1:
            raise ValueError("Select 1 quotation to extract from.")
        chosen_sessions = [s for s in all_sessions if s.id == req_ids[0]]
        if not chosen_sessions:
            raise ValueError("Selected quotation not found in this ledger.")
    elif mode == "selected":
        if len(req_ids) < 2:
            raise ValueError("Select at least 2 quotations/refs for side-by-side comparison.")
        chosen_sessions = [s for s in all_sessions if s.id in set(req_ids)]
        if len(chosen_sessions) < 2:
            raise ValueError("Selected quotations were not found in this ledger.")
    else:
        chosen_sessions = all_sessions

    candidates: list[dict[str, Any]] = []
    for s in chosen_sessions:
        is_ref = is_referred_case_session(s)
        comp = (getattr(s, "detected_company", None) or "Quotation").strip()
        filename = s.uploaded_file.original_filename if getattr(s, "uploaded_file", None) else None
        vals = _extract_session_core_values(s)
        candidates.append(
            {
                "session_id": s.id,
                "uploaded_file_id": s.uploaded_file_id,
                "company_name": comp,
                "filename": filename,
                "is_ref": is_ref,
                "label": f"{comp}{' (REF)' if is_ref else ''}",
                "uploaded_at": s.created_at.isoformat() if s.created_at else None,
                "values": vals,
            }
        )

    current_values = _current_ledger_values(db, tenure)
    det_proposed = _deterministic_compare(candidates)
    if mode in ("selected", "all") and len(candidates) > 1:
        proposed = _ai_compare_candidates(candidates, det_proposed)
    else:
        proposed = det_proposed

    for fk in LEDGER_REEXTRACT_FIELDS:
        proposed[fk]["changed"] = (proposed[fk]["value"] or "") != (current_values.get(fk) or "")

    top_source = _build_top_source(candidates, proposed)
    return {
        "tenure_id": tenure_id,
        "mode": mode,
        "needs_confirmation": mode in ("selected", "all") and len(candidates) > 1,
        "fields": list(LEDGER_REEXTRACT_FIELDS),
        "candidates": candidates,
        "current_values": current_values,
        "proposed": proposed,
        "top_source": top_source,
    }


def apply_ledger_reextract(
    db: Session,
    tenure_id: str,
    *,
    fields: dict[str, Any],
    mode: str,
    source_session_ids: list[str],
    top_source: dict[str, Any] | None = None,
    user: User | None = None,
    origin_tab_id: str | None = None,
) -> dict[str, Any]:
    """Persist user-confirmed ledger re-extraction values and provenance."""
    tenure = db.get(InsuranceTenure, tenure_id)
    if not tenure:
        raise ValueError("Tenure not found")

    cleaned: dict[str, Any] = {}
    for fk in LEDGER_REEXTRACT_FIELDS:
        if fk in fields:
            raw = fields.get(fk)
            cleaned[fk] = "" if raw is None else str(raw).strip()

    yom_int: int | None = None
    if cleaned.get("manufacture_year"):
        m_y = re.search(r"(19|20)\d{2}", cleaned["manufacture_year"])
        if m_y:
            yom_int = int(m_y.group(0))

    # Persist display values directly on tenure & linked drafts cleanly inside nested savepoint
    try:
        sp = db.begin_nested() if hasattr(db, "begin_nested") else contextlib.nullcontext()
        with sp:
            sync_tenure_identity_transaction(
                db,
                tenure_id=tenure_id,
                customer_name=cleaned.get("customer_name") or None,
                ic_or_brn=cleaned.get("ic_or_brn") or None,
                vehicle_no=cleaned.get("vehicle_no") or None,
                car_model=cleaned.get("car_model") or None,
                engine_cc=cleaned.get("engine_cc") or None,
                manufacture_year=yom_int,
                vehicle_type=cleaned.get("vehicle_type") or None,
                powertrain=cleaned.get("powertrain") or None,
                chassis_no=cleaned.get("chassis_no") or None,
                engine_no=cleaned.get("engine_no") or None,
            )
    except (IntegrityError, ValueError) as exc:
        logger.warning("Re-extract registry sync fell back to direct tenure persistence: %s", exc)
        if "customer_name" in cleaned and cleaned["customer_name"]:
            tenure.customer_name = cleaned["customer_name"]
        if "vehicle_no" in cleaned and cleaned["vehicle_no"]:
            tenure.vehicle_no = cleaned["vehicle_no"]

    if "customer_name" in cleaned and not cleaned["customer_name"]:
        tenure.customer_name = ""
    if "vehicle_no" in cleaned and not cleaned["vehicle_no"]:
        tenure.vehicle_no = ""

    rec_json = dict(tenure.recommended_sum_insured_json or {})
    if top_source:
        rec_json["_ledger_source"] = {
            **top_source,
            "mode": mode,
            "source_session_ids": source_session_ids,
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "updated_by": getattr(user, "name", None) or getattr(user, "email", None) or "User",
        }
    tenure.recommended_sum_insured_json = rec_json
    flag_modified(tenure, "recommended_sum_insured_json")

    from app.services.session_service import touch_tenure_sessions_activity
    touch_tenure_sessions_activity(db, tenure_id, user)

    db.commit()

    publish_realtime_update(
        scope="comparison",
        resource_id=tenure_id,
        actor=user,
        summary="Updated Customer & Vehicle Ledger via Re-extract",
        targets=build_tenure_sync_targets(db, tenure_id),
        origin_tab_id=origin_tab_id,
        changed_fields=list(cleaned.keys()),
        action_kind="ledger_reextract",
    )

    from app.services.marketing_comparison_service import get_marketing_comparison

    return get_marketing_comparison(db, tenure_id)
