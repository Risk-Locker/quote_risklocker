"""Session CRUD for the session-based review workflow."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from sqlalchemy import and_, func, or_, select, String
from sqlalchemy.orm import Session, defer, joinedload, object_session

from app.core.cache import _memory_cache, invalidate_cache
from app.core.errors import AppError
from app.models.tables import Session as SessionModel, UploadedFile, QuotationDraft, User, OutputTemplateConfig, TemplateRevision, InsuranceTenure
from app.services.workspace_common import _is_valid_uuid_for_db


def get_session_filter_options(db: Session) -> dict[str, Any]:
    """Return distinct available companies and users who created or edited sessions."""
    cached = _memory_cache.get("sessions:filter_options")
    if cached is not None:
        return cached

    company_rows = db.scalars(
        select(SessionModel.detected_company)
        .join(UploadedFile, SessionModel.uploaded_file_id == UploadedFile.id)
        .where(UploadedFile.deleted_at.is_(None), SessionModel.detected_company.is_not(None))
        .distinct()
    ).all()
    companies = sorted([c.strip() for c in company_rows if c and c.strip()])

    owner_ids = db.scalars(
        select(SessionModel.owner_id)
        .join(UploadedFile, SessionModel.uploaded_file_id == UploadedFile.id)
        .where(UploadedFile.deleted_at.is_(None))
        .distinct()
    ).all()
    editor_ids = db.scalars(
        select(SessionModel.last_edited_by_id)
        .join(UploadedFile, SessionModel.uploaded_file_id == UploadedFile.id)
        .where(UploadedFile.deleted_at.is_(None), SessionModel.last_edited_by_id.is_not(None))
        .distinct()
    ).all()
    user_ids = set(owner_ids).union(set(editor_ids))

    user_list: list[dict[str, str]] = []
    if user_ids:
        users = db.scalars(select(User).where(User.id.in_(list(user_ids)))).all()
        for u in users:
            name = u.name or (u.email.split("@")[0].capitalize() if u.email else "User")
            user_list.append({"id": u.id, "name": name, "email": u.email, "role": u.role})
        user_list.sort(key=lambda x: x["name"])

    result = {
        "companies": companies,
        "users": user_list,
        "staff": user_list,  # Backward compatibility for existing consumers
    }
    _memory_cache.set("sessions:filter_options", result, ttl_seconds=60.0)
    return result


def create_session(
    db: Session,
    owner_id: str,
    uploaded_file_id: str,
    draft_id: str,
    detected_company: str | None = None,
    is_test: bool = False,
) -> SessionModel:
    session = SessionModel(
        owner_id=owner_id,
        uploaded_file_id=uploaded_file_id,
        draft_id=draft_id,
        detected_company=detected_company,
        is_test=is_test,
    )
    db.add(session)
    db.flush()
    invalidate_cache("sessions:filter_options")
    db.refresh(session)
    return session


def _needs_ledger_assignment_expr():
    return and_(
        SessionModel.is_test.is_(False),
        SessionModel.tenure_id.is_(None),
        or_(
            func.cast(QuotationDraft.display_options, String).ilike('%"needs_ledger_assignment": true%'),
            func.cast(QuotationDraft.display_options, String).ilike('%"needs_ledger_assignment":true%'),
        ),
    )


def _base_visible_sessions_query():
    return (
        select(SessionModel)
        .join(UploadedFile, SessionModel.uploaded_file_id == UploadedFile.id)
        .outerjoin(QuotationDraft, SessionModel.draft_id == QuotationDraft.id)
        .outerjoin(InsuranceTenure, SessionModel.tenure_id == InsuranceTenure.id)
        .where(
            UploadedFile.deleted_at.is_(None),
            SessionModel.status != "trash",
            or_(
                SessionModel.is_test.is_(True),
                and_(
                    SessionModel.tenure_id.is_not(None),
                    InsuranceTenure.id.is_not(None),
                    InsuranceTenure.is_discarded.is_(False),
                ),
                _needs_ledger_assignment_expr(),
            ),
        )
    )


def get_session_tab_counts(db: Session) -> dict[str, int]:
    """Return exact server-side session counts across all tabs."""
    base = _base_visible_sessions_query()
    all_cnt = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    test_cnt = (
        db.scalar(
            select(func.count()).select_from(
                base.where(SessionModel.is_test.is_(True)).subquery()
            )
        )
        or 0
    )
    unassigned_cnt = (
        db.scalar(
            select(func.count()).select_from(
                base.where(_needs_ledger_assignment_expr()).subquery()
            )
        )
        or 0
    )
    live_cnt = max(0, all_cnt - test_cnt)
    cn_cnt = (
        db.scalar(
            select(func.count()).select_from(
                base.where(
                    SessionModel.is_test.is_(False),
                    SessionModel.document_type == "covernote",
                ).subquery()
            )
        )
        or 0
    )
    quote_cnt = max(0, live_cnt - cn_cnt)
    from app.models.tables import UploadRun
    runs_cnt = db.scalar(select(func.count(UploadRun.id))) or 0
    return {
        "all": all_cnt,
        "live": live_cnt,
        "quotations": quote_cnt,
        "covernotes": cn_cnt,
        "unassigned": unassigned_cnt,
        "test": test_cnt,
        "staging_batches": int(runs_cnt),
    }


def purge_test_sessions(db: Session) -> int:
    """Move all active test/sandbox sessions to trash and detach any accidental tenure link."""
    rows = list(
        db.scalars(
            select(SessionModel).where(
                SessionModel.is_test.is_(True),
                SessionModel.status != "trash",
            )
        ).all()
    )
    for row in rows:
        row.status = "trash"
        row.tenure_id = None
        row.customer_id = None
        row.tracked_vehicle_id = None
    if rows:
        db.commit()
        invalidate_cache("sessions:filter_options")
    return len(rows)


def preload_session_templates(
    db: Session,
    sessions: list[SessionModel],
) -> dict[str, tuple[str | None, str]]:
    """Batch-resolve (template_id, template_name) for a list of sessions in 2 queries (zero N+1)."""
    rev_ids: set[str] = set()
    direct_tpl_ids: set[str] = set()
    for s in sessions:
        if s.draft:
            if s.draft.layout_override_template_id and _is_valid_uuid_for_db(db, s.draft.layout_override_template_id):
                direct_tpl_ids.add(s.draft.layout_override_template_id)
            elif s.draft.template_revision_id and _is_valid_uuid_for_db(db, s.draft.template_revision_id):
                rev_ids.add(s.draft.template_revision_id)
        if s.uploaded_file and s.uploaded_file.template_id and _is_valid_uuid_for_db(db, s.uploaded_file.template_id):
            direct_tpl_ids.add(s.uploaded_file.template_id)

    rev_to_tpl: dict[str, str] = {}
    if rev_ids:
        for rev in db.scalars(select(TemplateRevision).where(TemplateRevision.id.in_(list(rev_ids)))).all():
            if rev.template_id:
                rev_to_tpl[rev.id] = rev.template_id
                if _is_valid_uuid_for_db(db, rev.template_id):
                    direct_tpl_ids.add(rev.template_id)

    tpl_names: dict[str, str] = {}
    if direct_tpl_ids:
        for tpl in db.scalars(select(OutputTemplateConfig).where(OutputTemplateConfig.id.in_(list(direct_tpl_ids)))).all():
            tpl_names[tpl.id] = tpl.name

    out: dict[str, tuple[str | None, str]] = {}
    for s in sessions:
        tpl_id = None
        if s.draft:
            tpl_id = s.draft.layout_override_template_id
            if not tpl_id and s.draft.template_revision_id:
                tpl_id = rev_to_tpl.get(s.draft.template_revision_id)
        if not tpl_id and s.uploaded_file:
            tpl_id = s.uploaded_file.template_id
        tpl_name = tpl_names.get(tpl_id, "Agency Motor (Bilingual)") if tpl_id else "Agency Motor (Bilingual)"
        out[s.id] = (tpl_id, tpl_name)
    return out


def list_sessions(
    db: Session,
    user_id: str,
    search: str | None = None,
    company: str | None = None,
    staff_id: str | None = None,
    status: str | None = None,
    sort_by: str = "date_desc",
    limit: int = 50,
    offset: int = 0,
    type_filter: str | None = None,
) -> tuple[list[SessionModel], int]:
    base = _base_visible_sessions_query()
    if search:
        like = f"%{search.strip()}%"
        base = base.where(
            or_(
                SessionModel.detected_company.ilike(like),
                SessionModel.quotation_ref.ilike(like),
                UploadedFile.original_filename.ilike(like),
                func.cast(QuotationDraft.fields, String).ilike(like),
            )
        )
    if company and company.lower() != "all":
        base = base.where(SessionModel.detected_company.ilike(f"%{company.strip()}%"))
    if staff_id and staff_id.lower() != "all":
        base = base.where(or_(SessionModel.owner_id == staff_id, SessionModel.last_edited_by_id == staff_id))
    if status and status.lower() != "all":
        base = base.where(func.lower(QuotationDraft.status) == status.strip().lower())
    tf = (type_filter or "").strip().lower()
    if tf == "live":
        base = base.where(SessionModel.is_test.is_(False))
    elif tf == "test":
        base = base.where(SessionModel.is_test.is_(True))
    elif tf in ("quotation", "quotations", "comparison"):
        base = base.where(
            SessionModel.is_test.is_(False),
            or_(SessionModel.document_type.is_(None), SessionModel.document_type != "covernote"),
        )
    elif tf in ("covernote", "covernotes", "policy"):
        base = base.where(
            SessionModel.is_test.is_(False),
            SessionModel.document_type == "covernote",
        )
    elif tf == "unassigned":
        base = base.where(_needs_ledger_assignment_expr())

    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0

    bind = getattr(db, "bind", None)
    is_pg = bind is not None and getattr(bind, "dialect", None) is not None and bind.dialect.name == "postgresql"

    # Sorting (default: newest uploaded first)
    if sort_by in ("vehicle", "plate_asc"):
        if is_pg:
            plate_expr = func.coalesce(func.jsonb_extract_path_text(QuotationDraft.fields, "vehicle_no", "value"), "")
            base = base.order_by(
                (plate_expr == "").asc(),
                plate_expr.asc(),
                SessionModel.created_at.desc(),
            )
        else:
            base = base.order_by(SessionModel.created_at.desc())
    elif sort_by == "edited_desc":
        base = base.order_by(
            func.coalesce(SessionModel.last_edited_at, SessionModel.updated_at, SessionModel.created_at).desc(),
            SessionModel.created_at.desc(),
        )
    elif sort_by == "date_asc":
        base = base.order_by(SessionModel.created_at.asc())
    elif sort_by == "ref_desc":
        base = base.order_by(SessionModel.quotation_ref.desc().nullslast(), SessionModel.created_at.desc())
    elif sort_by == "ref_asc":
        base = base.order_by(SessionModel.quotation_ref.asc().nullsfirst(), SessionModel.created_at.asc())
    elif sort_by == "customer_asc":
        if is_pg:
            cust_expr = func.coalesce(func.jsonb_extract_path_text(QuotationDraft.fields, "customer_name", "value"), "")
            base = base.order_by((cust_expr == "").asc(), cust_expr.asc(), SessionModel.created_at.desc())
        else:
            base = base.order_by(SessionModel.created_at.desc())
    else:  # default date_desc
        base = base.order_by(SessionModel.created_at.desc())

    rows = list(
        db.scalars(
            base.options(
                joinedload(SessionModel.uploaded_file),
                joinedload(SessionModel.draft)
                .defer(QuotationDraft.scalar_decisions)
                .defer(QuotationDraft.warnings)
                .defer(QuotationDraft.layout_override),
                joinedload(SessionModel.owner),
                joinedload(SessionModel.last_edited_by),
            )
            .limit(limit)
            .offset(offset)
        ).all()
    )
    return rows, total


def get_session(db: Session, session_id: str) -> SessionModel:
    session = db.get(SessionModel, session_id)
    if not session:
        raise AppError("Session not found.", 404)
    return session


def touch_session_activity(
    db: Session,
    session_obj: SessionModel | None,
    user: User | None,
    *,
    now: datetime | None = None,
) -> None:
    """Stamp last_edited_at / last_edited_by_id / updated_at on any user work action."""
    if session_obj is None:
        return
    ts = now or datetime.now(timezone.utc)
    session_obj.last_edited_at = ts
    if user is not None and getattr(user, "id", None):
        session_obj.last_edited_by_id = user.id
    session_obj.updated_at = ts


def touch_tenure_sessions_activity(
    db: Session,
    tenure_id: str | None,
    user: User | None,
    *,
    now: datetime | None = None,
) -> None:
    """Stamp activity on every active session attached to `tenure_id` and the tenure itself."""
    if not tenure_id:
        return
    ts = now or datetime.now(timezone.utc)
    tenure = db.get(InsuranceTenure, tenure_id)
    if tenure is not None:
        tenure.updated_at = ts
    sessions = list(
        db.scalars(
            select(SessionModel).where(
                SessionModel.tenure_id == tenure_id,
                SessionModel.status != "trash",
            )
        ).all()
    )
    for sess in sessions:
        touch_session_activity(db, sess, user, now=ts)


def _safe_field_val(fields: Any, key: str) -> str:
    if not isinstance(fields, dict):
        return ""
    val = fields.get(key)
    if isinstance(val, dict):
        return str(val.get("value") or "").strip()
    if val is not None:
        return str(val).strip()
    return ""


def serialize_session(
    session: SessionModel,
    *args: Any,
    **kwargs: Any,
) -> dict:
    filename = session.uploaded_file.original_filename if session.uploaded_file else ""
    draft_status = getattr(session.draft, "status", "") if session.draft else ""
    fields = session.draft.fields if session.draft and isinstance(session.draft.fields, dict) else {}

    # Extract identifiers safely
    insured_name = _safe_field_val(fields, "customer_name") or _safe_field_val(fields, "insured_name")
    vehicle_plate = _safe_field_val(fields, "vehicle_no") or _safe_field_val(fields, "vehicle_number")
    chassis_no = _safe_field_val(fields, "chassis_no") or _safe_field_val(fields, "chassis_number")
    if not chassis_no and session.tracked_vehicle:
        chassis_no = session.tracked_vehicle.chassis_no or ""
    vehicle_model = _safe_field_val(fields, "car_model")
    total_premium = _safe_field_val(fields, "total_amount")

    # Author and edit attribution
    created_by_name = ""
    created_by_email = ""
    if session.owner:
        created_by_name = session.owner.name or (session.owner.email.split("@")[0].capitalize() if session.owner.email else "")
        created_by_email = session.owner.email
    if not created_by_name:
        created_by_name = "System"

    last_edited_by_name = None
    last_edited_by_email = None
    if session.last_edited_by:
        last_edited_by_name = session.last_edited_by.name or (session.last_edited_by.email.split("@")[0].capitalize() if session.last_edited_by.email else "")
        last_edited_by_email = session.last_edited_by.email

    quotation_ref = session.quotation_ref or _safe_field_val(fields, "quotation_reference")

    # Resolve bound or default template name
    preloaded_templates: dict[str, tuple[str | None, str]] | None = kwargs.get("preloaded_templates")
    if preloaded_templates and session.id in preloaded_templates:
        template_id, template_name = preloaded_templates[session.id]
    else:
        template_id = None
        template_name = None
        db_inst = kwargs.get("db") or (object_session(session) if session else None)
        if session.draft:
            template_id = session.draft.layout_override_template_id
            if not template_id and session.draft.template_revision_id:
                if db_inst and _is_valid_uuid_for_db(db_inst, session.draft.template_revision_id):
                    rev = db_inst.get(TemplateRevision, session.draft.template_revision_id)
                    if rev:
                        template_id = rev.template_id
        if not template_id and session.uploaded_file:
            template_id = session.uploaded_file.template_id

        if template_id and db_inst and _is_valid_uuid_for_db(db_inst, template_id):
            tpl = db_inst.get(OutputTemplateConfig, template_id)
            if tpl:
                template_name = tpl.name
        if not template_name:
            template_name = "Agency Motor (Bilingual)"

    from app.extraction.referred_case import is_referred_case_session

    opts = (
        session.draft.display_options
        if session.draft and isinstance(session.draft.display_options, dict)
        else {}
    )
    is_ref = is_referred_case_session(session, uploaded=session.uploaded_file, draft=session.draft)
    needs_assign = (
        bool(opts.get("needs_ledger_assignment"))
        and not session.tenure_id
        and not bool(getattr(session, "is_test", False))
    )

    return {
        "id": session.id,
        "owner_id": session.owner_id,
        "is_test": bool(getattr(session, "is_test", False)),
        "created_by": created_by_name,
        "created_by_email": created_by_email,
        "last_edited_by": last_edited_by_name,
        "last_edited_by_name": last_edited_by_name,
        "last_edited_by_id": getattr(session, "last_edited_by_id", None),
        "last_edited_by_email": last_edited_by_email,
        "last_edited_at": session.last_edited_at.isoformat() if getattr(session, "last_edited_at", None) else None,
        "is_edited": session.last_edited_at is not None,
        "uploaded_file_id": session.uploaded_file_id,
        "draft_id": session.draft_id,
        "template_id": template_id,
        "template_name": template_name,
        "tenure_id": session.tenure_id,
        "customer_id": session.customer_id,
        "tracked_vehicle_id": session.tracked_vehicle_id,
        "detected_company": session.detected_company,
        "quotation_ref": quotation_ref,
        "filename": filename,
        "status": session.status,
        "draft_status": draft_status,
        "insured_name": insured_name,
        "vehicle_plate": vehicle_plate,
        "chassis_no": chassis_no,
        "vehicle_model": vehicle_model,
        "total_premium": total_premium,
        "quotation_status": session.quotation_status or "pending",
        "document_type": getattr(session, "document_type", "quotation"),
        "is_referred_case": is_ref,
        "needs_ledger_assignment": needs_assign,
        "unassigned_reason": opts.get("unassigned_reason") if isinstance(opts.get("unassigned_reason"), str) else None,
        "candidate_tenure_ids": list(opts.get("candidate_tenure_ids") or []) if isinstance(opts.get("candidate_tenure_ids"), list) else [],
        "detected_ref_plate": opts.get("detected_ref_plate") if isinstance(opts.get("detected_ref_plate"), str) else None,
        "converted_from_image": bool(opts.get("converted_from_image")),
        "policy_number": getattr(session, "policy_number", None),
        "miss_reason": session.miss_reason,
        "coverage_start_date": session.coverage_start_date.isoformat() if session.coverage_start_date else None,
        "coverage_end_date": session.coverage_end_date.isoformat() if session.coverage_end_date else None,
        "created_at": session.created_at.isoformat() if session.created_at else None,
        "updated_at": session.updated_at.isoformat() if session.updated_at else None,
    }


def archive_superseded_company_sessions(
    db: Session,
    tenure_id: str,
    company_id: str | None,
    detected_company: str | None,
    current_session_id: str,
) -> list[str]:
    """Demote older sessions for the same insurer under this tenure."""
    if not tenure_id:
        return []

    clean_comp = (detected_company or "").strip().lower()
    query = select(SessionModel).where(
        SessionModel.tenure_id == tenure_id,
        SessionModel.id != current_session_id,
        SessionModel.status != "trash",
        or_(
            SessionModel.document_type.is_(None),
            SessionModel.document_type.notin_(["covernote", "unlinked_covernote"]),
        ),
    )
    older_sessions = list(db.scalars(query).all())
    demoted_ids: list[str] = []

    from app.domain.quote_sync_engine import resolve_session_company_id

    for old_s in older_sessions:
        match = False
        old_cid = resolve_session_company_id(old_s)
        if company_id and old_cid and old_cid == company_id:
            match = True
        elif clean_comp and old_s.detected_company and old_s.detected_company.strip().lower() == clean_comp:
            match = True

        if match:
            old_s.is_tenure_active = False
            old_s.duplicate_resolution = "superseded"
            demoted_ids.append(old_s.id)

    return demoted_ids

