"""Serializers for Non-Motor sessions, slot documents, warnings, and comparisons."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from app.non_motor.comparison.baseline_diff_engine import build_baseline_comparison_bundle
from app.non_motor.domain.flexible_dates import compute_duration_days, compute_expiry_info, format_duration_label
from app.non_motor.models import (
    VALID_SLOTS,
    NonMotorSession,
    NonMotorSessionDocument,
    NonMotorVerificationWarning,
    utcnow,
)


def _serialize_doc_summary(doc: NonMotorSessionDocument | None) -> dict[str, Any] | None:
    if doc is None:
        return None
    return {
        "id": str(doc.id),
        "slot": doc.slot,
        "original_filename": doc.original_filename,
        "page_count": int(doc.page_count or 0),
        "file_size_bytes": int(doc.file_size_bytes or 0),
        "revision_number": int(getattr(doc, "revision_number", 1) or 1),
        "delete_reason": getattr(doc, "delete_reason", "manual") or "manual",
        "extraction_status": doc.extraction_status,
        "updated_at": doc.updated_at.isoformat() if doc.updated_at else None,
    }


def _serialize_doc_detail(doc: NonMotorSessionDocument | None) -> dict[str, Any] | None:
    if doc is None:
        return None
    return {
        "id": str(doc.id),
        "session_id": str(doc.session_id),
        "slot": doc.slot,
        "original_filename": doc.original_filename,
        "storage_bucket": doc.storage_bucket,
        "file_size_bytes": int(doc.file_size_bytes or 0),
        "sha256": doc.sha256,
        "page_count": int(doc.page_count or 0),
        "revision_number": int(getattr(doc, "revision_number", 1) or 1),
        "delete_reason": getattr(doc, "delete_reason", "manual") or "manual",
        "extraction_status": doc.extraction_status,
        "extraction_error": doc.extraction_error,
        "extracted_payload": doc.extracted_payload or {},
        "extraction_meta": doc.extraction_meta or {},
        "uploaded_by_email": doc.uploaded_by_email,
        "created_at": doc.created_at.isoformat() if doc.created_at else None,
        "updated_at": doc.updated_at.isoformat() if doc.updated_at else None,
    }


def _active_docs_by_slot(session_obj: NonMotorSession) -> dict[str, NonMotorSessionDocument | None]:
    slot_map: dict[str, NonMotorSessionDocument | None] = {slot: None for slot in VALID_SLOTS}
    for doc in session_obj.documents or []:
        if doc.deleted_at is None and doc.slot in slot_map:
            slot_map[doc.slot] = doc
    return slot_map


def _serialize_warning(w: NonMotorVerificationWarning) -> dict[str, Any]:
    return {
        "id": str(w.id),
        "session_id": str(w.session_id),
        "document_id": str(w.document_id) if w.document_id else None,
        "warning_type": w.warning_type,
        "severity": w.severity,
        "title": w.title,
        "detail": w.detail or "",
        "conflicting_session_id": str(w.conflicting_session_id) if w.conflicting_session_id else None,
        "payload": w.payload or {},
        "status": w.status,
        "resolved_by_email": w.resolved_by_email,
        "resolved_at": w.resolved_at.isoformat() if w.resolved_at else None,
        "created_at": w.created_at.isoformat() if w.created_at else None,
    }


def _fmt_dec(val: Any) -> str | None:
    if val is None:
        return None
    try:
        return f"RM {Decimal(str(val)):,.2f}"
    except Exception:
        return None


def _serialize_session_common(
    session_obj: NonMotorSession,
    slot_map: dict[str, NonMotorSessionDocument | None],
    thresholds: dict[str, int] | None,
    *,
    next_session_id: str | None = None,
) -> dict[str, Any]:
    expiry_info = compute_expiry_info(session_obj.existing_period_to, thresholds)
    if bool(getattr(session_obj, "is_historical_archive", False)):
        cycle_yr = getattr(session_obj, "cycle_year", None)
        expiry_info = {
            "days_until_expiry": None,
            "urgency": "archived",
            "urgency_label": f"Archived · {cycle_yr}" if cycle_yr else "Archived",
        }
    dur_days = compute_duration_days(session_obj.existing_period_from, session_obj.existing_period_to)
    return {
        "id": str(session_obj.id), "title": session_obj.title, "policy_class": session_obj.policy_class,
        "status": session_obj.status, "workflow_stage": session_obj.workflow_stage or "draft",
        "comparison_status": session_obj.comparison_status, "notes": session_obj.notes or "",
        "existing_policy_no": session_obj.existing_policy_no, "existing_policy_no_norm": session_obj.existing_policy_no_norm,
        "renewal_quote_no": session_obj.renewal_quote_no, "renewal_policy_no": session_obj.renewal_policy_no,
        "insured_name": session_obj.insured_name, "insurer_name": session_obj.insurer_name,
        "location_no": session_obj.location_no, "risk_location_short": session_obj.risk_location_short,
        "occupied_as": session_obj.occupied_as, "piam_code": session_obj.piam_code,
        "interested_parties": session_obj.interested_parties,
        "risk_locations_count": int(getattr(session_obj, "risk_locations_count", 1) or 1),
        "class_ids": list(getattr(session_obj, "class_ids", None) or []),
        "client_id": str(session_obj.client_id) if getattr(session_obj, "client_id", None) else None,
        "program_id": str(session_obj.program_id) if getattr(session_obj, "program_id", None) else None,
        "cycle_year": getattr(session_obj, "cycle_year", None),
        "is_historical_archive": bool(getattr(session_obj, "is_historical_archive", False)),
        "archive_reason": getattr(session_obj, "archive_reason", None),
        "archived_at": session_obj.archived_at.isoformat() if getattr(session_obj, "archived_at", None) else None,
        "final_locked_at": session_obj.final_locked_at.isoformat() if getattr(session_obj, "final_locked_at", None) else None,
        "final_locked_by": getattr(session_obj, "final_locked_by", None),
        "existing_period_from": session_obj.existing_period_from.isoformat() if session_obj.existing_period_from else None,
        "existing_period_to": session_obj.existing_period_to.isoformat() if session_obj.existing_period_to else None,
        "existing_duration_label": format_duration_label(dur_days) or None,
        "renewal_period_from": session_obj.renewal_period_from.isoformat() if session_obj.renewal_period_from else None,
        "renewal_period_to": session_obj.renewal_period_to.isoformat() if session_obj.renewal_period_to else None,
        "existing_total_sum_insured": _fmt_dec(session_obj.existing_total_sum_insured),
        "renewal_total_sum_insured": _fmt_dec(session_obj.renewal_total_sum_insured),
        "existing_gross_premium": _fmt_dec(session_obj.existing_gross_premium),
        "renewal_gross_premium": _fmt_dec(session_obj.renewal_gross_premium),
        "existing_total_due": _fmt_dec(session_obj.existing_total_due),
        "renewal_total_due": _fmt_dec(session_obj.renewal_total_due),
        "mismatch_count": int(session_obj.mismatch_count or 0),
        "critical_alert_count": int(session_obj.critical_alert_count or 0),
        "previous_session_id": str(session_obj.previous_session_id) if session_obj.previous_session_id else None,
        "next_session_id": next_session_id,
        "assigned_pic_user_id": session_obj.assigned_pic_user_id, "assigned_pic_name": session_obj.assigned_pic_name,
        **expiry_info,
        "created_by_email": session_obj.created_by_email,
        "created_at": session_obj.created_at.isoformat() if session_obj.created_at else None,
        "updated_at": session_obj.updated_at.isoformat() if session_obj.updated_at else None,
        "uploaded_count": sum(1 for d in slot_map.values() if d is not None),
        "ready_count": sum(1 for d in slot_map.values() if d is not None and d.extraction_status == "ready"),
    }


def serialize_session_list_item(
    session_obj: NonMotorSession,
    *,
    thresholds: dict[str, int] | None = None,
    next_session_id: str | None = None,
) -> dict[str, Any]:
    slot_map = _active_docs_by_slot(session_obj)
    open_warnings = [w for w in (session_obj.warnings or []) if w.status == "open"]
    base = _serialize_session_common(session_obj, slot_map, thresholds, next_session_id=next_session_id)
    base.update({
        "open_warnings_count": len(open_warnings),
        "slots": {slot: _serialize_doc_summary(doc) for slot, doc in slot_map.items()},
    })
    return base


def serialize_session_detail(
    session_obj: NonMotorSession,
    *,
    clause_rules: list[dict[str, Any]] | None = None,
    thresholds: dict[str, int] | None = None,
    next_session_id: str | None = None,
    blueprint: dict[str, Any] | None = None,
    available_classes: list[dict[str, Any]] | None = None,
    learned_equivalences: list[dict[str, Any]] | None = None,
    insurer_profiles: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    slot_map = _active_docs_by_slot(session_obj)
    open_warnings = [
        _serialize_warning(w)
        for w in sorted((session_obj.warnings or []), key=lambda x: x.created_at or utcnow(), reverse=True)
        if w.status == "open"
    ]
    base = _serialize_session_common(session_obj, slot_map, thresholds, next_session_id=next_session_id)
    row_overrides = dict(getattr(session_obj, "row_overrides", None) or {})
    base.update({
        "row_overrides": row_overrides,
        "available_classes": list(available_classes or []),
        "comparison_error": session_obj.comparison_error,
        "comparison_payload": session_obj.comparison_payload or {},
        "comparison_meta": session_obj.comparison_meta or {},
        "quote_verified_by": session_obj.quote_verified_by,
        "quote_verified_at": session_obj.quote_verified_at.isoformat() if session_obj.quote_verified_at else None,
        "policy_verified_by": session_obj.policy_verified_by,
        "policy_verified_at": session_obj.policy_verified_at.isoformat() if session_obj.policy_verified_at else None,
        "open_warnings": open_warnings,
        "documents": {slot: _serialize_doc_detail(doc) for slot, doc in slot_map.items()},
        "comparison_summary": build_baseline_comparison_bundle(
            slot_map,
            clause_rules,
            saved_ai_comparison=session_obj.comparison_payload,
            blueprint=blueprint,
            row_overrides=row_overrides,
            learned_equivalences=learned_equivalences,
            insurer_profiles=insurer_profiles,
        )["comparison_summary"],
    })
    return base
