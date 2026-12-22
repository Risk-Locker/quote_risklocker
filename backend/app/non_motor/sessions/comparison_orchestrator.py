"""Background Direct Multi-PDF AI semantic comparison orchestrator (`rl_nonmotor`)."""

from __future__ import annotations

import inspect
import logging
import threading
import time
from typing import Any

from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.orm.attributes import flag_modified

from app.core.config import Settings
from app.core.errors import AppError
from app.non_motor.comparison.ai_semantic_review import run_ai_semantic_comparison
from app.non_motor.db import get_nonmotor_engine
from app.non_motor.ledger.benchmarks import load_clause_rules
from app.non_motor.ledger.ledger_sync_service import sync_session_ledger_fields
from app.non_motor.models import NonMotorSession, utcnow
from app.non_motor.sessions.serializers import _active_docs_by_slot, serialize_session_detail
from app.non_motor.sessions.session_crud_service import get_active_session
from app.storage.supabase import SupabaseStorage

logger = logging.getLogger(__name__)
_CMP_LOCK = threading.Lock()
_ACTIVE_COMPARE_SESSIONS: set[str] = set()
_COMPARE_CANCEL_EVENTS: dict[str, threading.Event] = {}


def is_compare_active(session_id: str) -> bool:
    with _CMP_LOCK:
        return str(session_id) in _ACTIVE_COMPARE_SESSIONS


def mark_compare_cancelled(session_id: str) -> None:
    with _CMP_LOCK:
        ev = _COMPARE_CANCEL_EVENTS.get(str(session_id))
        if ev is not None:
            ev.set()
        else:
            ev = threading.Event()
            ev.set()
            _COMPARE_CANCEL_EVENTS[str(session_id)] = ev


def _is_compare_cancelled(session_id: str, cancel_event: threading.Event | None = None) -> bool:
    if cancel_event is not None and cancel_event.is_set():
        return True
    with _CMP_LOCK:
        ev = _COMPARE_CANCEL_EVENTS.get(str(session_id))
        return bool(ev is not None and ev.is_set())


def _persist_comparison_success(
    factory: sessionmaker,
    session_id: str,
    comp_payload: dict[str, Any],
    comp_meta: dict[str, Any],
    duration_seconds: float,
    cancel_event: threading.Event | None = None,
) -> None:
    if _is_compare_cancelled(session_id, cancel_event):
        return
    with factory() as bg_db:
        sess = bg_db.get(NonMotorSession, session_id)
        if sess is None or sess.deleted_at is not None or sess.comparison_status != "running":
            return
        prev_prog = (sess.comparison_meta or {}).get("progress") if isinstance(sess.comparison_meta, dict) else {}
        started_at = prev_prog.get("started_at") if isinstance(prev_prog, dict) else None
        merged_meta = dict(comp_meta or {})
        merged_meta["duration_seconds"] = duration_seconds
        merged_meta["progress"] = {
            "stage": "ready", "stage_label": "AI review ready", "progress_pct": 100,
            "started_at": started_at, "completed_at": utcnow().isoformat(), "duration_seconds": duration_seconds,
        }
        sess.comparison_payload = comp_payload
        sess.comparison_meta = merged_meta
        sess.comparison_status = "ready"
        sess.comparison_error = None
        sess.updated_at = utcnow()
        flag_modified(sess, "comparison_payload")
        flag_modified(sess, "comparison_meta")
        bg_db.flush()
        sync_session_ledger_fields(bg_db, sess)
        bg_db.commit()


def _persist_comparison_failure(
    factory: sessionmaker,
    session_id: str,
    exc: Exception,
    cancel_event: threading.Event | None = None,
) -> None:
    if _is_compare_cancelled(session_id, cancel_event):
        return
    try:
        with factory() as bg_db:
            sess = bg_db.get(NonMotorSession, session_id)
            if sess is not None and sess.deleted_at is None and sess.comparison_status == "running":
                sess.comparison_status = "failed"
                sess.comparison_error = str(exc)[:600] or "AI semantic comparison failed."
                sess.updated_at = utcnow()
                bg_db.commit()
    except Exception:
        logger.exception("Could not persist failed AI comparison state for session %s", session_id)


def _fetch_single_pdf(settings: Settings, ref: tuple[str, str] | None, slot: str) -> bytes | None:
    if not ref or not ref[1]:
        return None
    try:
        storage = SupabaseStorage(settings, bucket=ref[0])
        return storage.download_bytes(ref[1])
    except Exception:
        logger.debug("Skipping lazy PDF fetch for compare slot=%s", slot, exc_info=True)
        return None


def _run_background_ai_comparison(
    settings: Settings,
    *,
    session_id: str,
    actor_user_id: str | None,
) -> None:
    engine = get_nonmotor_engine(settings)
    if engine is None:
        logger.error("Non-Motor engine unavailable for background AI comparison of session %s", session_id)
        return
    sid = str(session_id)
    with _CMP_LOCK:
        cancel_event = threading.Event()
        _ACTIVE_COMPARE_SESSIONS.add(sid)
        _COMPARE_CANCEL_EVENTS[sid] = cancel_event
    factory = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    started_mono = time.monotonic()

    try:
        if cancel_event.is_set():
            return
        with factory() as bg_db:
            sess = get_active_session(bg_db, session_id)
            if sess.comparison_status != "running":
                return
            ready_docs = {
                s: doc for s, doc in _active_docs_by_slot(sess).items()
                if doc is not None and doc.extraction_status == "ready" and isinstance(doc.extracted_payload, dict)
            }
            if len(ready_docs) < 2:
                sess.comparison_status = "idle"
                sess.comparison_error = None
                bg_db.commit()
                return
            slot_payloads = {s: doc.extracted_payload for s, doc in ready_docs.items()}
            slot_metas = {s: (doc.extraction_meta or {}) for s, doc in ready_docs.items()}
            doc_storage_refs = {s: (doc.storage_bucket, doc.object_key) for s, doc in ready_docs.items() if getattr(doc, "object_key", None)}
            clause_rules = load_clause_rules(bg_db)
            session_title = sess.title

        if cancel_event.is_set():
            return
        sig_params = inspect.signature(run_ai_semantic_comparison).parameters
        extra_kwargs: dict[str, Any] = {}
        if "slot_metas" in sig_params:
            extra_kwargs["slot_metas"] = slot_metas or None
        if "clause_rules" in sig_params:
            extra_kwargs["clause_rules"] = clause_rules
        if "fetch_pdf_fn" in sig_params:
            extra_kwargs["fetch_pdf_fn"] = lambda slot: _fetch_single_pdf(settings, doc_storage_refs.get(slot), slot)
        comp_payload, comp_meta = run_ai_semantic_comparison(
            slot_payloads,
            session_title=session_title,
            actor_user_id=actor_user_id,
            **extra_kwargs,
        )
        duration_seconds = round(float(comp_meta.get("duration_seconds") or (time.monotonic() - started_mono)), 1)
        _persist_comparison_success(factory, session_id, comp_payload, comp_meta, duration_seconds, cancel_event=cancel_event)
    except Exception as exc:
        logger.warning("Non-Motor AI comparison failed for session %s: %s", session_id, exc)
        _persist_comparison_failure(factory, session_id, exc, cancel_event=cancel_event)
    finally:
        with _CMP_LOCK:
            _ACTIVE_COMPARE_SESSIONS.discard(sid)
            if _COMPARE_CANCEL_EVENTS.get(sid) is cancel_event:
                _COMPARE_CANCEL_EVENTS.pop(sid, None)


def start_session_ai_comparison(
    db: Session,
    settings: Settings,
    *,
    session_id: str,
    actor_user_id: str | None,
    run_sync: bool = False,
) -> dict[str, Any]:
    session_obj = get_active_session(db, session_id)
    ready_count = sum(1 for d in _active_docs_by_slot(session_obj).values() if d is not None and d.extraction_status == "ready")
    if ready_count < 2:
        raise AppError("Extract at least 2 documents before running AI comparison.", 400)

    now = utcnow()
    comp_meta = dict(session_obj.comparison_meta or {}) if isinstance(session_obj.comparison_meta, dict) else {}
    comp_meta["progress"] = {
        "stage": "comparing", "stage_label": "Running two-stage semantic comparison...",
        "progress_pct": 25, "started_at": now.isoformat(), "estimated_total_seconds": 16,
    }
    session_obj.comparison_status = "running"
    session_obj.comparison_error = None
    session_obj.comparison_meta = comp_meta
    session_obj.updated_at = now
    flag_modified(session_obj, "comparison_meta")
    db.commit()

    kwargs = {"settings": settings, "session_id": str(session_obj.id), "actor_user_id": actor_user_id}
    if run_sync:
        _run_background_ai_comparison(**kwargs)
    else:
        threading.Thread(target=_run_background_ai_comparison, kwargs=kwargs, daemon=True, name=f"nm-compare-{str(session_obj.id)[:8]}").start()

    return serialize_session_detail(get_active_session(db, session_id))
