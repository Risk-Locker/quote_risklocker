"""Stage 3: Cross-Workspace Value, Identity, and Malaysian Motor Math Verification.

Runs synchronously during saves in Quotation Workspace, Marketing Comparison,
and Motor Renewal Ledger (plus on-demand & historical audits) using pure Decimal
math and canonical identity rules to catch typos, swapped figures, period
inversions, plate drift, and company mismatches immediately.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
import logging
import re
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session as DbSession
from sqlalchemy.orm.attributes import flag_modified

from app.extraction.candidate_finder import is_placeholder_customer_name
from app.models.tables import (
    AIVerificationFinding,
    CustomerAccount,
    InsuranceTenure,
    QuotationDraft,
    Session as QuotationSession,
    TenureComparisonEntry,
    TrackedVehicle,
)
from app.services.ai_verification_gate_service import VerificationFindingPayload
from app.services.ai_verification_resolution_service import persist_verification_findings
from app.services.identity_normalization_service import (
    _INSURER_OWN_BRNS,
    _PLACEHOLDER_IDS,
    are_distinct_companies,
    extract_dual_government_ids,
)
from app.services.vehicle_tracking_service import (
    is_unplated_or_provisional,
    normalize_chassis_strict,
    normalize_plate,
    parse_date_safe,
)

logger = logging.getLogger(__name__)
ZERO = Decimal("0.00")
VALID_MY_NCD_TIERS = (
    Decimal("0"), Decimal("10"), Decimal("15"), Decimal("20"), Decimal("25"),
    Decimal("30"), Decimal("38.33"), Decimal("45"), Decimal("55"),
)


def _is_provisional_plate(plate: str) -> bool:
    return not plate or plate == "UNREGISTERED" or is_unplated_or_provisional(plate)


def safe_run_verification(db: DbSession, fn: Any, **kwargs: Any) -> dict[str, Any]:
    """Run verification inside a savepoint so an unexpected verifier error never aborts a staff save."""
    try:
        if hasattr(db, "begin_nested"):
            with db.begin_nested():
                return fn(db, **kwargs)
        return fn(db, **kwargs)
    except Exception as exc:
        logger.warning("Non-fatal verification skipped (%s): %s", getattr(fn, "__name__", "verify"), exc)
        return {"status": "skipped", "issue_count": 0, "blocking_count": 0, "warning_count": 0, "finding_ids": [], "issues": []}


def _scalars_all(db: Any, stmt: Any) -> list[Any]:
    res = db.scalars(stmt)
    return list(res.all()) if hasattr(res, "all") else list(res or [])


def _parse_dec(val: Any) -> Decimal | None:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, Decimal):
        return val
    if isinstance(val, (int, float)):
        try:
            return Decimal(str(val))
        except InvalidOperation:
            return None
    s = str(val).strip()
    if not s:
        return None
    cleaned = re.sub(r"(?i)\b(?:rm|myr)\b|[,\s%]", "", s)
    if not cleaned or cleaned in {"-", "--", "N/A", "NA", "NIL", "NONE"}:
        return None
    try:
        return Decimal(cleaned)
    except InvalidOperation:
        return None


def _parse_date(val: Any) -> date | None:
    if val is None:
        return None
    if isinstance(val, datetime):
        return val.date()
    if isinstance(val, date):
        return val
    s = str(val).strip()
    if not s:
        return None
    dt = parse_date_safe(s)
    if dt is not None:
        return dt.date()
    try:
        return datetime.fromisoformat(s[:10]).date()
    except Exception:
        return None


def _field_val(fields: dict[str, Any] | None, *keys: str) -> str:
    if not isinstance(fields, dict):
        return ""
    for k in keys:
        node = fields.get(k)
        raw = node.get("value") if isinstance(node, dict) else node
        if raw is not None and str(raw).strip():
            return str(raw).strip()
    return ""


def _issue(
    findings: list[VerificationFindingPayload],
    conflict_type: str,
    severity: str,
    summary: str,
    *,
    field: str = "",
    pdf_value: str = "",
    extracted_value: str = "",
    db_value: str = "",
    customer_id: str | None = None,
    candidate_customer_id: str | None = None,
    evidence: dict[str, Any] | None = None,
) -> None:
    findings.append(VerificationFindingPayload(
        conflict_type=conflict_type, severity=severity, summary=summary, field=field,
        pdf_value=pdf_value, extracted_value=extracted_value, db_value=db_value,
        customer_id=customer_id, candidate_customer_id=candidate_customer_id, evidence=evidence or {},
    ))


def _supersede_scope_findings(db: DbSession, *, scope: str, session_id: str | None = None, tenure_id: str | None = None, entry_id: str | None = None) -> None:
    stmt = select(AIVerificationFinding).where(AIVerificationFinding.status == "open", AIVerificationFinding.scope == scope)
    if session_id and tenure_id:
        stmt = stmt.where(or_(AIVerificationFinding.session_id == session_id, AIVerificationFinding.tenure_id == tenure_id))
    elif session_id:
        stmt = stmt.where(AIVerificationFinding.session_id == session_id)
    elif tenure_id:
        stmt = stmt.where(AIVerificationFinding.tenure_id == tenure_id)
    else:
        return

    now = datetime.now(timezone.utc)
    for row in _scalars_all(db, stmt):
        if entry_id is not None:
            ev = row.evidence_json if isinstance(row.evidence_json, dict) else {}
            if ev.get("entry_id") != entry_id:
                continue
        row.status = "resolved"
        row.resolution_action = "superseded_by_edit"
        row.resolved_at = now


def _summarize_findings(findings: list[VerificationFindingPayload], persisted: list[AIVerificationFinding]) -> dict[str, Any]:
    blocking = sum(1 for f in findings if f.severity == "blocking")
    warning = sum(1 for f in findings if f.severity == "warning")
    status = "hold" if blocking > 0 else ("warning" if warning > 0 else "clean")
    return {
        "status": status,
        "issue_count": len(findings),
        "blocking_count": blocking,
        "warning_count": warning,
        "finding_ids": [p.id for p in persisted],
        "issues": [
            {
                "conflict_type": f.conflict_type,
                "severity": f.severity,
                "field": f.field,
                "summary": f.summary,
                "pdf_value": f.pdf_value,
                "extracted_value": f.extracted_value,
                "db_value": f.db_value,
            }
            for f in findings
        ],
    }


def _check_draft_entry_parity(
    findings: list[VerificationFindingPayload],
    *,
    fields: dict[str, Any],
    entry: TenureComparisonEntry,
    source_label: str,
) -> None:
    overrides = set(entry.manual_overrides or [])
    d_si = _parse_dec(_field_val(fields, "coverage_amount", "sum_insured", "market_value", "agreed_value"))
    e_si = _parse_dec(entry.sum_insured)
    if "sum_insured" not in overrides and d_si is not None and e_si is not None and d_si > ZERO and e_si > ZERO:
        if abs(d_si - e_si) > Decimal("2.00"):
            _issue(
                findings, "cross_workspace_drift", "warning",
                f"Sum Insured mismatch between Quotation Draft (RM {d_si:,.2f}) and Comparison '{entry.company_name}' (RM {e_si:,.2f}).",
                field="sum_insured" if source_label == "comparison" else "coverage_amount",
                extracted_value=f"RM {(e_si if source_label == 'comparison' else d_si):,.2f}",
                db_value=f"RM {(d_si if source_label == 'comparison' else e_si):,.2f}",
                evidence={"entry_id": entry.id},
            )

    d_mp = _parse_dec(_field_val(fields, "motor_premium", "premium_due", "premium"))
    d_total = _parse_dec(_field_val(fields, "total_amount"))
    e_mp = _parse_dec(entry.motor_premium)
    e_tot = _parse_dec(entry.total_payable)
    target_d = d_mp if d_mp is not None else d_total
    if "motor_premium" not in overrides and target_d is not None and e_mp is not None and target_d > ZERO and e_mp > ZERO:
        mp_diff = abs(target_d - e_mp)
        tot_diff = abs((d_total or target_d) - e_tot) if (e_tot is not None and e_tot > ZERO and d_mp is None) else mp_diff
        if min(mp_diff, tot_diff) > Decimal("2.00"):
            _issue(
                findings, "cross_workspace_drift", "warning",
                f"Motor premium mismatch between Quotation Draft (RM {target_d:,.2f}) and Comparison '{entry.company_name}' (RM {e_mp:,.2f}).",
                field="motor_premium" if source_label == "comparison" else "total_amount",
                extracted_value=f"RM {(e_mp if source_label == 'comparison' else target_d):,.2f}",
                db_value=f"RM {(target_d if source_label == 'comparison' else e_mp):,.2f}",
                evidence={"entry_id": entry.id},
            )


def verify_quotation_draft_values(
    db: DbSession,
    *,
    draft: QuotationDraft,
    session: QuotationSession | None = None,
    persist_findings: bool = True,
    scope: str = "workspace_input",
) -> dict[str, Any]:
    """Verify Quotation Workspace draft fields, math, and cross-workspace parity."""
    if session is None and getattr(draft, "id", None) and hasattr(db, "scalar"):
        session = db.scalar(select(QuotationSession).where(QuotationSession.draft_id == draft.id))

    fields = dict(draft.fields or {}) if isinstance(draft.fields, dict) else {}
    findings: list[VerificationFindingPayload] = []

    cust_name = _field_val(fields, "customer_name", "insured_name", "policyholder_name")
    raw_id = _field_val(fields, "ic_or_brn", "ic_no", "nric_no")
    raw_new_brn = _field_val(fields, "new_brn")
    raw_old_brn = _field_val(fields, "old_brn")
    raw_nric = _field_val(fields, "nric_or_passport")

    for label_val in (raw_id, raw_new_brn, raw_old_brn, raw_nric):
        alnum = re.sub(r"[^A-Za-z0-9]", "", label_val.upper())
        if alnum and (alnum in _PLACEHOLDER_IDS or alnum in _INSURER_OWN_BRNS):
            reason = "insurer's own SSM registration" if alnum in _INSURER_OWN_BRNS else "placeholder text"
            _issue(
                findings, "pdf_value_mismatch", "warning",
                f"Identity ID '{label_val}' looks like {reason} rather than a customer ID.",
                field="ic_or_brn", extracted_value=label_val,
            )
            break

    linked_cust = db.get(CustomerAccount, session.customer_id) if (session and session.customer_id) else None
    linked_tenure = db.get(InsuranceTenure, session.tenure_id) if (session and session.tenure_id) else None
    linked_veh = db.get(TrackedVehicle, session.tracked_vehicle_id) if (session and session.tracked_vehicle_id) else None

    is_sealed_year_match = bool(
        scope == "historical_audit"
        and linked_tenure is not None
        and linked_tenure.stage == "Close - Win"
        and cust_name
        and linked_tenure.customer_name
        and not is_placeholder_customer_name(linked_tenure.customer_name)
        and not are_distinct_companies(cust_name, linked_tenure.customer_name)
    )
    ref_name = (linked_tenure.customer_name if linked_tenure else None) or (linked_cust.canonical_name if linked_cust else None) or ""
    if cust_name and ref_name and not is_sealed_year_match and are_distinct_companies(cust_name, ref_name):
        _issue(
            findings, "company_name_mismatch", "blocking",
            f"Quotation customer '{cust_name}' conflicts with linked ledger customer '{ref_name}'.",
            field="customer_name", extracted_value=cust_name, db_value=ref_name,
            customer_id=linked_cust.id if linked_cust else None,
        )
    else:
        cust_node = fields.get("customer_name")
        det_name = str(cust_node.get("detected_value") or "").strip() if isinstance(cust_node, dict) else ""
        if det_name and cust_name and not is_placeholder_customer_name(det_name) and are_distinct_companies(det_name, cust_name):
            _issue(
                findings, "company_name_mismatch", "warning",
                f"Saved customer '{cust_name}' differs from PDF-detected customer '{det_name}'.",
                field="customer_name", pdf_value=det_name, extracted_value=cust_name,
                customer_id=linked_cust.id if linked_cust else None,
            )

    parsed_ids = extract_dual_government_ids(
        raw_id, new_brn=raw_new_brn or None, old_brn=raw_old_brn or None,
        nric_or_passport=raw_nric or None, customer_name=cust_name or None,
    )
    id_toks = [t.upper() for t in (parsed_ids["new_brn"], parsed_ids["old_brn"], parsed_ids["primary_id"]) if t]
    if id_toks and cust_name:
        others = _scalars_all(
            db,
            select(CustomerAccount).where(or_(
                func.upper(CustomerAccount.id_number).in_(id_toks),
                func.upper(CustomerAccount.new_brn).in_(id_toks),
                func.upper(CustomerAccount.old_brn).in_(id_toks),
            )),
        )
        for other in others:
            if linked_cust and other.id == linked_cust.id:
                continue
            if are_distinct_companies(cust_name, other.canonical_name):
                _issue(
                    findings, "brn_owner_collision", "blocking",
                    f"Government ID '{id_toks[0]}' belongs to '{other.canonical_name}', conflicting with '{cust_name}'.",
                    field="ic_or_brn", extracted_value=f"{cust_name} ({id_toks[0]})",
                    db_value=f"{other.canonical_name} ({other.id_number})",
                    customer_id=linked_cust.id if linked_cust else None, candidate_customer_id=other.id,
                )
                break

    draft_plate = normalize_plate(_field_val(fields, "vehicle_no"))
    ref_plate = normalize_plate((linked_tenure.vehicle_no if linked_tenure else None) or (linked_veh.vehicle_no if linked_veh else None) or "")
    if not _is_provisional_plate(draft_plate) and not _is_provisional_plate(ref_plate) and draft_plate != ref_plate:
        from app.models.tables import VehiclePlateHistory

        in_plate_history = bool(
            linked_veh
            and db.scalar(
                select(VehiclePlateHistory.id).where(
                    VehiclePlateHistory.tracked_vehicle_id == linked_veh.id,
                    func.upper(VehiclePlateHistory.plate_no) == draft_plate,
                )
            )
        )
        if not in_plate_history:
            _issue(
                findings, "plate_mismatch", "warning",
                f"Quotation plate '{draft_plate}' does not match linked ledger plate '{ref_plate}'.",
                field="vehicle_no", extracted_value=draft_plate, db_value=ref_plate,
            )

    draft_chassis = normalize_chassis_strict(_field_val(fields, "chassis_no", "chassis_number"))
    veh_chassis = normalize_chassis_strict(linked_veh.chassis_no if linked_veh else "")
    if draft_chassis and veh_chassis and draft_chassis != veh_chassis:
        _issue(
            findings, "chassis_mismatch", "warning",
            f"Quotation chassis '{draft_chassis}' differs from vehicle record '{veh_chassis}'.",
            field="chassis_no", extracted_value=draft_chassis, db_value=veh_chassis,
        )

    si = _parse_dec(_field_val(fields, "coverage_amount", "sum_insured", "market_value", "agreed_value"))
    basic = _parse_dec(_field_val(fields, "basic_premium", "basic_contribution"))
    gross = _parse_dec(_field_val(fields, "gross_premium", "gross_contribution"))
    total = _parse_dec(_field_val(fields, "total_amount", "premium_due", "motor_premium", "premium"))
    ncd = _parse_dec(_field_val(fields, "ncd_percent", "ncd"))
    cov_type = _field_val(fields, "coverage_type").lower()

    for fname, val in (("coverage_amount", si), ("basic_premium", basic), ("gross_premium", gross), ("total_amount", total)):
        if val is not None and val < ZERO:
            _issue(
                findings, "pricing_or_benefit_drift", "blocking",
                f"Negative monetary amount ({val:.2f}) entered in '{fname}'.",
                field=fname, extracted_value=f"{val:.2f}",
            )

    if ncd is not None and (ncd < ZERO or ncd > Decimal("55") or not any(abs(ncd - t) <= Decimal("0.10") for t in VALID_MY_NCD_TIERS)):
        _issue(
            findings, "pricing_or_benefit_drift", "warning",
            f"Unusual Malaysian NCD rate '{ncd}%' (expected standard tier: 0–55%).",
            field="ncd_percent", extracted_value=f"{ncd}",
        )

    is_third_party = "third party" in cov_type and "fire" not in cov_type and "theft" not in cov_type
    if not is_third_party and si is not None and total is not None and si > ZERO and total > si:
        _issue(
            findings, "pricing_or_benefit_drift", "warning",
            f"Total payable (RM {total:,.2f}) exceeds Sum Insured (RM {si:,.2f}); check for swapped values or typo.",
            field="total_amount", extracted_value=f"Total RM {total:,.2f} vs SI RM {si:,.2f}",
        )

    if gross is not None and total is not None and gross > ZERO and total > ZERO:
        d_rt = _parse_dec(_field_val(fields, "roadtax", "road_tax_amount", "road_tax"))
        d_rf = _parse_dec(_field_val(fields, "service_fee", "runner_fee"))
        eff_rt = d_rt if (d_rt is not None and d_rt > ZERO) else (
            Decimal(str(linked_tenure.road_tax or 0)) if (linked_tenure and linked_tenure.include_road_tax is not False) else ZERO
        )
        eff_rf = d_rf if (d_rf is not None and d_rf > ZERO) else (
            Decimal(str(linked_tenure.runner_fee or 0)) if (linked_tenure and linked_tenure.include_runner_fee is not False) else ZERO
        )
        total_only = _parse_dec(_field_val(fields, "total_amount"))
        if total_only is not None and total_only > ZERO and total_only < gross * Decimal("0.85") - Decimal("5.00"):
            _issue(
                findings, "pricing_or_benefit_drift", "warning",
                f"Total payable (RM {total_only:,.2f}) is unexpectedly below Gross Premium (RM {gross:,.2f}); check for mixed schedules or pro-rata mismatch.",
                field="total_amount", extracted_value=f"Total RM {total_only:,.2f} vs Gross RM {gross:,.2f}",
            )
        elif gross >= Decimal("300.00") and (total - eff_rt - eff_rf) > gross * Decimal("2.50"):
            _issue(
                findings, "pricing_or_benefit_drift", "warning",
                f"Total payable net of fees (RM {total - eff_rt - eff_rf:,.2f}) exceeds 2.5x Gross Premium (RM {gross:,.2f}); check for decimal typo.",
                field="total_amount", extracted_value=f"Total RM {total:,.2f} vs Gross RM {gross:,.2f}",
            )

    start_dt = _parse_date(_field_val(fields, "coverage_start_date", "inception_date", "commencement_date"))
    end_dt = _parse_date(_field_val(fields, "coverage_end_date", "expiry_date"))
    if start_dt and end_dt:
        if end_dt <= start_dt:
            _issue(
                findings, "period_mismatch", "blocking",
                f"Coverage end date ({end_dt.isoformat()}) must be after start date ({start_dt.isoformat()}).",
                field="coverage_end_date", extracted_value=f"{start_dt.isoformat()} -> {end_dt.isoformat()}",
            )
        elif (end_dt - start_dt).days > 400:
            _issue(
                findings, "period_mismatch", "warning",
                f"Coverage period spans {(end_dt - start_dt).days} days (>400 days); verify start/end year.",
                field="coverage_end_date", extracted_value=f"{start_dt.isoformat()} -> {end_dt.isoformat()} ({(end_dt - start_dt).days}d)",
            )

    if session and getattr(session, "id", None):
        comp_entries = _scalars_all(
            db,
            select(TenureComparisonEntry).where(
                TenureComparisonEntry.session_id == session.id,
                TenureComparisonEntry.is_hidden == False,  # noqa: E712
            ),
        )
        for entry in comp_entries:
            _check_draft_entry_parity(findings, fields=fields, entry=entry, source_label="draft")

    persisted: list[AIVerificationFinding] = []
    if persist_findings and session is not None:
        _supersede_scope_findings(db, scope=scope, session_id=session.id)
        if findings:
            persisted = persist_verification_findings(
                db, scope=scope, findings=findings, session_id=session.id,
                tenure_id=linked_tenure.id if linked_tenure else session.tenure_id,
                customer_id=session.customer_id, tracked_vehicle_id=session.tracked_vehicle_id,
            )
        opts = dict(draft.display_options or {})
        has_blocking = any(f.severity == "blocking" for f in findings)
        has_warn = any(f.severity == "warning" for f in findings)
        opts["workspace_verification_status"] = "hold" if has_blocking else ("warning" if has_warn else "clean")
        opts["workspace_verification_summary"] = findings[0].summary[:280] if findings else "All workspace values and math verified."
        draft.display_options = opts
        flag_modified(draft, "display_options")

    return _summarize_findings(findings, persisted)


def verify_comparison_entry_values(
    db: DbSession,
    *,
    tenure: InsuranceTenure,
    entry: TenureComparisonEntry,
    persist_findings: bool = True,
    scope: str = "comparison_input",
) -> dict[str, Any]:
    """Verify Marketing Comparison entry math and parity with linked QuotationDraft & Tenure."""
    findings: list[VerificationFindingPayload] = []
    checks = (
        ("sum_insured", _parse_dec(entry.sum_insured)),
        ("motor_premium", _parse_dec(entry.motor_premium)),
        ("road_tax", _parse_dec(entry.road_tax)),
        ("runner_fee", _parse_dec(entry.runner_fee)),
        ("excess", _parse_dec(entry.excess)),
        ("windscreen_sum_insured", _parse_dec(entry.windscreen_sum_insured)),
        ("total_payable", _parse_dec(entry.total_payable)),
    )
    for fname, val in checks:
        if val is not None and val < ZERO:
            _issue(
                findings, "pricing_or_benefit_drift", "blocking",
                f"Negative comparison value ({val:.2f}) in '{fname}' for {entry.company_name}.",
                field=fname, extracted_value=f"{val:.2f}", evidence={"entry_id": entry.id},
            )

    si, mp, ws = _parse_dec(entry.sum_insured), _parse_dec(entry.motor_premium), _parse_dec(entry.windscreen_sum_insured)
    if si is not None and mp is not None and si > ZERO and mp > ZERO:
        if mp > si:
            _issue(
                findings, "pricing_or_benefit_drift", "warning",
                f"{entry.company_name} motor premium (RM {mp:,.2f}) exceeds Sum Insured (RM {si:,.2f}).",
                field="motor_premium", extracted_value=f"RM {mp:,.2f} vs SI RM {si:,.2f}", evidence={"entry_id": entry.id},
            )
        elif ((mp / si) * Decimal("100")) > Decimal("25"):
            _issue(
                findings, "pricing_or_benefit_drift", "warning",
                f"{entry.company_name} effective rate exceeds 25% of Sum Insured; verify for input typo.",
                field="motor_premium", extracted_value=f"{((mp / si) * Decimal('100')):.2f}%", evidence={"entry_id": entry.id},
            )

    if si is not None and ws is not None and si > ZERO and ws > si:
        _issue(
            findings, "pricing_or_benefit_drift", "warning",
            f"{entry.company_name} windscreen limit (RM {ws:,.2f}) exceeds vehicle Sum Insured (RM {si:,.2f}).",
            field="windscreen_sum_insured", extracted_value=f"RM {ws:,.2f} vs SI RM {si:,.2f}", evidence={"entry_id": entry.id},
        )

    sess = db.get(QuotationSession, entry.session_id) if entry.session_id else None
    if sess and sess.tenure_id and sess.tenure_id != tenure.id:
        sess = None
    draft = db.get(QuotationDraft, sess.draft_id) if (sess and sess.draft_id) else None
    if draft and isinstance(draft.fields, dict):
        d_cust = _field_val(draft.fields, "customer_name", "insured_name", "policyholder_name")
        if d_cust and tenure.customer_name and are_distinct_companies(d_cust, tenure.customer_name):
            _issue(
                findings, "company_name_mismatch", "blocking",
                f"Linked quotation customer '{d_cust}' conflicts with comparison tenure '{tenure.customer_name}'.",
                field="customer_name", extracted_value=d_cust, db_value=tenure.customer_name,
                customer_id=tenure.customer_id, evidence={"entry_id": entry.id},
            )
        _check_draft_entry_parity(findings, fields=draft.fields, entry=entry, source_label="comparison")

    persisted: list[AIVerificationFinding] = []
    if persist_findings:
        _supersede_scope_findings(db, scope=scope, tenure_id=tenure.id, entry_id=entry.id)
        if findings:
            persisted = persist_verification_findings(
                db, scope=scope, findings=findings, session_id=entry.session_id,
                tenure_id=tenure.id, customer_id=tenure.customer_id, tracked_vehicle_id=tenure.tracked_vehicle_id,
            )

    return _summarize_findings(findings, persisted)


def verify_tenure_ledger_values(
    db: DbSession,
    *,
    tenure: InsuranceTenure,
    persist_findings: bool = True,
    scope: str = "ledger_input",
) -> dict[str, Any]:
    """Verify Motor Renewal Ledger tenure consistency, dates, fees, and linked sessions."""
    findings: list[VerificationFindingPayload] = []

    start_dt, end_dt = _parse_date(tenure.coverage_start_date), _parse_date(tenure.coverage_end_date)
    if start_dt and end_dt:
        if end_dt <= start_dt:
            _issue(
                findings, "period_mismatch", "blocking",
                f"Ledger coverage end ({end_dt.isoformat()}) must be after start ({start_dt.isoformat()}).",
                field="coverage_end_date", db_value=f"{start_dt.isoformat()} -> {end_dt.isoformat()}",
            )
        elif (end_dt - start_dt).days > 400:
            _issue(
                findings, "period_mismatch", "warning",
                f"Ledger tenure period spans {(end_dt - start_dt).days} days (>400 days); check dates.",
                field="coverage_end_date", db_value=f"{start_dt.isoformat()} -> {end_dt.isoformat()}",
            )

    for fname in ("won_premium", "road_tax", "runner_fee"):
        val = _parse_dec(getattr(tenure, fname, None))
        if val is not None and val < ZERO:
            _issue(
                findings, "pricing_or_benefit_drift", "blocking",
                f"Negative monetary amount ({val:.2f}) in ledger '{fname}'.",
                field=fname, db_value=f"{val:.2f}",
            )

    cust = db.get(CustomerAccount, tenure.customer_id) if tenure.customer_id else None
    if cust and tenure.customer_name and are_distinct_companies(tenure.customer_name, cust.canonical_name):
        skip_sealed_owner_change = False
        if scope == "historical_audit" and tenure.stage == "Close - Win" and tenure.tracked_vehicle_id:
            newer_owner_tenure = db.scalar(
                select(InsuranceTenure.id).where(
                    InsuranceTenure.tracked_vehicle_id == tenure.tracked_vehicle_id,
                    InsuranceTenure.id != tenure.id,
                    InsuranceTenure.customer_id == cust.id,
                    InsuranceTenure.deleted_at.is_(None),
                )
            )
            if newer_owner_tenure is not None:
                skip_sealed_owner_change = True
        if not skip_sealed_owner_change:
            _issue(
                findings, "company_name_mismatch", "blocking",
                f"Ledger customer '{tenure.customer_name}' conflicts with linked CustomerAccount '{cust.canonical_name}'.",
                field="customer_name", extracted_value=tenure.customer_name, db_value=cust.canonical_name, customer_id=cust.id,
            )

    veh = db.get(TrackedVehicle, tenure.tracked_vehicle_id) if tenure.tracked_vehicle_id else None
    t_plate = normalize_plate(tenure.vehicle_no or "")
    v_plate = normalize_plate((veh.vehicle_no if veh else "") or "")
    if not _is_provisional_plate(t_plate) and not _is_provisional_plate(v_plate) and t_plate != v_plate:
        from app.models.tables import VehiclePlateHistory

        in_history = bool(
            veh
            and db.scalar(
                select(VehiclePlateHistory.id).where(
                    VehiclePlateHistory.tracked_vehicle_id == veh.id,
                    func.upper(VehiclePlateHistory.plate_no) == t_plate,
                )
            )
        )
        if not in_history:
            _issue(
                findings, "plate_mismatch", "warning",
                f"Ledger plate '{t_plate}' differs from TrackedVehicle plate '{v_plate}'.",
                field="vehicle_no", extracted_value=t_plate, db_value=v_plate,
            )

    linked_sessions = _scalars_all(
        db, select(QuotationSession).where(QuotationSession.tenure_id == tenure.id, QuotationSession.status == "active")
    )
    for sess in linked_sessions:
        if sess.tenure_id and sess.tenure_id != tenure.id:
            continue
        draft = db.get(QuotationDraft, sess.draft_id) if sess.draft_id else None
        if not draft or not isinstance(draft.fields, dict):
            continue
        d_cust = _field_val(draft.fields, "customer_name", "insured_name", "policyholder_name")
        if d_cust and tenure.customer_name and are_distinct_companies(d_cust, tenure.customer_name):
            _issue(
                findings, "company_name_mismatch", "blocking",
                f"Linked session customer '{d_cust}' conflicts with ledger tenure customer '{tenure.customer_name}'.",
                field="customer_name", extracted_value=d_cust, db_value=tenure.customer_name,
                customer_id=tenure.customer_id, evidence={"linked_session_id": sess.id},
            )

    persisted: list[AIVerificationFinding] = []
    if persist_findings:
        _supersede_scope_findings(db, scope=scope, tenure_id=tenure.id)
        if findings:
            persisted = persist_verification_findings(
                db, scope=scope, findings=findings, tenure_id=tenure.id,
                customer_id=tenure.customer_id, tracked_vehicle_id=tenure.tracked_vehicle_id,
            )

    return _summarize_findings(findings, persisted)
