"""Isolated Non-Motor Copilot HTTP & SSE Streaming Router (`rl_nonmotor`)."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, Query
from fastapi.responses import FileResponse, HTMLResponse, Response, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.api.deps import (
    AuthContext,
    current_auth,
    require_nonmotor_operator,
    require_nonmotor_portal_user,
    settings_dep,
)
from app.auth.rbac import has_portal_admin
from app.core.config import Settings
from app.core.errors import AppError
from app.non_motor.copilot import (
    cancel_nm_stream,
    create_nm_memory,
    create_nm_skill,
    create_nm_thread,
    delete_nm_memory,
    delete_nm_skill,
    delete_nm_thread,
    get_nm_copilot_status,
    get_nm_thread_detail,
    list_nm_memories,
    list_nm_skills,
    list_nm_threads,
    render_markdown_document_html,
    resolve_nm_artifact_path,
    stream_nonmotor_copilot_turn,
)
from app.non_motor.db import get_nonmotor_db
from app.non_motor.models import NonMotorCopilotArtifact, NonMotorCopilotThread

copilot_router = APIRouter(
    prefix="/copilot",
    tags=["non-motor-copilot"],
    dependencies=[Depends(require_nonmotor_portal_user)],
)


class NmThreadCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str | None = Field(default=None, max_length=200)
    linked_session_id: str | None = Field(default=None, max_length=64)


class NmChatStreamRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    thread_id: str = Field(..., min_length=1, max_length=64)
    query: str = Field(..., min_length=1, max_length=16000)
    page_context: dict[str, Any] | None = None
    enable_web_research: bool = False


class NmMemoryCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(..., min_length=1, max_length=180)
    content: str = Field(..., min_length=1, max_length=8000)
    category: str = Field(default="general", max_length=60)
    scope: str = Field(default="global", max_length=16)


class NmSkillCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(..., min_length=1, max_length=160)
    description: str = Field(default="", max_length=1000)
    instructions_markdown: str = Field(..., min_length=1, max_length=12000)
    scope: str = Field(default="global", max_length=16)


def _authorize_artifact(auth: AuthContext, db: Session, artifact_id: str) -> NonMotorCopilotArtifact:
    art = db.get(NonMotorCopilotArtifact, artifact_id)
    if art is None:
        raise AppError("Artifact not found.", 404)
    if has_portal_admin(auth.user, "non_motor"):
        return art
    thread = db.get(NonMotorCopilotThread, art.thread_id) if art.thread_id else None
    owner_id = str(thread.user_id) if thread is not None else str(art.owner_user_id)
    if owner_id != str(auth.user.id) or str(art.owner_user_id) != str(auth.user.id):
        raise AppError("Permission denied for this Non-Motor artifact.", 403)
    return art


@copilot_router.get("/status")
def nm_copilot_status(_auth: AuthContext = Depends(current_auth)) -> dict[str, Any]:
    return get_nm_copilot_status()


@copilot_router.get("/threads")
def nm_copilot_threads_list(
    linked_session_id: str | None = Query(default=None, max_length=64),
    auth: AuthContext = Depends(current_auth),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    return {"threads": list_nm_threads(db, user_id=str(auth.user.id), linked_session_id=linked_session_id)}


@copilot_router.post("/threads")
def nm_copilot_thread_create(
    payload: NmThreadCreateRequest,
    op: Any = Depends(require_nonmotor_operator),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    return {"thread": create_nm_thread(db, user_id=str(op.id), user_email=op.email, title=payload.title, linked_session_id=payload.linked_session_id)}


@copilot_router.get("/threads/{thread_id}")
def nm_copilot_thread_get(thread_id: str, auth: AuthContext = Depends(current_auth), db: Session = Depends(get_nonmotor_db)) -> dict[str, Any]:
    return get_nm_thread_detail(db, thread_id=thread_id, user_id=str(auth.user.id))


@copilot_router.delete("/threads/{thread_id}")
def nm_copilot_thread_delete(thread_id: str, op: Any = Depends(require_nonmotor_operator), db: Session = Depends(get_nonmotor_db)) -> dict[str, Any]:
    return delete_nm_thread(db, thread_id=thread_id, user_id=str(op.id))


@copilot_router.post("/threads/{thread_id}/cancel")
def nm_copilot_thread_cancel(thread_id: str, op: Any = Depends(require_nonmotor_operator), db: Session = Depends(get_nonmotor_db)) -> dict[str, Any]:
    thread = db.get(NonMotorCopilotThread, thread_id)
    if thread is None or thread.deleted_at is not None:
        raise AppError("Thread not found.", 404)
    if str(thread.user_id) != str(op.id) and not has_portal_admin(op, "non_motor"):
        raise AppError("Permission denied.", 403)
    return {"ok": True, "cancelled": cancel_nm_stream(str(op.id), thread_id=thread_id)}


@copilot_router.post("/streams/cancel")
def nm_copilot_cancel_stream(op: Any = Depends(require_nonmotor_operator)) -> dict[str, Any]:
    return {"ok": True, "cancelled": cancel_nm_stream(str(op.id))}


@copilot_router.post("/chat/stream")
def nm_copilot_chat_stream(payload: NmChatStreamRequest, op: Any = Depends(require_nonmotor_operator), settings: Settings = Depends(settings_dep)) -> StreamingResponse:
    def _event_gen():
        for evt in stream_nonmotor_copilot_turn(
            settings, thread_id=payload.thread_id, user_id=str(op.id), user_email=op.email,
            query=payload.query, page_context=payload.page_context, enable_web_research=payload.enable_web_research,
        ):
            yield f"data: {json.dumps(evt, ensure_ascii=False, default=str)}\n\n"

    return StreamingResponse(_event_gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"})


@copilot_router.get("/artifacts/{artifact_id}/download")
def nm_copilot_artifact_download(artifact_id: str, auth: AuthContext = Depends(current_auth), db: Session = Depends(get_nonmotor_db)):
    art = _authorize_artifact(auth, db, artifact_id)
    file_path = resolve_nm_artifact_path(art)
    if not file_path:
        raise AppError("Artifact file is no longer available.", 404)
    return FileResponse(path=str(file_path), media_type=art.mime_type, filename=art.filename)


@copilot_router.get("/artifacts/{artifact_id}/preview")
def nm_copilot_artifact_preview(artifact_id: str, raw: bool = Query(default=False), auth: AuthContext = Depends(current_auth), db: Session = Depends(get_nonmotor_db)):
    art = _authorize_artifact(auth, db, artifact_id)
    file_path = resolve_nm_artifact_path(art)
    if not file_path:
        raise AppError("Artifact file is no longer available.", 404)
    kind = (art.kind or "").lower()
    if kind in {"png", "svg", "pdf"}:
        return FileResponse(path=str(file_path), media_type=art.mime_type, headers={"Content-Disposition": f'inline; filename="{art.filename}"'})
    if kind == "md" and not raw:
        md_text = file_path.read_text(encoding="utf-8", errors="replace")
        return HTMLResponse(content=render_markdown_document_html(title=art.filename, markdown_text=md_text, download_url=f"/api/non-motor/copilot/artifacts/{art.id}/download"))
    if kind == "html":
        return Response(content=file_path.read_bytes(), media_type="text/html; charset=utf-8", headers={"Content-Security-Policy": "sandbox allow-scripts; default-src 'self' 'unsafe-inline' data:", "X-Content-Type-Options": "nosniff"})
    return {"id": str(art.id), "kind": art.kind, "filename": art.filename, "preview": art.preview_json or {}}


@copilot_router.get("/memories")
def nm_copilot_memories_list(auth: AuthContext = Depends(current_auth), db: Session = Depends(get_nonmotor_db)) -> dict[str, Any]:
    return {"memories": list_nm_memories(db, user_id=str(auth.user.id))}


@copilot_router.post("/memories")
def nm_copilot_memories_create(payload: NmMemoryCreateRequest, op: Any = Depends(require_nonmotor_operator), db: Session = Depends(get_nonmotor_db)) -> dict[str, Any]:
    return create_nm_memory(db, user_id=str(op.id), is_admin=has_portal_admin(op, "non_motor"), title=payload.title, content=payload.content, category=payload.category, scope=payload.scope)


@copilot_router.delete("/memories/{memory_id}")
def nm_copilot_memories_delete(memory_id: str, op: Any = Depends(require_nonmotor_operator), db: Session = Depends(get_nonmotor_db)) -> dict[str, Any]:
    return delete_nm_memory(db, memory_id=memory_id, user_id=str(op.id), is_admin=has_portal_admin(op, "non_motor"))


@copilot_router.get("/skills")
def nm_copilot_skills_list(auth: AuthContext = Depends(current_auth), db: Session = Depends(get_nonmotor_db)) -> dict[str, Any]:
    return {"skills": list_nm_skills(db, user_id=str(auth.user.id))}


@copilot_router.post("/skills")
def nm_copilot_skills_create(payload: NmSkillCreateRequest, op: Any = Depends(require_nonmotor_operator), db: Session = Depends(get_nonmotor_db)) -> dict[str, Any]:
    return create_nm_skill(db, user_id=str(op.id), is_admin=has_portal_admin(op, "non_motor"), name=payload.name, description=payload.description, instructions_markdown=payload.instructions_markdown, scope=payload.scope)


@copilot_router.delete("/skills/{skill_id}")
def nm_copilot_skills_delete(skill_id: str, op: Any = Depends(require_nonmotor_operator), db: Session = Depends(get_nonmotor_db)) -> dict[str, Any]:
    return delete_nm_skill(db, skill_id=skill_id, user_id=str(op.id), is_admin=has_portal_admin(op, "non_motor"))
