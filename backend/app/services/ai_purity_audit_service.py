"""Stage 4: Read-Only Historical AI Purity Audit Service & Routine Scheduler.

Audits all existing CustomerAccount, InsuranceTenure, QuotationDraft/Session, and
TenureComparisonEntry records across the database without mutating business tables.
Findings are written exclusively to AIPurityAuditRun & AIVerificationFinding.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import logging
import threading
import time
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session as DbSession

from app.models.tables import (
    AIPurityAuditRun,
    CustomerAccount,
    InsuranceTenure,
    QuotationDraft,
    Session as QuotationSession,
    TenureComparisonEntry,
    TrackedVehicle,
    UploadedFile,
    new_id,
)
from app.services.ai_purity_audit_helpers import (
    build_audit_run_summary,
    dict_issues_to_payloads,
    is_suspicious_session,
    load_existing_open_keys,
    persist_deduped_payloads,
    scan_customer_accounts_readonly,
    session_field_val,
)
from app.services.ai_verification_gate_service import run_multimodal_pre_ledger_verification
from app.services.identity_normalization_service import extract_dual_government_ids
from app.services.pdf_content import load_pdf_bytes
from app.services.workspace_value_verifier import (
    verify_comparison_entry_values,
    verify_quotation_draft_values,
    verify_tenure_ledger_values,
)

logger = logging.getLogger(__name__)

_load_existing_open_keys = load_existing_open_keys
_persist_deduped_payloads = persist_deduped_payloads
_dict_issues_to_payloads = dict_issues_to_payloads
_scan_customer_accounts_readonly = scan_customer_accounts_readonly
_session_field_val = session_field_val
_is_suspicious_session = is_suspicious_session


def summarize_audit_run(db: DbSession, run: AIPurityAuditRun) -> dict[str, Any]:
    return build_audit_run_summary(db, run)


def run_deterministic_purity_audit(
    db: DbSession,
    *,
    triggered_by_id: str | None = None,
    run_id: str | None = None,
    mode: str = "deterministic_only",
) -> AIPurityAuditRun:
    """Scan all CustomerAccount, InsuranceTenure, Session/Draft & Comparison rows read-only."""
    now = datetime.now(timezone.utc)
    run = db.get(AIPurityAuditRun, run_id) if run_id else None
    if run is None:
        run = AIPurityAuditRun(
            id=new_id(),
            mode=mode,
            status="running",
            started_by_id=triggered_by_id,
            started_at=now,
        )
        db.add(run)
        db.flush()
    else:
        run.status = "running"
        run.started_at = run.started_at or now

    try:
        seen_keys = _load_existing_open_keys(db)
        customers = list(db.scalars(select(CustomerAccount)).all())
        tenures = list(db.scalars(select(InsuranceTenure).where(InsuranceTenure.deleted_at.is_(None))).all())
        sessions = list(
            db.scalars(
                select(QuotationSession).where(
                    QuotationSession.status == "active",
                    QuotationSession.is_test == False,  # noqa: E712
                )
            ).all()
        )
        comp_entries = list(
            db.scalars(
                select(TenureComparisonEntry).where(TenureComparisonEntry.is_hidden == False)  # noqa: E712
            ).all()
        )

        total = len(customers) + len(tenures) + len(sessions) + len(comp_entries)
        run.total_targets = total
        processed = 0
        clean = 0
        created_total = 0

        cust_clean, cust_created = _scan_customer_accounts_readonly(
            db, customers=customers, seen_keys=seen_keys, run_id=run.id
        )
        processed += len(customers)
        clean += cust_clean
        created_total += cust_created

        for tenure in tenures:
            res = verify_tenure_ledger_values(db, tenure=tenure, persist_findings=False, scope="historical_audit")
            payloads = _dict_issues_to_payloads(res, customer_id=tenure.customer_id)
            if payloads:
                created_total += _persist_deduped_payloads(
                    db,
                    seen_keys=seen_keys,
                    payloads=payloads,
                    tenure_id=tenure.id,
                    customer_id=tenure.customer_id,
                    tracked_vehicle_id=tenure.tracked_vehicle_id,
                    audit_run_id=run.id,
                )
            else:
                clean += 1
            processed += 1

        for sess in sessions:
            draft = db.get(QuotationDraft, sess.draft_id) if sess.draft_id else None
            if draft is not None:
                res = verify_quotation_draft_values(
                    db, draft=draft, session=sess, persist_findings=False, scope="historical_audit"
                )
                payloads = _dict_issues_to_payloads(res, customer_id=sess.customer_id)
                if payloads:
                    created_total += _persist_deduped_payloads(
                        db,
                        seen_keys=seen_keys,
                        payloads=payloads,
                        session_id=sess.id,
                        tenure_id=sess.tenure_id,
                        customer_id=sess.customer_id,
                        tracked_vehicle_id=sess.tracked_vehicle_id,
                        audit_run_id=run.id,
                    )
                else:
                    clean += 1
            else:
                clean += 1
            processed += 1

        for entry in comp_entries:
            tenure = db.get(InsuranceTenure, entry.tenure_id)
            if tenure is not None:
                res = verify_comparison_entry_values(
                    db, tenure=tenure, entry=entry, persist_findings=False, scope="historical_audit"
                )
                payloads = _dict_issues_to_payloads(
                    res, customer_id=tenure.customer_id, extra_evidence={"entry_id": entry.id}
                )
                if payloads:
                    created_total += _persist_deduped_payloads(
                        db,
                        seen_keys=seen_keys,
                        payloads=payloads,
                        session_id=entry.session_id,
                        tenure_id=tenure.id,
                        customer_id=tenure.customer_id,
                        tracked_vehicle_id=tenure.tracked_vehicle_id,
                        audit_run_id=run.id,
                    )
                else:
                    clean += 1
            else:
                clean += 1
            processed += 1

        run.processed_count = processed
        run.verified_clean_count = clean
        run.findings_count = created_total
        run.status = "completed"
        run.finished_at = datetime.now(timezone.utc)
        db.commit()
        return run
    except Exception as exc:
        run.status = "failed"
        run.last_error = str(exc)[:500]
        run.finished_at = datetime.now(timezone.utc)
        db.commit()
        raise


def run_multimodal_purity_audit_batch(
    db: DbSession,
    *,
    run_id: str,
    settings: Any,
    max_sessions: int = 25,
    pace_seconds: float = 1.5,
    only_suspicious: bool = True,
) -> AIPurityAuditRun:
    """Resumable paced multimodal Gemini Vision audit over active sessions (zero business writes)."""
    run = db.get(AIPurityAuditRun, run_id)
    if run is None:
        raise ValueError(f"Audit run {run_id} not found")

    run.status = "running"
    run.started_at = run.started_at or datetime.now(timezone.utc)
    db.commit()

    try:
        seen_keys = _load_existing_open_keys(db)
        all_sessions = list(
            db.scalars(
                select(QuotationSession)
                .where(QuotationSession.status == "active", QuotationSession.is_test == False)  # noqa: E712
                .order_by(QuotationSession.created_at.asc(), QuotationSession.id.asc())
            ).all()
        )
        if run.cursor_session_id:
            ids = [s.id for s in all_sessions]
            if run.cursor_session_id in ids:
                all_sessions = all_sessions[ids.index(run.cursor_session_id) + 1 :]

        targets: list[tuple[QuotationSession, QuotationDraft]] = []
        for s in all_sessions:
            d = db.get(QuotationDraft, s.draft_id) if s.draft_id else None
            if not d:
                continue
            if only_suspicious and not _is_suspicious_session(db, s, d):
                continue
            targets.append((s, d))
            if len(targets) >= max_sessions:
                break

        run.total_targets = max(int(run.total_targets or 0), int(run.processed_count or 0) + len(targets))
        db.commit()

        for idx, (sess, draft) in enumerate(targets, start=1):
            db.refresh(run)
            if run.status == "cancelled":
                run.finished_at = datetime.now(timezone.utc)
                db.commit()
                return run

            uploaded = db.get(UploadedFile, sess.uploaded_file_id) if sess.uploaded_file_id else None
            if not uploaded or uploaded.deleted_at is not None:
                run.error_count = int(run.error_count or 0) + 1
                run.processed_count = int(run.processed_count or 0) + 1
                run.cursor_session_id = sess.id
                continue

            try:
                pdf_bytes = load_pdf_bytes(uploaded, settings)
                fields = dict(draft.fields or {})
                extracted_payload = {
                    "customer_name": _session_field_val(fields, "customer_name", "insured_name"),
                    "ic_or_brn": _session_field_val(fields, "ic_or_brn"),
                    "new_brn": _session_field_val(fields, "new_brn"),
                    "old_brn": _session_field_val(fields, "old_brn"),
                    "nric_or_passport": _session_field_val(fields, "nric_or_passport"),
                    "vehicle_no": _session_field_val(fields, "vehicle_no"),
                    "chassis_no": _session_field_val(fields, "chassis_no"),
                    "insurance_company": sess.detected_company or _session_field_val(fields, "insurance_company"),
                    "coverage_amount": _session_field_val(fields, "coverage_amount"),
                    "basic_premium": _session_field_val(fields, "basic_premium"),
                    "ncd_percent": _session_field_val(fields, "ncd_percent"),
                    "gross_premium": _session_field_val(fields, "gross_premium"),
                    "motor_premium": _session_field_val(fields, "premium", "motor_premium", "premium_due"),
                    "roadtax": _session_field_val(fields, "roadtax"),
                    "service_fee": _session_field_val(fields, "service_fee"),
                    "total_amount": _session_field_val(fields, "total_amount"),
                }
                parsed = extract_dual_government_ids(
                    extracted_payload["ic_or_brn"],
                    new_brn=extracted_payload["new_brn"] or None,
                    old_brn=extracted_payload["old_brn"] or None,
                    nric_or_passport=extracted_payload["nric_or_passport"] or None,
                    customer_name=extracted_payload["customer_name"] or None,
                )
                cands: list[CustomerAccount] = []
                seen_cid: set[str] = set()
                if sess.customer_id:
                    lc = db.get(CustomerAccount, sess.customer_id)
                    if lc:
                        cands.append(lc)
                        seen_cid.add(lc.id)
                toks = [t.upper() for t in (parsed["new_brn"], parsed["old_brn"], parsed["primary_id"]) if t]
                if toks:
                    for row in db.scalars(
                        select(CustomerAccount).where(
                            or_(
                                func.upper(CustomerAccount.id_number).in_(toks),
                                func.upper(CustomerAccount.new_brn).in_(toks),
                                func.upper(CustomerAccount.old_brn).in_(toks),
                            )
                        )
                    ).all():
                        if row.id not in seen_cid:
                            cands.append(row)
                            seen_cid.add(row.id)

                veh = db.get(TrackedVehicle, sess.tracked_vehicle_id) if sess.tracked_vehicle_id else None
                tenure = db.get(InsuranceTenure, sess.tenure_id) if sess.tenure_id else None
                ten_cust = db.get(CustomerAccount, tenure.customer_id) if (tenure and tenure.customer_id) else None

                gate_res = run_multimodal_pre_ledger_verification(
                    pdf_bytes=pdf_bytes,
                    source_filename=uploaded.original_filename or "quotation.pdf",
                    extracted=extracted_payload,
                    candidate_customers=cands,
                    matched_vehicle=veh,
                    target_tenure=tenure,
                    target_tenure_customer=ten_cust,
                    allow_live_ai=True,
                )
                if gate_res.findings:
                    added = _persist_deduped_payloads(
                        db,
                        seen_keys=seen_keys,
                        payloads=gate_res.findings,
                        session_id=sess.id,
                        tenure_id=sess.tenure_id,
                        customer_id=sess.customer_id,
                        tracked_vehicle_id=sess.tracked_vehicle_id,
                        audit_run_id=run.id,
                        verified_snapshot=gate_res.verified_snapshot,
                    )
                    run.findings_count = int(run.findings_count or 0) + added
                else:
                    run.verified_clean_count = int(run.verified_clean_count or 0) + 1
            except Exception as exc:
                logger.warning("Purity audit session %s failed: %s", sess.id, exc)
                run.error_count = int(run.error_count or 0) + 1
                run.last_error = str(exc)[:400]

            run.processed_count = int(run.processed_count or 0) + 1
            run.cursor_session_id = sess.id
            if idx % 5 == 0:
                db.commit()
            if pace_seconds > 0 and idx < len(targets):
                time.sleep(pace_seconds)

        run.status = "completed"
        run.finished_at = datetime.now(timezone.utc)
        db.commit()
        return run
    except Exception as exc:
        run.status = "failed"
        run.last_error = str(exc)[:500]
        run.finished_at = datetime.now(timezone.utc)
        db.commit()
        raise


def start_purity_audit_background(
    run_id: str,
    *,
    mode: str,
    max_sessions: int = 25,
    pace_seconds: float = 1.5,
) -> None:
    """Launch background daemon thread for paced multimodal historical audit."""
    from app.core.config import get_settings
    from app.db.session import SessionLocal

    only_susp = mode != "multimodal_full"

    def _runner() -> None:
        settings = get_settings()
        with SessionLocal() as db:
            run_multimodal_purity_audit_batch(
                db,
                run_id=run_id,
                settings=settings,
                max_sessions=max_sessions,
                pace_seconds=pace_seconds,
                only_suspicious=only_susp,
            )

    threading.Thread(target=_runner, name=f"purity-audit-{run_id[:8]}", daemon=True).start()


def mark_stale_audit_runs_interrupted(
    db: DbSession,
    *,
    max_age_minutes: int | None = None,
) -> int:
    """Close orphaned queued/running purity audit runs left by a server restart or crash."""
    now = datetime.now(timezone.utc)
    stmt = select(AIPurityAuditRun).where(AIPurityAuditRun.status.in_(["queued", "running"]))
    if max_age_minutes is not None:
        cutoff = now - timedelta(minutes=max_age_minutes)
        stmt = stmt.where(
            or_(
                AIPurityAuditRun.started_at.is_(None),
                AIPurityAuditRun.started_at <= cutoff,
            )
        )
    rows = list(db.scalars(stmt).all())
    for row in rows:
        row.status = "interrupted"
        row.finished_at = now
        if not row.last_error:
            row.last_error = "Interrupted by server restart or timeout."
    if rows:
        db.flush()
    return len(rows)


def maybe_run_routine_purity_audit(db: DbSession) -> AIPurityAuditRun | None:
    """Run zero-cost deterministic purity audit if none completed in the last 20 hours."""
    cutoff = datetime.now(timezone.utc) - timedelta(hours=20)
    recent = db.scalar(
        select(AIPurityAuditRun)
        .where(
            AIPurityAuditRun.status == "completed",
            AIPurityAuditRun.finished_at >= cutoff,
        )
        .order_by(AIPurityAuditRun.finished_at.desc())
        .limit(1)
    )
    if recent is not None:
        return None
    return run_deterministic_purity_audit(db, mode="routine_deterministic")
