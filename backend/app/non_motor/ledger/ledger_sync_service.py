"""Deterministic Policy-No ledger synchronization and cross-slot warning evaluation."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.non_motor.comparison.baseline_diff_engine import build_baseline_comparison_bundle
from app.non_motor.comparison.formatters import evaluate_quote_policy_period, values_semantically_equal
from app.non_motor.comparison.semantic_matcher import are_piam_codes_equivalent
from app.non_motor.domain.flexible_dates import parse_flexible_policy_date
from app.non_motor.domain.policy_identifiers import extract_primary_policy_identifier, normalize_policy_no
from app.non_motor.extraction.batch_merger import parse_decimal_amount
from app.non_motor.ledger.benchmarks import load_clause_rules
from app.non_motor.ledger.cycle_and_stage_helper import (
    find_cycle_policy_conflict,
    reconcile_workflow_stage,
)
from app.non_motor.ledger.warnings_service import close_auto_warning, upsert_auto_warning
from app.non_motor.models import (
    VALID_SLOTS,
    NonMotorSession,
    NonMotorSessionDocument,
    NonMotorVerificationWarning,
)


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


def _semantic_field_is_suppressed(comp: dict[str, Any], field_key: str, *, pair_key: str | None = None) -> bool:
    summary = comp.get("comparison_summary") or {}
    if pair_key:
        pv = (summary.get("pair_views") or {}).get(pair_key)
        if isinstance(pv, dict):
            for row in (*(pv.get("must_check_rows") or []), *(pv.get("field_diffs") or [])):
                if row.get("key") == field_key and row.get("semantic_verdict") in ("equivalent", "minor_wording"):
                    return True
            return False
    for row in (*(summary.get("must_check_rows") or []), *(summary.get("field_diffs") or [])):
        if row.get("key") == field_key and row.get("semantic_verdict") in ("equivalent", "minor_wording"):
            return True
    return False


def _evaluate_slot_warnings(
    db: Session,
    session_obj: NonMotorSession,
    ready_docs: dict[str, NonMotorSessionDocument],
    comp: dict[str, Any],
) -> None:
    sid = str(session_obj.id)
    ex_doc, qt_doc, rn_doc = ready_docs.get("existing_policy"), ready_docs.get("renewal_quotation"), ready_docs.get("renewal_policy")
    target_doc = rn_doc or qt_doc

    period_by_slot = (comp.get("comparison_summary") or {}).get("period_continuity_by_slot") or {}
    slot_labels = {"renewal_quotation": "Renewal Quote", "renewal_policy": "Renewal Policy"}
    period_issues = [
        f"{slot_labels[s]}: {period_by_slot[s]['text']}"
        for s in ("renewal_quotation", "renewal_policy")
        if s in ready_docs and (period_by_slot.get(s) or {}).get("is_mismatch") and period_by_slot[s].get("text")
    ]
    if not period_issues and qt_doc and rn_doc:
        qp_res = evaluate_quote_policy_period({"renewal_quotation": qt_doc.extracted_payload, "renewal_policy": rn_doc.extracted_payload})
        if qp_res.get("is_mismatch") and qp_res.get("text"):
            period_issues.append(f"Quote vs Policy: {qp_res['text']}")
    if period_issues:
        upsert_auto_warning(
            db, session_id=sid, document_id=str(target_doc.id) if target_doc else None,
            warning_type="period_gap_or_overlap", severity="critical",
            title=f"Policy Period Continuity Warning ({len(period_issues)} slot(s))",
            detail=" | ".join(period_issues),
        )
    else:
        close_auto_warning(db, sid, "period_gap_or_overlap")

    missing_perils = [
        p for p in comp["peril_diffs"]
        if p["charge_type"] == "chargeable" and p.get("status") == "dropped"
        and p["values"].get("existing_policy") and (
            ("renewal_quotation" in ready_docs and not p["values"].get("renewal_quotation"))
            or ("renewal_policy" in ready_docs and not p["values"].get("renewal_policy"))
        )
    ]
    if missing_perils:
        all_codes = [p.get("canonical_code") or p["title"] for p in missing_perils]
        upsert_auto_warning(
            db, session_id=sid, document_id=str(target_doc.id) if target_doc else None,
            warning_type="chargeable_peril_missing", severity="critical",
            title=f"Missing Chargeable Peril(s) vs Existing Policy: {', '.join(all_codes[:6])}",
            detail=f"Missing in renewal document: {', '.join(all_codes)}.",
            payload={"codes": all_codes},
        )
    else:
        close_auto_warning(db, sid, "chargeable_peril_missing")
    _evaluate_identity_and_quote_warnings(db, sid, ex_doc, qt_doc, rn_doc, comp)


def _evaluate_identity_and_quote_warnings(
    db: Session,
    sid: str,
    ex_doc: NonMotorSessionDocument | None,
    qt_doc: NonMotorSessionDocument | None,
    rn_doc: NonMotorSessionDocument | None,
    comp: dict[str, Any],
) -> None:
    ex_ps = (ex_doc.extracted_payload.get("policy_summary") or {}) if ex_doc else {}
    qt_ps, qt_pb = ((qt_doc.extracted_payload.get("policy_summary") or {}), (qt_doc.extracted_payload.get("premium_breakdown") or {})) if qt_doc else ({}, {})
    rn_ps, rn_pb = ((rn_doc.extracted_payload.get("policy_summary") or {}), (rn_doc.extracted_payload.get("premium_breakdown") or {})) if rn_doc else ({}, {})
    ex_name = ex_ps.get("insured_name")
    other_names = [(d.extracted_payload.get("policy_summary") or {}).get("insured_name") for d in (qt_doc, rn_doc) if d]
    insured_differs = bool(ex_doc and (qt_doc or rn_doc) and ex_name and any(n and not values_semantically_equal(n, ex_name) for n in other_names))
    if insured_differs and not _semantic_field_is_suppressed(comp, "insured_name"):
        upsert_auto_warning(
            db, session_id=sid, document_id=str((rn_doc or qt_doc).id), warning_type="insured_mismatch", severity="warning",
            title="Insured Name Differs From Existing Policy", detail=f"Existing: '{ex_ps.get('insured_name')}' vs Renewal: '{(rn_ps if rn_doc else qt_ps).get('insured_name')}'",
        )
    else:
        close_auto_warning(db, sid, "insured_mismatch")

    diffs_qp: list[str] = []
    if qt_doc and rn_doc:
        for fkey, lbl, a_val, b_val in (
            ("sum_insured_totals", "Total Sum Insured", qt_ps.get("total_sum_insured"), rn_ps.get("total_sum_insured")),
            ("gross_premium", "Gross Premium", qt_pb.get("gross_premium"), rn_pb.get("gross_premium")),
            ("total_due", "Total Due", qt_pb.get("total_payable") or qt_ps.get("total_payable"), rn_pb.get("total_payable") or rn_ps.get("total_payable")),
            ("location_no", "Location No.", qt_ps.get("location_no"), rn_ps.get("location_no")),
            ("situation_of_risk", "Situation of Risk", qt_ps.get("risk_location"), rn_ps.get("risk_location")),
            ("piam_code", "PIAM Code", qt_ps.get("piam_code"), rn_ps.get("piam_code")),
        ):
            if a_val and b_val and not values_semantically_equal(a_val, b_val):
                if fkey == "piam_code" and are_piam_codes_equivalent(a_val, b_val):
                    continue
                if not _semantic_field_is_suppressed(comp, fkey, pair_key="quote_vs_policy"):
                    diffs_qp.append(f"{lbl}: Quote '{a_val}' vs Policy '{b_val}'")
    if diffs_qp:
        upsert_auto_warning(
            db, session_id=sid, document_id=str(rn_doc.id), warning_type="policy_vs_quote_mismatch", severity="critical",
            title=f"Renewal Policy Differs From Renewal Quote ({len(diffs_qp)} field(s))", detail=" | ".join(diffs_qp),
        )
    else:
        close_auto_warning(db, sid, "policy_vs_quote_mismatch")


def _sync_class_ids_and_gatekeeper(
    db: Session,
    session_obj: NonMotorSession,
    ready_docs: dict[str, NonMotorSessionDocument],
    anchor_doc: NonMotorSessionDocument | None,
) -> None:
    from sqlalchemy.orm.attributes import flag_modified
    from app.non_motor.studio_models import NonMotorInsuranceClass

    sid = str(session_obj.id)
    # 1. Auto-assign detected Studio classes if session has none set yet
    existing_ids = list(getattr(session_obj, "class_ids", None) or [])
    if not existing_ids and anchor_doc is not None:
        detected = list((anchor_doc.extracted_payload or {}).get("detected_classes") or [])
        if not detected and isinstance(anchor_doc.extraction_meta, dict):
            detected = list(anchor_doc.extraction_meta.get("detected_class_slugs") or [])
        if detected:
            all_cls = list(db.scalars(select(NonMotorInsuranceClass).where(NonMotorInsuranceClass.is_active.is_(True))).all())
            by_slug = {c.slug.lower(): c for c in all_cls}
            matched = [by_slug[s.lower()] for s in detected if s.lower() in by_slug]
            if matched:
                session_obj.class_ids = [c.slug for c in matched]
                flag_modified(session_obj, "class_ids")
                if not session_obj.policy_class:
                    session_obj.policy_class = " + ".join(c.name for c in matched)[:80]

    # 2. Gatekeeper warning for misfiled Motor PDFs or Official Receipt-only uploads
    flagged_doc: NonMotorSessionDocument | None = None
    flagged_kind = ""
    flagged_reason = ""
    for slot in VALID_SLOTS:
        d = ready_docs.get(slot)
        if not d or not isinstance(d.extraction_meta, dict):
            continue
        fp = d.extraction_meta.get("structural_fingerprint") or {}
        gk = str(fp.get("gatekeeper_flag") or "ok")
        if gk in ("misfiled_motor", "receipt_or_invoice_only"):
            flagged_doc, flagged_kind, flagged_reason = d, gk, str(fp.get("gatekeeper_reason") or "")
            break
    if flagged_doc is not None:
        is_motor = flagged_kind == "misfiled_motor"
        upsert_auto_warning(
            db, session_id=sid, document_id=str(flagged_doc.id),
            warning_type="document_type_alert",
            severity="critical" if is_motor else "warning",
            title="Misfiled Motor PDF Detected" if is_motor else "Receipt / Invoice Only PDF Detected",
            detail=flagged_reason or "Please verify this document belongs in this Non-Motor renewal deal.",
            payload={"gatekeeper_flag": flagged_kind, "slot": flagged_doc.slot},
        )
    else:
        close_auto_warning(db, sid, "document_type_alert")

    # 3. Notify when Vision discovers a valid Non-Motor insurance class not in Studio yet
    unreg_name = ""
    unreg_doc: NonMotorSessionDocument | None = None
    if not list(getattr(session_obj, "class_ids", None) or []):
        for slot in VALID_SLOTS:
            d = ready_docs.get(slot)
            if not d or not isinstance(d.extraction_meta, dict):
                continue
            fp = d.extraction_meta.get("structural_fingerprint") or {}
            cand = str(fp.get("unregistered_class_name") or "").strip()
            if cand:
                unreg_name, unreg_doc = cand, d
                break
    if unreg_name and unreg_doc is not None:
        upsert_auto_warning(
            db, session_id=sid, document_id=str(unreg_doc.id),
            warning_type="unregistered_insurance_class",
            severity="warning",
            title=f"New Insurance Class Discovered: {unreg_name}",
            detail="This PDF's structure is not in Non-Motor Studio yet. Save its discovered fields as a reusable Studio class in 1 click.",
            payload={"unregistered_class_name": unreg_name, "session_id": sid},
        )
    else:
        close_auto_warning(db, sid, "unregistered_insurance_class")


    # 4. Honest verification completeness warning when classifier or blind double-check could not run
    incomplete_notes: list[str] = []
    incomplete_doc: NonMotorSessionDocument | None = None
    for slot in VALID_SLOTS:
        d = ready_docs.get(slot)
        if not d or not isinstance(d.extraction_meta, dict):
            continue
        fp = d.extraction_meta.get("structural_fingerprint") or {}
        cs = d.extraction_meta.get("consensus_summary") or {}
        if fp.get("classifier_status") == "fallback_unverified":
            incomplete_doc = incomplete_doc or d
            incomplete_notes.append(f"{slot.replace('_', ' ').title()}: document type check unavailable — confirm this is a Non-Motor policy.")
        if cs.get("status") == "skipped_unavailable":
            incomplete_doc = incomplete_doc or d
            incomplete_notes.append(f"{slot.replace('_', ' ').title()}: independent second read was unavailable — please double-check key numbers.")
    if incomplete_notes and incomplete_doc is not None:
        upsert_auto_warning(
            db, session_id=sid, document_id=str(incomplete_doc.id),
            warning_type="verification_incomplete",
            severity="warning",
            title="Some automatic double-checks could not finish",
            detail=" | ".join(incomplete_notes),
            payload={"notes": incomplete_notes},
        )
    else:
        close_auto_warning(db, sid, "verification_incomplete")


def _auto_link_client_and_program(
    db: Session,
    session_obj: NonMotorSession,
    anchor_doc: NonMotorSessionDocument | None,
) -> None:
    if not session_obj.insured_name or getattr(session_obj, "client_id", None):
        return
    from app.non_motor.clients.client_portfolio_service import (
        find_or_create_client,
        find_or_create_program,
        normalize_client_name,
    )

    if not normalize_client_name(session_obj.insured_name):
        return
    anchor_ps = (anchor_doc.extracted_payload.get("policy_summary") or {}) if anchor_doc and isinstance(anchor_doc.extracted_payload, dict) else {}
    client_obj, _ = find_or_create_client(
        db,
        display_name=session_obj.insured_name,
        brn_or_nric=anchor_ps.get("insured_brn"),
    )
    session_obj.client_id = str(client_obj.id)
    if not getattr(session_obj, "program_id", None):
        cls_ids = list(getattr(session_obj, "class_ids", None) or [])
        prog_obj, _ = find_or_create_program(
            db,
            client_id=str(client_obj.id),
            class_slug=(cls_ids[0] if cls_ids else session_obj.policy_class),
            master_policy_no_norm=session_obj.existing_policy_no_norm,
            insurer_name=session_obj.insurer_name,
            risk_location_short=session_obj.risk_location_short,
            fallback_name=session_obj.policy_class or session_obj.title or "Commercial Policy",
        )
        session_obj.program_id = str(prog_obj.id)


def sync_session_ledger_fields(db: Session, session_obj: NonMotorSession) -> None:
    """Populate typed Policy-No Ledger fields, evaluate verification warnings, and update workflow stage."""
    slot_map: dict[str, NonMotorSessionDocument | None] = {s: None for s in VALID_SLOTS}
    for doc in session_obj.documents or []:
        if doc.deleted_at is None and doc.slot in slot_map:
            slot_map[doc.slot] = doc
    ready_docs = {s: d for s, d in slot_map.items() if d is not None and d.extraction_status == "ready" and isinstance(d.extracted_payload, dict)}
    ex_doc, qt_doc, rn_doc = ready_docs.get("existing_policy"), ready_docs.get("renewal_quotation"), ready_docs.get("renewal_policy")
    anchor_doc = ex_doc or qt_doc or rn_doc
    raw_ex_no = _sync_policy_identity_and_dup_check(db, session_obj, ex_doc, qt_doc, rn_doc)
    _sync_typed_metadata_and_amounts(session_obj, anchor_doc, ex_doc, qt_doc, rn_doc, raw_ex_no)
    _sync_class_ids_and_gatekeeper(db, session_obj, ready_docs, anchor_doc)
    _auto_link_client_and_program(db, session_obj, anchor_doc)

    from app.non_motor.studio.auto_learning_service import load_approved_equivalences
    from app.non_motor.studio.studio_service import list_studio_classes
    from app.non_motor.studio.studio_patterns_service import list_insurer_profiles
    from app.non_motor.studio.template_resolver import resolve_blueprint_from_loaded_classes

    sess_class_ids = list(getattr(session_obj, "class_ids", None) or [])
    bp = resolve_blueprint_from_loaded_classes(list_studio_classes(db), sess_class_ids) if sess_class_ids else None
    active_cls_uuids = [str(c["id"]) for c in ((bp or {}).get("classes") or []) if c.get("id")]
    equivalences = load_approved_equivalences(db, class_ids=active_cls_uuids or None)
    comp = build_baseline_comparison_bundle(
        slot_map,
        load_clause_rules(db),
        saved_ai_comparison=session_obj.comparison_payload if isinstance(session_obj.comparison_payload, dict) else None,
        blueprint=bp,
        row_overrides=getattr(session_obj, "row_overrides", None),
        learned_equivalences=equivalences,
        insurer_profiles=list_insurer_profiles(db),
    )
    _evaluate_slot_warnings(db, session_obj, ready_docs, comp)
    db.flush()

    open_warnings = db.scalars(select(NonMotorVerificationWarning).where(NonMotorVerificationWarning.session_id == session_obj.id, NonMotorVerificationWarning.status == "open")).all()
    counts = (comp.get("comparison_summary") or {}).get("issue_counts") or {}
    session_obj.critical_alert_count = max(sum(1 for w in open_warnings if w.severity == "critical"), int(counts.get("critical_alert_count") or 0))
    session_obj.mismatch_count = int(counts.get("material_diff_count") or 0)
    reconcile_workflow_stage(session_obj, slot_map, ready_docs)
