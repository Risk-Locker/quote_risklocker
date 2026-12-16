"""Deterministic Policy-No ledger synchronization and cross-slot warning evaluation."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.non_motor.comparison.baseline_diff_engine import build_baseline_comparison_bundle
from app.non_motor.comparison.formatters import values_semantically_equal
from app.non_motor.domain.flexible_dates import parse_flexible_policy_date
from app.non_motor.domain.policy_identifiers import extract_primary_policy_identifier, normalize_policy_no
from app.non_motor.extraction.batch_merger import parse_decimal_amount
from app.non_motor.ledger.benchmarks import load_clause_rules
from app.non_motor.ledger.cycle_and_stage_helper import (
    find_cycle_policy_conflict,
    reconcile_workflow_stage,
    reset_stale_slot_signoffs,
)
from app.non_motor.ledger.warnings_service import close_auto_warning, upsert_auto_warning
from app.non_motor.models import (
    VALID_SLOTS,
    NonMotorSession,
    NonMotorSessionDocument,
    NonMotorVerificationWarning,
)
from app.shared.text_utils import normalize_whitespace


def _sync_policy_identity_and_dup_check(
    db: Session,
    session_obj: NonMotorSession,
    ex_doc: NonMotorSessionDocument | None,
    qt_doc: NonMotorSessionDocument | None,
    rn_doc: NonMotorSessionDocument | None,
) -> str | None:
    ex_ps = (ex_doc.extracted_payload.get("policy_summary") or {}) if ex_doc else {}
    ex_period_to = parse_flexible_policy_date(ex_ps.get("period_to")) if ex_doc else None
    session_obj.existing_period_to = ex_period_to

    raw_ex_no, _ = extract_primary_policy_identifier(ex_doc.extracted_payload if ex_doc else {})
    norm_ex_no = normalize_policy_no(raw_ex_no)
    session_obj.existing_policy_no = raw_ex_no[:120] if raw_ex_no else None
    if norm_ex_no:
        conflict = find_cycle_policy_conflict(db, session_id=str(session_obj.id), norm_policy_no=norm_ex_no, period_to=ex_period_to)
        if conflict:
            session_obj.existing_policy_no_norm = None
            upsert_auto_warning(
                db, session_id=str(session_obj.id), document_id=str(ex_doc.id) if ex_doc else None,
                warning_type="duplicate_policy_no", severity="critical",
                title=f"Duplicate Existing Policy No.: {raw_ex_no}",
                detail=f"Another active ledger session ('{conflict.title}') already owns Policy No. {raw_ex_no} for this period. Open that original deal or delete this duplicate.",
                conflicting_session_id=str(conflict.id),
                payload={"policy_no": raw_ex_no, "normalized": norm_ex_no, "existing_title": conflict.title},
            )
        else:
            session_obj.existing_policy_no_norm = norm_ex_no
            close_auto_warning(db, str(session_obj.id), "duplicate_policy_no")
    else:
        session_obj.existing_policy_no_norm = None
        close_auto_warning(db, str(session_obj.id), "duplicate_policy_no")

    qt_no, _ = extract_primary_policy_identifier(qt_doc.extracted_payload if qt_doc else {})
    rn_no, _ = extract_primary_policy_identifier(rn_doc.extracted_payload if rn_doc else {})
    session_obj.renewal_quote_no = qt_no[:120] if qt_no else None
    session_obj.renewal_policy_no = rn_no[:120] if rn_no else None
    return raw_ex_no


def _sync_typed_metadata_and_amounts(
    session_obj: NonMotorSession,
    anchor_doc: NonMotorSessionDocument | None,
    ex_doc: NonMotorSessionDocument | None,
    qt_doc: NonMotorSessionDocument | None,
    rn_doc: NonMotorSessionDocument | None,
    raw_ex_no: str | None,
) -> None:
    anchor_ps = (anchor_doc.extracted_payload.get("policy_summary") or {}) if anchor_doc else {}
    ex_ps = (ex_doc.extracted_payload.get("policy_summary") or {}) if ex_doc else {}
    ex_pb = (ex_doc.extracted_payload.get("premium_breakdown") or {}) if ex_doc else {}
    ren_doc = rn_doc or qt_doc
    ren_ps = (ren_doc.extracted_payload.get("policy_summary") or {}) if ren_doc else {}
    ren_pb = (ren_doc.extracted_payload.get("premium_breakdown") or {}) if ren_doc else {}

    session_obj.insured_name = (str(anchor_ps.get("insured_name") or "").strip()[:255] or None) if anchor_doc else None
    session_obj.insurer_name = (str(anchor_ps.get("insurer") or "").strip()[:160] or None) if anchor_doc else None
    if anchor_ps.get("policy_class") and not session_obj.policy_class:
        session_obj.policy_class = str(anchor_ps["policy_class"]).strip()[:80]
    session_obj.location_no = (str(anchor_ps.get("location_no") or "").strip()[:80] or None) if anchor_doc else None
    session_obj.risk_location_short = (str(anchor_ps.get("risk_location") or "").strip()[:300] or None) if anchor_doc else None
    session_obj.occupied_as = (str(anchor_ps.get("occupied_as") or "").strip()[:200] or None) if anchor_doc else None
    session_obj.piam_code = (str(anchor_ps.get("piam_code") or "").strip()[:60] or None) if anchor_doc else None
    session_obj.interested_parties = (str(anchor_ps.get("interested_parties") or "").strip()[:255] or None) if anchor_doc else None
    locs = (anchor_doc.extracted_payload.get("locations_and_risks") or []) if anchor_doc and isinstance(anchor_doc.extracted_payload, dict) else []
    session_obj.risk_locations_count = max(1, len(locs)) if anchor_doc else 1

    session_obj.existing_period_from = parse_flexible_policy_date(ex_ps.get("period_from")) if ex_doc else None
    session_obj.existing_period_to = parse_flexible_policy_date(ex_ps.get("period_to")) if ex_doc else None
    session_obj.renewal_period_from = parse_flexible_policy_date(ren_ps.get("period_from")) if ren_doc else None
    session_obj.renewal_period_to = parse_flexible_policy_date(ren_ps.get("period_to")) if ren_doc else None

    session_obj.existing_total_sum_insured = parse_decimal_amount(ex_ps.get("total_sum_insured")) if ex_doc else None
    session_obj.existing_gross_premium = parse_decimal_amount(ex_pb.get("gross_premium")) if ex_doc else None
    session_obj.existing_total_due = parse_decimal_amount(ex_pb.get("total_payable") or ex_ps.get("total_payable")) if ex_doc else None
    session_obj.renewal_total_sum_insured = parse_decimal_amount(ren_ps.get("total_sum_insured")) if ren_doc else None
    session_obj.renewal_gross_premium = parse_decimal_amount(ren_pb.get("gross_premium")) if ren_doc else None
    session_obj.renewal_total_due = parse_decimal_amount(ren_pb.get("total_payable") or ren_ps.get("total_payable")) if ren_doc else None

    if (not session_obj.title or session_obj.title.strip().lower() == "untitled session") and (session_obj.insured_name or raw_ex_no):
        parts = [p for p in (session_obj.insured_name, raw_ex_no or session_obj.renewal_quote_no) if p]
        if parts:
            session_obj.title = " · ".join(parts)[:200]


def _evaluate_slot_warnings(
    db: Session,
    session_obj: NonMotorSession,
    ready_docs: dict[str, NonMotorSessionDocument],
    comp: dict[str, Any],
) -> None:
    sid = str(session_obj.id)
    ex_doc, qt_doc, rn_doc = ready_docs.get("existing_policy"), ready_docs.get("renewal_quotation"), ready_docs.get("renewal_policy")
    target_doc = rn_doc or qt_doc

    if session_obj.existing_period_to and session_obj.renewal_period_from:
        gap = (session_obj.renewal_period_from - session_obj.existing_period_to).days
        if gap != 1:
            kind = f"{gap - 1}-day coverage gap" if gap > 1 else f"{abs(gap - 1)}-day overlap"
            upsert_auto_warning(db, session_id=sid, document_id=str(target_doc.id) if target_doc else None, warning_type="period_gap_or_overlap", severity="critical", title=f"Policy Period Continuity Warning ({kind})", detail=f"Existing Policy ends {session_obj.existing_period_to.isoformat()}, while Renewal starts {session_obj.renewal_period_from.isoformat()}.")
        else:
            close_auto_warning(db, sid, "period_gap_or_overlap")
    else:
        close_auto_warning(db, sid, "period_gap_or_overlap")

    missing_perils = [
        p for p in comp["peril_diffs"]
        if p["charge_type"] == "chargeable" and p["values"].get("existing_policy") and (
            ("renewal_quotation" in ready_docs and not p["values"].get("renewal_quotation"))
            or ("renewal_policy" in ready_docs and not p["values"].get("renewal_policy"))
        )
    ]
    if missing_perils:
        codes = ", ".join(p.get("canonical_code") or p["title"] for p in missing_perils[:6])
        upsert_auto_warning(
            db, session_id=sid, document_id=str(target_doc.id) if target_doc else None,
            warning_type="chargeable_peril_missing", severity="critical",
            title=f"Missing Chargeable Peril(s) vs Existing Policy: {codes}",
            detail="One or more chargeable perils present in Existing Policy were not detected in the renewal document.",
            payload={"codes": [p.get("canonical_code") or p["title"] for p in missing_perils]},
        )
    else:
        close_auto_warning(db, sid, "chargeable_peril_missing")
    _evaluate_identity_and_quote_warnings(db, sid, ex_doc, qt_doc, rn_doc)


def _evaluate_identity_and_quote_warnings(
    db: Session,
    sid: str,
    ex_doc: NonMotorSessionDocument | None,
    qt_doc: NonMotorSessionDocument | None,
    rn_doc: NonMotorSessionDocument | None,
) -> None:
    ex_ps = (ex_doc.extracted_payload.get("policy_summary") or {}) if ex_doc else {}
    qt_ps, qt_pb = ((qt_doc.extracted_payload.get("policy_summary") or {}), (qt_doc.extracted_payload.get("premium_breakdown") or {})) if qt_doc else ({}, {})
    rn_ps, rn_pb = ((rn_doc.extracted_payload.get("policy_summary") or {}), (rn_doc.extracted_payload.get("premium_breakdown") or {})) if rn_doc else ({}, {})
    ex_name = ex_ps.get("insured_name")
    other_names = [(d.extracted_payload.get("policy_summary") or {}).get("insured_name") for d in (qt_doc, rn_doc) if d]
    if ex_doc and (qt_doc or rn_doc) and ex_name and any(n and not values_semantically_equal(n, ex_name) for n in other_names):
        upsert_auto_warning(
            db, session_id=sid, document_id=str((rn_doc or qt_doc).id), warning_type="insured_mismatch", severity="warning",
            title="Insured Name Differs From Existing Policy", detail=f"Existing: '{ex_ps.get('insured_name')}' vs Renewal: '{(rn_ps if rn_doc else qt_ps).get('insured_name')}'",
        )
    else:
        close_auto_warning(db, sid, "insured_mismatch")

    diffs_qp: list[str] = []
    if qt_doc and rn_doc:
        for lbl, a_val, b_val in (
            ("Total Sum Insured", qt_ps.get("total_sum_insured"), rn_ps.get("total_sum_insured")),
            ("Gross Premium", qt_pb.get("gross_premium"), rn_pb.get("gross_premium")),
            ("Total Due", qt_pb.get("total_payable") or qt_ps.get("total_payable"), rn_pb.get("total_payable") or rn_ps.get("total_payable")),
            ("Location No.", qt_ps.get("location_no"), rn_ps.get("location_no")),
            ("Situation of Risk", qt_ps.get("risk_location"), rn_ps.get("risk_location")),
            ("PIAM Code", qt_ps.get("piam_code"), rn_ps.get("piam_code")),
        ):
            if a_val and b_val and not values_semantically_equal(a_val, b_val):
                diffs_qp.append(f"{lbl}: Quote '{a_val}' vs Policy '{b_val}'")
    if diffs_qp:
        upsert_auto_warning(
            db, session_id=sid, document_id=str(rn_doc.id), warning_type="policy_vs_quote_mismatch", severity="critical",
            title=f"Renewal Policy Differs From Renewal Quote ({len(diffs_qp)} field(s))", detail=" | ".join(diffs_qp[:4]),
        )
    else:
        close_auto_warning(db, sid, "policy_vs_quote_mismatch")


def sync_session_ledger_fields(db: Session, session_obj: NonMotorSession) -> None:
    """Populate typed Policy-No Ledger fields, evaluate verification warnings, and update workflow stage."""
    slot_map: dict[str, NonMotorSessionDocument | None] = {s: None for s in VALID_SLOTS}
    for doc in session_obj.documents or []:
        if doc.deleted_at is None and doc.slot in slot_map:
            slot_map[doc.slot] = doc
    ready_docs = {s: d for s, d in slot_map.items() if d is not None and d.extraction_status == "ready" and isinstance(d.extracted_payload, dict)}
    ex_doc, qt_doc, rn_doc = ready_docs.get("existing_policy"), ready_docs.get("renewal_quotation"), ready_docs.get("renewal_policy")
    raw_ex_no = _sync_policy_identity_and_dup_check(db, session_obj, ex_doc, qt_doc, rn_doc)
    _sync_typed_metadata_and_amounts(session_obj, ex_doc or qt_doc or rn_doc, ex_doc, qt_doc, rn_doc, raw_ex_no)

    comp = build_baseline_comparison_bundle(
        slot_map,
        load_clause_rules(db),
        saved_ai_comparison=session_obj.comparison_payload if isinstance(session_obj.comparison_payload, dict) else None,
    )
    _evaluate_slot_warnings(db, session_obj, ready_docs, comp)
    db.flush()

    open_warnings = db.scalars(select(NonMotorVerificationWarning).where(NonMotorVerificationWarning.session_id == session_obj.id, NonMotorVerificationWarning.status == "open")).all()
    ai_findings = ((session_obj.comparison_payload or {}).get("crucial_findings") or []) if isinstance(session_obj.comparison_payload, dict) else []
    ai_crit = sum(1 for f in ai_findings if isinstance(f, dict) and str(f.get("severity") or "").lower() == "critical")
    ai_warn = sum(1 for f in ai_findings if isinstance(f, dict) and str(f.get("severity") or "").lower() in ("critical", "warning"))
    session_obj.critical_alert_count = max(sum(1 for w in open_warnings if w.severity == "critical"), ai_crit)
    session_obj.mismatch_count = ai_warn if ai_findings else sum(1 for r in comp["must_check_rows"] if r["status"] in ("mismatch", "changed", "critical"))
    reconcile_workflow_stage(session_obj, slot_map, ready_docs)
