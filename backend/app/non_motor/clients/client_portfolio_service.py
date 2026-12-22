"""Client Account CRUD, safe merge, Policy Programs & multi-year portfolio trees (`rl_nonmotor`)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.errors import AppError
from app.non_motor.domain.flexible_dates import compute_expiry_info
from app.non_motor.models import (
    NonMotorClient,
    NonMotorIntakeItem,
    NonMotorPolicyProgram,
    NonMotorSession,
    utcnow,
)

_ZERO = Decimal("0.00")


def normalize_client_name(raw: str | None) -> str:
    """Normalize company/person name for duplicate-safe matching (no regex)."""
    txt = str(raw or "").strip().lower()
    if not txt:
        return ""
    cleaned_chars = [ch if (ch.isalnum() or ch.isspace()) else " " for ch in txt]
    return " ".join("".join(cleaned_chars).split())[:255]


def normalize_brn(raw: str | None) -> str | None:
    """Normalize Malaysian BRN/SSM/NRIC into uppercase alphanumeric key."""
    txt = "".join(ch for ch in str(raw or "").upper() if ch.isalnum())
    return txt[:64] or None


def _fmt_dec(val: Decimal | None) -> str:
    amount = val if isinstance(val, Decimal) else _ZERO
    return f"RM {amount:,.2f}"


def _to_dec(val: Any) -> Decimal:
    if val is None:
        return _ZERO
    if isinstance(val, Decimal):
        return val
    try:
        return Decimal(str(val))
    except Exception:
        return _ZERO


def _get_active_client(db: Session, client_id: str) -> NonMotorClient:
    client = db.scalar(
        select(NonMotorClient).where(
            NonMotorClient.id == client_id,
            NonMotorClient.deleted_at.is_(None),
        )
    )
    if client is None:
        raise AppError("Client account not found.", 404)
    return client


def _get_active_program(db: Session, program_id: str) -> NonMotorPolicyProgram:
    prog = db.scalar(
        select(NonMotorPolicyProgram).where(
            NonMotorPolicyProgram.id == program_id,
            NonMotorPolicyProgram.deleted_at.is_(None),
        )
    )
    if prog is None:
        raise AppError("Policy program not found.", 404)
    return prog


def find_or_create_client(
    db: Session,
    *,
    display_name: str,
    brn_or_nric: str | None = None,
) -> tuple[NonMotorClient, bool]:
    """Locate an active client by BRN/NRIC or normalized name, creating one if absent."""
    clean_name = (display_name or "").strip()[:255]
    norm_name = normalize_client_name(clean_name)
    norm_brn = normalize_brn(brn_or_nric)
    if not clean_name or not norm_name:
        raise AppError("Client display name cannot be empty.", 400)

    if norm_brn:
        by_brn = db.scalar(
            select(NonMotorClient).where(
                NonMotorClient.brn_or_nric == norm_brn,
                NonMotorClient.deleted_at.is_(None),
            )
        )
        if by_brn is not None:
            return by_brn, False

    by_name = db.scalar(
        select(NonMotorClient).where(
            NonMotorClient.normalized_name == norm_name,
            NonMotorClient.deleted_at.is_(None),
        )
    )
    if by_name is not None:
        if norm_brn and not by_name.brn_or_nric:
            by_name.brn_or_nric = norm_brn
        return by_name, False

    client = NonMotorClient(
        display_name=clean_name,
        normalized_name=norm_name,
        brn_or_nric=norm_brn,
        notes="",
    )
    db.add(client)
    db.flush()
    return client, True


def find_or_create_program(
    db: Session,
    *,
    client_id: str | None,
    class_slug: str | None,
    master_policy_no_norm: str | None,
    insurer_name: str | None,
    risk_location_short: str | None,
    fallback_name: str,
) -> tuple[NonMotorPolicyProgram, bool]:
    """Locate an active Policy Program by master policy no. or exact client/class/insurer."""
    clean_pol = (master_policy_no_norm or "").strip().upper()[:120] or None
    clean_cls = (class_slug or "").strip().lower()[:64] or None
    clean_ins = (insurer_name or "").strip()[:160] or None

    if clean_pol:
        stmt = select(NonMotorPolicyProgram).where(
            NonMotorPolicyProgram.master_policy_no_norm == clean_pol,
            NonMotorPolicyProgram.deleted_at.is_(None),
        )
        if client_id:
            stmt = stmt.where(NonMotorPolicyProgram.client_id == client_id)
        found = db.scalar(stmt)
        if found is not None:
            return found, False

    if client_id and clean_cls and clean_ins:
        candidates = list(
            db.scalars(
                select(NonMotorPolicyProgram).where(
                    NonMotorPolicyProgram.client_id == client_id,
                    NonMotorPolicyProgram.class_slug == clean_cls,
                    NonMotorPolicyProgram.deleted_at.is_(None),
                )
            ).all()
        )
        norm_ins = normalize_client_name(clean_ins)
        for cand in candidates:
            if normalize_client_name(cand.insurer_name) == norm_ins:
                if clean_pol and not cand.master_policy_no_norm:
                    cand.master_policy_no_norm = clean_pol
                return cand, False

    title_parts = [p for p in (fallback_name.strip(), (risk_location_short or "").strip()[:80]) if p]
    prog_name = " · ".join(title_parts)[:220] or "General Policy Program"
    prog = NonMotorPolicyProgram(
        client_id=client_id,
        class_slug=clean_cls,
        program_name=prog_name,
        master_policy_no_norm=clean_pol,
        insurer_name=clean_ins,
        risk_location_short=(risk_location_short or "").strip()[:300] or None,
        is_active=True,
    )
    db.add(prog)
    db.flush()
    return prog, True


def _serialize_cycle_summary(sess: NonMotorSession) -> dict[str, Any]:
    archived = bool(getattr(sess, "is_historical_archive", False))
    cycle_year = getattr(sess, "cycle_year", None)
    if cycle_year is None:
        if sess.existing_period_from:
            cycle_year = sess.existing_period_from.year
        elif sess.existing_period_to:
            cycle_year = sess.existing_period_to.year
    if archived:
        expiry_info = {
            "days_until_expiry": None,
            "urgency": "archived",
            "urgency_label": f"Archived · {cycle_year}" if cycle_year else "Archived",
        }
    else:
        expiry_info = compute_expiry_info(sess.existing_period_to)
    si_val = sess.renewal_total_sum_insured if sess.renewal_total_sum_insured is not None else sess.existing_total_sum_insured
    due_val = sess.renewal_total_due if sess.renewal_total_due is not None else sess.existing_total_due
    return {
        "id": str(sess.id),
        "title": sess.title,
        "policy_class": sess.policy_class,
        "policy_no": sess.renewal_policy_no or sess.existing_policy_no,
        "existing_policy_no": sess.existing_policy_no,
        "renewal_quote_no": sess.renewal_quote_no,
        "renewal_policy_no": sess.renewal_policy_no,
        "insurer_name": sess.insurer_name,
        "risk_location_short": sess.risk_location_short,
        "cycle_year": cycle_year,
        "period_from": sess.existing_period_from.isoformat() if sess.existing_period_from else None,
        "period_to": sess.existing_period_to.isoformat() if sess.existing_period_to else None,
        "sum_insured": _fmt_dec(si_val) if si_val is not None else None,
        "total_due": _fmt_dec(due_val) if due_val is not None else None,
        "workflow_stage": sess.workflow_stage or "draft",
        "status": sess.status,
        "is_historical_archive": archived,
        "archive_reason": getattr(sess, "archive_reason", None),
        "final_locked": bool(getattr(sess, "final_locked_at", None)),
        "previous_session_id": str(sess.previous_session_id) if sess.previous_session_id else None,
        "mismatch_count": int(sess.mismatch_count or 0),
        "open_warnings_count": sum(1 for w in (sess.warnings or []) if w.status == "open"),
        **expiry_info,
    }


def _cycle_sort_key(sess: NonMotorSession) -> tuple[int, date, str]:
    yr = getattr(sess, "cycle_year", None)
    anchor = sess.existing_period_from or sess.existing_period_to or date(1900, 1, 1)
    return (int(yr) if yr is not None else anchor.year, anchor, str(sess.created_at or ""))


def _serialize_client_row(
    client: NonMotorClient,
    programs: list[NonMotorPolicyProgram],
    sessions: list[NonMotorSession],
) -> dict[str, Any]:
    active_sessions = [s for s in sessions if not bool(getattr(s, "is_historical_archive", False)) and s.workflow_stage != "not_renewing"]
    archived_sessions = [s for s in sessions if bool(getattr(s, "is_historical_archive", False))]
    si_sum = sum((_to_dec(s.renewal_total_sum_insured if s.renewal_total_sum_insured is not None else s.existing_total_sum_insured) for s in active_sessions), _ZERO)
    due_sum = sum((_to_dec(s.renewal_total_due if s.renewal_total_due is not None else s.existing_total_due) for s in active_sessions), _ZERO)
    expiries = sorted(s.existing_period_to for s in active_sessions if s.existing_period_to is not None)
    classes = sorted({s.policy_class.strip() for s in sessions if s.policy_class and s.policy_class.strip()})
    insurers = sorted({s.insurer_name.strip() for s in sessions if s.insurer_name and s.insurer_name.strip()})
    return {
        "id": str(client.id),
        "display_name": client.display_name,
        "brn_or_nric": client.brn_or_nric,
        "primary_contact_name": client.primary_contact_name,
        "primary_contact_email": client.primary_contact_email,
        "primary_contact_phone": client.primary_contact_phone,
        "notes": client.notes or "",
        "program_count": len(programs),
        "active_cycle_count": len(active_sessions),
        "archived_cycle_count": len(archived_sessions),
        "total_active_sum_insured": _fmt_dec(si_sum),
        "total_active_due": _fmt_dec(due_sum),
        "earliest_active_expiry": expiries[0].isoformat() if expiries else None,
        "classes": classes,
        "insurers": insurers,
        "updated_at": client.updated_at.isoformat() if client.updated_at else None,
    }


def list_clients(db: Session, *, query: str | None = None) -> dict[str, Any]:
    """List active Non-Motor Client Accounts with backend Decimal rollups and search."""
    clients = list(
        db.scalars(
            select(NonMotorClient)
            .where(NonMotorClient.deleted_at.is_(None))
            .order_by(NonMotorClient.display_name.asc())
        ).all()
    )
    if not clients:
        return {"clients": [], "total": 0}
    client_ids = [c.id for c in clients]
    programs = list(
        db.scalars(
            select(NonMotorPolicyProgram).where(
                NonMotorPolicyProgram.client_id.in_(client_ids),
                NonMotorPolicyProgram.deleted_at.is_(None),
            )
        ).all()
    )
    sessions = list(
        db.scalars(
            select(NonMotorSession)
            .options(selectinload(NonMotorSession.warnings))
            .where(
                NonMotorSession.client_id.in_(client_ids),
                NonMotorSession.deleted_at.is_(None),
            )
        ).all()
    )
    progs_by_client: dict[str, list[NonMotorPolicyProgram]] = {}
    for p in programs:
        if p.client_id:
            progs_by_client.setdefault(str(p.client_id), []).append(p)
    sess_by_client: dict[str, list[NonMotorSession]] = {}
    for s in sessions:
        if s.client_id:
            sess_by_client.setdefault(str(s.client_id), []).append(s)

    q = (query or "").strip().lower()
    rows: list[dict[str, Any]] = []
    for c in clients:
        cid = str(c.id)
        c_progs = progs_by_client.get(cid, [])
        c_sess = sess_by_client.get(cid, [])
        if q:
            haystack = [
                c.display_name or "",
                c.brn_or_nric or "",
                c.primary_contact_name or "",
                c.primary_contact_email or "",
            ]
            for s in c_sess:
                haystack.extend([
                    s.existing_policy_no or "",
                    s.renewal_policy_no or "",
                    s.renewal_quote_no or "",
                    s.risk_location_short or "",
                    s.policy_class or "",
                ])
            if not any(q in h.lower() for h in haystack):
                continue
        rows.append(_serialize_client_row(c, c_progs, c_sess))
    return {"clients": rows, "total": len(rows)}


def get_client_portfolio(db: Session, client_id: str) -> dict[str, Any]:
    """Return full Client -> Policy Programs -> Chronological Yearly Cycles tree."""
    client = _get_active_client(db, client_id)
    programs = list(
        db.scalars(
            select(NonMotorPolicyProgram)
            .where(
                NonMotorPolicyProgram.client_id == client.id,
                NonMotorPolicyProgram.deleted_at.is_(None),
            )
            .order_by(NonMotorPolicyProgram.program_name.asc())
        ).all()
    )
    sessions = list(
        db.scalars(
            select(NonMotorSession)
            .options(selectinload(NonMotorSession.warnings))
            .where(
                NonMotorSession.client_id == client.id,
                NonMotorSession.deleted_at.is_(None),
            )
        ).all()
    )
    sess_by_prog: dict[str, list[NonMotorSession]] = {}
    orphan_sessions: list[NonMotorSession] = []
    prog_ids = {str(p.id) for p in programs}
    for s in sessions:
        pid = str(s.program_id) if s.program_id else ""
        if pid and pid in prog_ids:
            sess_by_prog.setdefault(pid, []).append(s)
        else:
            orphan_sessions.append(s)

    serialized_programs: list[dict[str, Any]] = []
    for p in programs:
        cycles = sorted(sess_by_prog.get(str(p.id), []), key=_cycle_sort_key)
        serialized_programs.append({
            "id": str(p.id),
            "program_name": p.program_name,
            "class_slug": p.class_slug,
            "master_policy_no_norm": p.master_policy_no_norm,
            "insurer_name": p.insurer_name,
            "risk_location_short": p.risk_location_short,
            "is_active": bool(p.is_active),
            "cycles": [_serialize_cycle_summary(s) for s in cycles],
        })
    if orphan_sessions:
        serialized_programs.append({
            "id": "unassigned",
            "program_name": "Other Policies",
            "class_slug": None,
            "master_policy_no_norm": None,
            "insurer_name": None,
            "risk_location_short": None,
            "is_active": True,
            "cycles": [_serialize_cycle_summary(s) for s in sorted(orphan_sessions, key=_cycle_sort_key)],
        })

    return {
        "client": _serialize_client_row(client, programs, sessions),
        "programs": serialized_programs,
    }


def create_client(
    db: Session,
    *,
    display_name: str,
    brn_or_nric: str | None = None,
    primary_contact_name: str | None = None,
    primary_contact_email: str | None = None,
    primary_contact_phone: str | None = None,
    notes: str = "",
) -> dict[str, Any]:
    clean_name = (display_name or "").strip()[:255]
    norm_name = normalize_client_name(clean_name)
    if not clean_name or not norm_name:
        raise AppError("Client name cannot be empty.", 400)
    dup = db.scalar(
        select(NonMotorClient).where(
            NonMotorClient.normalized_name == norm_name,
            NonMotorClient.deleted_at.is_(None),
        )
    )
    if dup is not None:
        raise AppError(f"A client named '{dup.display_name}' already exists.", 409)
    client = NonMotorClient(
        display_name=clean_name,
        normalized_name=norm_name,
        brn_or_nric=normalize_brn(brn_or_nric),
        primary_contact_name=(primary_contact_name or "").strip()[:160] or None,
        primary_contact_email=(primary_contact_email or "").strip()[:255] or None,
        primary_contact_phone=(primary_contact_phone or "").strip()[:60] or None,
        notes=(notes or "").strip(),
    )
    db.add(client)
    db.commit()
    return get_client_portfolio(db, str(client.id))


def update_client(
    db: Session,
    client_id: str,
    *,
    display_name: str | None = None,
    brn_or_nric: str | None = None,
    primary_contact_name: str | None = None,
    primary_contact_email: str | None = None,
    primary_contact_phone: str | None = None,
    notes: str | None = None,
) -> dict[str, Any]:
    client = _get_active_client(db, client_id)
    if display_name is not None:
        clean_name = display_name.strip()[:255]
        norm_name = normalize_client_name(clean_name)
        if not clean_name or not norm_name:
            raise AppError("Client name cannot be empty.", 400)
        dup = db.scalar(
            select(NonMotorClient).where(
                NonMotorClient.normalized_name == norm_name,
                NonMotorClient.id != client.id,
                NonMotorClient.deleted_at.is_(None),
            )
        )
        if dup is not None:
            raise AppError(f"Another client named '{dup.display_name}' already exists.", 409)
        client.display_name = clean_name
        client.normalized_name = norm_name
    if brn_or_nric is not None:
        client.brn_or_nric = normalize_brn(brn_or_nric)
    if primary_contact_name is not None:
        client.primary_contact_name = primary_contact_name.strip()[:160] or None
    if primary_contact_email is not None:
        client.primary_contact_email = primary_contact_email.strip()[:255] or None
    if primary_contact_phone is not None:
        client.primary_contact_phone = primary_contact_phone.strip()[:60] or None
    if notes is not None:
        client.notes = notes.strip()
    client.updated_at = utcnow()
    db.commit()
    return get_client_portfolio(db, str(client.id))


def merge_clients(
    db: Session,
    *,
    source_client_id: str,
    target_client_id: str,
) -> dict[str, Any]:
    """Safely merge source client into target client with zero data loss."""
    if source_client_id == target_client_id:
        raise AppError("Choose two different clients to merge.", 400)
    src = _get_active_client(db, source_client_id)
    dst = _get_active_client(db, target_client_id)

    for prog in db.scalars(select(NonMotorPolicyProgram).where(NonMotorPolicyProgram.client_id == src.id)).all():
        prog.client_id = dst.id
        prog.updated_at = utcnow()
    for sess in db.scalars(select(NonMotorSession).where(NonMotorSession.client_id == src.id)).all():
        sess.client_id = dst.id
        sess.updated_at = utcnow()
    for item in db.scalars(select(NonMotorIntakeItem).where(NonMotorIntakeItem.matched_client_id == src.id)).all():
        item.matched_client_id = dst.id
        item.updated_at = utcnow()

    if not dst.brn_or_nric and src.brn_or_nric:
        dst.brn_or_nric = src.brn_or_nric
    if not dst.primary_contact_name and src.primary_contact_name:
        dst.primary_contact_name = src.primary_contact_name
    if not dst.primary_contact_email and src.primary_contact_email:
        dst.primary_contact_email = src.primary_contact_email
    if not dst.primary_contact_phone and src.primary_contact_phone:
        dst.primary_contact_phone = src.primary_contact_phone
    if src.notes and src.notes.strip():
        dst.notes = f"{dst.notes}\n{src.notes}".strip() if dst.notes else src.notes.strip()

    now = utcnow()
    src.deleted_at = now
    src.updated_at = now
    dst.updated_at = now
    db.commit()
    return get_client_portfolio(db, str(dst.id))


def link_session_to_client(
    db: Session,
    *,
    session_id: str,
    client_id: str | None,
    program_id: str | None = None,
    cycle_year: int | None = None,
) -> dict[str, Any]:
    """Attach or detach a session from a Client Account and Policy Program."""
    from app.non_motor.sessions.session_crud_service import get_active_session, get_session_detail

    sess = get_active_session(db, session_id)
    if client_id:
        _get_active_client(db, client_id)
        sess.client_id = client_id
    else:
        sess.client_id = None
    if program_id:
        prog = _get_active_program(db, program_id)
        sess.program_id = str(prog.id)
        if not sess.client_id and prog.client_id:
            sess.client_id = str(prog.client_id)
    elif program_id == "":
        sess.program_id = None
    if cycle_year is not None:
        sess.cycle_year = int(cycle_year)
    sess.updated_at = utcnow()
    db.commit()
    return get_session_detail(db, session_id)


def auto_link_unassigned_sessions(db: Session) -> dict[str, Any]:
    """Backfill Client Accounts, Policy Programs & yearly chains for existing deals."""
    from app.non_motor.intake.timeline_linker import relink_program_chronology

    rows = list(
        db.scalars(
            select(NonMotorSession).where(
                NonMotorSession.deleted_at.is_(None),
                NonMotorSession.client_id.is_(None),
                NonMotorSession.insured_name.is_not(None),
            )
        ).all()
    )
    linked_count = 0
    clients_created = 0
    touched_programs: set[str] = set()
    for sess in rows:
        name = (sess.insured_name or "").strip()
        if not name:
            continue
        client, created = find_or_create_client(db, display_name=name)
        if created:
            clients_created += 1
        cls_slug = (sess.class_ids[0] if getattr(sess, "class_ids", None) else None) or sess.policy_class
        prog, _ = find_or_create_program(
            db,
            client_id=str(client.id),
            class_slug=str(cls_slug)[:64] if cls_slug else None,
            master_policy_no_norm=sess.existing_policy_no_norm,
            insurer_name=sess.insurer_name,
            risk_location_short=sess.risk_location_short,
            fallback_name=sess.policy_class or "Commercial Policy",
        )
        sess.client_id = str(client.id)
        sess.program_id = str(prog.id)
        if sess.cycle_year is None:
            if sess.existing_period_from:
                sess.cycle_year = sess.existing_period_from.year
            elif sess.existing_period_to:
                sess.cycle_year = sess.existing_period_to.year
        touched_programs.add(str(prog.id))
        linked_count += 1
    db.flush()
    for pid in touched_programs:
        relink_program_chronology(db, pid)
    db.commit()
    return {"linked_sessions": linked_count, "clients_created": clients_created}
