"""Persistence and 1-click conflict resolution for AI Verification Findings."""

from __future__ import annotations

import contextlib
from datetime import datetime, timezone
import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession
from sqlalchemy.orm.attributes import flag_modified

from app.core.errors import AppError
from app.extraction.candidate_finder import is_placeholder_customer_name
from app.models.tables import (
    AIVerificationFinding,
    CustomerAccount,
    InsuranceTenure,
    QuotationDraft,
    Session as QuotationSession,
    TrackedVehicle,
    UploadedFile,
    User,
    new_id,
)
from app.services.customer_account_service import (
    find_customer_by_government_ids,
    find_customers_by_match_key,
    merge_customer_accounts,
    resolve_or_create_customer,
)
from app.services.identity_normalization_service import (
    are_distinct_companies,
    extract_dual_government_ids,
    normalize_canonical_name,
    normalize_display_name,
)

ALLOWED_ACTIONS_BY_CONFLICT_TYPE: dict[str, tuple[str, ...]] = {
    "company_name_mismatch": ("link_same_company_proceed", "use_pdf_identity", "keep_existing_ledger", "keep_separate", "dismiss"),
    "brn_owner_collision": ("link_same_company_proceed", "use_pdf_identity", "keep_existing_ledger", "keep_separate", "dismiss"),
    "duplicate_company_candidate": ("merge_into_primary", "dismiss"),
    "old_to_new_brn_upgrade": ("apply_brn_split", "dismiss"),
}


def _looks_like_entity_name(raw: str) -> bool:
    cleaned = re.sub(r"\([^)]*\)", "", str(raw or "")).strip()
    return len(cleaned.split()) >= 2 and bool(re.search(r"[A-Za-z]{2,}", cleaned))


def allowed_resolution_actions(
    conflict_type: str,
    *,
    has_candidate: bool = False,
    evidence: dict[str, Any] | None = None,
) -> list[str]:
    """Return strictly permitted resolution actions for a verification finding conflict type."""
    base = list(ALLOWED_ACTIONS_BY_CONFLICT_TYPE.get(conflict_type, ("dismiss",)))
    if conflict_type == "duplicate_company_candidate" and not has_candidate:
        return ["dismiss"]
    if conflict_type == "company_name_mismatch" and isinstance(evidence, dict):
        p_raw = str(evidence.get("pdf_value") or evidence.get("extracted_value") or "").strip()
        d_raw = str(evidence.get("db_value") or "").strip()
        p_name = re.sub(r"\([^)]*\)", "", p_raw).strip()
        d_name = re.sub(r"\([^)]*\)", "", d_raw).strip()
        if _looks_like_entity_name(p_name) and _looks_like_entity_name(d_name) and are_distinct_companies(p_name, d_name):
            base = [a for a in base if a != "link_same_company_proceed"]
    return base


def _resolve_obsolete_duplicate_findings(
    db: DbSession,
    *,
    keeper: CustomerAccount,
    merged_ids: list[str],
    actor_id: str | None,
    now: datetime,
    action: str,
) -> None:
    """Auto-resolve open duplicate_company_candidate findings once the underlying accounts are merged."""
    peers = find_customers_by_match_key(db, keeper.canonical_name)
    if len(peers) > 1:
        return
    affected_ids = tuple(dict.fromkeys([keeper.id, *merged_ids]))
    stmt = select(AIVerificationFinding).where(
        AIVerificationFinding.status == "open",
        AIVerificationFinding.conflict_type == "duplicate_company_candidate",
        (
            AIVerificationFinding.customer_id.in_(affected_ids)
            | AIVerificationFinding.candidate_customer_id.in_(affected_ids)
        ),
    )
    for dup_finding in db.execute(stmt).scalars().all():
        dup_finding.status = "resolved"
        dup_finding.resolution_action = action
        dup_finding.resolution_note = "Auto-resolved after duplicate CustomerAccount merge."
        dup_finding.resolved_by_id = actor_id
        dup_finding.resolved_at = now
        db.flush()
        _clear_session_hold_if_clean(db, dup_finding.session_id)


def persist_verification_findings(
    db: DbSession,
    *,
    scope: str,
    findings: list[Any],
    session_id: str | None = None,
    tenure_id: str | None = None,
    customer_id: str | None = None,
    tracked_vehicle_id: str | None = None,
    audit_run_id: str | None = None,
    verified_snapshot: dict[str, Any] | None = None,
) -> list[AIVerificationFinding]:
    """Persist open or auto-applied AIVerificationFinding rows."""
    saved: list[AIVerificationFinding] = []
    now = datetime.now(timezone.utc)
    for item in findings:
        is_auto = item.conflict_type == "old_to_new_brn_upgrade" and item.severity == "info"
        row = AIVerificationFinding(
            id=new_id(),
            scope=scope,
            status="auto_applied" if is_auto else "open",
            severity=item.severity,
            conflict_type=item.conflict_type,
            session_id=session_id,
            tenure_id=tenure_id,
            customer_id=item.customer_id or customer_id,
            candidate_customer_id=item.candidate_customer_id,
            tracked_vehicle_id=tracked_vehicle_id,
            audit_run_id=audit_run_id,
            summary=item.summary,
            evidence_json={
                "field": item.field,
                "pdf_value": item.pdf_value,
                "extracted_value": item.extracted_value,
                "db_value": item.db_value,
                "verified_snapshot": verified_snapshot or {},
                **(item.evidence or {}),
            },
            resolution_action="auto_upgrade_brn" if is_auto else None,
            resolved_at=now if is_auto else None,
        )
        db.add(row)
        saved.append(row)
    db.flush()
    return saved


def _clear_session_hold_if_clean(db: DbSession, session_id: str | None) -> None:
    if not session_id:
        return
    sess = db.get(QuotationSession, session_id)
    if not sess or not sess.draft_id:
        return
    draft = db.get(QuotationDraft, sess.draft_id)
    if not draft:
        return
    open_blocking = db.scalars(
        select(AIVerificationFinding).where(
            AIVerificationFinding.session_id == session_id,
            AIVerificationFinding.status == "open",
            AIVerificationFinding.severity == "blocking",
        )
    ).all()
    opts = dict(draft.display_options or {})
    if open_blocking:
        opts["ai_verification_finding_ids"] = [f.id for f in open_blocking]
    else:
        opts["ai_verification_status"] = "verified"
        opts["ai_verified_at"] = datetime.now(timezone.utc).isoformat()
        opts.pop("ai_verification_finding_ids", None)
        opts.pop("ledger_plate_mismatch", None)
        if opts.get("unassigned_reason") == "ai_verification_hold":
            opts.pop("unassigned_reason", None)
    draft.display_options = opts
    flag_modified(draft, "display_options")


def resume_session_ledger_and_seal(
    db: DbSession,
    *,
    sess: QuotationSession | None,
    draft: QuotationDraft | None,
    cust: CustomerAccount | None,
    tenure_hint: InsuranceTenure | None = None,
    actor_id: str | None = None,
) -> InsuranceTenure | None:
    """Attach/create a ledger after a verification hold clears, clear quarantine flags, and seal Cover Notes."""
    if sess is None:
        return None
    if cust is not None:
        sess.customer_id = cust.id

    target_tenure = tenure_hint or (db.get(InsuranceTenure, sess.tenure_id) if sess.tenure_id else None)
    fields = dict(draft.fields or {}) if (draft is not None and isinstance(draft.fields, dict)) else {}

    def _fstr(key: str) -> str:
        node = fields.get(key)
        return str(node.get("value") or "").strip() if isinstance(node, dict) else str(node or "").strip()

    from app.domain.motor.quotation_validity import extract_issue_date_from_filename
    from app.services.insurance_tenure_service import resolve_or_create_tenure, seal_tenure_with_covernote
    from app.services.vehicle_tracking_service import parse_date_safe

    uploaded = db.get(UploadedFile, sess.uploaded_file_id) if sess.uploaded_file_id else None
    fn_date = extract_issue_date_from_filename(uploaded.original_filename if uploaded else None)
    raw_start = _fstr("cover_start_date") or (fn_date.isoformat() if fn_date else "") or _fstr("issue_date")
    raw_end = _fstr("cover_end_date")
    parsed_start = sess.coverage_start_date or (parse_date_safe(raw_start) if raw_start else None)
    parsed_end = sess.coverage_end_date or (parse_date_safe(raw_end) if raw_end else None)

    if target_tenure is None:
        plate_val = _fstr("vehicle_no") or "N/A"
        chassis_val = _fstr("chassis_no") or None
        engine_val = _fstr("engine_no") or None
        veh = db.get(TrackedVehicle, sess.tracked_vehicle_id) if sess.tracked_vehicle_id else None
        if veh is not None and veh.vehicle_no and plate_val == "N/A":
            plate_val = veh.vehicle_no
        cust_name = (
            (cust.canonical_name if cust else None)
            or _fstr("customer_name")
            or _fstr("insured_name")
            or "Valued Client"
        )
        target_tenure = resolve_or_create_tenure(
            db=db,
            vehicle_no=plate_val,
            customer_name=cust_name,
            start_date=parsed_start or raw_start or None,
            end_date=parsed_end or raw_end or None,
            tracked_vehicle_id=sess.tracked_vehicle_id,
            customer_id=cust.id if cust else sess.customer_id,
            chassis_no=chassis_val,
            engine_no=engine_val,
            created_by_id=actor_id or getattr(sess, "owner_id", None),
        )

    if target_tenure is None:
        return None

    sess.tenure_id = target_tenure.id
    sess.is_tenure_active = True
    if target_tenure.tracked_vehicle_id and not sess.tracked_vehicle_id:
        sess.tracked_vehicle_id = target_tenure.tracked_vehicle_id
    if cust is not None and not target_tenure.customer_id:
        target_tenure.customer_id = cust.id

    is_cn = (getattr(sess, "document_type", None) or "").lower() == "covernote"
    if draft is not None:
        opts = dict(draft.display_options or {})
        opts.pop("needs_ledger_assignment", None)
        opts.pop("unassigned_reason", None)
        opts.pop("ledger_plate_mismatch", None)
        draft.display_options = opts
        flag_modified(draft, "display_options")

    if is_cn:
        savepoint = db.begin_nested() if hasattr(db, "begin_nested") else contextlib.nullcontext()
        try:
            with savepoint:
                seal_tenure_with_covernote(
                    db=db,
                    tenure=target_tenure,
                    session=sess,
                    user_id=actor_id or getattr(sess, "owner_id", None),
                    parsed_start=parsed_start,
                    parsed_end=parsed_end,
                    policy_number=getattr(sess, "policy_number", None),
                )
        except Exception:
            pass
    else:
        if sess.coverage_start_date is None:
            sess.coverage_start_date = parsed_start or target_tenure.coverage_start_date
        if sess.coverage_end_date is None:
            sess.coverage_end_date = parsed_end or target_tenure.coverage_end_date

    try:
        from app.services.marketing_comparison.materialize import materialize_comparison_entries

        savepoint_mat = db.begin_nested() if hasattr(db, "begin_nested") else contextlib.nullcontext()
        with savepoint_mat:
            materialize_comparison_entries(db, str(target_tenure.id))
    except Exception:
        pass
    if not is_cn:
        try:
            from app.services.quote_task_service import mark_tenure_quote_task_uploaded

            savepoint_qt = db.begin_nested() if hasattr(db, "begin_nested") else contextlib.nullcontext()
            with savepoint_qt:
                mark_tenure_quote_task_uploaded(db, target_tenure, sess)
        except Exception:
            pass
    return target_tenure


def resolve_verification_finding(
    db: DbSession,
    *,
    finding: AIVerificationFinding,
    action: str,
    actor: User,
    target_customer_id: str | None = None,
    note: str | None = None,
) -> AIVerificationFinding:
    """Resolve an AI verification finding cleanly with strict action gating and audit trail."""
    permitted = allowed_resolution_actions(
        finding.conflict_type,
        has_candidate=bool(finding.candidate_customer_id),
    )
    if action not in permitted:
        raise AppError(
            f"Action '{action}' is not valid for '{finding.conflict_type}' findings (allowed: {', '.join(permitted)}).",
            422,
        )

    now = datetime.now(timezone.utc)
    sess = db.get(QuotationSession, finding.session_id) if finding.session_id else None
    draft = db.get(QuotationDraft, sess.draft_id) if (sess and sess.draft_id) else None
    ev = dict(finding.evidence_json or {})
    snap = ev.get("verified_snapshot") if isinstance(ev.get("verified_snapshot"), dict) else {}

    pdf_name = str(snap.get("verified_customer_name") or ev.get("pdf_value") or ev.get("pdf_customer_name") or "").strip()
    pdf_new_brn = str(snap.get("verified_new_brn") or ev.get("pdf_new_brn") or "").strip() or None
    pdf_old_brn = str(snap.get("verified_old_brn") or ev.get("pdf_old_brn") or "").strip() or None

    if action == "link_same_company_proceed":
        cust = db.get(
            CustomerAccount,
            target_customer_id or finding.customer_id or finding.candidate_customer_id or (sess.customer_id if sess else ""),
        )
        if cust is None and pdf_name:
            name_matches = find_customers_by_match_key(db, pdf_name)
            cust = name_matches[0] if name_matches else None
        if cust is None:
            cust, _ = resolve_or_create_customer(
                db,
                raw_name=pdf_name or None,
                raw_id=pdf_new_brn or pdf_old_brn,
                new_brn=pdf_new_brn,
                old_brn=pdf_old_brn,
            )
        if cust is None:
            raise AppError("Customer account could not be resolved for linking.", 422)

        cand_peer = (
            db.get(CustomerAccount, finding.candidate_customer_id)
            if (finding.candidate_customer_id and finding.candidate_customer_id != cust.id)
            else None
        )
        cand_same_company = bool(
            cand_peer is not None
            and not are_distinct_companies(cust.canonical_name, cand_peer.canonical_name)
        )

        draft_fields = dict(draft.fields or {}) if (draft is not None and isinstance(draft.fields, dict)) else {}
        def _df(k: str) -> str:
            node = draft_fields.get(k)
            return str(node.get("value") or "").strip() if isinstance(node, dict) else str(node or "").strip()

        raw_id_parts = [
            cust.id_number,
            _df("ic_or_brn"),
            ev.get("pdf_value"),
            ev.get("pdf_id_number"),
            ev.get("db_value"),
            ev.get("db_id_number"),
            cand_peer.id_number if cand_same_company and cand_peer is not None else None,
        ]
        parsed_all = extract_dual_government_ids(
            raw_id=";".join(str(x) for x in raw_id_parts if x),
            new_brn=pdf_new_brn or _df("new_brn") or cust.new_brn or (cand_peer.new_brn if cand_same_company and cand_peer is not None else None),
            old_brn=pdf_old_brn or _df("old_brn") or cust.old_brn or (cand_peer.old_brn if cand_same_company and cand_peer is not None else None),
            customer_name=pdf_name or cust.canonical_name,
        )
        final_new = parsed_all["new_brn"]
        final_old = parsed_all["old_brn"]

        merged_dup_ids: list[str] = []
        if cand_same_company and cand_peer is not None:
            merged_dup_ids.append(cand_peer.id)
            cust = merge_customer_accounts(db, keeper=cust, duplicate=cand_peer)
            db.flush()
        if final_new:
            owner_new = find_customer_by_government_ids(db, new_brn=final_new)
            if owner_new and owner_new.id != cust.id:
                if are_distinct_companies(cust.canonical_name, owner_new.canonical_name):
                    raise AppError(f"New BRN '{final_new}' already belongs to '{owner_new.canonical_name}'.", 409)
                merged_dup_ids.append(owner_new.id)
                cust = merge_customer_accounts(db, keeper=cust, duplicate=owner_new)
                db.flush()
        if final_old:
            owner_old = find_customer_by_government_ids(db, old_brn=final_old)
            if owner_old and owner_old.id != cust.id:
                if are_distinct_companies(cust.canonical_name, owner_old.canonical_name):
                    raise AppError(f"Old BRN '{final_old}' already belongs to '{owner_old.canonical_name}'.", 409)
                merged_dup_ids.append(owner_old.id)
                cust = merge_customer_accounts(db, keeper=cust, duplicate=owner_old)
                db.flush()

        if final_new:
            cust.new_brn = final_new
            cust.id_number = final_new
            cust.id_type = "brn_new"
            cust.entity_type = "corporate"
            cust.is_fleet = True
        elif parsed_all["primary_id"] and str(cust.id_number or "").upper().startswith(("PENDING-", "AUTO-", "TEMP-")):
            cust.id_number = parsed_all["primary_id"]
            if parsed_all["id_type"] != "unknown":
                cust.id_type = parsed_all["id_type"]
        if final_old:
            cust.old_brn = final_old
            if not cust.new_brn and str(cust.id_number or "").upper().startswith(("PENDING-", "AUTO-", "TEMP-")):
                cust.id_number = final_old
                cust.id_type = "brn_old"

        disp_pdf = normalize_display_name(pdf_name) if (pdf_name and not is_placeholder_customer_name(pdf_name)) else ""
        aliases = list(cust.name_aliases or [])
        if cust.canonical_name and cust.canonical_name not in aliases:
            aliases.append(cust.canonical_name)
        if pdf_name and pdf_name not in aliases:
            aliases.append(pdf_name)
        cust.name_aliases = aliases
        flag_modified(cust, "name_aliases")
        if disp_pdf and (("&" in disp_pdf and "&" not in (cust.canonical_name or "")) or len(disp_pdf) > len(normalize_display_name(cust.canonical_name))):
            cust.canonical_name = disp_pdf
        else:
            cust.canonical_name = normalize_display_name(cust.canonical_name) or cust.canonical_name

        if draft is not None and isinstance(draft.fields, dict):
            from app.services.tenure_identity_sync_service import apply_canonical_ledger_identity_to_fields

            draft.fields = apply_canonical_ledger_identity_to_fields(
                dict(draft.fields),
                tenure=db.get(InsuranceTenure, finding.tenure_id or (sess.tenure_id if sess else "")) if (finding.tenure_id or (sess and sess.tenure_id)) else None,
                tv=db.get(TrackedVehicle, sess.tracked_vehicle_id) if (sess and sess.tracked_vehicle_id) else None,
                cust=cust,
                sync_plate=False,
                overwrite_existing=True,
            )
            flag_modified(draft, "fields")

        finding.status = "resolved"
        finding.resolution_action = action
        finding.resolution_note = (note or "").strip() or None
        finding.resolved_by_id = getattr(actor, "id", None)
        finding.resolved_at = now
        db.flush()
        _resolve_obsolete_duplicate_findings(
            db,
            keeper=cust,
            merged_ids=merged_dup_ids,
            actor_id=getattr(actor, "id", None),
            now=now,
            action=action,
        )
        _clear_session_hold_if_clean(db, finding.session_id)
        tenure_hint = db.get(InsuranceTenure, finding.tenure_id or (sess.tenure_id if sess else "")) if (finding.tenure_id or (sess and sess.tenure_id)) else None
        resume_session_ledger_and_seal(
            db,
            sess=sess,
            draft=draft,
            cust=cust,
            tenure_hint=tenure_hint,
            actor_id=getattr(actor, "id", None),
        )
        db.flush()
        return finding

    if action == "keep_separate":
        if not pdf_name or is_placeholder_customer_name(pdf_name):
            draft_cust_node = (draft.fields or {}).get("customer_name") if (draft and isinstance(draft.fields, dict)) else None
            draft_cust_val = (
                str(draft_cust_node.get("value") or "").strip()
                if isinstance(draft_cust_node, dict)
                else str(draft_cust_node or "").strip()
            )
            if draft_cust_val and not is_placeholder_customer_name(draft_cust_val):
                pdf_name = draft_cust_val
            else:
                raise AppError("Cannot create a separate customer without a valid non-placeholder PDF customer name.", 422)
        new_cust, _ = resolve_or_create_customer(
            db,
            raw_name=pdf_name,
            raw_id=pdf_new_brn or pdf_old_brn,
            new_brn=pdf_new_brn,
            old_brn=pdf_old_brn,
        )
        if sess is not None:
            if new_cust is not None:
                sess.customer_id = new_cust.id
            if sess.tenure_id and finding.conflict_type == "company_name_mismatch":
                sess.tenure_id = None
        finding.status = "resolved"

    elif action == "apply_brn_split":
        cust = db.get(CustomerAccount, target_customer_id or finding.customer_id or (sess.customer_id if sess else ""))
        if cust is None:
            raise AppError("Customer account not found for BRN split.", 404)
        parsed = extract_dual_government_ids(
            cust.id_number,
            new_brn=pdf_new_brn or cust.new_brn,
            old_brn=pdf_old_brn or cust.old_brn,
            customer_name=cust.canonical_name,
        )
        split_new = parsed["new_brn"]
        split_old = parsed["old_brn"]
        if not split_new and not split_old:
            raise AppError("Could not extract valid New/Old SSM BRN numbers for this customer.", 422)
        if split_new:
            owner_new = find_customer_by_government_ids(db, new_brn=split_new)
            if owner_new and owner_new.id != cust.id:
                raise AppError(
                    f"New BRN '{split_new}' already belongs to '{owner_new.canonical_name}'.",
                    409,
                )
        if split_old:
            owner_old = find_customer_by_government_ids(db, old_brn=split_old)
            if owner_old and owner_old.id != cust.id:
                raise AppError(
                    f"Old BRN '{split_old}' already belongs to '{owner_old.canonical_name}'.",
                    409,
                )
        if split_new:
            cust.new_brn = split_new
            cust.id_number = split_new
            cust.id_type = "brn_new"
        if split_old:
            cust.old_brn = split_old
        finding.status = "resolved"

    elif action == "use_pdf_identity":
        cust = db.get(CustomerAccount, target_customer_id or finding.customer_id or (sess.customer_id if sess else ""))
        if cust is not None and pdf_name:
            disp_p = normalize_display_name(pdf_name) or normalize_canonical_name(pdf_name)
            if disp_p:
                aliases = list(cust.name_aliases or [])
                if cust.canonical_name not in aliases:
                    aliases.append(cust.canonical_name)
                if pdf_name not in aliases:
                    aliases.append(pdf_name)
                cust.name_aliases = aliases
                flag_modified(cust, "name_aliases")
                cust.canonical_name = disp_p
            if pdf_new_brn:
                owner = find_customer_by_government_ids(db, new_brn=pdf_new_brn)
                if not owner or owner.id == cust.id:
                    cust.new_brn = pdf_new_brn
                    cust.id_number = pdf_new_brn
                    cust.id_type = "brn_new"
            if pdf_old_brn:
                owner_old = find_customer_by_government_ids(db, old_brn=pdf_old_brn)
                if not owner_old or owner_old.id == cust.id:
                    cust.old_brn = pdf_old_brn
        tenure = db.get(InsuranceTenure, finding.tenure_id or (sess.tenure_id if sess else ""))
        if tenure is not None and pdf_name:
            tenure.customer_name = normalize_display_name(pdf_name) or normalize_canonical_name(pdf_name) or pdf_name
        finding.status = "resolved"
        finding.resolution_action = action
        finding.resolution_note = (note or "").strip() or None
        finding.resolved_by_id = getattr(actor, "id", None)
        finding.resolved_at = now
        db.flush()
        _resolve_obsolete_duplicate_findings(
            db,
            keeper=cust,
            merged_ids=merged_dup_ids,
            actor_id=getattr(actor, "id", None),
            now=now,
            action=action,
        )
        _clear_session_hold_if_clean(db, finding.session_id)
        resume_session_ledger_and_seal(
            db,
            sess=sess,
            draft=draft,
            cust=cust,
            tenure_hint=tenure,
            actor_id=getattr(actor, "id", None),
        )
        db.flush()
        return finding

    elif action == "keep_existing_ledger":
        cust = db.get(CustomerAccount, target_customer_id or finding.customer_id or (sess.customer_id if sess else ""))
        tenure = db.get(InsuranceTenure, finding.tenure_id or (sess.tenure_id if sess else ""))
        tv = db.get(TrackedVehicle, finding.tracked_vehicle_id or (sess.tracked_vehicle_id if sess else ""))
        if sess is not None:
            if cust is not None:
                sess.customer_id = cust.id
            if tenure is not None and not sess.tenure_id:
                sess.tenure_id = tenure.id
            if tv is not None and not sess.tracked_vehicle_id:
                sess.tracked_vehicle_id = tv.id
        if draft is not None and cust is not None and isinstance(draft.fields, dict):
            from app.services.tenure_identity_sync_service import apply_canonical_ledger_identity_to_fields

            draft.fields = apply_canonical_ledger_identity_to_fields(
                dict(draft.fields),
                tenure=tenure,
                tv=tv,
                cust=cust,
                sync_plate=False,
                overwrite_existing=True,
            )
            flag_modified(draft, "fields")
        finding.status = "resolved"
        finding.resolution_action = action
        finding.resolution_note = (note or "").strip() or None
        finding.resolved_by_id = getattr(actor, "id", None)
        finding.resolved_at = now
        db.flush()
        _resolve_obsolete_duplicate_findings(
            db,
            keeper=cust,
            merged_ids=merged_dup_ids,
            actor_id=getattr(actor, "id", None),
            now=now,
            action=action,
        )
        _clear_session_hold_if_clean(db, finding.session_id)
        resume_session_ledger_and_seal(
            db,
            sess=sess,
            draft=draft,
            cust=cust,
            tenure_hint=tenure,
            actor_id=getattr(actor, "id", None),
        )
        db.flush()
        return finding

    elif action == "merge_into_primary":
        keeper_id = target_customer_id or finding.customer_id
        other_id = finding.candidate_customer_id
        keeper = db.get(CustomerAccount, keeper_id) if keeper_id else None
        duplicate = db.get(CustomerAccount, other_id) if (other_id and other_id != keeper_id) else None
        merged_ids: list[str] = []
        if keeper and duplicate:
            merged_ids.append(duplicate.id)
            merge_customer_accounts(db, keeper=keeper, duplicate=duplicate)
            db.flush()
            if sess is not None:
                sess.customer_id = keeper.id
            _resolve_obsolete_duplicate_findings(
                db,
                keeper=keeper,
                merged_ids=merged_ids,
                actor_id=getattr(actor, "id", None),
                now=now,
                action=action,
            )
        finding.status = "resolved"

    elif action == "dismiss":
        finding.status = "dismissed"

    else:
        raise ValueError(f"Unsupported verification resolution action: {action}")

    finding.resolution_action = action
    finding.resolution_note = (note or "").strip() or None
    finding.resolved_by_id = getattr(actor, "id", None)
    finding.resolved_at = now
    db.flush()
    _clear_session_hold_if_clean(db, finding.session_id)
    db.flush()
    return finding
