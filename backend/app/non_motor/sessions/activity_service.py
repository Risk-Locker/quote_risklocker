"""Read-only background extraction & comparison Activity feed (`rl_nonmotor`, zero regex)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.non_motor.models import NonMotorSession, NonMotorSessionDocument
from app.non_motor.sessions.comparison_orchestrator import is_compare_active
from app.non_motor.sessions.extraction_orchestrator import is_doc_active, is_doc_running

_STALE_SECONDS = 20 * 60

_SLOT_LABELS: dict[str, str] = {
    "existing_policy": "01 Existing Policy",
    "renewal_quotation": "02 Renewal Quote",
    "renewal_policy": "03 Renewal Policy",
}


def _age_seconds(dt: datetime | None) -> float:
    if dt is None:
        return 0.0
    aware = dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)
    return max(0.0, (datetime.now(timezone.utc) - aware).total_seconds())


def _plain_stage_label(status: str, raw_stage: str | None) -> str:
    st = (status or "").lower()
    if st == "ready":
        return "Finished"
    if st == "failed":
        return "Needs attention"
    stage = (raw_stage or "").lower()
    if stage == "queued":
        return "Queued — waiting its turn (1 PDF runs at a time)"
    if stage in ("downloading", "preparing"):
        return "Preparing PDF..."
    if stage in ("triage", "classifying", "scanning_pages"):
        return "Scanning pages..."
    if stage in ("comparing", "comparison"):
        return "Comparing policies..."
    if stage in ("verifying", "consensus", "self_correct"):
        return "Double-checking numbers..."
    return "Reading PDF pages..."


def _doc_activity_item(doc: NonMotorSessionDocument, sess: NonMotorSession) -> dict[str, Any]:
    meta = doc.extraction_meta if isinstance(doc.extraction_meta, dict) else {}
    prog = meta.get("progress") if isinstance(meta.get("progress"), dict) else {}
    status = doc.extraction_status or "uploaded"
    raw_pct = prog.get("progress_pct")
    if status == "ready":
        pct = 100
    elif status == "failed":
        pct = 0
    elif isinstance(raw_pct, (int, float)):
        pct = max(5, min(98, int(raw_pct)))
    else:
        pct = 12
    queue_state: str | None = None
    stage_label = _plain_stage_label(status, str(prog.get("stage") or ""))
    if status == "extracting":
        doc_id = str(doc.id)
        if is_doc_running(doc_id) and _age_seconds(doc.updated_at) < _STALE_SECONDS:
            queue_state = "running"
        elif is_doc_active(doc_id) and _age_seconds(doc.updated_at) < _STALE_SECONDS:
            queue_state = "queued"
            stage_label = "Queued — waiting its turn (1 PDF runs at a time)"
        else:
            queue_state = "stale"
            stage_label = "Stuck / interrupted — click Cancel to clear"
    dur = meta.get("duration_seconds") if isinstance(meta.get("duration_seconds"), (int, float)) else prog.get("duration_seconds")
    return {
        "id": f"doc:{doc.id}",
        "kind": "extraction",
        "session_id": str(sess.id),
        "session_title": sess.title or "Untitled Policy",
        "slot": doc.slot,
        "slot_label": _SLOT_LABELS.get(doc.slot, doc.slot),
        "filename": doc.original_filename or "document.pdf",
        "page_count": int(doc.page_count or 0),
        "status": status,
        "queue_state": queue_state,
        "progress_pct": pct,
        "stage_label": stage_label,
        "started_at": prog.get("started_at"),
        "completed_at": prog.get("completed_at") if status == "ready" else None,
        "updated_at": doc.updated_at.isoformat() if doc.updated_at else None,
        "duration_seconds": round(float(dur), 1) if isinstance(dur, (int, float)) else None,
        "error": doc.extraction_error if status == "failed" else None,
    }


def _compare_activity_item(sess: NonMotorSession) -> dict[str, Any]:
    meta = sess.comparison_meta if isinstance(sess.comparison_meta, dict) else {}
    prog = meta.get("progress") if isinstance(meta.get("progress"), dict) else {}
    status = sess.comparison_status or "idle"
    raw_pct = prog.get("progress_pct")
    pct = 100 if status == "ready" else 0 if status == "failed" else max(15, min(95, int(raw_pct or 35)))
    queue_state: str | None = None
    stage_label = _plain_stage_label(status, "comparing")
    if status == "running":
        if is_compare_active(str(sess.id)) and _age_seconds(sess.updated_at) < _STALE_SECONDS:
            queue_state = "running"
        else:
            queue_state = "stale"
            stage_label = "Stuck / interrupted — click Cancel to clear"
    dur = meta.get("duration_seconds") if isinstance(meta.get("duration_seconds"), (int, float)) else prog.get("duration_seconds")
    return {
        "id": f"cmp:{sess.id}",
        "kind": "comparison",
        "session_id": str(sess.id),
        "session_title": sess.title or "Untitled Policy",
        "slot": None,
        "slot_label": "Policy Comparison",
        "filename": "Side-by-side AI check",
        "page_count": 0,
        "status": status,
        "queue_state": queue_state,
        "progress_pct": pct,
        "stage_label": stage_label,
        "started_at": prog.get("started_at"),
        "completed_at": meta.get("compared_at") if status == "ready" else None,
        "updated_at": sess.updated_at.isoformat() if sess.updated_at else None,
        "duration_seconds": round(float(dur), 1) if isinstance(dur, (int, float)) else None,
        "error": sess.comparison_error if status == "failed" else None,
    }


def list_non_motor_activity(db: Session, *, limit: int = 50) -> dict[str, Any]:
    """Return active and recent Non-Motor extraction/comparison tasks (read-only)."""
    cap = min(max(int(limit or 50), 1), 100)
    doc_rows = db.execute(
        select(NonMotorSessionDocument, NonMotorSession)
        .join(NonMotorSession, NonMotorSessionDocument.session_id == NonMotorSession.id)
        .where(
            NonMotorSessionDocument.deleted_at.is_(None),
            NonMotorSession.deleted_at.is_(None),
            NonMotorSessionDocument.extraction_status.in_(("extracting", "ready", "failed")),
        )
        .order_by(desc(NonMotorSessionDocument.updated_at))
        .limit(cap * 2)
    ).all()

    cmp_rows = list(
        db.scalars(
            select(NonMotorSession)
            .where(
                NonMotorSession.deleted_at.is_(None),
                NonMotorSession.comparison_status.in_(("running", "ready", "failed")),
            )
            .order_by(desc(NonMotorSession.updated_at))
            .limit(cap)
        ).all()
    )

    running: list[dict[str, Any]] = []
    recent: list[dict[str, Any]] = []
    for doc, sess in doc_rows:
        item = _doc_activity_item(doc, sess)
        if item["status"] == "extracting":
            running.append(item)
        else:
            recent.append(item)

    for sess in cmp_rows:
        item = _compare_activity_item(sess)
        if item["status"] == "running":
            running.append(item)
        else:
            recent.append(item)

    running.sort(key=lambda x: str(x.get("updated_at") or ""), reverse=True)
    recent.sort(key=lambda x: str(x.get("updated_at") or ""), reverse=True)
    active_reading_count = sum(1 for x in running if x.get("queue_state") == "running")
    queued_count = sum(1 for x in running if x.get("queue_state") == "queued")
    stale_count = sum(1 for x in running if x.get("queue_state") == "stale")
    return {
        "running": running,
        "recent": recent[:cap],
        "running_count": len(running),
        "active_reading_count": active_reading_count,
        "queued_count": queued_count,
        "stale_count": stale_count,
    }
