"""Read-only background extraction & comparison Activity feed (`rl_nonmotor`, zero regex)."""

from __future__ import annotations

from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.non_motor.models import NonMotorSession, NonMotorSessionDocument

_SLOT_LABELS: dict[str, str] = {
    "existing_policy": "01 Existing Policy",
    "renewal_quotation": "02 Renewal Quote",
    "renewal_policy": "03 Renewal Policy",
}


def _plain_stage_label(status: str, raw_stage: str | None) -> str:
    st = (status or "").lower()
    if st == "ready":
        return "Finished"
    if st == "failed":
        return "Needs attention"
    stage = (raw_stage or "").lower()
    if stage in ("queued", "downloading"):
        return "Preparing PDF..."
    if stage in ("triage", "classifying"):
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
        "progress_pct": pct,
        "stage_label": _plain_stage_label(status, str(prog.get("stage") or "")),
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
        "progress_pct": pct,
        "stage_label": _plain_stage_label(status, "comparing"),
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
    return {
        "running": running,
        "recent": recent[:cap],
        "running_count": len(running),
    }
