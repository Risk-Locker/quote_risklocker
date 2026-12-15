"""Non-Motor Copilot threads, messages, Brain memories, skills CRUD & reserve status."""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy import desc, or_, select
from sqlalchemy.orm import Session, selectinload

from app.core.errors import AppError
from app.non_motor.models import (
    NonMotorCopilotMemory,
    NonMotorCopilotMessage,
    NonMotorCopilotSkill,
    NonMotorCopilotThread,
    utcnow,
)
from app.services.ai_fleet_gateway import get_fleet_gateway


def serialize_thread(t: NonMotorCopilotThread) -> dict[str, Any]:
    return {
        "id": str(t.id),
        "user_id": str(t.user_id),
        "user_email": t.user_email,
        "title": t.title,
        "linked_session_id": str(t.linked_session_id) if t.linked_session_id else None,
        "created_at": t.created_at.isoformat() if t.created_at else None,
        "updated_at": t.updated_at.isoformat() if t.updated_at else None,
    }


def serialize_message(m: NonMotorCopilotMessage) -> dict[str, Any]:
    return {
        "id": str(m.id),
        "thread_id": str(m.thread_id),
        "role": m.role,
        "content_markdown": m.content_markdown,
        "tool_trace": m.tool_trace or [],
        "verified_links": m.verified_links or [],
        "artifacts": m.artifacts_json or [],
        "model_used": m.model_used,
        "total_tokens": int(m.total_tokens or 0),
        "feedback": m.feedback,
        "created_at": m.created_at.isoformat() if m.created_at else None,
    }


def list_nm_threads(db: Session, *, user_id: str, linked_session_id: str | None = None) -> list[dict[str, Any]]:
    stmt = select(NonMotorCopilotThread).where(
        NonMotorCopilotThread.user_id == str(user_id),
        NonMotorCopilotThread.deleted_at.is_(None),
    )
    if linked_session_id:
        stmt = stmt.where(NonMotorCopilotThread.linked_session_id == linked_session_id)
    stmt = stmt.order_by(desc(NonMotorCopilotThread.updated_at)).limit(80)
    return [serialize_thread(t) for t in db.scalars(stmt).all()]


def create_nm_thread(
    db: Session,
    *,
    user_id: str,
    user_email: str | None,
    title: str | None = None,
    linked_session_id: str | None = None,
) -> dict[str, Any]:
    t = NonMotorCopilotThread(
        user_id=str(user_id),
        user_email=user_email,
        title=(title or "").strip()[:200] or "New Non-Motor Chat",
        linked_session_id=linked_session_id or None,
    )
    db.add(t)
    db.commit()
    db.refresh(t)
    return serialize_thread(t)


def get_nm_thread_detail(db: Session, *, thread_id: str, user_id: str) -> dict[str, Any]:
    t = db.scalar(
        select(NonMotorCopilotThread)
        .options(selectinload(NonMotorCopilotThread.messages))
        .where(
            NonMotorCopilotThread.id == thread_id,
            NonMotorCopilotThread.user_id == str(user_id),
            NonMotorCopilotThread.deleted_at.is_(None),
        )
    )
    if t is None:
        raise AppError("Non-Motor Copilot thread not found.", 404)
    msgs = sorted(t.messages or [], key=lambda m: m.created_at or utcnow())
    return {"thread": serialize_thread(t), "messages": [serialize_message(m) for m in msgs]}


def delete_nm_thread(db: Session, *, thread_id: str, user_id: str) -> dict[str, Any]:
    t = db.get(NonMotorCopilotThread, thread_id)
    if t is None or t.deleted_at is not None or str(t.user_id) != str(user_id):
        raise AppError("Thread not found.", 404)
    t.deleted_at = utcnow()
    db.commit()
    return {"ok": True}


def get_nm_copilot_status() -> dict[str, Any]:
    barrels = get_fleet_gateway().get_non_motor_copilot_barrel_snapshot()
    dedicated = len({b["account_id"] for b in barrels if b.get("scope") == "non_motor_only"})
    total_rpd_rem = sum(int(b.get("rpd_remaining") or 0) for b in barrels)
    return {
        "ai_ready": bool(barrels),
        "dedicated_non_motor_keys_count": dedicated,
        "active_lanes_count": len(barrels),
        "total_rpd_remaining": total_rpd_rem,
        "barrels": barrels,
    }


def build_brain_block(db: Session, user_id: str) -> str:
    mems = list_nm_memories(db, user_id=user_id, limit=25)
    skills = list_nm_skills(db, user_id=user_id, limit=15)
    blocks: list[str] = []
    if mems:
        blocks.append("### SAVED NON-MOTOR BRAIN MEMORIES\n" + "\n".join(f"- [{m['category']}] **{m['title']}**: {m['content']}" for m in mems))
    if skills:
        blocks.append("### ACTIVE NON-MOTOR SKILLS\n" + "\n".join(f"- **{s['name']}** (`{s['slug']}`): {s['description']}\n  Instructions: {s['instructions_markdown'][:400]}" for s in skills))
    return "\n\n".join(blocks)


def list_nm_memories(db: Session, *, user_id: str, limit: int = 100) -> list[dict[str, Any]]:
    rows = db.scalars(
        select(NonMotorCopilotMemory)
        .where(
            NonMotorCopilotMemory.is_active.is_(True),
            or_(NonMotorCopilotMemory.scope == "global", NonMotorCopilotMemory.owner_user_id == str(user_id)),
        )
        .order_by(desc(NonMotorCopilotMemory.updated_at))
        .limit(limit)
    ).all()
    return [
        {"id": str(r.id), "scope": r.scope, "category": r.category, "title": r.title, "content": r.content, "updated_at": r.updated_at.isoformat() if r.updated_at else None}
        for r in rows
    ]


def create_nm_memory(db: Session, *, user_id: str, is_admin: bool, title: str, content: str, category: str, scope: str) -> dict[str, Any]:
    eff_scope = "global" if (scope != "personal" and is_admin) else "personal"
    row = NonMotorCopilotMemory(
        owner_user_id=str(user_id),
        scope=eff_scope,
        category=category.strip()[:60] or "general",
        title=title.strip()[:180],
        content=content.strip(),
        updated_at=utcnow(),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"id": str(row.id), "title": row.title, "scope": row.scope}


def delete_nm_memory(db: Session, *, memory_id: str, user_id: str, is_admin: bool) -> dict[str, Any]:
    row = db.get(NonMotorCopilotMemory, memory_id)
    if row is None:
        raise AppError("Memory not found.", 404)
    if str(row.owner_user_id) != str(user_id) and not is_admin:
        raise AppError("Permission denied.", 403)
    db.delete(row)
    db.commit()
    return {"ok": True}


def list_nm_skills(db: Session, *, user_id: str, limit: int = 100) -> list[dict[str, Any]]:
    rows = db.scalars(
        select(NonMotorCopilotSkill)
        .where(
            NonMotorCopilotSkill.is_active.is_(True),
            or_(NonMotorCopilotSkill.scope == "global", NonMotorCopilotSkill.owner_user_id == str(user_id)),
        )
        .order_by(desc(NonMotorCopilotSkill.updated_at))
        .limit(limit)
    ).all()
    return [
        {"id": str(r.id), "slug": r.slug, "name": r.name, "description": r.description, "instructions_markdown": r.instructions_markdown, "scope": r.scope, "updated_at": r.updated_at.isoformat() if r.updated_at else None}
        for r in rows
    ]


def create_nm_skill(db: Session, *, user_id: str, is_admin: bool, name: str, description: str, instructions_markdown: str, scope: str) -> dict[str, Any]:
    eff_scope = "global" if (scope != "personal" and is_admin) else "personal"
    clean_name = name.strip()[:160]
    slug = re.sub(r"[^a-z0-9]+", "-", clean_name.lower()).strip("-")[:80] or "skill"
    row = NonMotorCopilotSkill(
        owner_user_id=str(user_id),
        scope=eff_scope,
        slug=slug,
        name=clean_name,
        description=description.strip(),
        instructions_markdown=instructions_markdown.strip(),
        updated_at=utcnow(),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"id": str(row.id), "slug": row.slug, "name": row.name}


def delete_nm_skill(db: Session, *, skill_id: str, user_id: str, is_admin: bool) -> dict[str, Any]:
    row = db.get(NonMotorCopilotSkill, skill_id)
    if row is None:
        raise AppError("Skill not found.", 404)
    if str(row.owner_user_id) != str(user_id) and not is_admin:
        raise AppError("Permission denied.", 403)
    db.delete(row)
    db.commit()
    return {"ok": True}
