"""CRUD and Renewal Ledger list queries for Non-Motor sessions (`rl_nonmotor`)."""

from __future__ import annotations

from typing import Any

from sqlalchemy import desc, or_, select
from sqlalchemy.orm import Session, selectinload

from app.core.errors import AppError
from app.non_motor.domain.flexible_dates import DEFAULT_THRESHOLDS
from app.non_motor.ledger.benchmarks import load_clause_rules, load_nm_settings
from app.non_motor.models import VALID_SESSION_STATUSES, VALID_SLOTS, NonMotorSession, utcnow
from app.non_motor.sessions.serializers import serialize_session_detail, serialize_session_list_item


def get_active_session(db: Session, session_id: str) -> NonMotorSession:
    stmt = (
        select(NonMotorSession)
        .options(selectinload(NonMotorSession.documents), selectinload(NonMotorSession.warnings))
        .where(NonMotorSession.id == session_id, NonMotorSession.deleted_at.is_(None))
        .execution_options(populate_existing=True)
    )
    obj = db.scalar(stmt)
    if obj is None:
        raise AppError("Non-Motor session not found.", 404)
    return obj


_get_active_session = get_active_session


def validate_slot(slot: str) -> str:
    cleaned = (slot or "").strip().lower()
    if cleaned not in VALID_SLOTS:
        raise AppError(f"Invalid document slot '{slot}'. Expected one of {', '.join(VALID_SLOTS)}.", 400)
    return cleaned


_validate_slot = validate_slot


def _is_historical_archive_item(item: dict[str, Any]) -> bool:
    if bool(item.get("is_historical_archive")):
        return True
    return item.get("status") == "archived" and item.get("workflow_stage") != "not_renewing"


def _apply_urgency_filter(
    items: list[dict[str, Any]],
    urgency: str | None,
    thresholds: dict[str, int],
    *,
    has_query: bool = False,
) -> list[dict[str, Any]]:
    urg = (urgency or "").strip().lower()
    if urg == "not_renewing":
        return [i for i in items if i["workflow_stage"] == "not_renewing"]
    if urg == "archive":
        return [i for i in items if _is_historical_archive_item(i)]
    active = [
        i for i in items
        if i["workflow_stage"] != "not_renewing" and not _is_historical_archive_item(i)
    ]
    if not urg or urg == "all":
        if has_query:
            return active + [i for i in items if _is_historical_archive_item(i)]
        return active
    prep_d = int(thresholds.get("prepare_days", 90))
    issue_d = int(thresholds.get("issue_window_days", 60))
    urgent_d = int(thresholds.get("urgent_days", 30))
    filters = {
        "expiring_90": lambda i: i["days_until_expiry"] is not None and 0 <= i["days_until_expiry"] <= prep_d,
        "urgent_60": lambda i: i["days_until_expiry"] is not None and i["days_until_expiry"] <= issue_d,
        "urgent_30": lambda i: i["days_until_expiry"] is not None and i["days_until_expiry"] <= urgent_d,
        "open_warnings": lambda i: (i.get("open_warnings_count") or 0) > 0,
        "expired": lambda i: i["urgency"] == "expired",
        "quote_check": lambda i: i["workflow_stage"] in ("baseline_ready", "quote_uploaded"),
        "policy_check": lambda i: i["workflow_stage"] in ("quote_verified", "policy_uploaded"),
        "verified": lambda i: i["workflow_stage"] == "verified_complete",
    }
    pred = filters.get(urg)
    return [i for i in active if pred(i)] if pred else active


def _fetch_serialized_sessions(
    db: Session,
    *,
    query: str | None = None,
    stage: str | None = None,
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    stmt = (
        select(NonMotorSession)
        .options(selectinload(NonMotorSession.documents), selectinload(NonMotorSession.warnings))
        .where(NonMotorSession.deleted_at.is_(None))
    )
    q = (query or "").strip()
    if q:
        like_q = f"%{q}%"
        stmt = stmt.where(
            or_(
                NonMotorSession.title.ilike(like_q),
                NonMotorSession.policy_class.ilike(like_q),
                NonMotorSession.notes.ilike(like_q),
                NonMotorSession.existing_policy_no.ilike(like_q),
                NonMotorSession.renewal_quote_no.ilike(like_q),
                NonMotorSession.renewal_policy_no.ilike(like_q),
                NonMotorSession.insured_name.ilike(like_q),
                NonMotorSession.insurer_name.ilike(like_q),
                NonMotorSession.risk_location_short.ilike(like_q),
                NonMotorSession.piam_code.ilike(like_q),
                NonMotorSession.interested_parties.ilike(like_q),
                NonMotorSession.assigned_pic_name.ilike(like_q),
            )
        )
    if stage and stage.strip().lower() != "all":
        stmt = stmt.where(NonMotorSession.workflow_stage == stage.strip().lower())
    rows = db.scalars(stmt.order_by(desc(NonMotorSession.updated_at))).all()
    next_rows = db.execute(
        select(NonMotorSession.previous_session_id, NonMotorSession.id).where(
            NonMotorSession.deleted_at.is_(None),
            NonMotorSession.previous_session_id.is_not(None),
        )
    ).all()
    next_map = {str(prev_id): str(sid) for prev_id, sid in next_rows if prev_id}
    thresholds = (load_nm_settings(db)).get("renewal_thresholds") or DEFAULT_THRESHOLDS
    items = [serialize_session_list_item(r, thresholds=thresholds, next_session_id=next_map.get(str(r.id))) for r in rows]
    return items, thresholds


def list_sessions(
    db: Session,
    *,
    query: str | None = None,
    urgency: str | None = None,
    stage: str | None = None,
) -> list[dict[str, Any]]:
    q = (query or "").strip()
    items, thresholds = _fetch_serialized_sessions(db, query=query, stage=stage)
    if stage and stage.strip().lower() == "not_renewing" and not urgency:
        return items
    return _apply_urgency_filter(items, urgency, thresholds, has_query=bool(q))


def list_sessions_ledger(
    db: Session,
    *,
    query: str | None = None,
    urgency: str | None = None,
    stage: str | None = None,
) -> dict[str, Any]:
    q_clean = (query or "").strip()
    all_items, thresholds = _fetch_serialized_sessions(db, query=query, stage=None)
    if stage and stage.strip().lower() != "all":
        stage_norm = stage.strip().lower()
        stage_items = [i for i in all_items if (i.get("workflow_stage") or "").lower() == stage_norm]
    else:
        stage_items = all_items

    active_items = [
        i for i in all_items
        if i["workflow_stage"] != "not_renewing" and not _is_historical_archive_item(i)
    ]
    archive_items = [i for i in all_items if _is_historical_archive_item(i)]
    not_renewing_items = [i for i in all_items if i["workflow_stage"] == "not_renewing"]

    if stage and stage.strip().lower() == "not_renewing" and not urgency:
        filtered = stage_items
    else:
        filtered = _apply_urgency_filter(stage_items, urgency, thresholds, has_query=bool(q_clean))

    prep_d = int(thresholds.get("prepare_days", 90))
    issue_d = int(thresholds.get("issue_window_days", 60))
    urgent_d = int(thresholds.get("urgent_days", 30))
    counts = {
        "all": len(active_items),
        "expiring_90": sum(1 for i in active_items if i["days_until_expiry"] is not None and 0 <= i["days_until_expiry"] <= prep_d),
        "urgent_60": sum(1 for i in active_items if i["days_until_expiry"] is not None and i["days_until_expiry"] <= issue_d),
        "urgent_30": sum(1 for i in active_items if i["days_until_expiry"] is not None and i["days_until_expiry"] <= urgent_d),
        "open_warnings": sum(1 for i in active_items if (i.get("open_warnings_count") or 0) > 0),
        "quote_check": sum(1 for i in active_items if i["workflow_stage"] in ("baseline_ready", "quote_uploaded")),
        "policy_check": sum(1 for i in active_items if i["workflow_stage"] in ("quote_verified", "policy_uploaded")),
        "verified": sum(1 for i in active_items if i["workflow_stage"] == "verified_complete"),
        "archive": len(archive_items),
        "not_renewing": len(not_renewing_items),
    }
    return {"sessions": filtered, "counts": counts, "thresholds": thresholds}


def _match_studio_class_slug(db: Session, policy_class: str | None) -> str | None:
    """Match a human policy class label against active Studio classes (no regex)."""
    raw = (policy_class or "").strip().lower()
    if not raw:
        return None
    from app.non_motor.studio.studio_service import list_studio_classes

    def _tokens(txt: str) -> set[str]:
        cleaned = "".join(ch if ch.isalnum() else " " for ch in txt.lower())
        return {t for t in cleaned.split() if len(t) >= 2 and t not in ("and", "of", "the", "for")}

    classes = [c for c in list_studio_classes(db) if c.get("is_active", True)]
    raw_norm = " ".join("".join(ch if ch.isalnum() else " " for ch in raw).split())
    for c in classes:
        slug = str(c.get("slug") or "").strip().lower()
        name = str(c.get("name") or "").strip().lower()
        if raw == slug or raw == name or raw_norm == " ".join(slug.split("_")):
            return slug
    raw_tokens = _tokens(raw)
    if not raw_tokens:
        return None
    best_slug: str | None = None
    best_score = 0
    for c in classes:
        slug = str(c.get("slug") or "").strip().lower()
        cand_tokens = _tokens(f"{c.get('name') or ''} {slug.replace('_', ' ')}")
        overlap = len(raw_tokens & cand_tokens)
        if overlap > best_score:
            best_score = overlap
            best_slug = slug
    return best_slug if best_score > 0 else None


def create_session(
    db: Session,
    *,
    title: str | None,
    policy_class: str | None,
    notes: str | None,
    user_id: str | None,
    user_email: str | None,
    client_id: str | None = None,
    client_name: str | None = None,
) -> dict[str, Any]:
    from app.non_motor.clients.client_portfolio_service import find_or_create_client, find_or_create_program
    from app.non_motor.models import NonMotorClient

    clean_class = (policy_class or "").strip()[:80] or None
    matched_slug = _match_studio_class_slug(db, clean_class)

    linked_client: NonMotorClient | None = None
    clean_client_id = (client_id or "").strip() or None
    clean_client_name = (client_name or "").strip() or None
    if clean_client_id:
        linked_client = db.scalar(
            select(NonMotorClient).where(
                NonMotorClient.id == clean_client_id,
                NonMotorClient.deleted_at.is_(None),
            )
        )
        if linked_client is None:
            raise AppError("Selected client account was not found.", 404)
    elif clean_client_name:
        linked_client, _ = find_or_create_client(db, display_name=clean_client_name)

    clean_title = (title or "").strip()[:200]
    if not clean_title and linked_client is not None:
        clean_title = (
            f"{linked_client.display_name} — {clean_class}" if clean_class else linked_client.display_name
        )[:200]
    if not clean_title:
        clean_title = "Untitled Session"

    program_id: str | None = None
    if linked_client is not None:
        prog, _ = find_or_create_program(
            db,
            client_id=str(linked_client.id),
            class_slug=(matched_slug or clean_class),
            master_policy_no_norm=None,
            insurer_name=None,
            risk_location_short=None,
            fallback_name=(clean_class or clean_title),
        )
        program_id = str(prog.id)

    session_obj = NonMotorSession(
        title=clean_title,
        policy_class=clean_class,
        class_ids=[matched_slug] if matched_slug else [],
        client_id=str(linked_client.id) if linked_client is not None else None,
        program_id=program_id,
        insured_name=linked_client.display_name[:255] if linked_client is not None else None,
        notes=(notes or "").strip(),
        status="draft",
        comparison_status="idle",
        created_by_user_id=user_id,
        created_by_email=user_email,
    )
    db.add(session_obj)
    db.commit()
    db.refresh(session_obj)
    return get_session_detail(db, str(session_obj.id))


def get_session_detail(db: Session, session_id: str) -> dict[str, Any]:
    from app.non_motor.studio.auto_learning_service import load_approved_equivalences
    from app.non_motor.studio.studio_patterns_service import list_insurer_profiles
    from app.non_motor.studio.studio_service import list_studio_classes
    from app.non_motor.studio.template_resolver import resolve_blueprint_from_loaded_classes

    sess = get_active_session(db, session_id)
    rules = load_clause_rules(db)
    thresholds = (load_nm_settings(db)).get("renewal_thresholds") or DEFAULT_THRESHOLDS
    next_id = db.scalar(
        select(NonMotorSession.id)
        .where(NonMotorSession.previous_session_id == session_id, NonMotorSession.deleted_at.is_(None))
        .limit(1)
    )
    loaded_classes = list_studio_classes(db)
    available_classes = [
        {"id": c["id"], "slug": c["slug"], "name": c["name"], "category_group": c["category_group"]}
        for c in loaded_classes
        if c.get("is_active", True)
    ]
    class_ids = list(getattr(sess, "class_ids", None) or [])
    blueprint = resolve_blueprint_from_loaded_classes(loaded_classes, class_ids) if class_ids else None
    active_cls_uuids = [str(c["id"]) for c in ((blueprint or {}).get("classes") or []) if c.get("id")]
    equivalences = load_approved_equivalences(db, class_ids=active_cls_uuids or None)
    return serialize_session_detail(
        sess,
        clause_rules=rules,
        thresholds=thresholds,
        next_session_id=str(next_id) if next_id else None,
        blueprint=blueprint,
        available_classes=available_classes,
        learned_equivalences=equivalences,
        insurer_profiles=list_insurer_profiles(db),
    )


def update_session(
    db: Session,
    session_id: str,
    *,
    title: str | None = None,
    policy_class: str | None = None,
    notes: str | None = None,
    status: str | None = None,
    clear_policy_class: bool = False,
) -> dict[str, Any]:
    session_obj = get_active_session(db, session_id)
    if title is not None:
        clean_title = title.strip()[:200]
        if not clean_title:
            raise AppError("Session title cannot be empty.", 400)
        session_obj.title = clean_title
    if clear_policy_class:
        session_obj.policy_class = None
    elif policy_class is not None:
        session_obj.policy_class = policy_class.strip()[:80] or None
    if notes is not None:
        session_obj.notes = notes
    if status is not None:
        clean_status = status.strip().lower()
        if clean_status not in VALID_SESSION_STATUSES:
            raise AppError("Invalid session status.", 400)
        session_obj.status = clean_status
    session_obj.updated_at = utcnow()
    db.commit()
    return get_session_detail(db, session_id)


def delete_session(db: Session, session_id: str) -> dict[str, Any]:
    session_obj = get_active_session(db, session_id)
    now = utcnow()
    session_obj.deleted_at = now
    for doc in session_obj.documents or []:
        if doc.deleted_at is None:
            doc.deleted_at = now
            doc.delete_reason = "session_deleted"
    db.commit()
    return {"ok": True, "id": str(session_obj.id)}
