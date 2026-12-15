"""Copilot Runtime Inspector & Multimodal Stored File / Source PDF Vision Service."""

from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone
import logging
import re
import uuid
from pathlib import Path
from typing import Any

import fitz
from sqlalchemy import and_, desc, func, or_, select
from sqlalchemy.orm import Session

from app.auth.rbac import can_view_owner_record, has_portal_access
from app.core.config import get_settings
from app.core.errors import AppError
from app.models.enums import Role
from app.models.tables import (
    CustomerAccount,
    GeneratedPdfVersion,
    InsuranceTenure,
    Job,
    QuotationDraft,
    Session as SessionModel,
    TrackedVehicle,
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
            {
                "kind": "generated_pdf",
                "label": f"Quotation PDF ({filename})",
                "href": f"/api/generated-versions/{ver.id}/content",
                "download_href": f"/api/versions/{ver.id}/pdf?download=true",
                "filename": filename,
            }
        )
    else:
        uf: UploadedFile | None = None
        sess: SessionModel | None = None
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
            is_cn = str(getattr(sess, "document_type", "") or "").lower() == "covernote"
            evidence_links.append(
                {"kind": "session", "label": f"Workspace ({filename})", "href": f"/sessions/{resolved_session_id}"}
            )
            evidence_links.append(
                {
                    "kind": "covernote_pdf" if is_cn else "source_pdf",
                    "label": f"{'Cover Note PDF' if is_cn else 'Source PDF'} ({filename})",
                    "href": f"/api/sessions/{resolved_session_id}/source-pdf",
                    "download_href": f"/api/sessions/{resolved_session_id}/source-pdf?download=true",
                    "filename": filename,
                }
            )
        else:
            evidence_links.append(
                {
                    "kind": "source_pdf",
                    "label": f"Open Source PDF ({filename})",
                    "href": f"/api/uploaded-files/{uf.id}/content",
                    "download_href": f"/api/uploaded-files/{uf.id}/content?download=true",
                    "filename": filename,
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
                if isinstance(p, dict) and "text" in p and not p.get("thought")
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


_DOC_INTENT_RE = re.compile(
    r"\b(?:pdf|pdfs|cover\s*note|covernote|covernotes|download|source|file|files|document|documents|attachment|url|urls|link|links|quotation\s*pdf)\b",
    re.IGNORECASE,
)


def _norm_alnum(raw: str | None) -> str:
    return re.sub(r"[^A-Z0-9]", "", (raw or "").upper())


def _valid_uuid(raw: str | None) -> str | None:
    val = str(raw or "").strip()
    if not val:
        return None
    try:
        return str(uuid.UUID(val))
    except (ValueError, TypeError, AttributeError):
        return None


def _sql_norm_col(col: Any) -> Any:
    expr = func.upper(func.coalesce(col, ""))
    for ch in (" ", "-", "/", ".", "_"):
        expr = func.replace(expr, ch, "")
    return expr


def _build_session_document_entries(
    db: Session,
    user: User,
    rows: list[tuple[SessionModel, UploadedFile, InsuranceTenure | None, TrackedVehicle | None, CustomerAccount | None]],
    *,
    doc_kind: str = "all",
    limit: int = 20,
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """Assemble verified Source/CoverNote/Generated PDF entries with batch version lookup."""
    normalized_kind = (doc_kind or "all").strip().lower()
    if normalized_kind not in {"all", "covernote", "source", "generated"}:
        normalized_kind = "all"

    permitted: list[tuple[SessionModel, UploadedFile, InsuranceTenure | None, TrackedVehicle | None, CustomerAccount | None]] = []
    for row in rows:
        sess = row[0]
        if has_portal_access(user, "motor") and can_view_owner_record(db, user, sess.owner_id):
            permitted.append(row)

    draft_ids = [str(row[0].draft_id) for row in permitted if row[0].draft_id]
    latest_ver_by_draft: dict[str, GeneratedPdfVersion] = {}
    if draft_ids:
        versions = list(
            db.scalars(
                select(GeneratedPdfVersion)
                .where(GeneratedPdfVersion.draft_id.in_(draft_ids))
                .order_by(GeneratedPdfVersion.version_number.desc())
            ).all()
        )
        for ver in versions:
            did = str(ver.draft_id)
            if did not in latest_ver_by_draft:
                latest_ver_by_draft[did] = ver

    documents: list[dict[str, Any]] = []
    evidence_links: list[dict[str, str]] = []
    seen_hrefs: set[str] = set()

    for sess, uf, ten, tv, cust in permitted:
        if len(documents) >= limit:
            break
        sid = str(sess.id)
        is_covernote = (str(getattr(sess, "document_type", "") or "").lower() == "covernote") or (
            ten is not None and str(getattr(ten, "covernote_session_id", "") or "") == sid
        )
        plate_val = (
            (ten.vehicle_no if ten and ten.vehicle_no else None)
            or (tv.vehicle_no if tv and tv.vehicle_no else None)
            or ""
        ).strip()
        cust_val = (
            (ten.customer_name if ten and ten.customer_name else None)
            or (cust.canonical_name if cust and cust.canonical_name else None)
            or ""
        ).strip()
        company_val = str(sess.detected_company or "").strip()
        cov_dt = sess.coverage_start_date or (ten.coverage_start_date if ten else None)
        year_val = cov_dt.year if cov_dt else None

        sub_parts = [p for p in (plate_val, company_val, str(year_val) if year_val else "", cust_val) if p]
        subtitle = " · ".join(sub_parts)
        src_fname = uf.original_filename or "source.pdf"

        if normalized_kind in {"all", "source"} or (normalized_kind == "covernote" and is_covernote):
            src_kind = "covernote_pdf" if is_covernote else "source_pdf"
            src_href = f"/api/sessions/{sid}/source-pdf"
            src_dl = f"/api/sessions/{sid}/source-pdf?download=true"
            if src_href not in seen_hrefs and len(documents) < limit:
                seen_hrefs.add(src_href)
                tag_prefix = "Cover Note" if is_covernote else "Source PDF"
                label = f"{tag_prefix}: {plate_val or src_fname}" + (f" ({year_val})" if year_val else "")
                doc_entry = {
                    "doc_kind": src_kind,
                    "session_id": sid,
                    "tenure_id": str(sess.tenure_id) if sess.tenure_id else (str(ten.id) if ten else None),
                    "uploaded_file_id": str(uf.id),
                    "version_id": None,
                    "vehicle_no": plate_val or None,
                    "customer_name": cust_val or None,
                    "company_name": company_val or None,
                    "policy_year": year_val,
                    "policy_number": sess.policy_number,
                    "quotation_ref": sess.quotation_ref,
                    "filename": src_fname,
                    "href": src_href,
                    "download_href": src_dl,
                    "workspace_href": f"/sessions/{sid}",
                    "subtitle": subtitle,
                }
                documents.append(doc_entry)
                evidence_links.append(
                    {
                        "kind": src_kind,
                        "label": label[:72],
                        "href": src_href,
                        "download_href": src_dl,
                        "filename": src_fname,
                        "subtitle": subtitle,
                    }
                )

        latest_ver = latest_ver_by_draft.get(str(sess.draft_id))
        if latest_ver is not None and normalized_kind in {"all", "generated"} and len(documents) < limit:
            gen_fname = latest_ver.filename or f"quotation_v{latest_ver.version_number}.pdf"
            gen_href = f"/api/generated-versions/{latest_ver.id}/content"
            gen_dl = f"/api/versions/{latest_ver.id}/pdf?download=true"
            if gen_href not in seen_hrefs:
                seen_hrefs.add(gen_href)
                label = f"Quotation PDF: {plate_val or gen_fname}" + (f" ({year_val})" if year_val else "")
                doc_entry = {
                    "doc_kind": "generated_pdf",
                    "session_id": sid,
                    "tenure_id": str(sess.tenure_id) if sess.tenure_id else (str(ten.id) if ten else None),
                    "uploaded_file_id": str(uf.id),
                    "version_id": str(latest_ver.id),
                    "version_number": int(latest_ver.version_number),
                    "vehicle_no": plate_val or None,
                    "customer_name": cust_val or None,
                    "company_name": company_val or None,
                    "policy_year": year_val,
                    "policy_number": sess.policy_number,
                    "quotation_ref": sess.quotation_ref,
                    "filename": gen_fname,
                    "href": gen_href,
                    "download_href": gen_dl,
                    "workspace_href": f"/sessions/{sid}",
                    "subtitle": subtitle,
                }
                documents.append(doc_entry)
                evidence_links.append(
                    {
                        "kind": "generated_pdf",
                        "label": label[:72],
                        "href": gen_href,
                        "download_href": gen_dl,
                        "filename": gen_fname,
                        "subtitle": subtitle,
                    }
                )

    return documents, evidence_links


def find_stored_documents(
    db: Session,
    user: User,
    *,
    query: str | None = None,
    plate: str | None = None,
    tenure_id: str | None = None,
    session_id: str | None = None,
    doc_kind: str = "all",
    policy_year: int | None = None,
    limit: int = 20,
) -> dict[str, Any]:
    """Instant 0-token lookup for Source PDFs, Cover Notes, and Generated Quotation PDFs with RBAC."""
    capped_limit = max(1, min(int(limit or 20), 40))
    raw_sid = str(session_id or "").strip()
    raw_tid = str(tenure_id or "").strip()
    sid = _valid_uuid(raw_sid) if raw_sid else None
    tid = _valid_uuid(raw_tid) if raw_tid else None
    if (raw_sid and not sid) or (raw_tid and not tid):
        return {"count": 0, "documents": [], "evidence_links": []}
    plate_norm = _norm_alnum(plate)
    raw_q = str(query or "").strip()
    q_low = raw_q.lower()
    q_norm = _norm_alnum(raw_q)

    stmt = (
        select(SessionModel, UploadedFile, InsuranceTenure, TrackedVehicle, CustomerAccount)
        .join(UploadedFile, UploadedFile.id == SessionModel.uploaded_file_id)
        .join(QuotationDraft, QuotationDraft.id == SessionModel.draft_id)
        .outerjoin(
            InsuranceTenure,
            or_(
                InsuranceTenure.id == SessionModel.tenure_id,
                InsuranceTenure.covernote_session_id == SessionModel.id,
            ),
        )
        .outerjoin(TrackedVehicle, TrackedVehicle.id == SessionModel.tracked_vehicle_id)
        .outerjoin(CustomerAccount, CustomerAccount.id == SessionModel.customer_id)
        .where(
            UploadedFile.deleted_at.is_(None),
            QuotationDraft.deleted_at.is_(None),
            SessionModel.is_test.is_(False),
        )
        .order_by(SessionModel.created_at.desc())
    )
    if sid:
        stmt = stmt.where(SessionModel.id == sid)
    if tid:
        stmt = stmt.where(or_(SessionModel.tenure_id == tid, InsuranceTenure.id == tid))
    if policy_year is not None:
        yr = int(policy_year)
        yr_start = datetime(yr, 1, 1, tzinfo=timezone.utc) - timedelta(days=1)
        yr_end = datetime(yr + 1, 1, 1, tzinfo=timezone.utc) + timedelta(days=1)
        stmt = stmt.where(
            or_(
                and_(SessionModel.coverage_start_date >= yr_start, SessionModel.coverage_start_date < yr_end),
                and_(
                    SessionModel.coverage_start_date.is_(None),
                    InsuranceTenure.coverage_start_date >= yr_start,
                    InsuranceTenure.coverage_start_date < yr_end,
                ),
            )
        )
    if plate_norm:
        plate_pat = f"%{plate_norm}%"
        stmt = stmt.where(
            or_(
                _sql_norm_col(InsuranceTenure.vehicle_no).like(plate_pat),
                _sql_norm_col(TrackedVehicle.vehicle_no).like(plate_pat),
                _sql_norm_col(UploadedFile.original_filename).like(plate_pat),
            )
        )
    if raw_q:
        q_pat = f"%{raw_q}%"
        q_clauses = [
            InsuranceTenure.vehicle_no.ilike(q_pat),
            TrackedVehicle.vehicle_no.ilike(q_pat),
            InsuranceTenure.customer_name.ilike(q_pat),
            CustomerAccount.canonical_name.ilike(q_pat),
            UploadedFile.original_filename.ilike(q_pat),
            SessionModel.policy_number.ilike(q_pat),
            SessionModel.quotation_ref.ilike(q_pat),
            SessionModel.detected_company.ilike(q_pat),
        ]
        if q_norm:
            qn_pat = f"%{q_norm}%"
            q_clauses.extend(
                [
                    _sql_norm_col(InsuranceTenure.vehicle_no).like(qn_pat),
                    _sql_norm_col(TrackedVehicle.vehicle_no).like(qn_pat),
                    _sql_norm_col(UploadedFile.original_filename).like(qn_pat),
                    _sql_norm_col(SessionModel.policy_number).like(qn_pat),
                    _sql_norm_col(SessionModel.quotation_ref).like(qn_pat),
                ]
            )
        stmt = stmt.where(or_(*q_clauses))

    candidates = list(db.execute(stmt.limit(1200)).all())
    matched_rows: list[
        tuple[SessionModel, UploadedFile, InsuranceTenure | None, TrackedVehicle | None, CustomerAccount | None]
    ] = []

    for row in candidates:
        sess, uf, ten, tv, cust = row
        if policy_year is not None:
            cov_dt = sess.coverage_start_date or (ten.coverage_start_date if ten else None)
            if not cov_dt or cov_dt.year != int(policy_year):
                continue

        ten_plate = _norm_alnum(ten.vehicle_no if ten else None)
        tv_plate = _norm_alnum(tv.vehicle_no if tv else None)
        fname_norm = _norm_alnum(uf.original_filename)

        if plate_norm:
            if (
                plate_norm not in ten_plate
                and plate_norm not in tv_plate
                and plate_norm not in fname_norm
            ):
                continue

        if raw_q:
            hay_text = " ".join(
                p
                for p in (
                    ten.vehicle_no if ten else "",
                    tv.vehicle_no if tv else "",
                    ten.customer_name if ten else "",
                    cust.canonical_name if cust else "",
                    uf.original_filename or "",
                    sess.policy_number or "",
                    sess.quotation_ref or "",
                    sess.detected_company or "",
                )
                if p
            ).lower()
            hay_norm = _norm_alnum(hay_text)
            if q_low not in hay_text and (not q_norm or q_norm not in hay_norm):
                continue

        matched_rows.append(row)

    documents, evidence_links = _build_session_document_entries(
        db,
        user,
        matched_rows,
        doc_kind=doc_kind,
        limit=capped_limit,
    )
    return {
        "count": len(documents),
        "documents": documents,
        "evidence_links": evidence_links,
    }


def enrich_pdf_links_for_rows(
    db: Session,
    user: User,
    observed_rows: list[dict[str, Any]],
    *,
    final_markdown: str = "",
    user_query: str = "",
    max_docs: int = 8,
) -> list[dict[str, str]]:
    """Attach verified Source/CoverNote/Generated PDF quick-action links for DB rows referenced in an answer."""
    if not observed_rows:
        return []

    norm_answer = _norm_alnum(final_markdown)
    low_answer = (final_markdown or "").lower()
    relevant: list[dict[str, Any]] = []
    if len(observed_rows) <= 6 or not final_markdown.strip():
        relevant = list(observed_rows)
    else:
        for r in observed_rows:
            vno = _norm_alnum(str(r.get("vehicle_no") or ""))
            cname = str(r.get("customer_name") or r.get("canonical_name") or "").strip().lower()
            if (len(vno) >= 3 and vno in norm_answer) or (len(cname) >= 4 and cname in low_answer):
                relevant.append(r)
        if not relevant:
            relevant = observed_rows[:6]

    sids: list[str] = []
    tids: list[str] = []
    for r in relevant:
        for key in ("session_id", "covernote_session_id"):
            val = _valid_uuid(r.get(key))
            if val and val not in sids:
                sids.append(val)
        tval = _valid_uuid(r.get("tenure_id"))
        if tval and tval not in tids:
            tids.append(tval)

    has_doc_intent = bool(_DOC_INTENT_RE.search(user_query or ""))
    if not has_doc_intent and len(relevant) > 4:
        return []
    if not sids and not tids:
        return []

    where_filter = []
    if sids and tids:
        where_filter.append(
            or_(
                SessionModel.id.in_(sids[:40]),
                SessionModel.tenure_id.in_(tids[:40]),
                InsuranceTenure.id.in_(tids[:40]),
            )
        )
    elif sids:
        where_filter.append(SessionModel.id.in_(sids[:40]))
    else:
        where_filter.append(or_(SessionModel.tenure_id.in_(tids[:40]), InsuranceTenure.id.in_(tids[:40])))

    rows = list(
        db.execute(
            select(SessionModel, UploadedFile, InsuranceTenure, TrackedVehicle, CustomerAccount)
            .join(UploadedFile, UploadedFile.id == SessionModel.uploaded_file_id)
            .join(QuotationDraft, QuotationDraft.id == SessionModel.draft_id)
            .outerjoin(
                InsuranceTenure,
                or_(
                    InsuranceTenure.id == SessionModel.tenure_id,
                    InsuranceTenure.covernote_session_id == SessionModel.id,
                ),
            )
            .outerjoin(TrackedVehicle, TrackedVehicle.id == SessionModel.tracked_vehicle_id)
            .outerjoin(CustomerAccount, CustomerAccount.id == SessionModel.customer_id)
            .where(
                UploadedFile.deleted_at.is_(None),
                QuotationDraft.deleted_at.is_(None),
                SessionModel.is_test.is_(False),
                *where_filter,
            )
            .order_by(SessionModel.created_at.desc())
            .limit(40)
        ).all()
    )
    if not rows:
        return []

    _docs, links = _build_session_document_entries(db, user, rows, doc_kind="all", limit=max_docs)
    return links
