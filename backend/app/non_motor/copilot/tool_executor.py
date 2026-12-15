"""Dispatch-table tool execution for the Non-Motor ReAct Copilot agent."""

from __future__ import annotations

import base64
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import fitz
from sqlalchemy import desc, or_, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.non_motor.copilot.artifact_service import create_direct_document_artifact, run_nm_sandbox_python
from app.non_motor.copilot.sql_executor import (
    NonMotorSQLGuardError,
    execute_nonmotor_readonly_sql,
    inspect_non_motor_schema,
)
from app.non_motor.copilot.threads_service import (
    create_nm_memory,
    create_nm_skill,
    delete_nm_memory,
    delete_nm_skill,
    list_nm_memories,
    list_nm_skills,
)
from app.non_motor.domain.policy_identifiers import normalize_policy_no
from app.non_motor.extraction import SLOT_LABELS
from app.non_motor.models import NonMotorSession, NonMotorSessionDocument
from app.non_motor.service import get_session_detail
from app.services.ai_fleet_gateway import get_fleet_gateway
from app.shared.gemini_parts import extract_non_thought_text
from app.storage.supabase import SupabaseStorage


@dataclass
class NmToolContext:
    db: Session
    settings: Settings
    thread_id: str
    user_id: str
    verified_links_out: list[dict[str, Any]]
    artifacts_out: list[dict[str, Any]]
    scratch_dir: Path


def _handle_db_inspect_schema(_args: dict[str, Any], ctx: NmToolContext) -> dict[str, Any]:
    return inspect_non_motor_schema(ctx.db)


def _handle_db_query(args: dict[str, Any], ctx: NmToolContext) -> dict[str, Any]:
    try:
        return execute_nonmotor_readonly_sql(
            ctx.db,
            str(args.get("sql") or ""),
            output_mode=str(args.get("output_mode") or "inline"),
            scratch_dir=ctx.scratch_dir,
            filename=str(args.get("filename") or "nm_query.json"),
        )
    except NonMotorSQLGuardError as exc:
        return {"error": str(exc)}
    except Exception as exc:
        return {"error": f"SQL error: {exc}"}


def _handle_get_session_detail(args: dict[str, Any], ctx: NmToolContext) -> dict[str, Any]:
    sid, pol = str(args.get("session_id") or "").strip(), normalize_policy_no(args.get("policy_no"))
    if not sid and pol:
        row = ctx.db.scalar(
            select(NonMotorSession).where(
                NonMotorSession.deleted_at.is_(None),
                or_(NonMotorSession.existing_policy_no_norm == pol, NonMotorSession.existing_policy_no.ilike(f"%{args.get('policy_no')}%")),
            )
        )
        sid = str(row.id) if row else ""
    if not sid:
        return {"error": "Provide a valid session_id or policy_no."}
    try:
        return get_session_detail(ctx.db, sid)
    except Exception as exc:
        return {"error": str(exc)}


def _handle_find_documents(args: dict[str, Any], ctx: NmToolContext) -> dict[str, Any]:
    q, sid = str(args.get("query") or "").strip(), str(args.get("session_id") or "").strip()
    stmt = (
        select(NonMotorSessionDocument, NonMotorSession)
        .join(NonMotorSession, NonMotorSession.id == NonMotorSessionDocument.session_id)
        .where(NonMotorSessionDocument.deleted_at.is_(None), NonMotorSession.deleted_at.is_(None))
    )
    if sid:
        stmt = stmt.where(NonMotorSession.id == sid)
    if q:
        lk = f"%{q}%"
        stmt = stmt.where(or_(NonMotorSession.title.ilike(lk), NonMotorSession.existing_policy_no.ilike(lk), NonMotorSession.insured_name.ilike(lk), NonMotorSessionDocument.original_filename.ilike(lk)))
    docs_out: list[dict[str, Any]] = []
    for doc, sess in ctx.db.execute(stmt.order_by(desc(NonMotorSessionDocument.updated_at)).limit(15)).all():
        pdf_url = f"/api/non-motor/sessions/{sess.id}/documents/{doc.slot}/pdf"
        ctx.verified_links_out.append({
            "kind": "source_pdf",
            "label": f"{sess.existing_policy_no or sess.title} · {SLOT_LABELS.get(doc.slot, doc.slot)} ({doc.original_filename})",
            "href": pdf_url, "download_href": f"{pdf_url}?download=1", "slot": doc.slot, "session_id": str(sess.id),
        })
        docs_out.append({
            "session_id": str(sess.id), "session_title": sess.title, "policy_no": sess.existing_policy_no,
            "slot": doc.slot, "filename": doc.original_filename, "page_count": doc.page_count,
            "extraction_status": doc.extraction_status, "open_url": pdf_url,
        })
    return {"count": len(docs_out), "documents": docs_out}


def _handle_inspect_pdf_pages(args: dict[str, Any], ctx: NmToolContext) -> dict[str, Any]:
    sid, slot = str(args.get("session_id") or "").strip(), str(args.get("slot") or "").strip()
    pages = [int(p) for p in (args.get("pages") or [1]) if isinstance(p, (int, float)) and int(p) >= 1][:5]
    question = str(args.get("question") or "Read all details accurately.")
    doc = ctx.db.scalar(select(NonMotorSessionDocument).where(NonMotorSessionDocument.session_id == sid, NonMotorSessionDocument.slot == slot, NonMotorSessionDocument.deleted_at.is_(None)))
    if doc is None:
        return {"error": f"No PDF uploaded in slot '{slot}' for session {sid}."}
    pdf_doc = fitz.open(stream=SupabaseStorage(ctx.settings, bucket=doc.storage_bucket).download_bytes(doc.object_key), filetype="pdf")
    parts: list[dict[str, Any]] = [{"text": f"Inspect pages {pages} of {doc.original_filename} ({SLOT_LABELS.get(slot, slot)}) and answer: {question}"}]
    try:
        mat = fitz.Matrix(2.0, 2.0)
        for p_num in pages:
            if 1 <= p_num <= pdf_doc.page_count:
                pix = pdf_doc[p_num - 1].get_pixmap(matrix=mat, alpha=False)
                parts.extend([{"text": f"[Page {p_num}]"}, {"inlineData": {"mimeType": "image/jpeg", "data": base64.b64encode(pix.tobytes("jpeg", jpg_quality=85)).decode("ascii")}}])
    finally:
        pdf_doc.close()
    vis_resp = get_fleet_gateway().execute_gemini_request(
        payload={"contents": [{"role": "user", "parts": parts}], "generationConfig": {"temperature": 0.1}},
        purpose="non_motor_copilot", filename=doc.original_filename, actor_user_id=ctx.user_id,
        timeout_seconds=60.0, max_attempts=3, max_wait_seconds=90.0,
        parse_fn=lambda d: {"text": extract_non_thought_text(d)} if extract_non_thought_text(d) else None,
    )
    return {"filename": doc.original_filename, "pages": pages, "visual_answer": (vis_resp or {}).get("text") or ""}


def _handle_create_document_artifact(args: dict[str, Any], ctx: NmToolContext) -> dict[str, Any]:
    art = create_direct_document_artifact(
        ctx.db, thread_id=ctx.thread_id, owner_user_id=ctx.user_id,
        filename=str(args.get("filename") or "report.md"), content=str(args.get("content") or ""), kind=str(args.get("kind") or "md"),
    )
    ctx.db.commit()
    ctx.artifacts_out.append(art)
    return {"created": True, "artifact": art}


def _handle_run_sandbox_python(args: dict[str, Any], ctx: NmToolContext) -> dict[str, Any]:
    staged = {f.name: f for f in ctx.scratch_dir.iterdir() if f.is_file()} if ctx.scratch_dir.exists() else {}
    res = run_nm_sandbox_python(ctx.db, thread_id=ctx.thread_id, owner_user_id=ctx.user_id, code=str(args.get("code") or ""), staged_inputs=staged)
    ctx.db.commit()
    ctx.artifacts_out.extend(res.get("artifacts") or [])
    return res


def _handle_memory_manage(args: dict[str, Any], ctx: NmToolContext) -> dict[str, Any]:
    act = str(args.get("action") or "list")
    if act == "save":
        res = create_nm_memory(ctx.db, user_id=ctx.user_id, is_admin=False, title=str(args.get("title") or "Saved Note"), content=str(args.get("content") or ""), category=str(args.get("category") or "general"), scope="personal")
        return {"saved": True, "id": res["id"]}
    if act == "delete" and args.get("memory_id"):
        try:
            delete_nm_memory(ctx.db, memory_id=str(args["memory_id"]), user_id=ctx.user_id, is_admin=False)
        except Exception:
            pass
        return {"deleted": True}
    return {"memories": list_nm_memories(ctx.db, user_id=ctx.user_id, limit=50)}


def _handle_skill_manage(args: dict[str, Any], ctx: NmToolContext) -> dict[str, Any]:
    act = str(args.get("action") or "list")
    if act == "save":
        res = create_nm_skill(ctx.db, user_id=ctx.user_id, is_admin=False, name=str(args.get("name") or "Custom Skill"), description=str(args.get("description") or ""), instructions_markdown=str(args.get("instructions_markdown") or ""), scope="personal")
        return {"saved": True, "id": res["id"], "slug": res["slug"]}
    if act == "delete" and args.get("skill_id"):
        try:
            delete_nm_skill(ctx.db, skill_id=str(args["skill_id"]), user_id=ctx.user_id, is_admin=False)
        except Exception:
            pass
        return {"deleted": True}
    return {"skills": list_nm_skills(ctx.db, user_id=ctx.user_id, limit=50)}


_NM_TOOL_HANDLERS: dict[str, Callable[[dict[str, Any], NmToolContext], dict[str, Any]]] = {
    "nm_db_inspect_schema": _handle_db_inspect_schema,
    "nm_db_query": _handle_db_query,
    "nm_get_session_detail": _handle_get_session_detail,
    "nm_find_documents": _handle_find_documents,
    "nm_inspect_pdf_pages": _handle_inspect_pdf_pages,
    "nm_create_document_artifact": _handle_create_document_artifact,
    "nm_run_sandbox_python": _handle_run_sandbox_python,
    "nm_memory_manage": _handle_memory_manage,
    "nm_skill_manage": _handle_skill_manage,
}


def execute_nm_tool(tool_name: str, args: dict[str, Any], ctx: NmToolContext) -> dict[str, Any]:
    handler = _NM_TOOL_HANDLERS.get(tool_name)
    return handler(args, ctx) if handler else {"error": f"Unknown tool: {tool_name}"}
