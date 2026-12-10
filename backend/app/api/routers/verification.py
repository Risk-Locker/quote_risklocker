"""AI Verification Findings & Pre-Ledger Gate API Router."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from fastapi import APIRouter, Body, Depends, Query, Request
from pydantic import BaseModel
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.api.deps import AuthContext, current_auth, ensure_trusted_origin, require_motor_portal_user, settings_dep
from app.auth.rbac import can_view_owner_record, require_role
from app.core.config import Settings
from app.core.errors import AppError
from app.db.session import get_db
from app.models.enums import Role
from app.models.tables import (
    AIVerificationFinding,
    CustomerAccount,
    InsuranceTenure,
    QuotationDraft,
    Session as QuotationSession,
    TrackedVehicle,
    UploadedFile,
)
from app.services.ai_verification_gate_service import (
    persist_verification_findings,
    resolve_verification_finding,
    run_multimodal_pre_ledger_verification,
)
from app.services.ai_verification_resolution_service import (
    allowed_resolution_actions,
    resume_session_ledger_and_seal,
)
from app.services.customer_account_service import find_customers_by_match_key
from app.services.identity_normalization_service import (
    extract_dual_government_ids,
    normalize_canonical_name,
)
from app.services.pdf_content import load_pdf_bytes

router = APIRouter(prefix="/verification", tags=["verification"], dependencies=[Depends(require_motor_portal_user)])


class ResolveFindingRequest(BaseModel):
    action: Literal[
        "link_same_company_proceed",
        "keep_separate",
        "use_pdf_identity",
        "keep_existing_ledger",
        "merge_into_primary",
        "apply_brn_split",
        "dismiss",
    ]
    target_customer_id: str | None = None
    note: str | None = None


def _serialize_finding(row: AIVerificationFinding) -> dict[str, Any]:
    return {
        "id": row.id,
        "scope": row.scope,
        "status": row.status,
        "severity": row.severity,
        "conflict_type": row.conflict_type,
        "allowed_actions": allowed_resolution_actions(
            row.conflict_type,
            has_candidate=bool(row.candidate_customer_id),
            evidence=row.evidence_json if isinstance(row.evidence_json, dict) else None,
        ),
        "session_id": row.session_id,
        "tenure_id": row.tenure_id,
        "customer_id": row.customer_id,
        "candidate_customer_id": row.candidate_customer_id,
        "tracked_vehicle_id": row.tracked_vehicle_id,
        "audit_run_id": row.audit_run_id,
        "summary": row.summary,
        "evidence": row.evidence_json or {},
        "resolution_action": row.resolution_action,
        "resolution_note": row.resolution_note,
        "resolved_by_id": row.resolved_by_id,
        "resolved_at": row.resolved_at.isoformat() if row.resolved_at else None,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


@router.get("/findings")
def list_verification_findings(
    status: str | None = Query(default="open"),
    scope: str | None = Query(default=None),
    severity: str | None = Query(default=None),
    session_id: str | None = Query(default=None),
    tenure_id: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    auth: AuthContext = Depends(current_auth),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Read-only listing of AI verification findings and conflict counts."""
    is_privileged = (auth.user.role or "").lower() in {
        Role.DEV.value,
        Role.ADMIN.value,
        Role.DEV.value,
    }

    owner_filter = None
    if not is_privileged:
        allowed_session_ids = [
            s.id
            for s in db.scalars(select(QuotationSession)).all()
            if can_view_owner_record(db, auth.user, s.owner_id)
        ]
        if allowed_session_ids:
            owner_filter = or_(
                AIVerificationFinding.session_id.is_(None),
                AIVerificationFinding.session_id.in_(allowed_session_ids),
            )
        else:
            owner_filter = AIVerificationFinding.session_id.is_(None)

    stmt = select(AIVerificationFinding)
    if owner_filter is not None:
        stmt = stmt.where(owner_filter)
    if status and status != "all":
        stmt = stmt.where(AIVerificationFinding.status == status)
    if scope:
        stmt = stmt.where(AIVerificationFinding.scope == scope)
    if severity:
        stmt = stmt.where(AIVerificationFinding.severity == severity)
    if session_id:
        stmt = stmt.where(AIVerificationFinding.session_id == session_id)
    if tenure_id:
        stmt = stmt.where(AIVerificationFinding.tenure_id == tenure_id)

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = list(
        db.scalars(
            stmt.order_by(AIVerificationFinding.created_at.desc()).offset(offset).limit(limit)
        ).all()
    )

    blocking_stmt = select(func.count()).where(
        AIVerificationFinding.status == "open",
        AIVerificationFinding.severity == "blocking",
    )
    warning_stmt = select(func.count()).where(
        AIVerificationFinding.status == "open",
        AIVerificationFinding.severity == "warning",
    )
    if owner_filter is not None:
        blocking_stmt = blocking_stmt.where(owner_filter)
        warning_stmt = warning_stmt.where(owner_filter)

    open_blocking_count = db.scalar(blocking_stmt) or 0
    open_warning_count = db.scalar(warning_stmt) or 0

    return {
        "items": [_serialize_finding(r) for r in rows],
        "total": int(total),
        "open_blocking_count": int(open_blocking_count),
        "open_warning_count": int(open_warning_count),
    }


@router.post("/findings/{finding_id}/resolve")
def resolve_finding_endpoint(
    finding_id: str,
    request: Request,
    payload: ResolveFindingRequest = Body(...),
    auth: AuthContext = Depends(current_auth),
    settings: Settings = Depends(settings_dep),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Resolve an open AI verification conflict and clear session hold if resolved."""
    ensure_trusted_origin(request, settings)
    require_role(auth.user, Role.DEV, Role.ADMIN, Role.STAFF)

    finding = db.get(AIVerificationFinding, finding_id)
    if not finding:
        raise AppError("Verification finding not found.", 404)
    if finding.session_id:
        sess = db.get(QuotationSession, finding.session_id)
        if sess and not can_view_owner_record(db, auth.user, sess.owner_id):
            raise AppError("Not authorized to resolve this finding.", 403)

    updated = resolve_verification_finding(
        db,
        finding=finding,
        action=payload.action,
        actor=auth.user,
        target_customer_id=payload.target_customer_id,
        note=payload.note,
    )
    db.commit()
    return {"resolved": True, "finding": _serialize_finding(updated)}


@router.post("/sessions/{session_id}/verify")
def verify_session_against_pdf_endpoint(
    session_id: str,
    request: Request,
    auth: AuthContext = Depends(current_auth),
    settings: Settings = Depends(settings_dep),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Run fresh Multimodal AI verification for a session against its source PDF and live DB."""
    ensure_trusted_origin(request, settings)
    require_role(auth.user, Role.DEV, Role.ADMIN, Role.STAFF)

    sess = db.get(QuotationSession, session_id)
    if not sess or not can_view_owner_record(db, auth.user, sess.owner_id):
        raise AppError("Session not found.", 404)
    draft = db.get(QuotationDraft, sess.draft_id) if sess.draft_id else None
    uploaded = db.get(UploadedFile, sess.uploaded_file_id) if sess.uploaded_file_id else None
    if not draft or not uploaded or uploaded.deleted_at is not None:
        raise AppError("Session draft or uploaded PDF not found.", 404)

    pdf_bytes = load_pdf_bytes(uploaded, settings)
    fields = dict(draft.fields or {})

    def _fv(key: str) -> str:
        node = fields.get(key)
        if isinstance(node, dict):
            return str(node.get("value") or "").strip()
        return str(node or "").strip()

    extracted_payload = {
        "customer_name": _fv("customer_name") or _fv("insured_name"),
        "ic_or_brn": _fv("ic_or_brn"),
        "new_brn": _fv("new_brn"),
        "old_brn": _fv("old_brn"),
        "nric_or_passport": _fv("nric_or_passport"),
        "vehicle_no": _fv("vehicle_no"),
        "chassis_no": _fv("chassis_no"),
        "insurance_company": sess.detected_company or _fv("insurance_company"),
        "coverage_amount": _fv("coverage_amount"),
        "basic_premium": _fv("basic_premium"),
        "ncd_percent": _fv("ncd_percent"),
        "gross_premium": _fv("gross_premium"),
        "total_amount": _fv("total_amount"),
    }

    parsed_ids = extract_dual_government_ids(
        extracted_payload["ic_or_brn"],
        new_brn=extracted_payload["new_brn"] or None,
        old_brn=extracted_payload["old_brn"] or None,
        nric_or_passport=extracted_payload["nric_or_passport"] or None,
        customer_name=extracted_payload["customer_name"] or None,
    )
    cand_customers: list[CustomerAccount] = []
    seen_cids: set[str] = set()
    linked_cust = db.get(CustomerAccount, sess.customer_id) if sess.customer_id else None
    if linked_cust is not None:
        cand_customers.append(linked_cust)
        seen_cids.add(linked_cust.id)
    id_toks = [t.upper() for t in (parsed_ids["new_brn"], parsed_ids["primary_id"], parsed_ids["old_brn"]) if t]
    if id_toks:
        for row in db.scalars(
            select(CustomerAccount).where(
                or_(
                    func.upper(CustomerAccount.id_number).in_(id_toks),
                    func.upper(CustomerAccount.new_brn).in_(id_toks),
                    func.upper(CustomerAccount.old_brn).in_(id_toks),
                )
            )
        ).all():
            if row.id not in seen_cids:
                cand_customers.append(row)
                seen_cids.add(row.id)
    if extracted_payload["customer_name"]:
        for row in find_customers_by_match_key(db, extracted_payload["customer_name"]):
            if row.id not in seen_cids:
                cand_customers.append(row)
                seen_cids.add(row.id)

    veh = db.get(TrackedVehicle, sess.tracked_vehicle_id) if sess.tracked_vehicle_id else None
    tenure = db.get(InsuranceTenure, sess.tenure_id) if sess.tenure_id else None
    tenure_cust = db.get(CustomerAccount, tenure.customer_id) if (tenure and tenure.customer_id) else linked_cust

    gate_res = run_multimodal_pre_ledger_verification(
        pdf_bytes=pdf_bytes,
        source_filename=uploaded.original_filename or "quotation.pdf",
        extracted=extracted_payload,
        candidate_customers=cand_customers,
        matched_vehicle=veh,
        target_tenure=tenure,
        target_tenure_customer=tenure_cust,
        allow_live_ai=True,
    )

    now = datetime.now(timezone.utc)
    prior_open = db.scalars(
        select(AIVerificationFinding).where(
            AIVerificationFinding.session_id == sess.id,
            AIVerificationFinding.scope == "upload_gate",
            AIVerificationFinding.status == "open",
        )
    ).all()
    for prior in prior_open:
        prior.status = "resolved"
        prior.resolution_action = "superseded_by_reverify"
        prior.resolved_by_id = auth.user.id
        prior.resolved_at = now

    saved_findings = persist_verification_findings(
        db,
        scope="upload_gate",
        findings=gate_res.findings,
        session_id=sess.id,
        tenure_id=tenure.id if tenure else None,
        customer_id=sess.customer_id,
        tracked_vehicle_id=veh.id if veh else None,
        verified_snapshot=gate_res.verified_snapshot,
    )

    opts = dict(draft.display_options or {})
    if gate_res.verdict == "HOLD_CONFLICT":
        opts["ai_verification_status"] = "hold"
        opts["ai_verification_summary"] = gate_res.reasoning[:300]
        opts["ai_verification_finding_ids"] = [f.id for f in saved_findings if f.status == "open"]
    else:
        opts["ai_verification_status"] = "verified"
        opts["ai_verified_at"] = now.isoformat()
        opts["ai_verification_summary"] = gate_res.reasoning[:300]
        opts.pop("ai_verification_finding_ids", None)
        if opts.get("unassigned_reason") == "ai_verification_hold":
            opts.pop("unassigned_reason", None)
        if sess.tenure_id is None and opts.get("needs_ledger_assignment"):
            target_cust = linked_cust or (cand_customers[0] if cand_customers else None)
            draft.display_options = opts
            flag_modified(draft, "display_options")
            resume_session_ledger_and_seal(
                db,
                sess=sess,
                draft=draft,
                cust=target_cust,
                tenure_hint=tenure,
                actor_id=auth.user.id,
            )
            opts = dict(draft.display_options or {})
    draft.display_options = opts
    flag_modified(draft, "display_options")
    db.commit()

    return {
        "verdict": gate_res.verdict,
        "ai_ran": gate_res.ai_ran,
        "reasoning": gate_res.reasoning,
        "findings": [_serialize_finding(f) for f in saved_findings],
    }


@router.post("/tenures/{tenure_id}/verify")
def verify_tenure_cross_workspace_endpoint(
    tenure_id: str,
    request: Request,
    auth: AuthContext = Depends(current_auth),
    settings: Settings = Depends(settings_dep),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Run unified cross-workspace value & parity verification across Ledger, Comparison, and Quotation Drafts."""
    ensure_trusted_origin(request, settings)
    require_role(auth.user, Role.DEV, Role.ADMIN, Role.STAFF)

    from app.models.tables import TenureComparisonEntry
    from app.services.workspace_value_verifier import (
        verify_comparison_entry_values,
        verify_quotation_draft_values,
        verify_tenure_ledger_values,
    )

    tenure = db.get(InsuranceTenure, tenure_id)
    if not tenure or tenure.deleted_at is not None:
        raise AppError("Tenure not found.", 404)

    ledger_res = verify_tenure_ledger_values(db, tenure=tenure)
    comp_results: list[dict[str, Any]] = []
    for entry in db.scalars(
        select(TenureComparisonEntry).where(
            TenureComparisonEntry.tenure_id == tenure_id,
            TenureComparisonEntry.is_hidden == False,  # noqa: E712
        )
    ).all():
        comp_results.append(
            {
                "entry_id": entry.id,
                "company_name": entry.company_name,
                **verify_comparison_entry_values(db, tenure=tenure, entry=entry),
            }
        )

    draft_results: list[dict[str, Any]] = []
    for sess in db.scalars(
        select(QuotationSession).where(
            QuotationSession.tenure_id == tenure_id,
            QuotationSession.status == "active",
        )
    ).all():
        draft = db.get(QuotationDraft, sess.draft_id) if sess.draft_id else None
        if draft is not None:
            draft_results.append(
                {
                    "session_id": sess.id,
                    "draft_id": draft.id,
                    **verify_quotation_draft_values(db, draft=draft, session=sess),
                }
            )

    db.commit()
    open_rows = list(
        db.scalars(
            select(AIVerificationFinding)
            .where(
                AIVerificationFinding.tenure_id == tenure_id,
                AIVerificationFinding.status == "open",
            )
            .order_by(AIVerificationFinding.created_at.desc())
        ).all()
    )
    blocking_count = sum(1 for r in open_rows if r.severity == "blocking")
    warning_count = sum(1 for r in open_rows if r.severity == "warning")
    overall = "hold" if blocking_count > 0 else ("warning" if warning_count > 0 else "clean")
    return {
        "status": overall,
        "open_blocking_count": blocking_count,
        "open_warning_count": warning_count,
        "ledger": ledger_res,
        "comparison": comp_results,
        "drafts": draft_results,
        "findings": [_serialize_finding(r) for r in open_rows],
    }
