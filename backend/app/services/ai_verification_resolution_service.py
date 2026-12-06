"""Persistence and 1-click conflict resolution for AI Verification Findings."""

from __future__ import annotations

from datetime import datetime, timezone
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
    User,
    new_id,
)
from app.services.customer_account_service import (
    find_customer_by_government_ids,
    merge_customer_accounts,
    resolve_or_create_customer,
)
from app.services.identity_normalization_service import (
    extract_dual_government_ids,
    normalize_canonical_name,
)

ALLOWED_ACTIONS_BY_CONFLICT_TYPE: dict[str, tuple[str, ...]] = {
    "company_name_mismatch": ("keep_separate", "use_pdf_identity", "keep_existing_ledger", "dismiss"),
    "brn_owner_collision": ("keep_separate", "use_pdf_identity", "keep_existing_ledger", "dismiss"),
    "duplicate_company_candidate": ("merge_into_primary", "dismiss"),
    "old_to_new_brn_upgrade": ("apply_brn_split", "dismiss"),
}


def allowed_resolution_actions(conflict_type: str, *, has_candidate: bool = False) -> list[str]:
    """Return strictly permitted resolution actions for a verification finding conflict type."""
    base = ALLOWED_ACTIONS_BY_CONFLICT_TYPE.get(conflict_type, ("dismiss",))
    if conflict_type == "duplicate_company_candidate" and not has_candidate:
        return ["dismiss"]
    return list(base)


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

    pdf_name = str(snap.get("verified_customer_name") or ev.get("pdf_value") or "").strip()
    pdf_new_brn = str(snap.get("verified_new_brn") or "").strip() or None
    pdf_old_brn = str(snap.get("verified_old_brn") or "").strip() or None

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
            norm_p = normalize_canonical_name(pdf_name)
            if norm_p:
                aliases = list(cust.name_aliases or [])
                if cust.canonical_name not in aliases:
                    aliases.append(cust.canonical_name)
                if pdf_name not in aliases:
                    aliases.append(pdf_name)
                cust.name_aliases = aliases
                flag_modified(cust, "name_aliases")
                cust.canonical_name = norm_p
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
            tenure.customer_name = normalize_canonical_name(pdf_name) or pdf_name
        if sess is not None:
            if cust is not None and not sess.customer_id:
                sess.customer_id = cust.id
            if tenure is not None and not sess.tenure_id:
                sess.tenure_id = tenure.id
        finding.status = "resolved"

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

    elif action == "merge_into_primary":
        keeper_id = target_customer_id or finding.customer_id
        other_id = finding.candidate_customer_id
        keeper = db.get(CustomerAccount, keeper_id) if keeper_id else None
        duplicate = db.get(CustomerAccount, other_id) if (other_id and other_id != keeper_id) else None
        if keeper and duplicate:
            merge_customer_accounts(db, keeper=keeper, duplicate=duplicate)
            if sess is not None:
                sess.customer_id = keeper.id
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
