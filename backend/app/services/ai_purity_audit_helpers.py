"""Helper primitives for Stage 4 Read-Only Historical Purity Audits."""

from __future__ import annotations

from collections import Counter
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession

from app.extraction.candidate_finder import is_placeholder_customer_name
from app.models.tables import (
    AIPurityAuditRun,
    AIVerificationFinding,
    CustomerAccount,
    InsuranceTenure,
    QuotationDraft,
    Session as QuotationSession,
)
from app.services.ai_verification_gate_service import VerificationFindingPayload
from app.services.ai_verification_resolution_service import persist_verification_findings
from app.services.identity_normalization_service import (
    _INSURER_OWN_BRNS,
    _PLACEHOLDER_IDS,
    are_distinct_companies,
    extract_dual_government_ids,
    normalize_canonical_name,
    normalize_match_key,
)


def finding_dedup_key(
    *,
    conflict_type: str,
    session_id: str | None = None,
    tenure_id: str | None = None,
    customer_id: str | None = None,
    candidate_customer_id: str | None = None,
    field_name: str = "",
    summary: str = "",
) -> tuple[str, str, str, str, str, str]:
    return (
        conflict_type or "",
        session_id or "",
        tenure_id or "",
        customer_id or "",
        candidate_customer_id or "",
        field_name or summary[:80],
    )


def load_existing_open_keys(db: DbSession) -> set[tuple[str, str, str, str, str, str]]:
    rows = db.scalars(
        select(AIVerificationFinding).where(AIVerificationFinding.status == "open")
    ).all()
    keys: set[tuple[str, str, str, str, str, str]] = set()
    for row in rows:
        ev = row.evidence_json if isinstance(row.evidence_json, dict) else {}
        keys.add(
            finding_dedup_key(
                conflict_type=row.conflict_type,
                session_id=row.session_id,
                tenure_id=row.tenure_id,
                customer_id=row.customer_id,
                candidate_customer_id=row.candidate_customer_id,
                field_name=str(ev.get("field") or ""),
                summary=row.summary or "",
            )
        )
    return keys


def build_audit_run_summary(db: DbSession, run: AIPurityAuditRun) -> dict[str, Any]:
    rows = db.scalars(
        select(AIVerificationFinding).where(AIVerificationFinding.audit_run_id == run.id)
    ).all()
    by_type = dict(Counter(r.conflict_type for r in rows))
    by_severity = dict(Counter(r.severity for r in rows))
    return {
        "id": run.id,
        "mode": run.mode,
        "status": run.status,
        "total_targets": int(run.total_targets or 0),
        "processed_count": int(run.processed_count or 0),
        "verified_clean_count": int(run.verified_clean_count or 0),
        "findings_count": int(run.findings_count or 0),
        "error_count": int(run.error_count or 0),
        "cursor_session_id": run.cursor_session_id,
        "last_error": run.last_error,
        "started_by_id": run.started_by_id,
        "started_at": run.started_at.isoformat() if run.started_at else None,
        "finished_at": run.finished_at.isoformat() if run.finished_at else None,
        "created_at": run.created_at.isoformat() if run.created_at else None,
        "by_conflict_type": by_type,
        "by_severity": by_severity,
    }


def persist_deduped_payloads(
    db: DbSession,
    *,
    seen_keys: set[tuple[str, str, str, str, str, str]],
    payloads: list[VerificationFindingPayload],
    session_id: str | None = None,
    tenure_id: str | None = None,
    customer_id: str | None = None,
    tracked_vehicle_id: str | None = None,
    audit_run_id: str | None = None,
    verified_snapshot: dict[str, Any] | None = None,
) -> int:
    fresh: list[VerificationFindingPayload] = []
    for p in payloads:
        # Read-only historical audit never auto-mutates BRNs; surface as warning for staff review
        item = p
        if p.conflict_type == "old_to_new_brn_upgrade" and p.severity == "info":
            item = VerificationFindingPayload(
                conflict_type="old_to_new_brn_upgrade",
                severity="warning",
                summary=p.summary,
                field=p.field,
                pdf_value=p.pdf_value,
                extracted_value=p.extracted_value,
                db_value=p.db_value,
                customer_id=p.customer_id,
                candidate_customer_id=p.candidate_customer_id,
                evidence=p.evidence,
            )
        k = finding_dedup_key(
            conflict_type=item.conflict_type,
            session_id=session_id,
            tenure_id=tenure_id,
            customer_id=item.customer_id or customer_id,
            candidate_customer_id=item.candidate_customer_id,
            field_name=item.field,
            summary=item.summary,
        )
        if k in seen_keys:
            continue
        seen_keys.add(k)
        fresh.append(item)

    if not fresh:
        return 0
    persist_verification_findings(
        db,
        scope="historical_audit",
        findings=fresh,
        session_id=session_id,
        tenure_id=tenure_id,
        customer_id=customer_id,
        tracked_vehicle_id=tracked_vehicle_id,
        audit_run_id=audit_run_id,
        verified_snapshot=verified_snapshot,
    )
    return len(fresh)


def dict_issues_to_payloads(
    res: dict[str, Any],
    *,
    customer_id: str | None = None,
    extra_evidence: dict[str, Any] | None = None,
) -> list[VerificationFindingPayload]:
    return [
        VerificationFindingPayload(
            conflict_type=str(iss.get("conflict_type") or "pdf_value_mismatch"),
            severity=str(iss.get("severity") or "warning"),
            summary=str(iss.get("summary") or "Verification issue"),
            field=str(iss.get("field") or ""),
            pdf_value=str(iss.get("pdf_value") or ""),
            extracted_value=str(iss.get("extracted_value") or ""),
            db_value=str(iss.get("db_value") or ""),
            customer_id=customer_id,
            evidence=extra_evidence or {},
        )
        for iss in (res.get("issues") or [])
    ]


def scan_customer_accounts_readonly(
    db: DbSession,
    *,
    customers: list[CustomerAccount],
    seen_keys: set[tuple[str, str, str, str, str, str]],
    run_id: str,
) -> tuple[int, int]:
    """Read-only scan across CustomerAccount rows for BRN pollution, misclassification & duplicates."""
    findings_created = 0
    clean = 0
    by_name: dict[str, list[CustomerAccount]] = {}
    by_id_tok: dict[str, list[CustomerAccount]] = {}

    for cust in customers:
        flagged = False
        raw_id = str(cust.id_number or "").strip()
        raw_alnum = "".join(ch for ch in raw_id.upper() if ch.isalnum())
        parsed = extract_dual_government_ids(
            raw_id, new_brn=cust.new_brn, old_brn=cust.old_brn, customer_name=cust.canonical_name
        )

        if parsed["new_brn"] and parsed["old_brn"] and (
            not cust.new_brn or not cust.old_brn or ";" in raw_id or "(" in raw_id
        ):
            findings_created += persist_deduped_payloads(
                db,
                seen_keys=seen_keys,
                payloads=[
                    VerificationFindingPayload(
                        conflict_type="old_to_new_brn_upgrade",
                        severity="warning",
                        field="ic_or_brn",
                        db_value=raw_id,
                        pdf_value=f"New={parsed['new_brn']} / Old={parsed['old_brn']}",
                        customer_id=cust.id,
                        summary=(
                            f"Customer '{cust.canonical_name}' has combined BRN string '{raw_id}'; "
                            f"split into new_brn={parsed['new_brn']} and old_brn={parsed['old_brn']}."
                        ),
                    )
                ],
                customer_id=cust.id,
                audit_run_id=run_id,
            )
            flagged = True

        if raw_alnum and (raw_alnum in _PLACEHOLDER_IDS or raw_alnum in _INSURER_OWN_BRNS):
            findings_created += persist_deduped_payloads(
                db,
                seen_keys=seen_keys,
                payloads=[
                    VerificationFindingPayload(
                        conflict_type="pdf_value_mismatch",
                        severity="warning",
                        field="ic_or_brn",
                        db_value=raw_id,
                        customer_id=cust.id,
                        summary=f"Customer '{cust.canonical_name}' holds invalid/placeholder/insurer BRN '{raw_id}'.",
                    )
                ],
                customer_id=cust.id,
                audit_run_id=run_id,
            )
            flagged = True

        # 3. Corrupted BRN metadata / missing dual-BRN column backfill
        if (cust.id_type or "").lower() == "brn_old" and parsed["id_type"] == "brn_new":
            findings_created += persist_deduped_payloads(
                db,
                seen_keys=seen_keys,
                payloads=[
                    VerificationFindingPayload(
                        conflict_type="pdf_value_mismatch",
                        severity="warning",
                        field="id_type",
                        db_value=f"brn_old ({raw_id})",
                        pdf_value=f"brn_new ({parsed['new_brn']})",
                        customer_id=cust.id,
                        summary=f"Corporate customer '{cust.canonical_name}' ({raw_id}) has id_type='brn_old' on a 12-digit SSM New BRN.",
                    )
                ],
                customer_id=cust.id,
                audit_run_id=run_id,
            )
            flagged = True

        if (cust.id_type or "").lower() == "nric" and parsed["id_type"] in ("brn_new", "brn_old"):
            target_t = parsed["id_type"]
            findings_created += persist_deduped_payloads(
                db,
                seen_keys=seen_keys,
                payloads=[
                    VerificationFindingPayload(
                        conflict_type="pdf_value_mismatch",
                        severity="warning",
                        field="id_type",
                        db_value=f"nric ({raw_id})",
                        pdf_value=f"{target_t} ({parsed.get('new_brn') or parsed.get('old_brn') or raw_id})",
                        customer_id=cust.id,
                        summary=f"Corporate customer '{cust.canonical_name}' ({raw_id}) is misclassified as NRIC instead of {target_t}.",
                    )
                ],
                customer_id=cust.id,
                audit_run_id=run_id,
            )
            flagged = True
        elif (cust.id_type or "").lower() == "passport" and parsed["id_type"] == "brn_old":
            findings_created += persist_deduped_payloads(
                db,
                seen_keys=seen_keys,
                payloads=[
                    VerificationFindingPayload(
                        conflict_type="pdf_value_mismatch",
                        severity="warning",
                        field="id_type",
                        db_value=f"passport ({raw_id})",
                        pdf_value=f"brn_old ({parsed['old_brn'] or raw_id})",
                        customer_id=cust.id,
                        summary=f"Malaysian ROB Enterprise '{cust.canonical_name}' ({raw_id}) is misclassified as passport instead of brn_old.",
                    )
                ],
                customer_id=cust.id,
                audit_run_id=run_id,
            )
            flagged = True

        if (parsed["new_brn"] and not cust.new_brn) or (parsed["old_brn"] and not cust.old_brn):
            findings_created += persist_deduped_payloads(
                db,
                seen_keys=seen_keys,
                payloads=[
                    VerificationFindingPayload(
                        conflict_type="old_to_new_brn_upgrade",
                        severity="warning",
                        field="ic_or_brn",
                        db_value=raw_id,
                        pdf_value=f"New={parsed['new_brn'] or ''} / Old={parsed['old_brn'] or ''}",
                        customer_id=cust.id,
                        summary=f"Customer '{cust.canonical_name}' is missing new_brn/old_brn column backfill for '{raw_id}'.",
                    )
                ],
                customer_id=cust.id,
                audit_run_id=run_id,
            )
            flagged = True

        # 4. Placeholder / document-label string persisted as customer canonical_name
        if is_placeholder_customer_name(cust.canonical_name):
            findings_created += persist_deduped_payloads(
                db,
                seen_keys=seen_keys,
                payloads=[
                    VerificationFindingPayload(
                        conflict_type="pdf_value_mismatch",
                        severity="warning",
                        field="canonical_name",
                        db_value=str(cust.canonical_name or ""),
                        customer_id=cust.id,
                        summary=f"Customer account ({raw_id}) has placeholder/document-label name '{cust.canonical_name}'.",
                    )
                ],
                customer_id=cust.id,
                audit_run_id=run_id,
            )
            flagged = True

        if not flagged:
            clean += 1

        cname = normalize_match_key(cust.canonical_name or "") or normalize_canonical_name(cust.canonical_name or "")
        if cname:
            by_name.setdefault(cname, []).append(cust)
        for tok in {t for t in (parsed["new_brn"], parsed["old_brn"], cust.new_brn, cust.old_brn, parsed["primary_id"]) if t}:
            tok_u = str(tok).strip().upper()
            if tok_u and not tok_u.startswith("PENDING"):
                by_id_tok.setdefault(tok_u, []).append(cust)

    for cname, group in by_name.items():
        if len(group) < 2:
            continue
        keeper = group[0]
        for dup in group[1:]:
            findings_created += persist_deduped_payloads(
                db,
                seen_keys=seen_keys,
                payloads=[
                    VerificationFindingPayload(
                        conflict_type="duplicate_company_candidate",
                        severity="warning",
                        field="canonical_name",
                        db_value=f"{keeper.canonical_name} ({keeper.id_number})",
                        extracted_value=f"{dup.canonical_name} ({dup.id_number})",
                        customer_id=keeper.id,
                        candidate_customer_id=dup.id,
                        summary=f"Duplicate CustomerAccount rows share canonical name '{cname}' ({keeper.id_number} vs {dup.id_number}).",
                    )
                ],
                customer_id=keeper.id,
                audit_run_id=run_id,
            )

    for tok_u, group in by_id_tok.items():
        unique_group = list({c.id: c for c in group}.values())
        if len(unique_group) < 2:
            continue
        primary = unique_group[0]
        for other in unique_group[1:]:
            if are_distinct_companies(primary.canonical_name, other.canonical_name):
                findings_created += persist_deduped_payloads(
                    db,
                    seen_keys=seen_keys,
                    payloads=[
                        VerificationFindingPayload(
                            conflict_type="brn_owner_collision",
                            severity="blocking",
                            field="ic_or_brn",
                            db_value=f"{primary.canonical_name} ({tok_u})",
                            extracted_value=f"{other.canonical_name} ({tok_u})",
                            customer_id=primary.id,
                            candidate_customer_id=other.id,
                            summary=f"ID '{tok_u}' is shared by distinct companies '{primary.canonical_name}' and '{other.canonical_name}'.",
                        )
                    ],
                    customer_id=primary.id,
                    audit_run_id=run_id,
                )

    return clean, findings_created


def session_field_val(fields: dict[str, Any], *keys: str) -> str:
    for k in keys:
        node = fields.get(k)
        val = node.get("value") if isinstance(node, dict) else node
        if val is not None and str(val).strip():
            return str(val).strip()
    return ""


def is_suspicious_session(db: DbSession, sess: QuotationSession, draft: QuotationDraft) -> bool:
    opts = dict(draft.display_options or {})
    if opts.get("ai_verification_status") in {"hold", "warning"} or opts.get("unassigned_reason") == "ai_verification_hold":
        return True
    if opts.get("ai_verification_status") != "verified":
        has_open = db.scalar(
            select(func.count()).where(
                AIVerificationFinding.session_id == sess.id,
                AIVerificationFinding.status == "open",
            )
        )
        if has_open:
            return True
    if sess.tenure_id:
        ten = db.get(InsuranceTenure, sess.tenure_id)
        d_name = session_field_val(draft.fields or {}, "customer_name", "insured_name")
        if ten and d_name and are_distinct_companies(d_name, ten.customer_name):
            return True
    return opts.get("ai_verification_status") != "verified"
