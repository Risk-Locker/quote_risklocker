"""Copilot Runtime Inspector & Multimodal Stored File / Source PDF Vision Service."""

from __future__ import annotations

import base64
import logging
import re
from pathlib import Path
from typing import Any

import fitz
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.auth.rbac import can_view_owner_record
from app.core.config import get_settings
from app.core.errors import AppError
from app.models.enums import Role
from app.models.tables import (
    GeneratedPdfVersion,
    Job,
    Session as SessionModel,
    UploadedFile,
    User,
    WorkerHeartbeat,
)
from app.services.copilot_orchestrator import get_copilot_orchestrator
from app.services.pdf_content import load_pdf_bytes
from app.services.realtime_hub import realtime_hub

logger = logging.getLogger(__name__)


def _is_admin(user: User) -> bool:
    return (user.role or "").lower() in {Role.DEV.value, Role.ADMIN.value}


def inspect_runtime_state(db: Session, user: User, domain: str = "all") -> dict[str, Any]:
    """Read live system runtime telemetry (presence, jobs, workers, AI fleet, queue)."""
    dom = (domain or "all").strip().lower()
    is_admin = _is_admin(user)
    hub = realtime_hub
    out: dict[str, Any] = {"domain": dom, "role": user.role}

    if dom in {"all", "presence", "staff"}:
        if is_admin:
            out["live_staff"] = hub.get_live_staff_snapshot()
            out["active_sse_subscribers"] = hub.get_active_subscribers_snapshot()
        else:
            all_staff = hub.get_live_staff_snapshot()
            out["live_staff"] = [s for s in all_staff if str(s.get("user_id")) == str(user.id)]

    if dom in {"all", "jobs", "workers"} and is_admin:
        job_counts = {
            str(st): int(cnt or 0)
            for st, cnt in db.execute(select(Job.state, func.count(Job.id)).group_by(Job.state)).all()
        }
        recent_jobs = list(
            db.scalars(select(Job).order_by(desc(Job.created_at)).limit(20)).all()
        )
        heartbeats = list(
            db.scalars(select(WorkerHeartbeat).order_by(desc(WorkerHeartbeat.heartbeat_at)).limit(10)).all()
        )
        out["jobs"] = {
            "counts_by_state": job_counts,
            "recent": [
                {
                    "id": str(j.id),
                    "job_type": j.job_type,
                    "state": j.state,
                    "attempts": int(j.attempt or 0),
                    "error": (j.safe_error or None) if j.safe_error else None,
                    "created_at": j.created_at.isoformat() if j.created_at else None,
                    "completed_at": j.completed_at.isoformat() if j.completed_at else None,
                }
                for j in recent_jobs
            ],
        }
        out["workers"] = [
            {
                "worker_id": str(w.worker_id),
                "process_id": int(w.process_id),
                "state": w.state,
                "release_id": w.release_id,
                "heartbeat_at": w.heartbeat_at.isoformat() if w.heartbeat_at else None,
            }
            for w in heartbeats
        ]

    if dom in {"all", "fleet", "ai"} and is_admin:
        from app.services.ai_fleet_gateway import get_fleet_gateway

        gw = get_fleet_gateway()
        out["ai_fleet"] = {
            "barrels": gw.get_copilot_barrel_snapshot(db),
            "copilot_queue": get_copilot_orchestrator().get_queue_snapshot(),
        }
    elif dom in {"all", "fleet", "ai"}:
        out["copilot_queue"] = get_copilot_orchestrator().get_queue_snapshot()

    return out


def _safe_basename(raw_name: str | None, fallback: str = "document.pdf") -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", (raw_name or fallback).strip()).strip("._")
    return (cleaned or fallback)[:140]


def resolve_stored_file_record(
    db: Session,
    user: User,
    *,
    file_id: str | None = None,
    session_id: str | None = None,
    version_id: str | None = None,
) -> tuple[Any, bytes, str, list[dict[str, str]]]:
    """Resolve an UploadedFile / Session / GeneratedPdfVersion, enforce RBAC, and load raw bytes."""
    settings = get_settings()
    record: Any = None
    filename = "document.pdf"
    evidence_links: list[dict[str, str]] = []
    resolved_session_id: str | None = None

    if version_id:
        ver = db.get(GeneratedPdfVersion, version_id)
        if not ver:
            raise AppError("Generated PDF version not found.", 404)
        uf = db.get(UploadedFile, ver.uploaded_file_id)
        if not uf or uf.deleted_at is not None:
            raise AppError("Generated PDF version not found.", 404)
        if not can_view_owner_record(db, user, uf.owner_id):
            raise AppError("You do not have permission to access this file.", 403)
        record = ver
        filename = ver.filename or uf.original_filename or "generated.pdf"
        evidence_links.append(
            {"kind": "source_pdf", "label": f"Open Generated PDF ({filename})", "href": f"/api/versions/{ver.id}/pdf"}
        )
    else:
        uf: UploadedFile | None = None
        if session_id:
            sess = db.get(SessionModel, session_id)
            if not sess:
                raise AppError("Session not found.", 404)
            resolved_session_id = str(sess.id)
            uf = db.get(UploadedFile, sess.uploaded_file_id)
        elif file_id:
            uf = db.get(UploadedFile, file_id)
            if uf:
                sess = db.scalar(select(SessionModel).where(SessionModel.uploaded_file_id == uf.id))
                if sess:
                    resolved_session_id = str(sess.id)
        else:
            raise AppError("Provide file_id, session_id, or version_id.", 422)

        if not uf or uf.deleted_at is not None:
            raise AppError("Stored file not found.", 404)
        if not can_view_owner_record(db, user, uf.owner_id):
            raise AppError("You do not have permission to access this file.", 403)

        record = uf
        filename = uf.original_filename or "document.pdf"
        if resolved_session_id:
            evidence_links.append(
                {"kind": "session", "label": f"Workspace ({filename})", "href": f"/sessions/{resolved_session_id}"}
            )
            evidence_links.append(
                {
                    "kind": "source_pdf",
                    "label": f"Open Source PDF ({filename})",
                    "href": f"/api/sessions/{resolved_session_id}/source-pdf",
                }
            )
        else:
            evidence_links.append(
                {
                    "kind": "source_pdf",
                    "label": f"Open Source PDF ({filename})",
                    "href": f"/api/uploaded-files/{uf.id}/content",
                }
            )

    data: bytes | None = None
    try:
        data = load_pdf_bytes(record, settings)
    except AppError:
        local_candidate = getattr(record, "storage_path", None)
        if local_candidate and Path(local_candidate).is_file():
            data = Path(local_candidate).read_bytes()
        else:
            raise

    return record, data, filename, evidence_links


def stage_stored_files_for_sandbox(
    db: Session,
    user: User,
    *,
    file_ids: list[str] | None = None,
    session_ids: list[str] | None = None,
    dest_dir: Path,
) -> dict[str, Any]:
    """Copy up to 50 stored PDFs/images into sandbox input dir for conversion, extraction, or zipping."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    targets: list[tuple[str | None, str | None]] = []
    for sid in (session_ids or [])[:50]:
        if str(sid or "").strip():
            targets.append((None, str(sid).strip()))
    for fid in (file_ids or [])[:50]:
        if str(fid or "").strip() and len(targets) < 50:
            targets.append((str(fid).strip(), None))

    if not targets:
        raise AppError("Provide at least one file_id or session_id to stage.", 422)

    staged: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    used_names: set[str] = set()

    for idx, (fid, sid) in enumerate(targets, start=1):
        try:
            rec, raw_bytes, filename, links = resolve_stored_file_record(db, user, file_id=fid, session_id=sid)
            safe_name = _safe_basename(filename, f"file_{idx}.pdf")
            if safe_name in used_names:
                stem = Path(safe_name).stem
                suf = Path(safe_name).suffix or ".pdf"
                safe_name = f"{stem}_{idx}{suf}"
            used_names.add(safe_name)
            out_path = (dest_dir / safe_name).resolve()
            if not out_path.is_relative_to(dest_dir.resolve()):
                continue
            out_path.write_bytes(raw_bytes)
            staged.append(
                {
                    "id": str(rec.id),
                    "session_id": sid,
                    "original_filename": filename,
                    "sandbox_path": f"in/{safe_name}",
                    "size_bytes": len(raw_bytes),
                    "links": links,
                }
            )
        except Exception as exc:
            errors.append({"id": str(sid or fid), "error": str(exc)})

    return {"staged_count": len(staged), "staged_files": staged, "errors": errors}


def inspect_stored_file_with_vision(
    db: Session,
    user: User,
    *,
    gateway: Any,
    file_id: str | None = None,
    session_id: str | None = None,
    version_id: str | None = None,
    instruction: str = "Extract all policyholder, BRN/NRIC, vehicle, insurer, coverage, and pricing details accurately.",
    pages: list[int] | None = None,
    stage_dir: Path | None = None,
) -> dict[str, Any]:
    """Read a stored PDF or image with PyMuPDF + Flash-Lite multimodal vision and return verified evidence links."""
    rec, raw_bytes, filename, evidence_links = resolve_stored_file_record(
        db, user, file_id=file_id, session_id=session_id, version_id=version_id
    )

    staged_path: str | None = None
    if stage_dir is not None:
        stage_dir.mkdir(parents=True, exist_ok=True)
        safe_name = _safe_basename(filename)
        dst = (stage_dir / safe_name).resolve()
        if dst.is_relative_to(stage_dir.resolve()):
            dst.write_bytes(raw_bytes)
            staged_path = f"in/{safe_name}"

    is_pdf = raw_bytes[:5] == b"%PDF-" or filename.lower().endswith(".pdf")
    parts: list[dict[str, Any]] = []
    native_excerpts: list[str] = []
    total_pages = 1
    scanned_pages: list[int] = []

    if is_pdf:
        doc = fitz.open(stream=raw_bytes, filetype="pdf")
        try:
            total_pages = len(doc)
            req_pages = [int(p) for p in (pages or [1, 2, 3]) if 1 <= int(p) <= total_pages]
            if not req_pages:
                req_pages = list(range(1, min(total_pages, 3) + 1))
            req_pages = req_pages[:6]
            scanned_pages = req_pages
            for p_num in req_pages:
                page = doc[p_num - 1]
                txt = (page.get_text("text") or "").strip()
                if txt:
                    native_excerpts.append(f"--- PAGE {p_num} TEXT ---\n{txt[:4000]}")
                pix = page.get_pixmap(dpi=150, alpha=False)
                png_bytes = pix.tobytes("png")
                parts.append(
                    {
                        "inline_data": {
                            "mime_type": "image/png",
                            "data": base64.b64encode(png_bytes).decode("ascii"),
                        }
                    }
                )
        finally:
            doc.close()
    else:
        mime = getattr(rec, "content_type", None) or "image/png"
        if not mime.startswith("image/"):
            mime = "image/png"
        scanned_pages = [1]
        parts.append(
            {
                "inline_data": {
                    "mime_type": mime,
                    "data": base64.b64encode(raw_bytes).decode("ascii"),
                }
            }
        )

    prompt_txt = (
        f"FILE: {filename} (total_pages={total_pages}, inspected_pages={scanned_pages})\n\n"
        f"TASK: {instruction}\n\n"
        "Inspect the attached page image(s) AND extracted text carefully. Quote exact text, numbers, names, "
        "NRIC/SSM BRNs, plates, dates, and RM amounts directly from what you observe. "
        "Do NOT guess obscured characters."
    )
    if native_excerpts:
        prompt_txt += "\n\nNATIVE EXTRACTED TEXT:\n" + "\n\n".join(native_excerpts)

    parts.insert(0, {"text": prompt_txt})
    payload = {
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {"temperature": 0.1, "maxOutputTokens": 8192},
    }

    tel: list[dict[str, Any]] = []
    analysis = gateway.execute_gemini_request(
        payload=payload,
        timeout_seconds=45.0,
        max_attempts=2,
        max_wait_seconds=45.0,
        purpose="copilot_vision",
        actor_user_id=str(user.id),
        priority=10,
        telemetry_log=tel,
        allow_quota_raise=False,
        parse_fn=lambda d: (
            "".join(
                str(p.get("text") or "")
                for p in (((d.get("candidates") or [{}])[0].get("content") or {}).get("parts") or [])
                if isinstance(p, dict) and "text" in p
            ).strip()
            or None
        ),
    )

    tokens_used = int(tel[-1].get("total_tokens", 0) or 0) if tel else 0
    return {
        "file_id": str(rec.id),
        "filename": filename,
        "page_count": total_pages,
        "pages_scanned": scanned_pages,
        "staged_sandbox_path": staged_path,
        "analysis": analysis or "Vision analysis unavailable (quota or empty output). Check native_text_excerpt.",
        "native_text_excerpt": "\n\n".join(native_excerpts)[:6000],
        "evidence_links": evidence_links,
        "tokens_used": tokens_used,
    }
