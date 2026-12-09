"""Persistent Copilot Brain Service (Cross-Thread Memories & Reusable Skills)."""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy import desc, or_, select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.core.errors import AppError
from app.models.enums import Role
from app.models.tables import AppSetting, AuditEvent, CopilotMemory, CopilotSkill, User

_ADMIN_ROLES = {Role.DEV.value, Role.ADMIN.value}


def _is_admin(user: User) -> bool:
    return (user.role or "").lower() in _ADMIN_ROLES


def _slugify_skill(raw: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", (raw or "").strip().lower()).strip("-")
    return (cleaned[:96] or "custom-skill")


def _clean_tags(raw: Any) -> list[str]:
    if not isinstance(raw, list):
        return []
    out: list[str] = []
    seen: set[str] = set()
    for item in raw:
        val = str(item or "").strip()[:48]
        if val and val.lower() not in seen:
            seen.add(val.lower())
            out.append(val)
    return out[:20]


def serialize_memory(m: CopilotMemory) -> dict[str, Any]:
    return {
        "id": str(m.id),
        "scope": m.scope,
        "owner_user_id": str(m.owner_user_id) if m.owner_user_id else None,
        "category": m.category,
        "title": m.title,
        "content": m.content,
        "tags": list(m.tags_json or []),
        "is_active": bool(m.is_active),
        "created_at": m.created_at.isoformat() if m.created_at else None,
        "updated_at": m.updated_at.isoformat() if m.updated_at else None,
    }


def serialize_skill(s: CopilotSkill) -> dict[str, Any]:
    return {
        "id": str(s.id),
        "scope": s.scope,
        "owner_user_id": str(s.owner_user_id) if s.owner_user_id else None,
        "slug": s.slug,
        "name": s.name,
        "description": s.description,
        "instructions_markdown": s.instructions_markdown,
        "trigger_hints": list(s.trigger_hints_json or []),
        "is_active": bool(s.is_active),
        "created_at": s.created_at.isoformat() if s.created_at else None,
        "updated_at": s.updated_at.isoformat() if s.updated_at else None,
    }


def list_memories(
    db: Session,
    user: User,
    *,
    scope: str | None = None,
    category: str | None = None,
    search: str | None = None,
    include_inactive: bool = False,
) -> list[dict[str, Any]]:
    stmt = select(CopilotMemory)
    if not include_inactive:
        stmt = stmt.where(CopilotMemory.is_active.is_(True))
    if scope == "global":
        stmt = stmt.where(CopilotMemory.scope == "global")
    elif scope == "user":
        stmt = stmt.where(CopilotMemory.scope == "user", CopilotMemory.owner_user_id == str(user.id))
    else:
        stmt = stmt.where(
            or_(
                CopilotMemory.scope == "global",
                CopilotMemory.owner_user_id == str(user.id),
            )
        )
    if category and category.strip() and category.strip().lower() != "all":
        stmt = stmt.where(CopilotMemory.category == category.strip()[:60])
    if search and search.strip():
        q = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                CopilotMemory.title.ilike(q),
                CopilotMemory.content.ilike(q),
                CopilotMemory.category.ilike(q),
            )
        )
    rows = list(db.scalars(stmt.order_by(desc(CopilotMemory.updated_at)).limit(200)).all())
    return [serialize_memory(m) for m in rows]


def save_memory(
    db: Session,
    user: User,
    *,
    title: str,
    content: str,
    category: str = "general",
    scope: str = "user",
    tags: list[str] | None = None,
    memory_id: str | None = None,
    is_active: bool | None = None,
) -> dict[str, Any]:
    clean_scope = "global" if (scope or "user").strip().lower() == "global" else "user"
    if clean_scope == "global" and not _is_admin(user):
        raise AppError("Only Admin or Dev can create or update global workspace memories.", 403)

    clean_title = (title or "").strip()[:180]
    clean_content = (content or "").strip()[:20_000]
    if not clean_title or not clean_content:
        raise AppError("Memory title and content are required.", 422)
    clean_cat = (category or "general").strip().lower()[:60] or "general"

    mem: CopilotMemory | None = None
    if memory_id:
        mem = db.get(CopilotMemory, memory_id)
        if not mem:
            raise AppError("Memory not found.", 404)
        is_owner = mem.owner_user_id == str(user.id)
        if mem.scope == "global" and not _is_admin(user):
            raise AppError("Only Admin or Dev can modify global memories.", 403)
        if mem.scope == "user" and not is_owner and not _is_admin(user):
            raise AppError("Memory not found.", 404)
        mem.title = clean_title
        mem.content = clean_content
        mem.category = clean_cat
        mem.scope = clean_scope
        mem.owner_user_id = None if clean_scope == "global" else (mem.owner_user_id or str(user.id))
        if tags is not None:
            mem.tags_json = _clean_tags(tags)
            flag_modified(mem, "tags_json")
        if is_active is not None:
            mem.is_active = bool(is_active)
        action = "copilot.memory.update"
    else:
        mem = CopilotMemory(
            scope=clean_scope,
            owner_user_id=None if clean_scope == "global" else str(user.id),
            created_by_user_id=str(user.id),
            category=clean_cat,
            title=clean_title,
            content=clean_content,
            tags_json=_clean_tags(tags or []),
            is_active=True if is_active is None else bool(is_active),
        )
        db.add(mem)
        db.flush()
        action = "copilot.memory.create"

    db.add(
        AuditEvent(
            actor_id=str(user.id),
            action=action,
            entity_type="copilot_memories",
            entity_id=str(mem.id),
            details={"scope": mem.scope, "category": mem.category, "title": mem.title},
        )
    )
    db.commit()
    db.refresh(mem)
    return serialize_memory(mem)


def delete_memory(db: Session, user: User, memory_id: str) -> dict[str, Any]:
    mem = db.get(CopilotMemory, memory_id)
    if not mem:
        raise AppError("Memory not found.", 404)
    if mem.scope == "global" and not _is_admin(user):
        raise AppError("Only Admin or Dev can delete global memories.", 403)
    if mem.scope == "user" and mem.owner_user_id != str(user.id) and not _is_admin(user):
        raise AppError("Memory not found.", 404)
    mem.is_active = False
    db.add(
        AuditEvent(
            actor_id=str(user.id),
            action="copilot.memory.delete",
            entity_type="copilot_memories",
            entity_id=str(mem.id),
            details={"scope": mem.scope, "title": mem.title},
        )
    )
    db.commit()
    return {"ok": True, "id": str(mem.id)}


def list_skills(
    db: Session,
    user: User,
    *,
    scope: str | None = None,
    search: str | None = None,
    include_inactive: bool = False,
) -> list[dict[str, Any]]:
    stmt = select(CopilotSkill)
    if not include_inactive:
        stmt = stmt.where(CopilotSkill.is_active.is_(True))
    if scope == "global":
        stmt = stmt.where(CopilotSkill.scope == "global")
    elif scope == "user":
        stmt = stmt.where(CopilotSkill.scope == "user", CopilotSkill.owner_user_id == str(user.id))
    else:
        stmt = stmt.where(
            or_(
                CopilotSkill.scope == "global",
                CopilotSkill.owner_user_id == str(user.id),
            )
        )
    if search and search.strip():
        q = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                CopilotSkill.slug.ilike(q),
                CopilotSkill.name.ilike(q),
                CopilotSkill.description.ilike(q),
            )
        )
    rows = list(db.scalars(stmt.order_by(desc(CopilotSkill.updated_at)).limit(200)).all())
    return [serialize_skill(s) for s in rows]


def get_skill_by_slug_or_id(db: Session, user: User, identifier: str) -> dict[str, Any] | None:
    ident = (identifier or "").strip()
    if not ident:
        return None
    skill = db.scalar(
        select(CopilotSkill).where(
            CopilotSkill.is_active.is_(True),
            or_(CopilotSkill.scope == "global", CopilotSkill.owner_user_id == str(user.id)),
            or_(CopilotSkill.id == ident, CopilotSkill.slug == ident.lower()),
        )
    )
    return serialize_skill(skill) if skill else None


def save_skill(
    db: Session,
    user: User,
    *,
    name: str,
    instructions_markdown: str,
    description: str = "",
    slug: str | None = None,
    trigger_hints: list[str] | None = None,
    scope: str = "user",
    skill_id: str | None = None,
    is_active: bool | None = None,
) -> dict[str, Any]:
    clean_scope = "global" if (scope or "user").strip().lower() == "global" else "user"
    if clean_scope == "global" and not _is_admin(user):
        raise AppError("Only Admin or Dev can create or update global skills.", 403)

    clean_name = (name or "").strip()[:180]
    clean_inst = (instructions_markdown or "").strip()[:40_000]
    if not clean_name or not clean_inst:
        raise AppError("Skill name and instructions are required.", 422)
    clean_slug = _slugify_skill(slug or clean_name)
    clean_desc = (description or "").strip()[:1000]

    skill: CopilotSkill | None = None
    if skill_id:
        skill = db.get(CopilotSkill, skill_id)
        if not skill:
            raise AppError("Skill not found.", 404)
    else:
        # Upsert on matching active slug within same scope/owner for clean ergonomics
        stmt = select(CopilotSkill).where(
            CopilotSkill.slug == clean_slug,
            CopilotSkill.scope == clean_scope,
            CopilotSkill.is_active.is_(True),
        )
        if clean_scope == "user":
            stmt = stmt.where(CopilotSkill.owner_user_id == str(user.id))
        skill = db.scalar(stmt)

    if skill:
        if skill.scope == "global" and not _is_admin(user):
            raise AppError("Only Admin or Dev can modify global skills.", 403)
        if skill.scope == "user" and skill.owner_user_id != str(user.id) and not _is_admin(user):
            raise AppError("Skill not found.", 404)
        skill.slug = clean_slug
        skill.name = clean_name
        skill.description = clean_desc
        skill.instructions_markdown = clean_inst
        skill.scope = clean_scope
        skill.owner_user_id = None if clean_scope == "global" else (skill.owner_user_id or str(user.id))
        if trigger_hints is not None:
            skill.trigger_hints_json = _clean_tags(trigger_hints)
            flag_modified(skill, "trigger_hints_json")
        if is_active is not None:
            skill.is_active = bool(is_active)
        action = "copilot.skill.update"
    else:
        skill = CopilotSkill(
            scope=clean_scope,
            owner_user_id=None if clean_scope == "global" else str(user.id),
            created_by_user_id=str(user.id),
            slug=clean_slug,
            name=clean_name,
            description=clean_desc,
            instructions_markdown=clean_inst,
            trigger_hints_json=_clean_tags(trigger_hints or []),
            is_active=True if is_active is None else bool(is_active),
        )
        db.add(skill)
        db.flush()
        action = "copilot.skill.create"

    db.add(
        AuditEvent(
            actor_id=str(user.id),
            action=action,
            entity_type="copilot_skills",
            entity_id=str(skill.id),
            details={"scope": skill.scope, "slug": skill.slug, "name": skill.name},
        )
    )
    db.commit()
    db.refresh(skill)
    return serialize_skill(skill)


def delete_skill(db: Session, user: User, skill_id: str) -> dict[str, Any]:
    skill = db.get(CopilotSkill, skill_id)
    if not skill:
        raise AppError("Skill not found.", 404)
    if skill.scope == "global" and not _is_admin(user):
        raise AppError("Only Admin or Dev can delete global skills.", 403)
    if skill.scope == "user" and skill.owner_user_id != str(user.id) and not _is_admin(user):
        raise AppError("Skill not found.", 404)
    skill.is_active = False
    db.add(
        AuditEvent(
            actor_id=str(user.id),
            action="copilot.skill.delete",
            entity_type="copilot_skills",
            entity_id=str(skill.id),
            details={"scope": skill.scope, "slug": skill.slug},
        )
    )
    db.commit()
    return {"ok": True, "id": str(skill.id)}


def build_brain_context_block(db: Session, user: User, query_text: str = "") -> str:
    """Build compact persistent memory + active skills prompt context for every Copilot turn."""
    sections: list[str] = []

    custom_setting = db.get(AppSetting, "copilot_system_instructions")
    if custom_setting and isinstance(custom_setting.value, dict):
        custom_txt = str(custom_setting.value.get("text") or "").strip()
        if custom_txt:
            sections.append(f"### WORKSPACE CUSTOM COPILOT INSTRUCTIONS\n{custom_txt[:4000]}")

    memories = list(
        db.scalars(
            select(CopilotMemory)
            .where(
                CopilotMemory.is_active.is_(True),
                or_(CopilotMemory.scope == "global", CopilotMemory.owner_user_id == str(user.id)),
            )
            .order_by(desc(CopilotMemory.updated_at))
            .limit(40)
        ).all()
    )
    if memories:
        mem_lines = ["### PERSISTENT BRAIN MEMORIES (auto-loaded across all chats)"]
        for m in memories:
            tag_str = f" [tags: {', '.join(m.tags_json)}]" if m.tags_json else ""
            snippet = (m.content or "").strip().replace("\n", " ")[:450]
            mem_lines.append(f"- [{m.scope}/{m.category}] **{m.title}** (id:`{m.id}`){tag_str}: {snippet}")
        sections.append("\n".join(mem_lines))

    skills = list(
        db.scalars(
            select(CopilotSkill)
            .where(
                CopilotSkill.is_active.is_(True),
                or_(CopilotSkill.scope == "global", CopilotSkill.owner_user_id == str(user.id)),
            )
            .order_by(desc(CopilotSkill.updated_at))
            .limit(50)
        ).all()
    )
    if skills:
        q_low = (query_text or "").lower()
        idx_lines = ["### LEARNED COPILOT SKILLS (call `skill_manage(action='get', slug=...)` for full instructions)"]
        matched: list[CopilotSkill] = []
        for s in skills:
            hints = ", ".join(s.trigger_hints_json or [])
            idx_lines.append(f"- `{s.slug}` ({s.scope}): {s.name} — {s.description[:180]}" + (f" [triggers: {hints}]" if hints else ""))
            hit = (
                s.slug.lower() in q_low
                or s.name.lower() in q_low
                or any(str(h).lower() in q_low for h in (s.trigger_hints_json or []) if h)
            )
            if hit and len(matched) < 3:
                matched.append(s)
        sections.append("\n".join(idx_lines))
        if matched:
            active_lines = ["### AUTO-ACTIVATED SKILL INSTRUCTIONS FOR THIS TURN"]
            for s in matched:
                active_lines.append(f"#### Skill `{s.slug}` — {s.name}\n{(s.instructions_markdown or '')[:4000]}")
            sections.append("\n".join(active_lines))

    return "\n\n".join(sections)
